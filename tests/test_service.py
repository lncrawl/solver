from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest
from helpers import SITE, USER_AGENT, FakeSolver, service_with
from scraper import (
    Action,
    Diagnosis,
    Layer,
    RenderedPage,
    RenderError,
    SolveResult,
    SolverUnavailable,
    TierUnavailable,
)
from scraper.browser import SolveError, StillUp

from solver import service as module
from solver.config import Settings
from solver.schemas import Command
from solver.service import MAX_SESSIONS, Failure, Service, _proxy_url

LIMIT = Diagnosis(Action.BACKOFF, Layer.BEHAVIOURAL, "rate limited")


def get(**fields: object) -> Command:
    return Command.model_validate({"cmd": "request.get", "url": SITE, **fields})


class TestAskingForAPass:
    def test_the_cookies_and_the_user_agent_come_back(self, tmp_path: Path) -> None:
        service, fake = service_with(tmp_path)
        fake.result = SolveResult({"cf_clearance": "abc"}, USER_AGENT, 1900000000.0)

        answer = service.handle(get(returnOnlyCookies=True))

        assert answer["message"] == "Challenge solved!"
        solution = answer["solution"]
        assert solution["userAgent"] == USER_AGENT
        assert solution["response"] == ""
        assert solution["cookies"] == [
            {
                "name": "cf_clearance",
                "value": "abc",
                "domain": "1.1.1.1",
                "path": "/",
                "expires": 1900000000.0,
            }
        ]
        assert fake.calls[0]["kind"] == "solve"

    def test_a_page_with_no_check_is_ok_and_does_not_claim_a_pass(
        self, tmp_path: Path
    ) -> None:
        service, fake = service_with(tmp_path)
        fake.result = SolveResult({"session": "x"}, USER_AGENT)

        answer = service.handle(get(returnOnlyCookies=True))

        assert answer["message"] == "Challenge not detected!"
        assert answer["solution"]["passed"] is False
        assert answer["solution"]["cookies"][0]["expires"] == -1

    def test_a_site_that_let_the_browser_in_without_a_cookie_says_so(
        self, tmp_path: Path
    ) -> None:
        service, fake = service_with(tmp_path)
        fake.result = SolveResult({}, USER_AGENT, 0.0, True)

        answer = service.handle(get(returnOnlyCookies=True))

        assert answer["message"] == "Challenge solved!"
        assert answer["solution"]["passed"] is True
        assert answer["solution"]["refusal"] is None

    def test_a_site_that_turned_the_browser_away_is_still_ok_and_says_so(
        self, tmp_path: Path
    ) -> None:
        service, fake = service_with(tmp_path)
        fake.result = SolveResult({}, USER_AGENT, refusal=LIMIT)

        answer = service.handle(get(returnOnlyCookies=True))

        # The first two are FlareSolverr's and mean what they mean there.
        assert answer["message"] == "Challenge not detected!"
        assert answer["solution"]["status"] == 200
        assert answer["solution"]["passed"] is False
        assert answer["solution"]["refusal"] == {
            "action": "backoff",
            "layer": 8,
            "detail": "rate limited",
            "wantsPerson": "",
        }

    def test_a_check_still_up_at_the_end_is_a_failure_that_says_pending(
        self, tmp_path: Path
    ) -> None:
        service, fake = service_with(tmp_path)
        fake.result = SolveResult({}, USER_AGENT, pending=True)

        with pytest.raises(Failure) as raised:
            service.handle(get(returnOnlyCookies=True, maxTimeout=30000))

        assert raised.value.pending
        assert "Timeout after 30.0 seconds" in str(raised.value)

    @pytest.mark.parametrize("window", [False, True])
    def test_a_check_that_wants_a_person_is_named(
        self, tmp_path: Path, window: bool
    ) -> None:
        service, fake = service_with(tmp_path)
        fake.interactive = window
        fake.result = SolveResult(
            {}, USER_AGENT, pending=True, wants_person="Visit Blocker"
        )

        with pytest.raises(Failure, match="The check of Visit Blocker") as raised:
            service.handle(get(returnOnlyCookies=True, maxTimeout=30000))

        assert raised.value.pending
        assert raised.value.wants_person == "Visit Blocker"
        # In front, where a client of FlareSolverr looks for its sentence.
        assert str(raised.value).startswith("Error solving the challenge. Timeout")
        # Advice that would be wrong where the window was there and nobody answered.
        assert ("SOLVER_WINDOW" in str(raised.value)) is not window

    def test_what_the_solver_refuses_is_said_in_its_own_words(
        self, tmp_path: Path
    ) -> None:
        service, fake = service_with(tmp_path)
        fake.error = TierUnavailable("browser", "this proxy needs credentials")

        with pytest.raises(Failure) as raised:
            service.handle(get(returnOnlyCookies=True))

        assert "needs credentials" in str(raised.value)
        assert not raised.value.pending


