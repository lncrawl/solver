"""The HTTP front: ``POST /v1`` in FlareSolverr's shape, and two pages that say it runs.

A failure is answered the way FlareSolverr answers one, with status 500 and
``{"status": "error", "message": "Error: ..."}``, so a caller written for that
interface reads this service without knowing which of the two it is talking to.

A solve runs in a thread and can take minutes. While it does, the connection is
watched: a caller that has gone away is not coming back for the answer, and the
browser it left behind would hold a place that the next request is waiting for.
"""

from __future__ import annotations

import asyncio
import hmac
import logging
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from scraper import Aborted

from . import __version__
from .config import Settings
from .schemas import Command
from .service import Failure, Service, told

logger = logging.getLogger(__name__)

_WATCH = 1.0
"""Seconds between two looks at whether the caller is still there."""


def create_app(
    settings: Settings | None = None,
    service: Service | None = None,
) -> FastAPI:
    """The application. Tests pass a *service* that has no browser behind it."""
    settings = settings or Settings.from_env()
    held = service or Service(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        held.close()

    # No generated pages. They would describe an interface that is not this one's own.
    app = FastAPI(
        title="lncrawl-solver",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.service = held

    @app.get("/")
    def index() -> dict[str, Any]:
        return {
            "msg": "Solver is ready!",
            "version": __version__,
            # Known from the first answer on. Asking a browser for it costs a start.
            "userAgent": held.user_agent,
            "interactive": held.interactive,
            "tick": settings.tick,
        }

    @app.get("/health")
    def health() -> JSONResponse:
        problem = held.problem()
        if problem:
            return JSONResponse({"status": "error", "message": problem}, 503)
        return JSONResponse({"status": "ok"})

    @app.post("/v1")
    async def v1(request: Request) -> JSONResponse:
        started = _now()
        if settings.token and not _has_token(request, settings.token):
            answer = _failed("The bearer token is missing or wrong.", started)
            return JSONResponse(
                answer, status_code=401, headers={"WWW-Authenticate": "Bearer"}
            )
        try:
            command = Command.model_validate(await request.json())
        except (ValueError, ValidationError):
            answer = _failed("The request is not a command of this interface.", started)
            return JSONResponse(answer, status_code=500)

        gone = threading.Event()
        work = asyncio.create_task(asyncio.to_thread(held.handle, command, gone))
        while not work.done():
            await asyncio.wait({work}, timeout=_WATCH)
            if not work.done() and await request.is_disconnected():
                gone.set()
                break
        try:
            fields = await work
        except Failure as failure:
            answer = _failed(
                str(failure),
                started,
                pending=failure.pending,
                wants_person=failure.wants_person,
                refusal=told(failure.refusal),
                page_status=failure.page_status,
                unavailable=failure.unavailable,
            )
            return JSONResponse(answer, status_code=500)
        except Aborted:
            return JSONResponse(_failed("The caller went away.", started), 500)
        except Exception:  # noqa: BLE001 - the caller gets a sentence, the log gets the rest
            logger.exception("A command failed in a way that was not foreseen")
            answer = _failed("The solver failed. Its log has the reason.", started)
            return JSONResponse(answer, status_code=500)
        return JSONResponse(
            {
                "status": "ok",
                **fields,
                "startTimestamp": started,
                "endTimestamp": _now(),
                "version": __version__,
            }
        )

    return app


def _now() -> int:
    return int(time.time() * 1000)


def _failed(
    message: str,
    started: int,
    *,
    pending: bool = False,
    wants_person: str = "",
    refusal: dict[str, Any] | None = None,
    page_status: int = 0,
    unavailable: bool = False,
) -> dict[str, Any]:
    return {
        "status": "error",
        "message": f"Error: {message}",
        # Not FlareSolverr's. Its own sentence for a timeout is all it has to say these.
        "pending": pending,
        "wantsPerson": wants_person,
        "refusal": refusal,
        "pageStatus": page_status,
        "unavailable": unavailable,
        "startTimestamp": started,
        "endTimestamp": _now(),
        "version": __version__,
    }


def _has_token(request: Request, token: str) -> bool:
    scheme, _, given = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer":
        return False
    return hmac.compare_digest(given.strip().encode(), token.encode())
