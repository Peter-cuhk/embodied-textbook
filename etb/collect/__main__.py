"""etb: record robot episodes with the plan you already have, and share them."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

from . import check, review, share, work
from .schedule import decide, next_reset, used
from .settings import HOME, TEMPLATE, hours, load, state


def init(a):
    p = HOME / "config.toml"
    if p.exists(): sys.exit(f"{p} exists already; edit it instead")
    HOME.mkdir(parents=True, exist_ok=True); p.write_text(TEMPLATE); print(f"Wrote {p}\nNext: edit it, then run `etb login <account>` for each account.")


def login(a):
    acc = load().account(a.account); Path(acc.home).mkdir(parents=True, exist_ok=True, mode=0o700)
    argv = {"claude": ["claude", "auth", "login"], "codex": ["codex", "login"]}.get(acc.kind)
    if not argv or acc.auth == "apikey": sys.exit(f"{acc.name} uses an API key: put it in ${acc.key_env or 'key_env'}")
    print(f"Opening the official sign-in: {' '.join(argv)}", flush=True)
    code = subprocess.run(argv, env=work_env(acc)).returncode
    if code == 0: work.note(acc, blocked_until=0)  # a pause for an expired sign-in ends here
    sys.exit(code)


def work_env(acc):
    import os
    return {k: v for k, v in os.environ.items() if k not in work.STRIP} | acc.env()


def status(a):
    cfg = load(); now = time.time()
    with state() as s: known, done, waiting = s["accounts"], len(s["done"]), len(s["done"]) - len(s.get("packed", []))
    print(f"{'account':14s} {'model':20s} {'week used':>9s}  {'resets':17s} {'runs from':17s} now")
    for acc in cfg.accounts:
        k = known.get(acc.name, {}); reset = next_reset(acc, k, now); w = k.get("weekly")
        print(f"{acc.name:14s} {acc.model:20s} {f'{used(w, now):.0%}' if w else 'unknown':>9s}  {work.clock(reset):17s} {work.clock(reset - hours(acc.start_before) * 3600):17s} {decide(acc, k, now).why}")
    print(f"\n{done} episodes recorded, {waiting} not packed yet. Files: {cfg.runs}")


def run(a): work.run(load(), a.account or [], a.now, a.episodes, a.platform)


def do_check(a):
    eps = check.find(Path(a.folder) if a.folder else load().runs); bad = 0
    for ep in eps:
        problems, facts = check.episode(ep); bad += bool(problems)
        print(f"{'PROBLEM' if problems else 'ok     '} {ep.name}  " + ("; ".join(problems) if problems else f"{facts['turns']} turns, {facts['frames']} frames, {facts['model']}"))
    print(f"{len(eps) - bad} of {len(eps)} episodes are ready to share"); sys.exit(bool(bad))


def pack(a):
    if b := share.pack(load()): print(f"\nBatch: {b}\nNext: etb upload")


def upload(a):
    cfg = load(); batches = sorted((HOME / "batches").glob("*/manifest.json"), key=lambda p: p.stat().st_mtime)
    batch = Path(a.batch) if a.batch else share.pack(cfg) or (batches[-1].parent if batches else sys.exit("nothing to upload yet"))
    repo = share.upload(cfg, batch, a.public)
    print(f"\nUploaded: https://huggingface.co/datasets/{repo}" + ("" if a.public else "  (private; run again with --public, or make it public on the site, before asking for a merge)"))
    print(f"\nAsk for a merge:\n{share.merge_link(repo, batch)}")


def do_review(a):
    sims = load().simulators if a.replay else None; batch = review.fetch(a.batch); r = review.review(batch, a.ledger, sims)
    for e in r["accepted"]: print(f"accept  {e['id']}")
    for e in r["rejected"]: print(f"reject  {e['id']}: {'; '.join(e['problems'][:3])}")
    print(f"{len(r['accepted'])} accepted, {len(r['rejected'])} rejected, from {r['contributor']['name']}")
    if a.merge: print(f"merged {review.merge(r, a.ledger, a.batch)} episodes into {a.ledger}")


def do_rank(a):
    top = review.rank(a.ledger, a.top)
    for i, c in enumerate(top, 1): print(f"{i:3d}  {c['name']:30s} {c['merged']:6d} merged  {c['turns']:7d} turns")
    if a.json: a.json.write_text(json.dumps({"contributors": top, "benchmarks": review.counts(a.ledger)}, indent=1)); print(f"wrote {a.json}")


def main():
    p = argparse.ArgumentParser(prog="etb", description=__doc__); s = p.add_subparsers(dest="cmd", required=True)
    def add(name, fn, text): q = s.add_parser(name, help=text, description=text); q.set_defaults(fn=fn); return q
    add("init", init, "write a settings file to edit")
    add("login", login, "sign in to one account with its official client").add_argument("account")
    add("status", status, "show each account's allowance and next window")
    q = add("run", run, "record episodes; each account works inside its own window"); q.add_argument("--now", action="store_true", help="do not wait for the window (your reserve still holds)"); q.add_argument("--episodes", type=int, help="stop after this many"); q.add_argument("--account", action="append", help="only this account (repeatable)"); q.add_argument("--platform")
    add("check", do_check, "check recorded episodes").add_argument("folder", nargs="?")
    add("pack", pack, "collect good episodes into a batch without private data")
    q = add("upload", upload, "send a batch to your Hugging Face account"); q.add_argument("batch", nargs="?"); q.add_argument("--public", action="store_true", help="make the repository public")
    q = add("review", do_review, "maintainers: check a batch"); q.add_argument("batch", help="folder or Hugging Face repository"); q.add_argument("--ledger", type=Path, default=Path("ledger.jsonl")); q.add_argument("--replay", action="store_true", help="also replay every episode here"); q.add_argument("--merge", action="store_true")
    q = add("rank", do_rank, "maintainers: rank contributors"); q.add_argument("--ledger", type=Path, default=Path("ledger.jsonl")); q.add_argument("--top", type=int, default=10); q.add_argument("--json", type=Path)
    a = p.parse_args()
    try: a.fn(a)
    except (ValueError, TypeError) as err: sys.exit(f"etb: {err}")


if __name__ == "__main__": main()
