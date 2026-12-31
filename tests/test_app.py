from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from helpers import SITE, USER_AGENT, FakeSolver, service_with
from scraper import (
    Action,
    Diagnosis,
    Layer,
    RenderError,
    SolveResult,
    SolverUnavailable,
)

from solver import __version__
from solver.app import create_app
from solver.config import Settings


@pytest.fixture
def fake() -> FakeSolver:
    return FakeSolver()


@pytest.fixture
def client(tmp_path: Path, fake: FakeSolver) -> Iterator[TestClient]:
    service, _ = service_with(tmp_path, fake)
    with TestClient(create_app(service.settings, service)) as client:
        yield client


def ask(client: TestClient, **fields: object) -> dict[str, object]:
    reply = client.post("/v1", json={"cmd": "request.get", "url": SITE, **fields})
    said: dict[str, object] = reply.json()
    said["http"] = reply.status_code
    return said


class TestThePagesThatSayItIsUp:
    def test_the_front_page_says_what_the_service_is(
        self, client: TestClient, fake: FakeSolver
    ) -> None:
        fake.interactive = True

        said = client.get("/").json()

        assert said["msg"] == "Solver is ready!"
        assert said["version"] == __version__
        assert said["interactive"] is True
        assert said["tick"] is True

    def test_the_user_agent_is_there_once_a_browser_has_answered(
        self, client: TestClient
    ) -> None:
        assert client.get("/").json()["userAgent"] == ""

        ask(client)

        assert client.get("/").json()["userAgent"] == USER_AGENT

    def test_health(self, client: TestClient) -> None:
        assert client.get("/health").json() == {"status": "ok"}

    def test_health_says_when_no_browser_starts(
        self, client: TestClient, fake: FakeSolver
    ) -> None:
        fake.error = SolverUnavailable("the browser exited immediately (status 127)")
        ask(client)

        said = client.get("/health")

        # Docker asks with a client that takes the status for the answer.
        assert said.status_code == 503
        assert said.json()["status"] == "error"
        assert "exited immediately (status 127)" in said.json()["message"]

        fake.error = None
        ask(client)

        assert client.get("/health").json() == {"status": "ok"}


class TestAnAnswer:
    def test_a_page_is_answered_in_the_shape_of_the_interface(
        self, client: TestClient
    ) -> None:
        said = ask(client)

        assert said["http"] == 200
        assert said["status"] == "ok"
        assert said["message"] == "Challenge not detected!"
        assert said["version"] == __version__
        assert isinstance(said["startTimestamp"], int)
        assert said["endTimestamp"] >= said["startTimestamp"]  # type: ignore[operator]
        solution = said["solution"]
        assert isinstance(solution, dict)
        assert solution["response"].startswith("<html>")
        assert solution["headers"] == {}

    def test_a_failure_is_a_500_with_the_word_error_in_front(
        self, client: TestClient
    ) -> None:
        said = ask(client, url="http://127.0.0.1/")

        assert said["http"] == 500
        assert said["status"] == "error"
        assert str(said["message"]).startswith("Error: ")
        assert said["pending"] is False
        assert said["wantsPerson"] == ""
        assert said["refusal"] is None
        assert said["pageStatus"] == 0
        assert said["unavailable"] is False
        assert "solution" not in said

    def test_a_browser_that_does_not_start_is_a_sentence(
        self, client: TestClient, fake: FakeSolver
    ) -> None:
        fake.error = SolverUnavailable("the browser exited immediately (status 1)")

        said = ask(client)

        assert said["http"] == 500
        assert said["unavailable"] is True
        assert "exited immediately (status 1)" in str(said["message"])

    def test_a_page_without_what_was_waited_for_has_its_status(
        self, client: TestClient, fake: FakeSolver
    ) -> None:
        fake.error = RenderError("#toc never appeared", status=404)

        said = ask(client, waitFor="#toc")

        assert said["http"] == 500
        assert said["pageStatus"] == 404
        assert said["unavailable"] is False

    def test_a_failure_says_what_the_site_refused(
        self, client: TestClient, fake: FakeSolver
    ) -> None:
        met = Diagnosis(Action.ROTATE, Layer.IP_REPUTATION, "blocked by Cloudflare")
        fake.error = RenderError("#toc never appeared", refusal=met)

        said = ask(client, waitFor="#toc")

        assert said["http"] == 500
        assert said["pending"] is False
        assert said["refusal"] == {
            "action": "rotate",
            "layer": 1,
            "detail": "blocked by Cloudflare",
            "wantsPerson": "",
        }

    def test_a_check_still_up_says_pending(
        self, client: TestClient, fake: FakeSolver
    ) -> None:
        fake.result = SolveResult({}, USER_AGENT, pending=True)

        said = ask(client, returnOnlyCookies=True)

        assert said["http"] == 500
        assert said["pending"] is True
        assert said["wantsPerson"] == ""
        assert "Timeout after" in str(said["message"])

    def test_a_check_for_a_person_says_whose_it_is(
        self, client: TestClient, fake: FakeSolver
    ) -> None:
        fake.result = SolveResult(
            {}, USER_AGENT, pending=True, wants_person="Visit Blocker"
        )

        said = ask(client, returnOnlyCookies=True)

        assert said["http"] == 500
        assert said["pending"] is True
        assert said["wantsPerson"] == "Visit Blocker"

    @pytest.mark.parametrize("body", ["not json", "[1, 2]", '"text"'])
    def test_a_body_that_is_no_command_is_a_failure_and_not_a_crash(
        self, client: TestClient, body: str
    ) -> None:
        reply = client.post(
            "/v1", content=body, headers={"content-type": "application/json"}
        )

        assert reply.status_code == 500
        assert reply.json()["status"] == "error"

    def test_a_solver_that_breaks_says_a_sentence_and_not_its_trace(
        self, client: TestClient, fake: FakeSolver
    ) -> None:
        fake.error = RuntimeError("secret detail of the machine")

        said = ask(client)

        assert said["http"] == 500
        assert "secret detail" not in str(said["message"])

    def test_sessions_are_listed(self, client: TestClient) -> None:
        client.post("/v1", json={"cmd": "sessions.create", "session": "book"})

        said = client.post("/v1", json={"cmd": "sessions.list"}).json()

        assert said["status"] == "ok"
        assert said["sessions"] == ["book"]