class TestAskingForAPage:
    def test_the_page_comes_back_with_where_it_ended(self, tmp_path: Path) -> None:
        service, fake = service_with(tmp_path)
        fake.page = RenderedPage(
            "<html>story</html>",
            "https://1.1.1.1/novel/1/",
            cookies={"cf_clearance": "abc"},
            user_agent=USER_AGENT,
            status=200,
        )

        solution = service.handle(get())["solution"]

        assert solution["response"] == "<html>story</html>"
        assert solution["url"] == "https://1.1.1.1/novel/1/"
        assert solution["status"] == 200
        assert solution["userAgent"] == USER_AGENT
        assert solution["cookies"][0]["name"] == "cf_clearance"
        assert fake.calls[0]["kind"] == "render"

    def test_a_selector_is_waited_for_and_said_to_have_been(
        self, tmp_path: Path
    ) -> None:
        service, fake = service_with(tmp_path)

        solution = service.handle(get(waitFor="div.chapter"))["solution"]

        assert fake.calls[0]["wait_for"] == "div.chapter"
        assert solution["waitFor"] == "div.chapter"

    def test_a_solver_that_returns_plain_text_is_read_too(self, tmp_path: Path) -> None:
        service, fake = service_with(tmp_path)
        fake.page = "<html>plain</html>"

        solution = service.handle(get())["solution"]

        assert solution["response"] == "<html>plain</html>"
        assert solution["url"] == SITE
        assert solution["status"] == 200

    def test_a_check_that_never_went_is_pending(self, tmp_path: Path) -> None:
        service, fake = service_with(tmp_path)
        # Told by the field. The words are the scraper's to change.
        fake.error = RenderError("in other words", pending=True)

        with pytest.raises(Failure, match="Timeout after") as raised:
            service.handle(get())

        assert raised.value.pending
        assert raised.value.wants_person == ""
        assert raised.value.refusal is None

    def test_a_page_behind_a_check_for_a_person_names_it(self, tmp_path: Path) -> None:
        service, fake = service_with(tmp_path)
        fake.error = StillUp("hCaptcha").error(SITE, 60)

        with pytest.raises(Failure, match="only a person can do") as raised:
            service.handle(get())

        assert raised.value.pending
        assert raised.value.wants_person == "hCaptcha"

    def test_a_selector_that_never_appeared_is_not_a_check(
        self, tmp_path: Path
    ) -> None:
        service, fake = service_with(tmp_path)
        # The words of a check, in what the error says the page did hold.
        fake.error = RenderError(
            f"{SITE} did not render after 60s: div never appeared; it held "
            "'Life is still a challenge'"
        )

        with pytest.raises(Failure) as raised:
            service.handle(get(waitFor="div"))

        assert not raised.value.pending
        assert "never appeared" in str(raised.value)
        assert raised.value.refusal is None

    @pytest.mark.parametrize("pending", [False, True])
    def test_a_page_the_site_refused_keeps_what_it_said(
        self, tmp_path: Path, pending: bool
    ) -> None:
        service, fake = service_with(tmp_path)
        # Both at once: too many requests, with a box to tick on the page.
        fake.error = RenderError("no page", pending=pending, refusal=LIMIT)

        with pytest.raises(Failure) as raised:
            service.handle(get(waitFor="div"))

        assert raised.value.pending is pending
        assert raised.value.refusal == LIMIT


