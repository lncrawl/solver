"""What the service is told when it starts. All of it comes from the environment."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

MODES = ("headless", "auto", "headed")

_ON = ("1", "true", "yes", "on")
_OFF = ("0", "false", "no", "off")


def _default_data_dir() -> Path:
    return Path(tempfile.gettempdir()) / "lncrawl-solver"


@dataclass(frozen=True)
class Settings:
    """The settings of one running service.

    Attributes:
        token: The bearer token ``POST /v1`` must carry. Empty leaves it open.
        chrome: Path to the browser. Empty looks one up on ``PATH``.
        mode: ``headless`` never opens a window. ``auto`` opens one for a person
            when the hidden browser did not get through, which only helps where a
            person can see the display. ``headed`` opens one every time.
        tick: Press the box of a check that waits for a click.
        browsers: How many browsers may run at once.
        max_timeout: The longest one request may take, in seconds, whatever it asks.
        allow_private: Open addresses on this machine and its network too.
        data_dir: Where the browser profiles of sessions are kept.
    """

    token: str = ""
    chrome: str = ""
    mode: str = "headless"
    tick: bool = True
    browsers: int = 1
    max_timeout: float = 300.0
    allow_private: bool = False
    data_dir: Path = field(default_factory=_default_data_dir)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        """Read the settings, and refuse to start on one that cannot be meant."""
        env = os.environ if env is None else env
        mode = (env.get("SOLVER_BROWSER") or "headless").strip().lower()
        if mode not in MODES:
            raise ValueError(f"SOLVER_BROWSER must be one of {MODES}, not {mode!r}")
        data_dir = (env.get("SOLVER_DATA") or "").strip()
        return cls(
            token=(env.get("SOLVER_API_TOKEN") or "").strip(),
            chrome=(env.get("SOLVER_CHROME") or "").strip(),
            mode=mode,
            tick=_flag(env, "SOLVER_TICK", True),
            browsers=int(_number(env, "SOLVER_BROWSERS", 1, least=1)),
            max_timeout=_number(env, "SOLVER_MAX_TIMEOUT", 300.0, least=1),
            allow_private=_flag(env, "SOLVER_ALLOW_PRIVATE", False),
            data_dir=Path(data_dir) if data_dir else _default_data_dir(),
        )


def _flag(env: Mapping[str, str], name: str, default: bool) -> bool:
    said = (env.get(name) or "").strip().lower()
    if not said:
        return default
    if said in _ON:
        return True
    if said in _OFF:
        return False
    # Not the default. A switch that was set and misread is worse than no start.
    raise ValueError(f"{name} must be 1 or 0, not {said!r}")


def _number(
    env: Mapping[str, str], name: str, default: float, *, least: float
) -> float:
    said = (env.get(name) or "").strip()
    if not said:
        return default
    try:
        value = float(said)
    except ValueError:
        raise ValueError(f"{name} must be a number, not {said!r}") from None
    if value < least:
        raise ValueError(f"{name} must be at least {least:g}, not {said}")
    return value
