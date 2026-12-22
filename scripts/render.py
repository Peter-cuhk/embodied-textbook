"""Render every control step of recorded episodes from their physics states (simulator Python).

    python scripts/render.py <episode folders>
Writes hidden/video/<camera>.mp4, lossless, one image per frame 0..T.
"""
import json, sys
from pathlib import Path
import imageio, numpy as np
ROOT = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(ROOT), str(ROOT / "third_party/xsteer")]
from xsteer.check_task import _load_adapter  # noqa: E402
from xsteer.evaluate import load_suite  # noqa: E402

for d in map(Path, sys.argv[1:]):
    if not (d / "outcome.json").exists() or (d / "hidden/video").exists(): continue
    o = json.loads((d / "outcome.json").read_text()); suite = o.get("suite", "standard")
    entry = next(e for e in load_suite(o["platform"], suite).entries if e.entry_id == o["entry"])
    ad = _load_adapter(o["platform"]); ad.reset(entry, o["seed"]); sim = ad.env.sim
    with np.load(d / "hidden/tape/tape.npz") as z: states = list(z["state"])
    cams = [json.loads(x)["camera"] for x in (d / "hidden/truth/views.jsonl").read_text().splitlines()]; cams = list(dict.fromkeys(cams))
    (d / "hidden/video").mkdir()
    out = {c: imageio.get_writer(d / f"hidden/video/{c}.mp4", fps=20, codec="libx264rgb", output_params=["-crf", "0", "-preset", "veryfast"], pixelformat="rgb24", macro_block_size=1) for c in cams}
    for s in states:
        sim.set_state_from_flattened(s); sim.forward()
        for c in cams: out[c].append_data(sim.render(camera_name=c, width=256, height=256)[::-1])
    for w in out.values(): w.close()
    print(d.name, len(states), cams, flush=True)
