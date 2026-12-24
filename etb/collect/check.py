"""Check recorded episodes: complete, consistent, replayable, and free of private data."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

NEEDED = ("episode.json", "outcome.json", "turns.jsonl", "labels.json", "replay_check.json", "model/prompt.txt", "hidden/tape/tape.npz", "hidden/tape/tape.json", "hidden/truth/truth.json", "hidden/truth/frames.npz", "hidden/replay/steps.npz")
NOTE = ("seen", "last_result", "subtask", "why", "expect")
HIDDEN = ("true_progress", "grasp_try", "object_pose", "boxes_xyxy")  # simulator facts; the agent must not have seen them
PRIVATE = {
    "API key": re.compile(r"\bsk-[A-Za-z0-9_-]{16,}|\bhf_[A-Za-z0-9]{20,}|\bgh[pousr]_[A-Za-z0-9]{20,}|\bAKIA[A-Z0-9]{16}\b"),
    "sign-in token": re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}|\"(?:access|refresh|id)_token\""),
    "account id": re.compile(r"creator_user_id|creator_account_id|\"account_id\"|\buser-[A-Za-z0-9]{20,}"),
    "e-mail address": re.compile(r"\b[\w.+-]+@[\w-]+\.[A-Za-z]{2,}\b"),
    "home folder": re.compile(r"/(?:home|Users)/[^/\s\"\\]+|/root/"),
}
TEXT = {".json", ".jsonl", ".txt", ".md", ".log", ".py", ".toml", ".yaml"}
rows = lambda p: [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


def private(folder: Path) -> list[str]:
    """Where private data still is. Never prints the data itself."""
    out = []
    for f in sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix in TEXT):
        text = f.read_text(errors="replace")
        out += [f"{f.relative_to(folder)}: contains {'an' if name[0] in 'aeA' else 'a'} {name}" for name, pattern in PRIVATE.items() if pattern.search(text)]
    return out


def episode(ep: Path) -> tuple[list[str], dict]:
    """-> (problems, facts)"""
    try: return _episode(ep)
    except (KeyError, TypeError, ValueError, AttributeError, OSError, IndexError) as exc:
        return [f"invalid record: {exc}"], {}


def _episode(ep: Path):
    bad = [f"missing {n}" for n in NEEDED if not (ep / n).is_file() or not (ep / n).stat().st_size]
    if not any((ep / "model" / n).is_file() for n in ("session.jsonl", "stream.jsonl", "messages.jsonl")): bad.append("no record of the dialogue")
    if bad: return bad, {}
    try:
        rec, out, turns, replay = (json.loads((ep / "episode.json").read_text()), json.loads((ep / "outcome.json").read_text()), rows(ep / "turns.jsonl"), json.loads((ep / "replay_check.json").read_text()))
    except ValueError as err: return [f"damaged file: {err}"], {}
    if not turns: return ["no turns"], {}
    if [t["turn"] for t in turns] != list(range(len(turns))): bad.append("turn numbers have gaps")
    at = 0
    for t in turns:
        if t["frame_before"] != at or t["frame_after"] < t["frame_before"]: bad.append(f"turn {t['turn']}: its frames do not follow the previous turn"); break
        at = t["frame_after"]
    if not bad and at != out["frames"]: bad.append(f"turns cover {at} frames, the episode has {out['frames']}")
    for t in turns:
        for im in t.get("images") or []:
            if not re.fullmatch(r"images/[0-9a-f]{24}\.(?:jpg|png)", im["file"]):
                bad.append("invalid image path")
                break
            f = ep / im["file"]
            if not f.is_file(): bad.append(f"turn {t['turn']}: image missing"); break
            if hashlib.sha256(f.read_bytes()).hexdigest()[:24] != f.stem: bad.append(f"turn {t['turn']}: image changed after recording"); break
    moves = [t for t in turns if t["tool"] == "robot" and not t["is_error"]]
    if not moves: bad.append("the robot never moved")
    if empty := [t["turn"] for t in moves if any(not (t["args"].get("note") or {}).get(k) for k in NOTE)]: bad.append(f"turns {empty[:5]}: incomplete note")
    if not any(t["tool"] == "plan" and not t["is_error"] for t in turns): bad.append("no plan")
    if replay.get("exact") is not True: bad.append("replaying the actions gives a different result")
    seen = (ep / "model/prompt.txt").read_text() + json.dumps([t.get("reply") for t in turns])
    if leak := [w for w in HIDDEN if w in seen]: bad.append(f"the agent saw simulator facts: {leak}")
    m = rec.get("model") or {}
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", rec["entry"]) or type(rec["seed"]) != int:
        bad.append("invalid task id or seed")
    dialogue = {"codex":"session", "claude":"stream", "chat":"messages"}.get(m.get("driver"))
    if not dialogue or not rows(ep / "model" / f"{dialogue}.jsonl"): bad.append("empty or missing dialogue")
    if not json.loads((ep / "labels.json").read_text()): bad.append("empty labels")
    if out["frames"] <= 0: bad.append("no simulator frames")
    facts = {"platform": rec["platform"], "entry": rec["entry"], "seed": rec["seed"], "model": m.get("model"), "driver": m.get("driver"), "harness": rec.get("harness"), "success": bool(out["success"]), "turns": len(turns), "frames": out["frames"],
             "actions": hashlib.sha256((ep / "hidden/tape/tape.npz").read_bytes()).hexdigest()}
    return bad, facts


def find(folder: Path) -> list[Path]:
    """Finished episodes below a folder; stopped attempts are skipped."""
    return sorted(p.parent for p in folder.rglob("episode.json") if "unfinished" not in p.relative_to(folder).parts)