class TestTheToken:
    @pytest.fixture
    def locked(self, tmp_path: Path, fake: FakeSolver) -> Iterator[TestClient]:
        service, _ = service_with(tmp_path, fake, token="s3cret")
        with TestClient(create_app(service.settings, service)) as client:
            yield client

    @pytest.mark.parametrize(
        "headers",
        [{}, {"Authorization": "Bearer wrong"}, {"Authorization": "Basic s3cret"}],
    )
    def test_a_command_without_it_is_refused(
        self, locked: TestClient, fake: FakeSolver, headers: dict[str, str]
    ) -> None:
        reply = locked.post(
            "/v1", json={"cmd": "request.get", "url": SITE}, headers=headers
        )

        assert reply.status_code == 401
        assert reply.json()["status"] == "error"
        assert fake.calls == []

    def test_a_command_with_it_is_answered(self, locked: TestClient) -> None:
        reply = locked.post(
            "/v1",
            json={"cmd": "request.get", "url": SITE},
            headers={"Authorization": "Bearer s3cret"},
        )

        assert reply.status_code == 200

    def test_the_pages_that_say_it_is_up_need_none(self, locked: TestClient) -> None:
        assert locked.get("/health").status_code == 200
        assert locked.get("/").status_code == 200


def test_the_settings_come_from_the_environment(tmp_path: Path) -> None:
    settings = Settings.from_env(
        {
            "SOLVER_API_TOKEN": " t ",
            "SOLVER_BROWSER": "Auto",
            "SOLVER_TICK": "off",
            "SOLVER_BROWSERS": "3",
            "SOLVER_MAX_TIMEOUT": "120",
            "SOLVER_ALLOW_PRIVATE": "yes",
            "SOLVER_DATA": str(tmp_path),
        }
    )

    assert settings == Settings(
        token="t",
        mode="auto",
        tick=False,
        browsers=3,
        max_timeout=120.0,
        allow_private=True,
        data_dir=tmp_path,
    )


def test_nothing_set_is_a_hidden_browser_that_ticks() -> None:
    settings = Settings.from_env({})

    assert settings.mode == "headless"
    assert settings.tick is True
    assert settings.browsers == 1
    assert settings.token == ""
    assert settings.allow_private is False


@pytest.mark.parametrize(
    "env",
    [
        {"SOLVER_BROWSER": "visible"},
        {"SOLVER_TICK": "maybe"},
        {"SOLVER_BROWSERS": "0"},
        {"SOLVER_MAX_TIMEOUT": "soon"},
    ],
)
def test_a_setting_that_cannot_be_meant_stops_the_start(env: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        Settings.from_env(env)
