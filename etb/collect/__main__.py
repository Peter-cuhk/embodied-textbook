"""etb: record robot episodes with the plan you already have, and share them."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import check, review, share, work
from .schedule import decide, next_reset, used
from .settings import HOME, TEMPLATE, hours, load, state, REPO


def init(a):
    p = HOME / "config.toml"
    if p.exists(): sys.exit(f"{p} exists already; edit it instead")
    HOME.mkdir(parents=True, exist_ok=True, mode=0o700)
    py = REPO / "third_party/libero/plus-env/bin/python"
    text = TEMPLATE.replace('# libero = "/path/to/libero/plus-env/bin/python"', 'libero = ' + json.dumps(str(py))) if py.exists() else TEMPLATE
    p.write_text(text)
    print(f"Wrote {p}\nNext: edit it, then run `etb login <account>` for each account.")


def login(a):
    cfg = load(); acc = cfg.account(a.account)
    argv = {"claude": ["claude", "auth", "login"], "codex": ["codex", "login"]}.get(acc.kind)
    if not argv or acc.auth == "apikey": sys.exit(f"{acc.name} uses an API key: put it in ${acc.key_env or 'key_env'}")
    Path(acc.home).mkdir(parents=True, exist_ok=True, mode=0o700)
    print(f"Opening the official sign-in: {' '.join(argv)}", flush=True)
    code = subprocess.run(argv, env=work.child_env(cfg, acc)).returncode
    if code == 0: work.note(acc, blocked_until=0)  # a pause for an expired sign-in ends here
    sys.exit(code)


def status(a):
    cfg = load(); now = time.time()
    with state() as s: known, done, waiting = s["accounts"], len(s["done"]), len(s["done"]) - len(s.get("packed", []))
    def window(w):
        if not w or w.get("resets_at", 0) <= now: return "unknown"
        return f"{used(w, now):.1%} used until {work.clock(w['resets_at'])}"
    for acc in cfg.accounts:
        k = known.get(acc.name, {})
        reset = next_reset(acc, k, now)
        d = decide(acc, k, now)
        print(f"{acc.name} ({acc.model})  {d.why}" + ("" if d.go else f" until {work.clock(d.again_at)}"))
        print(f"  Weekly: {window(k.get('weekly'))}   5h: {window(k.get('five_hour'))}")
        print(f"  Window starts {work.clock(reset - hours(acc.start_before)*3600)}   Last quota report: {work.clock(k['reported_at']) if k.get('reported_at') else 'none'}")
    print(f"\n{done} episodes recorded, {waiting} not packed yet. Files: {cfg.runs}")


def run(a):
    cfg = load()
    if a.platform and a.platform not in work.tasks.open_tasks(): sys.exit("unknown platform")
    if not (REPO / "scripts/run_episode.py").is_file(): sys.exit("install from the source directory with pip install -e .")
    if not (REPO / "third_party/xsteer/xsteer").is_dir(): sys.exit("run bash scripts/setup_xsteer.sh first")
    for platform in ([a.platform] if a.platform else cfg.simulators):
        py = cfg.simulators.get(platform)
        if not py or not shutil.which(py): sys.exit(f"{platform}: set [simulators] to its Python executable")
    for acc in ([cfg.account(n) for n in a.account] if a.account else cfg.accounts):
        if acc.kind == "chat":
            if not acc.base_url.startswith(("http://", "https://")): sys.exit(f"{acc.name}: set base_url")
        elif not shutil.which(os.getenv(f"XSTEER_{acc.kind.upper()}_BIN") or acc.kind):
            sys.exit(f"{acc.name}: install {acc.kind} first")
        if (acc.auth == "apikey" or acc.key_env) and not os.getenv(acc.key_env):
            sys.exit(f"{acc.name}: missing API key, check key_env")
    work.run(cfg, a.account or [], a.now, a.episodes, a.platform)


def do_check(a):
    eps = check.find(Path(a.folder) if a.folder else load().runs); bad = 0
    for ep in eps:
        problems, facts = check.episode(ep); bad += bool(problems)
        print(f"{'PROBLEM' if problems else 'ok     '} {ep.name}  " + ("; ".join(problems) if problems else f"{facts['turns']} turns, {facts['frames']} frames, {facts['model']}"))
    print(f"{len(eps) - bad} of {len(eps)} episodes are ready to share"); sys.exit(bool(bad) or not eps)


def pack(a):
    if b := share.pack(load()): print(f"\nBatch: {b}\nNext: inspect this folder, then run etb upload '{b}'")
    else: sys.exit(1)


def upload(a):
    cfg = load(); batches = sorted((HOME / "batches").glob("*/manifest.json"), key=lambda p: p.stat().st_mtime)
    if not a.batch and len(batches) != 1:
        sys.exit("specify the inspected batch folder printed by etb pack")
    batch = Path(a.batch) if a.batch else batches[0].parent
    repo = share.upload(cfg, batch, a.public)
    print(f"\nUploaded: https://huggingface.co/datasets/{repo}" + ("" if a.public else "  (private, grant reviewers access before requesting a merge)"))
    print(f"\nAsk for a merge:\n{share.merge_link(repo, batch)}")


def do_review(a):
    from tempfile import TemporaryDirectory
    sims = load().simulators if a.replay else None
    with TemporaryDirectory(prefix="etb-review-") as tmp:
        batch = review.fetch(a.batch, tmp)
        r = review.review(batch, a.ledger, sims)
    for e in r["accepted"]: print(f"accept  {e['id']}")
    for e in r["rejected"]: print(f"reject  {e['id']}: {'; '.join(e['problems'][:3])}")
    print(f"{len(r['accepted'])} accepted, {len(r['rejected'])} rejected, from {r['contributor']['name']}")
    if r["rejected"] or not r["accepted"]: sys.exit(1)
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
    q = add("run", run, "record episodes; each account works inside its own window"); q.add_argument("--now", action="store_true", help="skip the calendar wait, respecting reported limits"); q.add_argument("--episodes", type=int, help="stop after this many"); q.add_argument("--account", action="append", help="only this account (repeatable)"); q.add_argument("--platform")
    add("check", do_check, "check recorded episodes").add_argument("folder", nargs="?")
    add("pack", pack, "collect good episodes into a batch without private data")
    q = add("upload", upload, "send a batch to your Hugging Face account"); q.add_argument("batch", nargs="?"); q.add_argument("--public", action="store_true", help="create a new public repository")
    q = add("review", do_review, "maintainers: check a batch"); q.add_argument("batch", help="folder or Hugging Face repository"); q.add_argument("--ledger", type=Path, default=Path("ledger.jsonl")); q.add_argument("--replay", action="store_true", help="also replay every episode here"); q.add_argument("--merge", action="store_true")
    q = add("rank", do_rank, "maintainers: rank contributors"); q.add_argument("--ledger", type=Path, default=Path("ledger.jsonl")); q.add_argument("--top", type=int, default=10); q.add_argument("--json", type=Path)
    a = p.parse_args()
    try: a.fn(a)
    except (ValueError, TypeError, OSError, KeyError, subprocess.TimeoutExpired) as err: sys.exit(f"etb: {err}")


if __name__ == "__main__": main()
