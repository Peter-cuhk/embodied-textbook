"""When may an account work? Before its weekly reset, and only on what you decided to give away."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from .settings import Account, hours, parse_reset

WEEK = 7 * 86400
FIVE_HOUR_FULL = 0.95


@dataclass
class Decision:
    go: bool
    why: str
    again_at: float  # look again at this time


def next_reset(a: Account, known: dict, now: float) -> float:
    """The provider's own reset time when a run has reported one, else the time in your settings."""
    seen = (known.get("weekly") or {}).get("resets_at") or 0
    if seen:
        while seen <= now: seen += WEEK
        return seen
    day, h, m = parse_reset(a.reset); t = dt.datetime.fromtimestamp(now)
    at = (t + dt.timedelta(days=(day - t.weekday()) % 7)).replace(hour=h, minute=m, second=0, microsecond=0)
    if at.timestamp() <= now: at += dt.timedelta(days=7)
    return at.timestamp()


def used(window: dict | None, now: float) -> float:
    """Share of a quota window that is used; 0 when it has reset since it was reported."""
    return window["used"] if window and window.get("resets_at", 0) > now else 0.0


def decide(a: Account, known: dict, now: float, ignore_window: bool = False) -> Decision:
    if known.get("blocked_until", 0) > now: return Decision(False, known.get("why", "paused"), known["blocked_until"])
    reset = next_reset(a, known, now); start = reset - hours(a.start_before) * 3600
    if now < start and not ignore_window: return Decision(False, "waiting for its window", start)
    if used(known.get("weekly"), now) >= 1 - a.keep / 100: return Decision(False, f"reached your limit, {a.keep}% kept for you", reset)
    if used(known.get("five_hour"), now) >= FIVE_HOUR_FULL: return Decision(False, "5-hour allowance is used up", known["five_hour"]["resets_at"])
    return Decision(True, "may run", now)
