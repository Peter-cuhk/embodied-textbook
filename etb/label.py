"""Turn the two records of an episode into step-by-step labels, without a model.

Physical events come from contacts and object poses; what the agent believed comes from its
notes and plans. Both are kept side by side, so a wrong belief is visible as such.
Writes labels.json: events, turns, subtasks, summary.
"""
from __future__ import annotations

import collections as C
import json
from pathlib import Path

import numpy as np

MOVED_M, LIFT_M, TILT_DEG, HOLD_FRAMES, GAP_FRAMES = 0.005, 0.02, 30.0, 3, 3


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in Path(path).read_text().splitlines() if x.strip()] if Path(path).exists() else []


def camera_name(native: str) -> str:
    """The simulator's camera name -> the name the agent and the dataset use."""
    return native.replace("robot0_", "").replace("eye_in_hand", "wrist")


def _pairs(rows: list[dict], frames: int) -> dict[tuple[str, str], np.ndarray]:
    out: dict = {}
    for r in rows:
        a = out.setdefault((r["a"], r["b"]), np.zeros(frames, bool))
        a[r["frame"]:] = r["event"] == "begin"
    return out


def _runs(x: np.ndarray, min_len: int, gap: int) -> list[tuple[int, int]]:
    """Intervals [start, end) where x holds, joining short gaps and dropping short runs."""
    runs: list[list[int]] = []
    for i in map(int, np.flatnonzero(x)):
        if runs and i - runs[-1][1] <= gap: runs[-1][1] = i + 1
        else: runs.append([i, i + 1])
    return [(a, b) for a, b in runs if b - a >= min_len]


def _tilt(q0, q1) -> float:
    """Angle between the object's up axes at two frames, in degrees."""
    def rot(q):
        w, x, y, z = q
        return np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)], [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)], [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])
    up = rot(q0).T @ np.array([0, 0, 1.0])  # the body axis that pointed up at the first frame
    return float(np.degrees(np.arccos(np.clip((rot(q1) @ up)[2], -1, 1))))


