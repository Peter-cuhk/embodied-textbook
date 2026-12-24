"""Pack episodes without private data, upload them to your Hugging Face account, ask for a merge."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import time
import uuid
import urllib.parse
from pathlib import Path

from . import check
from .settings import HOME, REPO, Settings, state

ISSUES = "https://github.com/Peter-cuhk/embodied-textbook/issues/new"
EXTRA = {"hidden/commands.jsonl", "hidden/replay/meta.json", "hidden/truth/contacts.jsonl",
         "hidden/truth/views.jsonl", "model/requests.jsonl", "model/tools.json"}
TRANSCRIPT = {"codex": "model/session.jsonl", "claude": "model/stream.jsonl", "chat": "model/messages.jsonl"}


def allowed(path, kind):
    return (path in check.NEEDED or path == TRANSCRIPT[kind] or
            (path in EXTRA and (kind == "chat" or not path.startswith("model/"))) or
            re.fullmatch(r"images/[a-f0-9]{24}\.(?:jpg|png)", path))


DIALOGUE = ("type", "role", "content", "name", "namespace", "arguments", "input", "call_id", "output", "summary", "phase", "status")


def _codex(text: str) -> str:
    """Keep the dialogue; drop account ids, client settings and encrypted reasoning."""
    out = []
    for line in text.splitlines():
        r = json.loads(line)
        if r.get("type") != "response_item": continue
        p = {k: v for k, v in r["payload"].items() if k in DIALOGUE}
        out.append(json.dumps({"type": "response_item", "payload": p}, ensure_ascii=False))
    return "\n".join(out) + "\n"


def _claude(text: str) -> str:
    out = []
    for line in text.splitlines():
        if not line.startswith("{"): continue
        r = json.loads(line)
        if r.get("type") not in ("assistant", "user"): continue
        content = r["message"].get("content")
        if isinstance(content, list):
            r["message"]["content"] = [x for x in content if x.get("type") not in ("thinking", "redacted_thinking")]
        out.append(json.dumps({"type": r["type"], "message": {k: v for k, v in r["message"].items() if k in ("role", "content", "model", "stop_reason", "usage")}}, ensure_ascii=False))
    return "\n".join(out) + "\n"


def clean(src: Path, dst: Path) -> None:
    """Copy one episode without private data. The original is not changed."""
    kind = json.loads((src / "episode.json").read_text())["model"]["driver"]
    dst.mkdir(parents=True)
    for f in src.rglob("*"):
        rel = f.relative_to(src)
        if not f.is_file() or not allowed(str(rel), kind): continue
        if f.is_symlink() or not f.resolve().is_relative_to(src.resolve()):
            raise ValueError(f"unsafe path: {rel}")
        (dst / rel).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(f, dst / rel)
    rec = json.loads((dst / "episode.json").read_text()); kind = rec["model"]["driver"]
    for k in ("cli_session_id", "auth_write_back", "quota"): rec["model"].pop(k, None)
    (dst / "episode.json").write_text(json.dumps(rec, indent=1))
    m = dst / "model"
    if kind == "codex":
        (m / "stream.jsonl").unlink(missing_ok=True); f = m / "session.jsonl"; f.write_text(_codex(f.read_text()))
    if kind == "claude": f = m / "stream.jsonl"; f.write_text(_claude(f.read_text()))
    swap = [(str(p), name) for p, name in ((src.resolve(), "<episode>"), (REPO, "<repo>"), (HOME.resolve(), "<etb>"), (Path.home(), "<home>")) if str(p) != "/"]
    for f in dst.rglob("*"):
        if f.is_file() and f.suffix in check.TEXT:
            text = new = f.read_text(errors="replace")
            for a, b in swap: new = new.replace(a, b)
            new = re.sub(r"/tmp/[\w./-]*", "<tmp>", new)
            if new != text: f.write_text(new)


def pack(cfg: Settings, out: Path | None = None) -> Path | None:
    """All good episodes that were not packed before -> one batch folder."""
    who = cfg.contributor.get("name", "")
    if not re.fullmatch(r"[\w .-]{1,60}", who) or who == "your-name": raise SystemExit("set [contributor] name in your settings first; it is how you are credited")
    with state() as s: packed = set(s.setdefault("packed", []))
    slug = re.sub(r"[^a-z0-9]+", "-", who.lower()).strip("-") or "contributor"
    batch = out or HOME / "batches" / f"{slug}-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}"
    batch.mkdir(parents=True, exist_ok=False)
    entries, new = [], []
    for ep in check.find(cfg.runs):
        if str(ep) in packed: continue
        problems, facts = check.episode(ep)
        if problems: print(f"left out  {ep.name}: {problems[0]}"); continue
        name = f"{facts['entry']}__{facts['seed']}"; dst = batch / "episodes" / name; clean(ep, dst)
        if left := check.private(dst) + check.episode(dst)[0]: shutil.rmtree(dst); print(f"left out  {ep.name}: {left[0]}"); continue
        entries.append({"id": name, **facts}); new.append(str(ep)); print(f"packed    {name}")
    if not entries: shutil.rmtree(batch, ignore_errors=True); print("nothing new to share"); return None
    files = {str(f.relative_to(batch)): hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(batch.rglob("*")) if f.is_file()}
    (batch / "manifest.json").write_text(json.dumps({"format": "embodied-textbook-batch/1", "contributor": {k: v for k, v in cfg.contributor.items() if v and k in ("name", "github", "huggingface")}, "made": time.strftime("%Y-%m-%d"), "episodes": entries, "files": files}, indent=1))
    models = sorted({e["model"] for e in entries})
    (batch / "README.md").write_text(f"""---
