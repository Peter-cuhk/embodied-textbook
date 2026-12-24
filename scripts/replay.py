"""Replay recorded episodes in the simulator and compare with the recording (simulator Python).

    python scripts/replay.py <episode folders>                       raw recordings; writes replay_check.json
    python scripts/replay.py --dataset exports/pilot     from the exported dataset alone
    python scripts/replay.py --dataset exports/... --episode 2 --to 150   stop at frame 150 (Player keeps the live simulator)
"""
import argparse, json, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(ROOT), str(ROOT / "third_party/xsteer")]
from etb.replay import Player  # noqa: E402

def judge(r, about, to=None):
    if to is not None: return r["largest_error"] == 0 if r["largest_error"] is not None else None
    same = r["success_at_end"] == about["success_at_end"]
    return same and (r["largest_error"] in (0, None))

def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--no-write", action="store_true")
    p.add_argument("runs", nargs="*", type=Path); p.add_argument("--dataset", type=Path); p.add_argument("--episode", type=int); p.add_argument("--to", type=int); a = p.parse_args()
    if a.dataset:
        info = json.loads((a.dataset / "textbook/replay/index.json").read_text()); jobs = [(a.dataset / f"textbook/replay/episode_{i:06d}.npz", x, None) for i, x in enumerate(info) if a.episode in (None, i)]
    else: jobs = [(d / "hidden/tape/tape.npz", json.loads((d / "hidden/tape/tape.json").read_text()), d / "replay_check.json") for d in a.runs]
    bad = 0
    for npz, about, out in jobs:
        t = time.time(); r = Player(npz, about).play(a.to); r["exact"] = judge(r, about, a.to); bad += not r["exact"]
        if out and not a.no_write: out.write_text(json.dumps(r, indent=1))
        print("REPLAY", "EXACT" if r["exact"] else "DIFFERS", about["entry"][:80], json.dumps({k: v for k, v in r.items() if k != "exact"}), f"{time.time() - t:.0f}s", flush=True)
    sys.exit(bad > 0)

if __name__ == "__main__": main()
