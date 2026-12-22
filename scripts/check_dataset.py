"""Load an export with the official LeRobot loader and check that both clocks agree.

    python scripts/check_dataset.py exports/pilot
"""
import json, sys
from pathlib import Path
import numpy as np, pyarrow.parquet as pq
from lerobot.datasets.lerobot_dataset import LeRobotDataset
r = Path(sys.argv[1]); ds = LeRobotDataset("embodied-textbook/pilot", root=r); tb = r / "textbook"
rows = {k: pq.read_table(tb / f"{k}.parquet").to_pylist() for k in ("turns", "events", "subtasks", "views", "episodes")}
problems = []; ok = lambda c, m: c or problems.append(m)
x = ds[0]; print("loaded:", len(ds), "frames,", ds.meta.total_episodes, "episodes;", {k: tuple(v.shape) for k, v in x.items() if hasattr(v, "shape") and v.ndim}); print("tools:", [t["function"]["name"] for t in ds.meta.tools])
E, F, TI = (np.array(ds.hf_dataset[k]).ravel() for k in ("episode_index", "frame_index", "turn_index"))
for t in rows["turns"]:
    m = (E == t["episode_index"]) & (F >= t["frame_start"]) & (F < t["frame_end"]); ok((TI[m] == t["turn"]).all() and m.sum() == t["frame_end"] - t["frame_start"], f"turn {t['episode_index']}/{t['turn']} does not own its frames")
    for i in json.loads(t["images"]): ok((tb / i["file"]).exists(), f"missing {i['file']}")
for e in rows["episodes"]:
    i = e["episode_index"]; msgs = [json.loads(l) for l in (tb / f"messages/episode_{i:06d}.jsonl").read_text().splitlines()]; calls = [c for m in msgs for c in m.get("tool_calls") or []]; turns = [t for t in rows["turns"] if t["episode_index"] == i]
    ok(len(calls) == len(turns), f"episode {i}: {len(calls)} calls in the dialogue, {len(turns)} turns"); answered = {m.get("tool_call_id") for m in msgs}; ok(all(c["id"] in answered for c in calls), f"episode {i}: a call without a reply")
    ok([c["function"]["name"] for c in calls] == [t["tool"] for t in turns], f"episode {i}: tool order differs")
    pics = [p["image"] for m in msgs if isinstance(m.get("content"), list) for p in m["content"] if p.get("type") == "image"]; ok(all((r / p).exists() for p in pics), f"episode {i}: dialogue image missing"); text = json.dumps(msgs)
    ok(not any(w in text for w in ("true_progress", "grasp_try", "object_pose", "boxes_xyxy")), f"episode {i}: hidden truth leaked into the dialogue"); ok("base64" not in text, f"episode {i}: raw image left in the dialogue"); ok("account_id" not in text and "user-" not in text, f"episode {i}: account data")
    print(f"episode {i}: {e['instruction'][:60]} | success {e['success']} | {len(turns)} turns, {len(msgs)} messages, {len(pics)} images in the dialogue, {(E == i).sum()} frames")
index = json.loads((tb / "replay/index.json").read_text()); ok(len(index) == len(rows["episodes"]), "replay index is incomplete")
A = np.stack(ds.hf_dataset["action"])
for e, x in zip(rows["episodes"], index):
    i = e["episode_index"]; z = np.load(tb / f"replay/episode_{i:06d}.npz"); ok(x["entry"] == e["entry"] and x["seed"] == e["seed"], f"episode {i}: replay belongs to another episode")
    ok(np.array_equal(A[E == i], z["action"].astype(np.float32)), f"episode {i}: LeRobot actions differ from the replay tape"); ok(len(z["state"]) == (E == i).sum() + 1, f"episode {i}: replay states missing")
k = next(j for j in range(len(ds)) if ds.hf_dataset[j]["language_events"]); print("language_events example:", json.dumps(ds.hf_dataset[k]["language_events"][0], ensure_ascii=False, default=str)[:260])
print("PROBLEMS:" if problems else "all checks passed", *problems[:15], sep="\n  "); sys.exit(bool(problems))