tags: [robotics, embodied-textbook]
---
# Embodied Textbook batch by {who}

{len(entries)} raw episodes recorded with the [Embodied Textbook](https://github.com/Peter-cuhk/embodied-textbook) harness.
Models: {', '.join(models)}. Solved: {sum(e['success'] for e in entries)} of {len(entries)}.

`manifest.json` lists every episode and the SHA-256 of every file. The batch waits for review; it is not part of the dataset yet.
""")
    with state() as s: s.setdefault("packed", []).extend(new)
    return batch


def upload(cfg: Settings, batch: Path, public: bool) -> str:
    try: from huggingface_hub import HfApi
    except ImportError: raise SystemExit("install the upload helper first: pip install huggingface_hub")
    if any(f.is_symlink() for f in batch.rglob("*")): raise SystemExit("not uploaded: symbolic link")
    m = json.loads((batch / "manifest.json").read_text())
    if left := check.private(batch): raise SystemExit("not uploaded, private data found:\n  " + "\n  ".join(left[:10]))
    from .review import review
    expected = set(m["files"]) | {"manifest.json", "README.md"}
    if {str(f.relative_to(batch)) for f in batch.rglob("*") if f.is_file()} != expected:
        raise SystemExit("not uploaded: unexpected or missing files")
    report = review(batch, None)
    if not report["accepted"] or report["rejected"]: raise SystemExit("not uploaded: batch failed review")
    api = HfApi(); user = cfg.contributor.get("huggingface") or api.whoami()["name"]; repo = f"{user}/embodied-textbook-{batch.name}"
    api.create_repo(repo, repo_type="dataset", private=not public, exist_ok=True)
    info = api.repo_info(repo_id=repo, repo_type="dataset")
    private = not public
    if info.private is not private:
        raise SystemExit("repository visibility differs from requested visibility, check it on Hugging Face")
    api.upload_folder(allow_patterns=sorted(expected), repo_id=repo, repo_type="dataset", folder_path=str(batch), commit_message=f"{len(m['episodes'])} episodes")
    return repo


def merge_link(repo: str, batch: Path) -> str:
    m = json.loads((batch / "manifest.json").read_text())
    body = f"Batch: https://huggingface.co/datasets/{repo}\nContributor: {m['contributor']['name']}\nEpisodes: {len(m['episodes'])}\nManifest SHA-256: {hashlib.sha256((batch / 'manifest.json').read_bytes()).hexdigest()}\n\n- [ ] These runs used only accounts or API keys that are mine.\n- [ ] I checked that my provider's terms allow me to share this output."
    return ISSUES + "?" + urllib.parse.urlencode({"title": f"Batch: {m['contributor']['name']}, {len(m['episodes'])} episodes", "labels": "batch", "body": body})