class TestWhatMayBeOpened:
    @pytest.mark.parametrize(
        "url",
        ["http://127.0.0.1:8080/", "http://192.168.1.1/", "http://localhost/admin"],
    )
    def test_an_address_on_this_network_is_refused(
        self, tmp_path: Path, url: str
    ) -> None:
        service, fake = service_with(tmp_path)

        with pytest.raises(Failure, match="not a public address"):
            service.handle(get(url=url))

        assert fake.calls == []

    def test_it_is_opened_where_the_settings_allow_it(self, tmp_path: Path) -> None:
        service, fake = service_with(tmp_path, allow_private=True)
        fake.page = RenderedPage("<html></html>", "http://127.0.0.1:8080/")

        service.handle(get(url="http://127.0.0.1:8080/"))

        assert len(fake.calls) == 1

    def test_a_page_that_ended_on_this_network_is_not_handed_back(
        self, tmp_path: Path
    ) -> None:
        service, fake = service_with(tmp_path)
        fake.page = RenderedPage("<html>router</html>", "http://192.168.1.1/")

        with pytest.raises(Failure, match="not a public address"):
            service.handle(get())

    @pytest.mark.parametrize("url", ["file:///etc/passwd", "chrome://version", "x"])
    def test_only_a_web_address_is_opened(self, tmp_path: Path, url: str) -> None:
        service, fake = service_with(tmp_path)

        with pytest.raises(Failure, match="Not a web address"):
            service.handle(get(url=url))

        assert fake.calls == []


class TestWhatACommandMaySay:
    def test_the_time_is_given_in_milliseconds(self, tmp_path: Path) -> None:
        service, fake = service_with(tmp_path)

        service.handle(get(maxTimeout=45000))

        assert 44 < fake.calls[0]["timeout"] <= 45

    def test_no_time_means_a_minute(self, tmp_path: Path) -> None:
        service, fake = service_with(tmp_path)

        service.handle(get(maxTimeout=0))

        assert 59 < fake.calls[0]["timeout"] <= 60

    def test_more_time_than_the_settings_allow_is_cut(self, tmp_path: Path) -> None:
        service, fake = service_with(tmp_path, max_timeout=20.0)

        service.handle(get(maxTimeout=600000))

        assert fake.calls[0]["timeout"] <= 20

    def test_the_proxy_is_handed_to_the_browser(self, tmp_path: Path) -> None:
        service, fake = service_with(tmp_path)

        service.handle(get(proxy={"url": "socks5://tor:9050"}))

        assert fake.calls[0]["proxy"] == "socks5://tor:9050"

    @pytest.mark.parametrize(
        ("cmd", "words"),
        [
            (None, "'cmd' is mandatory"),
            ("request.put", "'cmd' = 'request.put' is invalid"),
            ("request.post", "not supported"),
        ],
    )
    def test_a_command_it_does_not_have_is_refused(
        self, tmp_path: Path, cmd: str | None, words: str
    ) -> None:
        service, _ = service_with(tmp_path)

        with pytest.raises(Failure, match=words):
            service.handle(Command.model_validate({"cmd": cmd, "url": SITE}))

    def test_a_get_needs_an_address(self, tmp_path: Path) -> None:
        service, _ = service_with(tmp_path)

        with pytest.raises(Failure, match="'url' is mandatory"):
            service.handle(Command.model_validate({"cmd": "request.get"}))

    def test_cookies_to_send_are_refused_and_not_dropped(self, tmp_path: Path) -> None:
        service, fake = service_with(tmp_path)

        with pytest.raises(Failure, match="'cookies' is not supported"):
            service.handle(get(cookies=[{"name": "login", "value": "1"}]))

        assert fake.calls == []


