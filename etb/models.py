"""Tell apart a run that the agent ended and a run that the account ended."""
from __future__ import annotations

import re
import time

QUOTA = re.compile(r"usage limit|rate.?limit|quota|too many requests|\b429\b|hit your limit|subscription has ended", re.I)
LOGIN = re.compile(r"could not be refreshed|token revoked|failed to authenticate|invalid credential|\b401\b|log out and sign in|not logged in|please run /login", re.I)


class Unavailable(RuntimeError):
    """The model stopped because of its account, not because of the task."""

    def __init__(self, model: str, kind: str, reason: str, until: float):
        super().__init__(f"{model}: {reason}")
        self.quota = {}
        self.model, self.kind, self.reason, self.until = model, kind, reason, until


def account_trouble(model: str, text: str, windows: dict | None) -> Unavailable | None:
    """Read an error message: a used-up quota, a broken sign-in, or neither (None)."""
    now = time.time()
    if QUOTA.search(text):
        full = [w["resets_at"] for w in (windows or {}).values() if w["used"] >= 0.99 and w["resets_at"] > now]
        return Unavailable(model, "quota", "quota used up", max(full) if full else now + 3600)
    if LOGIN.search(text):
        return Unavailable(model, "login", "sign in again", now + 6 * 3600)
    return None


def _window(value, reset, scale=1):
    if type(value) not in (float, int) or not 0 <= value <= scale: return None
    if type(reset) not in (float, int) or not 0 < reset < 10**11: return None
    return {"used": value / scale, "resets_at": reset}


def codex_windows(row: dict) -> dict:
    """Only the client's subscription windows, ignoring unrelated credit records."""
    out = {}
    limits = (row.get("payload") or {}).get("rate_limits") or {}
    if not isinstance(limits, dict) or limits.get("limit_id") not in (None, "codex"): return {}
    for w in limits.values():
        if not isinstance(w, dict): continue
        key = {300: "five_hour", 10080: "weekly"}.get(w.get("window_minutes"))
        if key and (window := _window(w.get("used_percent"), w.get("resets_at"), 100)):
            out[key] = window
    return out


def claude_windows(row: dict) -> dict:
    """Quota windows reported by Claude Code, including partial reports."""
    if row.get("type") != "rate_limit_event": return {}
    info = row.get("rate_limit_info") or {}
    found = info.get("unifiedWindows") or {}
    out = {}
    for name, key in (("five_hour", "five_hour"), ("seven_day", "weekly")):
        w = found.get(name) or (info if info.get("rateLimitType") == name else {})
        if isinstance(w, dict) and (window := _window(w.get("utilization"), w.get("resetsAt"))):
            out[key] = window
    return out