def label_episode(ep: Path) -> dict:
    ep = Path(ep); hidden = ep / "hidden"
    info = json.loads((hidden / "truth/truth.json").read_text())
    with np.load(hidden / "truth/frames.npz") as z: pose, goal, tcp = z["object_pose"], z["goal"], z["tcp_world"] if "tcp_world" in z.files else None
    with np.load(hidden / "replay/steps.npz") as z: grip = z["gripper"].astype(float); target = z["target"].astype(float)
    names, T = info["objects"], len(pose)
    pairs = _pairs(read_jsonl(hidden / "truth/contacts.jsonl"), T)
    none = np.zeros(T, bool)
    touch = lambda a, b: pairs.get(tuple(sorted((a, b))), none)
    turns, outcome = read_jsonl(ep / "turns.jsonl"), json.loads((ep / "outcome.json").read_text())
    acts = [t for t in turns if t["tool"] == "robot" and t["frame_after"] > t["frame_before"]]

    # A grasp needs both fingers on the object while they press inwards. Contact alone is not enough:
    # fingers opening inside a bowl touch it on both sides too.
    arms = grip.shape[1]; w = target.shape[1] // arms
    press = np.zeros(T, bool); press[1:] = np.any(target[:, w - 1::w] < grip - 0.02, axis=1)

    # -------------------------------------------------- events on the physics clock
    held = np.full(T, -1)
    events: list[dict] = []
    for i, n in enumerate(names):
        for a, b in _runs(touch("finger_left", n) & touch("finger_right", n) & press, HOLD_FRAMES, GAP_FRAMES):
            held[a:b] = i
            peak = float(pose[a:b, i, 2].max() - pose[a, i, 2])
            events.append({"frame": a, "event": "grasp", "object": n, "until": b, "lifted_cm": round(100 * peak, 1)})
            if b < T:
                t = next((t for t in acts if t["frame_before"] < b <= t["frame_after"]), None)
                meant = bool(t and "gripper=" in t["args"]["command"] and "gripper=close" not in t["args"]["command"])
                events.append({"frame": b, "event": "release" if meant else "slip", "object": n})
    for g, name in enumerate(info["goals"]):
        for f in np.flatnonzero(np.diff(goal[:, g].astype(int))) + 1:
            events.append({"frame": int(f), "event": "goal_met" if goal[f, g] else "goal_lost", "goal": name})
    for n in names:
        i = names.index(n)
        for t in acts:
            a, b = t["frame_before"], t["frame_after"]
            if (held[a:b + 1] == i).any(): continue
            d = float(np.linalg.norm(pose[b, i, :3] - pose[a, i, :3]))
            if d > MOVED_M:
                events.append({"frame": b, "event": "pushed", "object": n, "cm": round(100 * d, 1)})
            if _tilt(pose[a, i, 3:], pose[b, i, 3:]) > TILT_DEG:
                events.append({"frame": b, "event": "toppled", "object": n})
    events.sort(key=lambda e: e["frame"])
    for e in events:
        e["turn"] = next((t["turn"] for t in acts if t["frame_before"] < e["frame"] <= t["frame_after"]), None)

    # Staged progress: a goal counts fully once met, half while its object is held.
    stage = goal.astype(float)
    for g, name in enumerate(info["goals"]):
        obj = next((i for i, n in enumerate(names) if n in name.split()[1:2]), names.index("obj") if name == "task" and "obj" in names else None)
        if obj is not None: stage[:, g] = np.maximum(stage[:, g], 0.5 * (held == obj))
    stage = 100 * stage.mean(axis=1)
    views = {(v["frame"], camera_name(v["camera"])): v for v in read_jsonl(hidden / "truth/views.jsonl")}

    def touched(who: str, a: int, b: int) -> list[str]:
        """What `who` newly touched during frames a..b."""
        return sorted({y for (p, q), on in pairs.items() if who in (p, q) for y in [q if p == who else p]
                       if not y.startswith("finger") and y != "robot" and on[a + 1:b + 1].any() and not on[a]})

    # -------------------------------------------------- one row per turn
    rows, plan, opening = [], None, 1.0
    for t in turns:
        a, b = t["frame_before"], t["frame_after"]
        r: dict = {"turn": t["turn"], "tool": t["tool"], "frames": [a, b], "goal": goal[b].tolist(), "true_progress": round(float(stage[b]))}
        if t["tool"] == "plan" and not t["is_error"]: plan = t["args"]
        if plan: r["claimed_progress"] = plan["progress"]
        if t in acts:
            mine = [e for e in events if e["turn"] == t["turn"]]
            kinds = {e["event"] for e in mine}
            if kinds & {"goal_lost", "slip", "toppled"}: effect = "setback"
            elif kinds & {"goal_met", "grasp"}: effect = "progress"
            elif held[b] >= 0: effect = "carrying"
            elif "release" in kinds: effect = "released"
            elif "pushed" in kinds: effect = "pushed_object"
            else: effect = "free_motion"
            rep = t.get("report") or {}
            miss = rep.get("stopped_from_target") or {}
            hit = [x for x in touched("robot", a, b) if held[a] < 0 or x != names[held[a]]]
            rub = touched(names[held[a]], a, b) if held[a] >= 0 else []
            if effect in ("carrying", "free_motion", "pushed_object") and (rep.get("stopped_early") or miss.get("cm", 0) >= 2 or miss.get("deg", 0) >= 15): effect = "off_target"
            r |= {"effect": effect, "events": [e["event"] + ":" + str(e.get("object") or e.get("goal")) for e in mine], "holding": names[held[b]] if held[b] >= 0 else None,
                  "arrived": rep.get("arrived"), "miss_cm": miss.get("cm"), "miss_deg": miss.get("deg"), "robot_touched": hit, "held_object_touched": rub, "stopped_early": bool(rep.get("stopped_early"))}
            now = float(grip[b - 1, 0])
            if "gripper=close" in t["args"]["command"] and opening > 0.15 and len(names) and tcp is not None and tcp.shape[1] == 1:
                off = pose[b, :, :3] - tcp[b, 0, :3]; k = int(held[b]) if held[b] >= 0 else int(np.argmin(np.linalg.norm(off, axis=1)))
                r["grasp_try"] = {"object": names[k], "offset_cm": [round(100 * float(v), 1) for v in off[k]], "caught": names[held[b]] if held[b] >= 0 else None}
            opening = now
            note = t["args"].get("note") or {}
            if note: r["note"] = note
            aim = note.get("aim") or {}
            cam = aim.get("camera")
            view = views.get((a, cam)) or next((v for (f, c), v in sorted(views.items(), reverse=True) if c == cam and f <= a), None)
            if view and len(aim.get("pixel") or []) == 2:  # the smallest visible box around the pixel the agent pointed at
                u, v_ = aim["pixel"]; inside = [(k, x) for k, x in (view.get("boxes_xyxy_px") or {}).items() if x[0] - 2 <= u <= x[2] + 2 and x[1] - 2 <= v_ <= x[3] + 2]
                r["aim_truth"] = {"points_at": min(inside, key=lambda z: (z[1][2] - z[1][0]) * (z[1][3] - z[1][1]))[0] if inside else None}
        rows.append(r)

    # -------------------------------------------------- the agent's subtasks, with what happened in them
    subs: dict[str, dict] = {}
    for t in turns:
        if t["tool"] != "plan" or t["is_error"]: continue
        for s in (x for x in t["args"]["subtasks"] if x.get("id") and x.get("goal") and x.get("state")):
            d = subs.setdefault(s["id"], {"id": s["id"], "goal": s["goal"], "history": []})
            if not d["history"] or d["history"][-1]["state"] != s["state"]:
                d["history"].append({"state": s["state"], "turn": t["turn"], "frame": t["frame_after"]})
    for d in subs.values():
        start = next((h for h in d["history"] if h["state"] == "doing"), d["history"][0]); end = d["history"][-1]
        d["frames"] = [start["frame"], end["frame"] if end["state"] in ("done", "failed") else T - 1]
        d["events"] = [e["event"] + ":" + str(e.get("object") or e.get("goal")) for e in events if d["frames"][0] < e["frame"] <= d["frames"][1]]
    fin = next((t["args"] for t in turns if t["tool"] == "finish" and not t["is_error"]), None)
    count = C.Counter(t["tool"] for t in turns)
    review = []  # episodes whose verdict should not be trusted without a look
    if outcome["success"] and not outcome["success_at_finish"]: review.append("the goal was met and then lost")
    if fin and fin["claim"] != "unsure" and (fin["claim"] == "success") != bool(outcome["success_at_finish"]): review.append("the agent and the judge disagree")
    if fin is None: review.append("the agent did not finish the episode itself")
    check = json.loads((ep / "replay_check.json").read_text()) if (ep / "replay_check.json").exists() else None
    if check and not check["exact"]: review.append("the replay differs from the recording")
    summary = {
        "replay_exact": check and check["exact"],
        "needs_review": review,
        "turns": len(turns), "tools": dict(count), "frames": T - 1, "events": dict(C.Counter(e["event"] for e in events)),
        "images_shown": sum(len(t.get("images") or []) for t in turns), "zoomed": sum(bool(i["box"]) for t in turns for i in t.get("images") or []),
        "effects": dict(C.Counter(r["effect"] for r in rows if r.get("effect"))), "aims": sum("aim_truth" in r for r in rows), "aims_on_an_object": sum(bool(r.get("aim_truth", {}).get("points_at")) for r in rows),
        "notes_filled": sum(bool(t["args"].get("note")) for t in acts), "motions": len(acts), "plans": count["plan"],
        "claim": fin and fin["claim"], "claim_correct": bool(fin) and ((fin["claim"] == "success") == bool(outcome["success_at_finish"])) if fin and fin["claim"] != "unsure" else None,
    }
    (ep / "labels.json").write_text(json.dumps({"events": events, "turns": rows, "subtasks": list(subs.values()), "summary": summary}, indent=1, ensure_ascii=False))
    return summary


if __name__ == "__main__":
    import sys
    for d in sys.argv[1:]: print(d, json.dumps(label_episode(Path(d))))