class TestSessions:
    def test_a_session_keeps_one_profile_between_calls(self, tmp_path: Path) -> None:
        service, fake = service_with(tmp_path)
        made = service.handle(Command(cmd="sessions.create", session="book"))

        service.handle(get(session="book"))
        service.handle(get(session="book"))

        assert made == {"message": "Session created successfully.", "session": "book"}
        first, second = (call["profile_dir"] for call in fake.calls)
        assert first == second
        assert first.is_dir()
        assert tmp_path in first.parents

    def test_without_a_session_the_browser_makes_its_own_profile(
        self, tmp_path: Path
    ) -> None:
        service, fake = service_with(tmp_path)

        service.handle(get())

        assert fake.calls[0]["profile_dir"] is None

    def test_a_session_gets_a_name_when_none_is_given(self, tmp_path: Path) -> None:
        service, _ = service_with(tmp_path)

        name = service.handle(Command(cmd="sessions.create"))["session"]

        assert service.handle(Command(cmd="sessions.list"))["sessions"] == [name]

    def test_making_one_twice_says_that_it_exists(self, tmp_path: Path) -> None:
        service, _ = service_with(tmp_path)
        service.handle(Command(cmd="sessions.create", session="book"))

        again = service.handle(Command(cmd="sessions.create", session="book"))

        assert again["message"] == "Session already exists."

    def test_a_request_makes_the_session_it_names(self, tmp_path: Path) -> None:
        service, _ = service_with(tmp_path)

        service.handle(get(session="new"))

        assert service.handle(Command(cmd="sessions.list"))["sessions"] == ["new"]

    def test_destroying_one_deletes_its_profile(self, tmp_path: Path) -> None:
        service, fake = service_with(tmp_path)
        service.handle(get(session="book"))
        profile = fake.calls[0]["profile_dir"]

        gone = service.handle(Command(cmd="sessions.destroy", session="book"))

        assert gone["message"] == "The session has been removed."
        assert not profile.exists()
        with pytest.raises(Failure, match="doesn't exist"):
            service.handle(Command(cmd="sessions.destroy", session="book"))

    def test_the_name_of_a_session_is_never_a_path(self, tmp_path: Path) -> None:
        service, fake = service_with(tmp_path)

        service.handle(get(session="../../outside"))

        profile = fake.calls[0]["profile_dir"]
        assert profile.parent == tmp_path / "sessions"

    def test_the_proxy_of_a_session_is_used_for_its_requests(
        self, tmp_path: Path
    ) -> None:
        service, fake = service_with(tmp_path)
        service.handle(
            Command.model_validate(
                {
                    "cmd": "sessions.create",
                    "session": "book",
                    "proxy": {"url": "socks5://tor:9050"},
                }
            )
        )

        service.handle(get(session="book", proxy={"url": "http://other:8080"}))

        assert fake.calls[0]["proxy"] == "socks5://tor:9050"

    def test_a_session_older_than_asked_for_starts_over(self, tmp_path: Path) -> None:
        service, fake = service_with(tmp_path)
        service.handle(get(session="book"))
        service._sessions["book"].created -= 600

        service.handle(get(session="book", session_ttl_minutes=5))

        old, new = (call["profile_dir"] for call in fake.calls)
        assert old != new
        assert not old.exists()

    def test_there_is_an_end_to_how_many_exist(self, tmp_path: Path) -> None:
        service, _ = service_with(tmp_path)
        for number in range(MAX_SESSIONS):
            service.handle(Command(cmd="sessions.create", session=str(number)))

        with pytest.raises(Failure, match="sessions already"):
            service.handle(Command(cmd="sessions.create", session="one more"))

    def test_closing_the_service_deletes_every_profile(self, tmp_path: Path) -> None:
        service, fake = service_with(tmp_path)
        service.handle(get(session="book"))

        service.close()

        assert not fake.calls[0]["profile_dir"].exists()


