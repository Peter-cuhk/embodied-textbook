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


def codex_windows(row: dict) -> dict:
    """Quota windows in one line of a Codex session file."""
    out = {}
    for w in ((row.get("payload") or {}).get("rate_limits") or {}).values():
        if isinstance(w, dict) and w.get("window_minutes"):
            out["weekly" if w["window_minutes"] > 1440 else "five_hour"] = {"used": w["used_percent"] / 100, "resets_at": w.get("resets_at") or 0}
    return out


def claude_windows(row: dict) -> dict:
    """Quota windows in one line of Claude Code's stream-json output."""
    if row.get("type") != "rate_limit_event": return {}
    found = (row.get("rate_limit_info") or {}).get("unifiedWindows") or {}
    return {"weekly" if k == "seven_day" else k: {"used": w["utilization"], "resets_at": w["resetsAt"]} for k, w in found.items()}
