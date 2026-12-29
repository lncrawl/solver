"""What a request may say, in FlareSolverr's own field names.

The names are the interface, so they are kept as they are on the wire, capitals and
all. A field that is not listed is ignored, as FlareSolverr ignores it.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict


class Proxy(BaseModel):
    """The proxy to leave by. A login goes beside the address, not inside it."""

    model_config = ConfigDict(extra="ignore")

    url: str = ""
    username: str | None = None
    password: str | None = None


class Command(BaseModel):
    """One ``POST /v1``.

    ``waitFor`` is this service's own: a CSS selector that has to be on the page
    before it is returned. FlareSolverr does not know it and ignores it.
    """

    model_config = ConfigDict(extra="ignore")

    cmd: str | None = None
    url: str | None = None
    session: str | None = None
    session_ttl_minutes: float | None = None
    maxTimeout: float | None = None
    cookies: list[dict[str, Any]] | None = None
    returnOnlyCookies: bool = False
    proxy: Proxy | None = None
    postData: str | None = None
    waitFor: str | None = None
