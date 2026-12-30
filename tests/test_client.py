"""The service and the scraper's own client for it, over a real socket.

Each half has tests of its own against a stand-in for the other. These are the ones
that fail when the two stop agreeing on a field.
"""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import uvicorn
from helpers import SITE, USER_AGENT, FakeSolver, service_with
from scraper import (
    Action,
    Diagnosis,
    FlareSolverrSolver,
    Layer,
    RenderedPage,
    RenderError,
    SolveResult,
)
from scraper.browser import SolveError, StillUp

from solver.app import create_app


@pytest.fixture
def fake() -> FakeSolver:
    return FakeSolver()


@pytest.fixture
def endpoint(tmp_path: Path, fake: FakeSolver) -> Iterator[str]:
    service, _ = service_with(tmp_path, fake, token="s3cret")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(service.settings, service),
            host="127.0.0.1",
            port=port,
            log_level="warning",
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    assert server.started
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(10)


def test_a_pass_arrives_as_the_browser_gave_it(endpoint: str, fake: FakeSolver) -> None:
    fake.result = SolveResult({"cf_clearance": "abc"}, USER_AGENT, 1900000000.0)
    client = FlareSolverrSolver(endpoint, token="s3cret")

    result = client.solve(SITE, proxy="socks5h://tor:9050", timeout=30)

    assert result.cookies == {"cf_clearance": "abc"}
    assert result.user_agent == USER_AGENT
    assert result.expires_at == 1900000000.0
    assert result.cleared
    # As Chrome takes it, and what the browser was given is what was asked for.
    assert fake.calls[0]["proxy"] == "socks5://tor:9050"
    assert 29 < fake.calls[0]["timeout"] <= 30


def test_being_let_in_without_a_cookie_counts(endpoint: str, fake: FakeSolver) -> None:
    fake.result = SolveResult({}, USER_AGENT, 0.0, True)

    result = FlareSolverrSolver(endpoint, token="s3cret").solve(SITE)

    assert result.cleared
    assert result.cookies == {}


def test_a_check_that_waits_for_a_click_reads_as_pending(
    endpoint: str, fake: FakeSolver
) -> None:
    fake.result = SolveResult({}, USER_AGENT, pending=True)

    result = FlareSolverrSolver(endpoint, token="s3cret").solve(SITE)

    assert result.pending
    assert not result.cleared


def test_a_check_for_a_person_arrives_with_the_name_of_its_product(
    endpoint: str, fake: FakeSolver
) -> None:
    client = FlareSolverrSolver(endpoint, token="s3cret")
    fake.result = SolveResult(
        {}, USER_AGENT, pending=True, wants_person="Visit Blocker"
    )

    result = client.solve(SITE)

    assert result.pending
    assert result.wants_person == "Visit Blocker"

    fake.error = StillUp("hCaptcha").error(SITE, 60)
    with pytest.raises(RenderError, match="the check of hCaptcha") as raised:
        client.render(SITE)
    assert raised.value.wants_person == "hCaptcha"


def test_a_refusal_of_the_service_is_an_error_with_its_words(
    endpoint: str, fake: FakeSolver
) -> None:
    client = FlareSolverrSolver(endpoint, token="s3cret")

    with pytest.raises(SolveError, match="not a public address"):
        client.solve("http://127.0.0.1/")

    assert fake.calls == []


def test_a_page_arrives_with_the_pass_of_the_same_visit(
    endpoint: str, fake: FakeSolver
) -> None:
    fake.page = RenderedPage(
        "<html><div class='chapter'>story</div></html>",
        "https://1.1.1.1/novel/1/",
        cookies={"cf_clearance": "abc"},
        user_agent=USER_AGENT,
        expires_at=1900000000.0,
        status=200,
    )

    page = FlareSolverrSolver(endpoint, token="s3cret").render(
        SITE, wait_for="div.chapter"
    )

    assert isinstance(page, RenderedPage)
    assert "story" in page
    assert page.url == "https://1.1.1.1/novel/1/"
    assert page.cookies == {"cf_clearance": "abc"}
    assert page.user_agent == USER_AGENT
    assert page.expires_at == 1900000000.0
    assert fake.calls[0]["wait_for"] == "div.chapter"


def test_a_page_still_behind_its_check_is_a_render_error(
    endpoint: str, fake: FakeSolver
) -> None:
    fake.error = StillUp().error(SITE, 60)

    with pytest.raises(RenderError, match="still a challenge") as raised:
        FlareSolverrSolver(endpoint, token="s3cret").render(SITE)

    assert raised.value.pending
    assert raised.value.refusal is None


def test_a_refusal_of_the_site_arrives_as_the_browser_met_it(
    endpoint: str, fake: FakeSolver
) -> None:
    client = FlareSolverrSolver(endpoint, token="s3cret")
    met = Diagnosis(Action.BACKOFF, Layer.BEHAVIOURAL, "rate limited")
    fake.result = SolveResult({}, USER_AGENT, refusal=met)

    result = client.solve(SITE)

    assert not result.cleared
    assert result.refusal == met

    for pending in (False, True):
        fake.error = RenderError("no page", pending=pending, refusal=met)
        with pytest.raises(RenderError) as raised:
            client.render(SITE, wait_for="div.chapter")
        assert raised.value.pending is pending
        assert raised.value.refusal == met


def test_the_client_learns_from_the_service_whether_a_person_can_help(
    endpoint: str, fake: FakeSolver
) -> None:
    fake.interactive = True
    client = FlareSolverrSolver(endpoint, token="s3cret")

    assert client.interactive is True
    assert client.tick is True


def test_the_wrong_token_is_an_error_and_not_an_empty_pass(endpoint: str) -> None:
    client = FlareSolverrSolver(endpoint, token="wrong")

    with pytest.raises(SolveError, match="token"):
        client.solve(SITE)
