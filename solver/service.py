"""The work behind ``POST /v1``: one command in, one answer out.

A command is FlareSolverr's. ``request.get`` opens a page in a browser, waits until the
check of the site is gone, and answers with the cookies and the User-Agent the pass
is bound to, and with the page unless only the cookies were asked for. The browser is
:class:`scraper.CdpSolver`: this module decides nothing about how a check is passed.

What it does decide:

**How many browsers run at once.** A browser is a process with a profile of its own,
so there is a fixed number of them and a request waits for one. The wait counts
against the time the request was given, since the caller stops listening after that.

**What a session is.** FlareSolverr keeps a browser open for each session. Here a
session is a browser profile that is kept between calls, so the cookies and the
history of one visit are there on the next, and nothing runs in between. Without a
session each call gets a new profile that is deleted with the browser.

**Which addresses may be opened.** A caller names any address, and this browser sits
on somebody's network. Unless the settings allow it, an address on this machine or
its network is refused, and so is a page that ended on one.

**What "ok" means.** FlareSolverr says ``ok`` for every page that is not a check, a
refusal included. That is kept, and fields are added for a caller that wants to
know more: ``solution.passed`` when the browser had the site's own page open,
``pending`` on a failure when the check was still up at the end, which is what a
check that waits for a click looks like, ``wantsPerson`` beside it when that check
asked for something no browser gives, such as picking a picture, ``refusal`` when
the site showed neither a check nor its page, but turned the browser away,
``pageStatus`` for the status of a page that never showed what was waited for, and
``unavailable`` when no browser was sent, which is this service's fault and not the
site's.

**Whether it works.** A browser is started for each command and not before, so a service
without a working one would look fine until somebody needed it. :meth:`Service.problem`
is what ``GET /health`` answers with.
"""

from __future__ import annotations

import logging
import queue
import shutil
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import quote, urlsplit

from scraper import (
    Aborted,
    BrowserSolver,
    CdpSolver,
    Diagnosis,
    RenderedPage,
    RenderError,
    ScraperError,
    SolverUnavailable,
    find_chromium,
    set_browser_slots,
)
from scraper.flaresolverr import tell_refusal
from scraper.utils.address import require_public

from .config import Settings
from .schemas import Command, Proxy

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 60.0
"""Seconds for a request that names none, as in FlareSolverr."""

MAX_SESSIONS = 64
"""How many sessions may exist at once. Each is a browser profile on disk."""

PROBLEM_LASTS = 300.0
"""Seconds that a browser which did not start is remembered as a problem.

Not until the next one starts. Whatever watches the health sends nothing to a service
that is unwell, so there would be no next one, and one bad moment would be for good.
"""

_POLL = 0.25
"""How often a request that waits for a browser looks whether it was given up."""


class Signal(Protocol):
    """Whatever says that the caller has gone. A ``threading.Event`` is one."""

    def is_set(self) -> bool: ...


class Failure(Exception):
    """A command that cannot be answered with ``ok``. The message goes to the caller.

    Args:
        pending: The check of the site was still up when the time ran out.
        wants_person: With *pending*, the product whose check only a person can answer.
        refusal: What the site said where it turned the browser away.
        page_status: The status of a page that never showed what was waited for.
        unavailable: No browser was sent, so nothing is known of the site.
    """

    def __init__(
        self,
        message: str,
        *,
        pending: bool = False,
        wants_person: str = "",
        refusal: Diagnosis | None = None,
        page_status: int = 0,
        unavailable: bool = False,
    ) -> None:
        super().__init__(message)
        self.pending = pending
        self.wants_person = wants_person
        self.refusal = refusal
        self.page_status = page_status
        self.unavailable = unavailable


@dataclass
class _Session:
    """A browser profile that outlives a call, and the proxy it was made with."""

    profile: Path
    proxy: str | None
    created: float = field(default_factory=time.monotonic)
    # Two browsers in one profile corrupt it.
    lock: threading.Lock = field(default_factory=threading.Lock)


