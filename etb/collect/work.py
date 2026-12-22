"""Run every account side by side, each inside its own window."""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from datetime import datetime

from . import tasks
from .schedule import decide
from .settings import REPO, Account, Settings, state

STRIP = ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "ETB_CHAT_KEY", "ETB_AUTH")
clock = lambda t: datetime.fromtimestamp(t).strftime("%a %d %b %H:%M")


def say(who: str, text: str) -> None: print(f"{datetime.now():%H:%M:%S}  {who:14s} {text}", flush=True)


def one(cfg: Settings, a: Account, task: dict) -> dict:
    """Record one episode. -> the runner's last JSON line"""
    out = cfg.runs / task["platform"]; out.mkdir(parents=True, exist_ok=True)
    argv = [str(cfg.simulators[task["platform"]]), str(REPO / "scripts/run_episode.py"), "--platform", task["platform"], "--entry", task["entry"], "--seed", str(task["seed"]),
            "--driver", a.kind, "--model", a.model, "--effort", a.effort, "--out", str(out), *(["--base-url", a.base_url] if a.base_url else [])]
    env = {k: v for k, v in os.environ.items() if k not in STRIP} | a.env()  # no account inherits another one's sign-in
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
    while not stop.is_set():
        with state() as s: known = dict(s["accounts"].get(a.name, {}))
        d = decide(a, known, time.time(), ignore_window=now_mode)
        if not d.go:
            text = f"{d.why}; next look {clock(d.again_at)}"
            if text != said: say(a.name, text); said = text
            if now_mode: return
            stop.wait(min(max(d.again_at - time.time(), 5), 900)); continue
        if not budget.take(): return
        task = tasks.claim(cfg, platform)
        if not task: say(a.name, "no open task for the simulators in your settings"); return
        say(a.name, f"recording {task['entry']} (seed {task['seed']})"); said = ""
        try: r = one(cfg, a, task)
        except BaseException: tasks.close(task["key"], None); raise
        if r.get("quota"): note(a, r["quota"])
        if r.get("stopped"):
            tasks.close(task["key"], None); budget.give_back(); fails += 1
            say(a.name, f"stopped: {r['reason']}")
            if r["stopped"] in ("quota", "login"): note(a, blocked_until=r["until"], why=r["reason"])
            elif fails >= 3: say(a.name, "three failures in a row, giving up"); return
            continue
        fails = 0; tasks.close(task["key"], r["episode"])
        week = (r.get("quota") or {}).get("weekly"); say(a.name, f"done: {'success' if r['success'] else 'not solved'}, {r['turns']} turns" + (f", week {week['used']:.0%} used" if week else ""))


class Budget:
    """At most n episodes in total (None: no limit)."""

    def __init__(self, n: int | None): self.n, self.lock = n, threading.Lock()

    def take(self) -> bool:
        with self.lock:
            if self.n is None: return True
            self.n -= 1; return self.n >= 0

    def give_back(self) -> None:
        with self.lock:
            if self.n is not None: self.n = max(self.n, 0) + 1


def run(cfg: Settings, names: list[str], now_mode: bool, limit: int | None, platform: str | None) -> None:
    chosen = [cfg.account(n) for n in names] if names else cfg.accounts
    if not chosen: raise SystemExit("no accounts in your settings")
    if not cfg.simulators: raise SystemExit("no simulator in your settings; see [simulators] in config.toml")
    stop, budget = threading.Event(), Budget(limit)
    threads = [threading.Thread(target=loop, args=(cfg, a, stop, now_mode, budget, platform), name=a.name) for a in chosen for _ in range(a.jobs)]
    for t in threads: t.start()
    try:
        while any(t.is_alive() for t in threads): time.sleep(0.3)
    except KeyboardInterrupt:
        stop.set(); print("\nFinishing the episodes in progress. Press Ctrl+C again to drop them.", flush=True)
        for t in threads: t.join()
