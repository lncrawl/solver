"""A solver without a browser, which answers what a test tells it to."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from scraper import BrowserSolver, RenderedPage, SolveResult

from solver.config import Settings
from solver.service import Service

# An address literal, so that no test looks a name up.
SITE = "https://1.1.1.1/novel/1"
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) Chrome/140.0.0.0 Safari/537.36"


class FakeSolver(BrowserSolver):
    name = "fake"
    engine = "fake"
    cancellable = True

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.result = SolveResult({"cf_clearance": "abc"}, USER_AGENT, 0.0, True)
        self.page: str = RenderedPage(
            "<html><body><h1>Title</h1></body></html>",
            SITE,
            cookies={"cf_clearance": "abc"},
            user_agent=USER_AGENT,
            status=200,
        )
        self.error: Exception | None = None
        self.interactive = False
        # Set `hold` and a call waits in the browser until it is cleared or given up.
        self.hold = threading.Event()
        self.entered = threading.Event()

    def _run(self, kind: str, url: str, signal: Any, **said: Any) -> None:
        self.calls.append({"kind": kind, "url": url, **said})
        self.entered.set()
        while self.hold.is_set():
            if signal is not None and signal.is_set():
                from scraper import Aborted

                raise Aborted("given up")
            threading.Event().wait(0.02)
        if self.error is not None:
            raise self.error

    def solve(
        self,
        url: str,
        *,
        proxy: str | None = None,
        profile_dir: Path | None = None,
        timeout: float = 60.0,
        signal: Any = None,
    ) -> SolveResult:
        self._run(
            "solve", url, signal, proxy=proxy, profile_dir=profile_dir, timeout=timeout
        )
        return self.result

    def render(
        self,
        url: str,
        *,
        wait_for: str | None = None,
        proxy: str | None = None,
        profile_dir: Path | None = None,
        timeout: float = 60.0,
        signal: Any = None,
    ) -> str:
        self._run(
            "render",
            url,
            signal,
            wait_for=wait_for,
            proxy=proxy,
            profile_dir=profile_dir,
            timeout=timeout,
        )
        return self.page


def service_with(
    tmp_path: Path, solver: FakeSolver | None = None, **settings: Any
) -> tuple[Service, FakeSolver]:
    fake = solver or FakeSolver()
    said = Settings(data_dir=tmp_path, **settings)
    return Service(said, make=lambda: fake), fake
