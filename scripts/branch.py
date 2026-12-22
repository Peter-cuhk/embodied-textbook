"""Go back to a turn of a recorded episode and try something else from there.

    python scripts/branch.py <episode> 13 "move_eef z=1.05" "move_eef x=0.032 z=1.05" ...
Reruns the original commands up to (not including) the turn, checks that the physics is identical, then runs the new ones.
"""
import json, sys, tempfile
from pathlib import Path
import numpy as np
R = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(R), str(R / "third_party/xsteer")]
from etb.session import TextbookSession
from xsteer.agents.e2e_harness import E2EConfig
from xsteer.check_task import _load_adapter
from xsteer.evaluate import load_suite
d, turn = Path(sys.argv[1]), int(sys.argv[2]); about = json.loads((d / "hidden/tape/tape.json").read_text()); t = Path(tempfile.mkdtemp())
e = next(x for x in load_suite(about["platform"], about["suite"]).entries if x.entry_id == about["entry"])
s = TextbookSession(_load_adapter(about["platform"]), e, about["seed"], t / "w", E2EConfig(max_steps=None, max_commands=None, motion_scale=2.0), truth_dir=t / "t"); s.start()
for l in (d / "turns.jsonl").read_text().splitlines():
    r = json.loads(l)
    if r["turn"] < turn and r["tool"] == "robot": s.run(r["args"]["command"])
with np.load(d / "hidden/tape/tape.npz") as z: same = np.array_equal(np.stack(s.tape.states), z["state"][:s.step + 1])
print("BRANCH at frame", s.step, "| identical to the recording so far:", same)
if not same: sys.exit(1)
for c in sys.argv[3:]:
    a = s.step; v, _ = s.run(c); touch = sorted(x for x in s.truth.contacts if "finger_left" in x or "finger_right" in x)
    print("BRANCH ", c, "|", v.get("stopped_from_target"), v.get("error", ""), "| gripper", v["state"]["gripper_opening"], "| fingers on:", sorted({y for x in touch for y in x if not y.startswith("finger")}), "| goal", s.truth.goals[-1], f"| frames {a}-{s.step}")
