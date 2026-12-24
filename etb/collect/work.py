"""Run every account side by side, each inside its own window."""
from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
from datetime import datetime

from . import tasks
from .schedule import decide
from .settings import REPO, Account, Settings, state

STRIP = ("HF_TOKEN", "HUGGING_FACE_HUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN", "XSTEER_CLAUDE_OAUTH_TOKEN", "XSTEER_CODEX_AUTH_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "ETB_CHAT_KEY", "ETB_AUTH")
clock = lambda t: datetime.fromtimestamp(t).strftime("%a %d %b %H:%M")


def say(who: str, text: str) -> None: print(f"{datetime.now():%H:%M:%S}  {who:14s} {text}", flush=True)


def child_env(cfg, a):
    skip = set(STRIP) | {other.key_env for other in cfg.accounts}
    if a.auth == "plan":
        skip.update(("XSTEER_OPENAI_BASE_URL", "XSTEER_ANTHROPIC_BASE_URL", "OPENAI_BASE_URL", "ANTHROPIC_BASE_URL"))
    return {k: v for k, v in os.environ.items() if k not in skip} | a.env()


def one(cfg: Settings, a: Account, task: dict) -> dict:
    """Record one episode. -> the runner's last JSON line"""
    out = cfg.runs / task["platform"]; out.mkdir(parents=True, exist_ok=True)
    argv = [str(cfg.simulators[task["platform"]]), str(REPO / "scripts/run_episode.py"), "--platform", task["platform"], "--entry", task["entry"], "--seed", str(task["seed"]),
            "--driver", a.kind, "--model", a.model, "--effort", a.effort, "--out", str(out), *(["--base-url", a.base_url] if a.base_url else [])]
    env = child_env(cfg, a)  # no account inherits another one's sign-in
    r = subprocess.run(argv, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    last = next((json.loads(x) for x in reversed(r.stdout.splitlines()) if x.startswith("{")), {})
    if r.returncode not in (0, 3) or not last:
        log = cfg.runs / "errors.log"
        with log.open("a") as f: f.write(f"\n== {task['key']} {a.name}\n{r.stderr[-4000:]}\n")
        return {"stopped": "error", "reason": f"the run failed, see {log}"}
    return last


def note(a: Account, quota: dict | None = None, **more) -> None:
    with state() as s:
        me = s["accounts"].setdefault(a.name, {}); me.update(quota or {}); me.update(more)


def loop(cfg: Settings, a: Account, stop: threading.Event, now_mode: bool, budget: "Budget", platform: str | None) -> None:
    fails, said = 0, ""
    while not stop.is_set() and not budget.finished():
        with state() as s: known = dict(s["accounts"].get(a.name, {}))
        d = decide(a, known, time.time(), ignore_window=now_mode)
        if not d.go:
            text = f"{d.why}; next look {clock(d.again_at)}"
            if text != said: say(a.name, text); said = text
            if now_mode: return
            budget.done.wait(min(max(d.again_at - time.time(), 5), 900)); continue
        if not budget.take(): return
        task = tasks.claim(cfg, platform)
        if not task: budget.give_back(); raise ValueError("no open task for the requested simulator")
        say(a.name, f"recording {task['entry']} (seed {task['seed']})"); said = ""
        try: r = one(cfg, a, task)
        except BaseException: tasks.close(task["key"], None); budget.give_back(); raise
        quota = r.get("quota") or {}
        plan = a.kind != "chat" and a.auth == "plan"
        weekly = quota.get("weekly") or {}
        if quota: note(a, quota, reported_at=time.time())
        if r.get("stopped"):
            tasks.close(task["key"], None); budget.give_back(); fails += 1
            say(a.name, f"stopped: {r['reason']}")
            if r["stopped"] in ("quota", "login"): note(a, blocked_until=r["until"], why=r["reason"])
            elif plan and weekly.get("resets_at", 0) <= time.time():
                raise RuntimeError("attempt failed without a weekly quota report, stopping")
            elif fails >= 3: raise RuntimeError("three failed attempts")
            continue
        fails = 0; tasks.close(task["key"], r["episode"]); budget.complete()
        week = (r.get("quota") or {}).get("weekly"); say(a.name, f"done: {'success' if r['success'] else 'not solved'}, {r['turns']} turns" + (f", week {week['used']:.0%} used" if week else ""))

        if plan and weekly.get("resets_at", 0) <= time.time():
            say(a.name, "no weekly report from client, stopping this account")
            return


class Budget:
    """At most n episodes in total (None: no limit)."""

    def __init__(self, n: int | None):
        self.limit, self.active, self.count = n, 0, 0
        self.cv, self.done = threading.Condition(), threading.Event()

    def finished(self):
        return self.done.is_set()

    def take(self):
        with self.cv:
            while self.limit and self.active + self.count >= self.limit and not self.finished():
                self.cv.wait()
            if self.finished(): return False
            self.active += 1
            return True

    def give_back(self):
        with self.cv:
            self.active -= 1
            self.cv.notify_all()

    def complete(self):
        with self.cv:
            self.count += 1
            if self.count == self.limit: self.done.set()
            self.give_back()

    def cancel(self):
        with self.cv:
            self.done.set()
            self.cv.notify_all()


def run(cfg: Settings, names: list[str], now_mode: bool, limit: int | None, platform: str | None) -> None:
    chosen = [cfg.account(n) for n in names] if names else cfg.accounts
    if not chosen: raise SystemExit("no accounts in your settings")
    if not cfg.simulators: raise SystemExit("no simulator in your settings; see [simulators] in config.toml")
    stop, budget = threading.Event(), Budget(limit)
    if limit is not None and limit <= 0: raise ValueError("--episodes must be positive")
    if len(names) != len(set(names)): raise ValueError("duplicate --account")
    errors = queue.SimpleQueue()

    def worker(a):
        try:
            loop(cfg, a, stop, now_mode, budget, platform)
        except BaseException as exc:
            errors.put(f"{a.name}: {exc}")
            budget.cancel()

    threads = [threading.Thread(target=worker, args=(a,), name=a.name) for a in chosen for _ in range(a.jobs)]
    for t in threads: t.start()
    try:
        for t in threads: t.join()
    except KeyboardInterrupt:
        stop.set()
        budget.cancel()
        for t in threads: t.join()
        raise SystemExit(130)
    if not errors.empty(): raise SystemExit(errors.get())
    if not budget.count or (limit and budget.count < limit):
        raise SystemExit(f"Only {budget.count} of {limit or 'requested'} episodes recorded. Run etb status.")
