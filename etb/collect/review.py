"""For maintainers: check a batch, merge it into the ledger, rank contributors."""
from __future__ import annotations

import hashlib
import json
import subprocess
import time
from collections import defaultdict
from pathlib import Path

from . import check, share
from .settings import REPO


def fetch(batch: str, target: str | None = None) -> Path:
    if Path(batch).is_dir(): return Path(batch)
    from huggingface_hub import snapshot_download
    from tempfile import mkdtemp
    return Path(snapshot_download(batch, repo_type="dataset", local_dir=target or mkdtemp(prefix="etb-review-")))


def ledger(path: Path | None) -> list[dict]:
    return check.rows(path) if path and path.exists() else []


def review(batch: Path, book: Path | None, replay_with: dict[str, str] | None = None) -> dict:
    """Nothing in a batch is trusted: hashes, structure, privacy and duplicates are checked again here."""
    m = json.loads((batch / "manifest.json").read_text()); report = {"contributor": m["contributor"], "accepted": [], "rejected": []}
    if m.get("format") != "embodied-textbook-batch/1" or not m.get("episodes"): raise ValueError("empty or unknown batch")
    if any(f.is_symlink() for f in batch.rglob("*")): raise ValueError("batch contains symbolic links")
    real = {str(f.relative_to(batch)): hashlib.sha256(f.read_bytes()).hexdigest() for f in batch.rglob("*") if f.is_file() and f.name != "manifest.json" and ".cache" not in f.parts}
    listed = m["files"]; seen = {r["actions"] for r in ledger(book)}; tasks = {(r["platform"], r["entry"], r["seed"], r["model"]) for r in ledger(book)}
    ids = {e["id"] for e in m["episodes"]}
    episode_files = {k for k in real if k not in ("README.md", ".gitattributes")}
    if any(len(parts := k.split("/", 2)) != 3 or parts[0] != "episodes" or parts[1] not in ids
           for k in set(listed) | episode_files):
        raise ValueError("manifest contains unrelated files")
    for e in m["episodes"]:
        ep, bad = batch / "episodes" / e["id"], []
        if e["id"] in ("", ".", "..") or Path(e["id"]).name != e["id"] or not ep.is_dir(): report["rejected"].append({"id": e["id"], "problems": ["no such episode in the batch"]}); continue
        prefix = f"episodes/{e['id']}/"
        if {k: v for k, v in real.items() if k.startswith(prefix)} != {k: v for k, v in listed.items() if k.startswith(prefix)}: bad.append("files differ from the manifest")
        problems, facts = check.episode(ep); bad += problems + check.private(ep)
        if any(ep.rglob("*.pkl")): bad.append("contains a pickle file")
        if facts and not problems:
            if e != {"id": f"{facts['entry']}__{facts['seed']}", **facts}: bad.append("manifest metadata mismatch")
            if any(not share.allowed(str(f.relative_to(ep)), facts["driver"]) for f in ep.rglob("*") if f.is_file()):
                bad.append("unexpected file in episode")
            if facts["actions"] in seen: bad.append("already in the dataset")
            elif (key := (facts["platform"], facts["entry"], facts["seed"], facts["model"])) in tasks: bad.append("this model already recorded this scene")
            if not bad and replay_with is not None:
                py = replay_with.get(facts["platform"])
                if not py: bad.append(f"cannot replay: no simulator for {facts['platform']}")
                elif subprocess.run([py, str(REPO / "scripts/replay.py"), "--no-write", str(ep)], capture_output=True, timeout=900).returncode: bad.append("our own replay gives a different result")
        if bad: report["rejected"].append({"id": e["id"], "problems": bad})
        else: seen.add(facts["actions"]); tasks.add(key); report["accepted"].append({"id": e["id"], **facts})
    return report


def merge(report: dict, book: Path, source: str) -> int:
    book.parent.mkdir(parents=True, exist_ok=True)
    with book.open("a") as f:
        for e in report["accepted"]: f.write(json.dumps({"contributor": report["contributor"]["name"], "github": report["contributor"].get("github", ""), "source": source, "merged": time.strftime("%Y-%m-%d"), **e}) + "\n")
    return len(report["accepted"])


def rank(book: Path, top: int = 10) -> list[dict]:
    """Contributors by merged episodes; ties go to the one with more decision turns."""
    n, t, g = defaultdict(int), defaultdict(int), {}
    for r in ledger(book): n[r["contributor"]] += 1; t[r["contributor"]] += r["turns"]; g[r["contributor"]] = r.get("github", "")
    order = sorted(n, key=lambda c: (-n[c], -t[c], c))
    return [{"name": c, "url": f"https://github.com/{g[c]}" if g[c] else None, "merged": n[c], "turns": t[c]} for c in order[:top]]


def counts(book: Path) -> dict:
    out: dict = defaultdict(lambda: {"tasks": set(), "episodes": 0, "turns": 0, "frames": 0})
    for r in ledger(book): b = out[r["platform"]]; b["tasks"].add(r["entry"]); b["episodes"] += 1; b["turns"] += r["turns"]; b["frames"] += r["frames"]
    return {k: {**v, "tasks": len(v["tasks"])} for k, v in out.items()}