class Service:
    """Answers commands with a fixed number of browsers.

    Args:
        make: Builds one solver. For tests, which have no browser.
    """

    def __init__(
        self,
        settings: Settings,
        make: Callable[[], BrowserSolver] | None = None,
    ) -> None:
        self.settings = settings
        self.user_agent = ""
        self._chromes = make is None
        # When a browser last failed to start, and in which words.
        self._did_not_start: tuple[float, str] | None = None
        self._idle: queue.LifoQueue[BrowserSolver] = queue.LifoQueue()
        self._solvers = [
            (make or self._chrome)() for _ in range(max(1, settings.browsers))
        ]
        for solver in self._solvers:
            self._idle.put(solver)
        # The scraper lets one browser of an engine run at a time until told otherwise.
        for engine in {solver.engine for solver in self._solvers if solver.engine}:
            set_browser_slots(len(self._solvers), engine)

        self._sessions: dict[str, _Session] = {}
        self._guard = threading.Lock()
        self._profiles = settings.data_dir / "sessions"
        # Sessions are not remembered over a restart. What is there belongs to nobody.
        shutil.rmtree(self._profiles, ignore_errors=True)

    def _chrome(self) -> BrowserSolver:
        return CdpSolver(
            executable=self.settings.chrome or None,
            mode=self.settings.mode,
            tick=self.settings.tick,
        )

    @property
    def interactive(self) -> bool:
        """Whether a person can be shown a window to finish a check in."""
        return any(bool(solver.interactive) for solver in self._solvers)

    def problem(self) -> str:
        """Why no browser can be sent, in a sentence, or nothing where one can.

        Starts none to find out. That takes seconds and half a gigabyte, and whatever
        asks this does so every few of them.
        """
        chrome = self.settings.chrome
        if self._chromes and chrome and not shutil.which(chrome):
            return f"There is no browser at {chrome}."
        if self._chromes and not chrome and not find_chromium():
            return "No Chrome or Chromium was found. SOLVER_CHROME names one."
        failed = self._did_not_start
        if failed is not None and time.monotonic() - failed[0] < PROBLEM_LASTS:
            return failed[1]
        return ""

    def close(self) -> None:
        with self._guard:
            sessions, self._sessions = self._sessions, {}
        for session in sessions.values():
            shutil.rmtree(session.profile, ignore_errors=True)
        for solver in self._solvers:
            solver.close()

    # ----------------------------------------------------------------- #
    # Commands
    # ----------------------------------------------------------------- #

    def handle(self, command: Command, signal: Signal | None = None) -> dict[str, Any]:
        """Run *command* and return the fields of its answer, or raise `Failure`."""
        cmd = command.cmd
        if not cmd:
            raise Failure("Request parameter 'cmd' is mandatory.")
        if cmd == "sessions.create":
            return self._create_session(command)
        if cmd == "sessions.list":
            with self._guard:
                return {"message": "", "sessions": list(self._sessions)}
        if cmd == "sessions.destroy":
            return self._destroy_session(command)
        if cmd == "request.get":
            return self._get(command, signal)
        if cmd == "request.post":
            raise Failure(
                "Request parameter 'cmd' = 'request.post' is not supported. "
                "This service opens pages and does not send forms."
            )
        raise Failure(f"Request parameter 'cmd' = '{cmd[:60]}' is invalid.")

    def _create_session(self, command: Command) -> dict[str, Any]:
        name = command.session or uuid.uuid4().hex
        with self._guard:
            if name in self._sessions:
                return {"message": "Session already exists.", "session": name}
            self._new_session(name, _proxy_url(command.proxy))
        return {"message": "Session created successfully.", "session": name}

    def _destroy_session(self, command: Command) -> dict[str, Any]:
        with self._guard:
            session = self._sessions.pop(command.session or "", None)
        if session is None:
            raise Failure("The session doesn't exist.")
        # After a browser that is still in it, which would write the profile back.
        with session.lock:
            shutil.rmtree(session.profile, ignore_errors=True)
        return {"message": "The session has been removed."}

    def _new_session(self, name: str, proxy: str | None) -> _Session:
        """Add a session. The caller holds the guard."""
        if len(self._sessions) >= MAX_SESSIONS:
            raise Failure(
                f"There are {MAX_SESSIONS} sessions already. Destroy one that is not "
                "used anymore."
            )
        # Not under its name, which is the caller's text and would be a path here.
        profile = self._profiles / uuid.uuid4().hex
        profile.mkdir(parents=True, exist_ok=True)
        session = _Session(profile=profile, proxy=proxy)
        self._sessions[name] = session
        return session

    def _session_for(self, command: Command) -> _Session | None:
        """The session a request names. One that does not exist yet is made."""
        name = command.session
        if not name:
            return None
        ttl = command.session_ttl_minutes
        stale: _Session | None = None
        with self._guard:
            session = self._sessions.get(name)
            if session and ttl and time.monotonic() - session.created > ttl * 60:
                stale = self._sessions.pop(name)
                session = None
            if session is None:
                session = self._new_session(name, stale.proxy if stale else None)
        if stale is not None:
            with stale.lock:
                shutil.rmtree(stale.profile, ignore_errors=True)
        return session

    def _get(self, command: Command, signal: Signal | None) -> dict[str, Any]:
        url = (command.url or "").strip()
        if not url:
            raise Failure(
                "Request parameter 'url' is mandatory in 'request.get' command."
            )
        if command.postData:
            raise Failure("Cannot use 'postBody' when sending a GET request.")
        if command.cookies:
            # Left out without a word, the page would come back as a stranger sees it.
            raise Failure("Request parameter 'cookies' is not supported.")
        if urlsplit(url).scheme not in ("http", "https") or not urlsplit(url).hostname:
            raise Failure(f"Not a web address: {url[:120]!r}")

        asked = command.maxTimeout or 0.0
        timeout = asked / 1000.0 if asked >= 1 else DEFAULT_TIMEOUT
        timeout = max(1.0, min(timeout, self.settings.max_timeout))
        deadline = time.monotonic() + timeout

        session = self._session_for(command)
        proxy = (session.proxy if session else None) or _proxy_url(command.proxy)
        self._require_public(url, proxy)
        profile = session.profile if session else None
        host = urlsplit(url).hostname or ""

        with self._browser(signal, deadline) as solver, _held(session):
            remaining = max(1.0, deadline - time.monotonic())
            more: dict[str, Any] = {"signal": signal} if solver.cancellable else {}
            logger.info("Opening %s for %.0fs.", host, remaining)
            try:
                if command.returnOnlyCookies:
                    answer = self._pass(solver, url, proxy, profile, remaining, more)
                else:
                    answer = self._page(
                        command, solver, url, proxy, profile, remaining, more
                    )
                self._did_not_start = None
                return answer
            except Aborted:
                raise
            except SolverUnavailable as error:
                said = f"No browser could be used: {error}."
                self._did_not_start = (time.monotonic(), said)
                logger.error("%s", said)
                raise Failure(said, unavailable=True) from error
            except RenderError as error:
                self._did_not_start = None
                if error.pending:
                    raise self._still_up(
                        timeout, error.wants_person, error.refusal
                    ) from error
                # Its own words. They name the page and never the proxy's login.
                raise Failure(
                    str(error), refusal=error.refusal, page_status=error.status
                ) from error
            except ScraperError as error:
                raise Failure(str(error)) from error

    def _still_up(
        self, timeout: float, wants_person: str, refusal: Diagnosis | None = None
    ) -> Failure:
        """The failure of a visit that ended with the check still on the page.

        With a *refusal* as well, that page said something besides, as one for too many
        requests does that has a box to tick on it.
        """
        said = _timed_out(timeout)
        if wants_person:
            said += (
                f" The check of {wants_person} asks for something only a person can "
                "do, such as picking a picture."
            )
            if not self.interactive:
                said += " SOLVER_WINDOW=1 opens a window for that."
        return Failure(said, pending=True, wants_person=wants_person, refusal=refusal)

    def _pass(
        self,
        solver: BrowserSolver,
        url: str,
        proxy: str | None,
        profile: Path | None,
        timeout: float,
        more: dict[str, Any],
    ) -> dict[str, Any]:
        result = solver.solve(
            url, proxy=proxy, profile_dir=profile, timeout=timeout, **more
        )
        if result.pending and not result.cleared:
            raise self._still_up(timeout, result.wants_person)
        self.user_agent = result.user_agent or self.user_agent
        return {
            "message": "Challenge solved!"
            if result.cleared
            else "Challenge not detected!",
            "solution": {
                "url": url,
                "status": 200,
                "headers": {},
                "response": "",
                "cookies": _listed(result.cookies, url, result.expires_at),
                "userAgent": result.user_agent,
                "passed": result.passed,
                # The status above is FlareSolverr's constant and says nothing of it.
                "refusal": told(result.refusal),
            },
        }

    def _page(
        self,
        command: Command,
        solver: BrowserSolver,
        url: str,
        proxy: str | None,
        profile: Path | None,
        timeout: float,
        more: dict[str, Any],
    ) -> dict[str, Any]:
        wait_for = command.waitFor or None
        page = solver.render(
            url,
            wait_for=wait_for,
            proxy=proxy,
            profile_dir=profile,
            timeout=timeout,
            **more,
        )
        seen = page if isinstance(page, RenderedPage) else RenderedPage(page)
        landed = seen.url or url
        # The page is already open by now. What this stops is handing it back.
        self._require_public(landed, proxy)
        self.user_agent = seen.user_agent or self.user_agent
        solution: dict[str, Any] = {
            "url": landed,
            "status": seen.status or 200,
            "headers": {},
            "response": str(seen),
            "cookies": _listed(seen.cookies, url, seen.expires_at),
            "userAgent": seen.user_agent,
        }
        if wait_for:
            # So that the caller need not look for it again.
            solution["waitFor"] = wait_for
        return {"message": "Challenge not detected!", "solution": solution}

    # ----------------------------------------------------------------- #

    def _require_public(self, url: str, proxy: str | None) -> None:
        if self.settings.allow_private:
            return
        try:
            # With a proxy the name is looked up there, and a lookup here says nothing.
            require_public(url, resolve=not proxy)
        except ScraperError as error:
            raise Failure(str(error)) from None
        except OSError:
            raise Failure(f"{urlsplit(url).hostname} could not be looked up.") from None

    @contextmanager
    def _browser(
        self, signal: Signal | None, deadline: float
    ) -> Iterator[BrowserSolver]:
        """A browser that nobody else is using, for as long as the block runs."""
        while True:
            try:
                solver = self._idle.get(timeout=_POLL)
                break
            except queue.Empty:
                if signal is not None and signal.is_set():
                    raise Aborted("the caller went away") from None
                if time.monotonic() >= deadline:
                    raise Failure(
                        "No browser was free in the time the request was given. "
                        "SOLVER_BROWSERS sets how many run at once.",
                        unavailable=True,
                    ) from None
        try:
            yield solver
        finally:
            self._idle.put(solver)


