"""Recorded episodes -> one dataset: LeRobot v3 plus the textbook/ layer (docs/format.md).

    python scripts/export.py --out exports/pilot <episode folders>
"""
import argparse, base64, hashlib, json, re, shutil, sys
from pathlib import Path
import imageio.v3 as iio, numpy as np, pyarrow as pa, pyarrow.parquet as pq
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from etb.label import camera_name, read_jsonl  # noqa: E402
from etb.tools import TOOLS  # noqa: E402
from lerobot.datasets.language import language_feature_info  # noqa: E402
from lerobot.datasets.lerobot_dataset import LeRobotDataset  # noqa: E402

J = lambda x: json.dumps(x, ensure_ascii=False)
SCHEMAS = [{"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["inputSchema"]}} for t in TOOLS]


def codex_messages(path: Path, prompt: str) -> list[dict]:
    """The dialogue in the CLI's own session file, with images replaced by their stored copies."""
    out, first = [], True
    for r in read_jsonl(path):
        p = r.get("payload") or {}
        if r.get("type") != "response_item": continue
        k = p.get("type")
        if k == "message":
            text = "".join(c.get("text", "") for c in p.get("content") or [])
            if text: out.append({"role": p["role"], "content": text})
        elif k == "reasoning":
            text = "\n".join(s.get("text", "") for s in p.get("summary") or [])
            if text: out.append({"role": "assistant", "reasoning_summary": text})
        elif k in ("function_call", "custom_tool_call"):
            name = re.sub(r"^(mcp__)?textbook(__|\.)?", "", p["name"])
            out.append({"role": "assistant", "tool_calls": [{"id": p["call_id"], "type": "function", "function": {"name": name, "arguments": p.get("arguments") or p.get("input")}}]})
        elif k in ("function_call_output", "custom_tool_call_output"):
            o = p.get("output"); o = o if isinstance(o, list) else [{"type": "input_text", "text": str(o)}]
            out.append({"role": "tool", "tool_call_id": p["call_id"], "content": [image_part(c) for c in o]})
    return out


def image_part(c: dict) -> dict:
    url = c.get("image_url"); url = url.get("url") if isinstance(url, dict) else url
    if url and url.startswith("data:"):
        sha = hashlib.sha256(base64.b64decode(url.split(",", 1)[1])).hexdigest()[:24]
        return {"type": "image", "image": f"textbook/images/{sha}.jpg"}
    return {"type": "text", "text": c.get("text", "")}


def claude_messages(path: Path, prompt: str) -> list[dict]:
    out = [{"role": "user", "content": prompt}]
    for r in read_jsonl_lines(path):
        body = (r.get("message") or {}).get("content")
        if r.get("type") not in ("assistant", "user") or not isinstance(body, list): continue
        for b in body:
            if b["type"] == "text" and r["type"] == "assistant": out.append({"role": "assistant", "content": b["text"]})
            elif b["type"] == "thinking" and b.get("thinking"): out.append({"role": "assistant", "reasoning_summary": b["thinking"]})
            elif b["type"] == "tool_use": out.append({"role": "assistant", "tool_calls": [{"id": b["id"], "type": "function", "function": {"name": b["name"].removeprefix("mcp__textbook__"), "arguments": J(b["input"])}}]})
            elif b["type"] == "tool_result":
                c = b["content"] if isinstance(b["content"], list) else [{"type": "text", "text": str(b["content"])}]
                out.append({"role": "tool", "tool_call_id": b["tool_use_id"], "content": [image_part({"image_url": f"data:image/jpeg;base64,{x['source']['data']}"} if x["type"] == "image" else x) for x in c]})
    return out


def kimi_messages(path: Path, prompt: str, turns: list[dict]) -> list[dict]:
    """Kimi's record names images by its own ids; they are matched to ours by the order of the calls."""
    out, k = [{"role": "user", "content": prompt}], 0
    for r in read_jsonl_lines(path):
        if r.get("role") == "assistant":
            m = {"role": "assistant"}
            if r.get("content"): m["content"] = r["content"]
            for key in ("reasoning_content", "thinking"):
                if r.get(key): m["reasoning_content"] = r[key]
            if r.get("tool_calls"): m["tool_calls"] = [{"id": c["id"], "type": "function", "function": {"name": c["function"]["name"].removeprefix("mcp__textbook__"), "arguments": c["function"]["arguments"]}} for c in r["tool_calls"]]
            out.append(m)
        elif r.get("role") == "tool":
            try: parts = json.loads(r["content"])
            except ValueError: parts = None
            pics = iter(turns[k].get("images") or []) if k < len(turns) else iter(()); k += 1
            body = [{"type": "text", "text": x["text"]} if x.get("type") == "text" else {"type": "image", "image": "textbook/" + next(pics)["file"]} for x in parts] if isinstance(parts, list) and parts and isinstance(parts[0], dict) and "type" in parts[0] else [{"type": "text", "text": str(r["content"])}]
            out.append({"role": "tool", "tool_call_id": r["tool_call_id"], "content": body})
    return out


def read_jsonl_lines(path: Path):
    return [json.loads(x) for x in path.read_text(errors="replace").splitlines() if x.startswith("{")]


def chat_messages(path: Path) -> list[dict]:
    return [m | {"content": [image_part(c) for c in m["content"]]} if isinstance(m.get("content"), list) else m for m in read_jsonl(path)]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", type=Path, required=True); ap.add_argument("episodes", type=Path, nargs="+"); a = ap.parse_args()
    if a.out.exists(): sys.exit(f"{a.out} exists")
    eps = [e for e in a.episodes if (e / "labels.json").exists() and (e / "hidden/video").exists()]
    if lost := [e.name for e in eps if not (e / "hidden/tape/tape.npz").exists()]: sys.exit(f"no replay tape: {lost}")
    info = json.loads((eps[0] / "hidden/truth/truth.json").read_text()); F = info["robot_fields"]
    CAMERAS = {f.stem: camera_name(f.stem) for f in sorted((eps[0] / "hidden/video").glob("*.mp4"))}
    with np.load(eps[0] / "hidden/replay/steps.npz") as z: na, nt = z["native"].shape[1], z["target"].shape[1]
    ns = len(F) - sum(".joint." in "." + f for f in F)
    vec = lambda n, names: {"dtype": "float32", "shape": (n,), "names": names}
    joints = [f for f in F if ".joint." in "." + f]
    features = {f"observation.images.{v}": {"dtype": "video", "shape": (256, 256, 3), "names": ["height", "width", "channels"]} for v in CAMERAS.values()} | {
        "observation.state": vec(ns, [f for f in F if ".joint." not in "." + f]), "observation.joint_pos": vec(len(joints), joints),
        "action": vec(na, [f"native.{k}" for k in range(na)]), "action.target": vec(nt, [f"{x}.{k // 8}" for k, x in enumerate(["x", "y", "z", "qw", "qx", "qy", "qz", "gripper"] * (nt // 8))]),
        "turn_index": {"dtype": "int64", "shape": (1,), "names": None}, "true_progress": vec(1, None), "claimed_progress": vec(1, None)}
    ds = LeRobotDataset.create("embodied-textbook/pilot", fps=int(info["control_hz"]), features=features, root=a.out, robot_type="panda", use_videos=True)
    tb = a.out / "textbook"; (tb / "replay").mkdir(parents=True); tapes = []; T = {k: [] for k in ("turns", "events", "subtasks", "views", "episodes")}; lang = {}
    for i, ep in enumerate(eps):
        lab, turns = json.loads((ep / "labels.json").read_text()), read_jsonl(ep / "turns.jsonl")
        out, rec, tr = (json.loads((ep / n).read_text()) for n in ("outcome.json", "episode.json", "hidden/truth/truth.json"))
        with np.load(ep / "hidden/truth/frames.npz") as z: truth = dict(z)
        with np.load(ep / "hidden/replay/steps.npz") as z: steps = {k: z[k] for k in ("native", "target")}
        n = len(steps["native"]); vids = {v: iio.imread(ep / f"hidden/video/{c}.mp4") for c, v in CAMERAS.items()}
        rob = truth["robot"]; js = [k for k, f in enumerate(F) if ".joint." in "." + f]; other = [k for k in range(len(F)) if k not in js]
        owner = np.zeros(n, np.int64); claimed = np.zeros(n, np.float32); now = 0
        for t in lab["turns"]:
            now = t.get("claimed_progress", now); x, y = t["frames"]; owner[x:y] = t["turn"]; claimed[x:] = now
        for f in range(n):  # row f: what was seen before control step f, and the action of that step
            ds.add_frame({**{f"observation.images.{v}": vids[v][f] for v in CAMERAS.values()}, "observation.state": rob[f, other], "observation.joint_pos": rob[f, js],
                          "action": steps["native"][f], "action.target": steps["target"][f], "turn_index": np.array([owner[f]]), "true_progress": np.array([100 * truth["goal"][f].mean()], np.float32),
                          "claimed_progress": np.array([claimed[f]], np.float32), "task": out["instruction"]})
        ds.save_episode()
        # ---- language columns: what LeRobot can hold
        fps = float(info["control_hz"]); at = int; pers, ev = [], {}
        for t in turns:
            if t["frame_after"] >= n: continue  # decided after the last action: it would leak the ending into the last frame; textbook/turns.parquet has it
            if t["tool"] == "plan" and not t["is_error"]:
                doing = [s["goal"] for s in t["args"]["subtasks"] if s["state"] == "doing"]; ts = at(t["frame_after"]) / fps
                pers.append(("assistant", "\n".join(f"[{s['state']}] {s['goal']}" for s in t["args"]["subtasks"]), "plan", ts))
                if doing: pers.append(("assistant", doing[0], "subtask", ts))
            note = t["args"].get("note") or {}
            ev.setdefault(at(t["frame_before"]), []).append({"role": "assistant", "content": note.get("why"), "style": None, "camera": None, "tool_calls": [{"type": "function", "function": {"name": t["tool"], "arguments": J(t["args"])}}]})
        lang[i] = ([dict(role=r, content=c, style=s, timestamp=ts, camera=None, tool_calls=None) for r, c, s, ts in pers], ev)
        # ---- textbook layer: the decision clock and the truth
        (tb / "images").mkdir(parents=True, exist_ok=True); (tb / "messages").mkdir(exist_ok=True); (tb / "truth").mkdir(exist_ok=True)
        for f in (ep / "images").glob("*.jpg"): shutil.copy2(f, tb / "images" / f.name)
        m = ep / "model"; prompt = (m / "prompt.txt").read_text(); kind = rec["model"]["driver"]
        msgs = {"codex": lambda: codex_messages(m / "session.jsonl", prompt), "claude": lambda: claude_messages(m / "stream.jsonl", prompt), "kimi": lambda: kimi_messages(m / "stream.jsonl", prompt, turns), "chat": lambda: chat_messages(m / "messages.jsonl")}[kind]()
        (tb / f"messages/episode_{i:06d}.jsonl").write_text("".join(J(x) + "\n" for x in msgs))
        np.savez_compressed(tb / f"truth/episode_{i:06d}.npz", object_pose=truth["object_pose"], goal=truth["goal"], objects=tr["objects"], goals=tr["goals"])
        shutil.copy2(ep / "hidden/tape/tape.npz", tb / f"replay/episode_{i:06d}.npz"); tapes.append(json.loads((ep / "hidden/tape/tape.json").read_text()))
        prev = None
        for t, l in zip(turns, lab["turns"]):
            a_ = t["args"]; note = a_.get("note") or {}
            T["turns"].append({"episode_index": i, "turn": t["turn"], "tool": t["tool"], "arguments": J(a_), "reply": J(t["reply"]), "is_error": t["is_error"], "frame_start": t["frame_before"], "frame_end": t["frame_after"],
                "think_s": None if prev is None else round(t["t_start"] - prev, 2), "run_s": round(t["t_end"] - t["t_start"], 2), "images": J(t.get("images") or []),
                **{"note_" + k: note.get(k) for k in ("seen", "last_result", "subtask", "why", "expect")}, "claimed_progress": l.get("claimed_progress"), "true_progress": l["true_progress"],
                "effect": l.get("effect"), "events": l.get("events") or [], "holding": l.get("holding"), "arrived": l.get("arrived"), "miss_cm": l.get("miss_cm"), "grasp_try": J(l["grasp_try"]) if l.get("grasp_try") else None}); prev = t["t_end"]
        T["events"] += [{"episode_index": i, **{k: e.get(k) for k in ("frame", "turn", "event", "object", "goal", "until", "lifted_cm", "cm")}} for e in lab["events"]]
        T["subtasks"] += [{"episode_index": i, "id": s["id"], "goal": s["goal"], "frame_start": s["frames"][0], "frame_end": s["frames"][1], "final_state": s["history"][-1]["state"], "history": J(s["history"]), "events": s["events"]} for s in lab["subtasks"]]
        T["views"] += [{"episode_index": i, "frame": v["frame"], "camera": CAMERAS.get(v["camera"], v["camera"]), "K": np.ravel(v["K"]).tolist(), "T_world_cam": np.ravel(v["T_world_cam"]).tolist(), "boxes": J(v.get("boxes_xyxy_px") or {})} for v in read_jsonl(ep / "hidden/truth/views.jsonl")]
        T["episodes"].append({"episode_index": i, "instruction": out["instruction"], "platform": out["platform"], "entry": out["entry"], "seed": out["seed"], "success": out["success"], "success_at_finish": out["success_at_finish"], "claim": lab["summary"]["claim"], "needs_review": lab["summary"]["needs_review"], "model": rec["model"]["model"], "driver": rec["model"]["driver"], "effort": rec["model"].get("effort"), "usage": J(rec["model"].get("usage")), "wall_s": rec["model"].get("wall_s"), "harness": rec["harness"], "dialogue": "exact" if rec["model"]["driver"] == "chat" else "cli_session"})
    ds.finalize()
    for k, rows in T.items(): pq.write_table(pa.Table.from_pylist(rows), tb / f"{k}.parquet")
    (tb / "replay/index.json").write_text(json.dumps(tapes, indent=1, ensure_ascii=False))
    (tb / "tools.json").write_text(json.dumps(SCHEMAS, indent=1, ensure_ascii=False))
    for f in sorted((a.out / "data").rglob("*.parquet")):  # add the two language columns, as lerobot-annotate does
        t = pq.read_table(f); ei, fi = t["episode_index"].to_pylist(), t["frame_index"].to_pylist()
        for name, col in (("language_persistent", [lang[e][0] for e in ei]), ("language_events", [lang[e][1].get(x, []) for e, x in zip(ei, fi)])):
            t = t.append_column(name, pa.array(col))  # untyped, like LeRobot's own annotation writer
        with pq.ParquetWriter(f, t.replace_schema_metadata(None).schema) as w:  # one row group per episode
            for e in sorted(set(ei)): w.write_table(t.replace_schema_metadata(None).filter(pa.array([x == e for x in ei])))
    p = a.out / "meta/info.json"; meta = json.loads(p.read_text()); meta["features"] |= json.loads(json.dumps(language_feature_info())); meta["tools"] = SCHEMAS; p.write_text(json.dumps(meta, indent=2))
    print(json.dumps({"episodes": len(eps), "frames": ds.meta.total_frames, "turns": len(T["turns"]), "images": len(list((tb / "images").iterdir()))}))


if __name__ == "__main__": main()