class TestWaitingForABrowser:
    def test_a_request_waits_while_the_only_browser_is_busy(
        self, tmp_path: Path
    ) -> None:
        service, fake = service_with(tmp_path)
        fake.hold.set()
        first = threading.Thread(target=service.handle, args=(get(),))
        first.start()
        assert fake.entered.wait(5)

        with pytest.raises(Failure, match="No browser was free") as raised:
            service.handle(get(maxTimeout=1000))
        assert raised.value.unavailable
        # It works, and is busy. Nothing for whoever watches it.
        assert service.problem() == ""

        fake.hold.clear()
        first.join(5)
        assert len(fake.calls) == 1

    def test_a_caller_that_went_away_frees_the_browser(self, tmp_path: Path) -> None:
        from scraper import Aborted

        service, fake = service_with(tmp_path)
        fake.hold.set()
        gone = threading.Event()
        raised: list[BaseException] = []

        def ask() -> None:
            try:
                service.handle(get(), gone)
            except Aborted as error:
                raised.append(error)

        asking = threading.Thread(target=ask)
        asking.start()
        assert fake.entered.wait(5)
        gone.set()
        asking.join(5)
        fake.hold.clear()

        assert raised
        started = time.monotonic()
        service.handle(get(maxTimeout=2000))
        assert time.monotonic() - started < 2


class TestTheProxyOfARequest:
    def test_a_login_is_put_into_the_address(self) -> None:
        from solver.schemas import Proxy

        proxy = Proxy(url="http://proxy:8080", username="me", password="p@ss")

        assert _proxy_url(proxy) == "http://me:p%40ss@proxy:8080"

    def test_no_address_is_no_proxy(self) -> None:
        from solver.schemas import Proxy

        assert _proxy_url(Proxy(url=" ")) is None
        assert _proxy_url(None) is None


def test_a_service_runs_as_many_browsers_as_the_settings_say(tmp_path: Path) -> None:
    from solver.config import Settings
    from solver.service import Service

    made: list[FakeSolver] = []

    def make() -> FakeSolver:
        made.append(FakeSolver())
        return made[-1]

    Service(Settings(data_dir=tmp_path, browsers=3), make=make)

    assert len(made) == 3


class TestWhetherABrowserCanBeSent:
    """`/health` said ok, and each request found out for itself that there was none."""

    def test_one_that_is_not_there_is_known_before_it_is_needed(
        self, tmp_path: Path
    ) -> None:
        gone = tmp_path / "chrome"
        service = Service(Settings(data_dir=tmp_path, chrome=str(gone)))

        assert service.problem() == f"There is no browser at {gone}."

    @pytest.mark.parametrize("found", [[], ["/usr/bin/chromium"]])
    def test_none_that_was_named_is_looked_for(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, found: list[str]
    ) -> None:
        monkeypatch.setattr(module, "find_chromium", lambda: found)
        service = Service(Settings(data_dir=tmp_path))

        assert bool(service.problem()) is not bool(found)

    def test_one_that_did_not_start_is_not_held_against_it_for_good(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        service, fake = service_with(tmp_path)
        fake.error = SolverUnavailable("the browser did not answer")
        with pytest.raises(Failure) as raised:
            service.handle(get())

        assert raised.value.unavailable
        assert "did not answer" in service.problem()

        # Nobody sends a request to a service that says it is unwell.
        monkeypatch.setattr(module, "PROBLEM_LASTS", 0.0)
        assert service.problem() == ""

    def test_a_page_that_failed_in_one_shows_that_it_started(
        self, tmp_path: Path
    ) -> None:
        service, fake = service_with(tmp_path)
        for error, problem in (
            (SolverUnavailable("the browser did not answer"), True),
            # Broke off, or a host that is not there. Neither says it would start.
            (SolveError("the browser went away"), True),
            (RenderError("#toc never appeared"), False),
        ):
            fake.error = error
            with pytest.raises(Failure):
                service.handle(get())
            assert bool(service.problem()) is problem