@contextmanager
def _held(session: _Session | None) -> Iterator[None]:
    if session is None:
        yield
        return
    with session.lock:
        yield


def told(refusal: Diagnosis | None) -> dict[str, Any] | None:
    """*refusal* as the field of an answer, in the form the scraper's client reads."""
    return tell_refusal(refusal) if refusal is not None else None


def _timed_out(timeout: float) -> str:
    # FlareSolverr's sentence for it, which callers of that interface already read.
    return f"Error solving the challenge. Timeout after {timeout:.1f} seconds."


def _proxy_url(proxy: Proxy | None) -> str | None:
    """*proxy* as one address, with its login inside where it has one."""
    if proxy is None or not proxy.url.strip():
        return None
    address = proxy.url.strip()
    if not proxy.username or "@" in address or "://" not in address:
        return address
    scheme, rest = address.split("://", 1)
    login = quote(proxy.username, safe="")
    if proxy.password:
        login += ":" + quote(proxy.password, safe="")
    return f"{scheme}://{login}@{rest}"


def _listed(
    cookies: dict[str, str], url: str, expires_at: float
) -> list[dict[str, Any]]:
    """*cookies* in the list form of the interface.

    The solver hands over names and values, already narrowed to the site that was
    asked for, and one time: when the pass among them ends. So each cookie is given
    the host that was asked for, and that time. A caller that keeps them only as long
    as the pass loses nothing by it.
    """
    host = urlsplit(url).hostname or ""
    return [
        {
            "name": name,
            "value": value,
            "domain": host,
            "path": "/",
            "expires": expires_at if expires_at > 0 else -1,
        }
        for name, value in cookies.items()
    ]
