"""Your settings (config.toml) and the small state file next to it."""
from __future__ import annotations

import fcntl
import json
import os
import re
import tomllib
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

HOME = Path(os.environ.get("ETB_HOME", Path.home() / ".etb")).expanduser().resolve()
REPO = Path(__file__).resolve().parents[2]
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

TEMPLATE = '''\
# Embodied Textbook: your settings. Nothing here is uploaded except [contributor].

[contributor]
name = "your-name"            # shown on the contributor list
github = ""                   # optional
huggingface = ""              # your Hugging Face user name, used by `etb upload`

[simulators]                  # the Python of each simulator you installed (see README)
# libero = "/path/to/libero/plus-env/bin/python"
# robocasa365 = "/path/to/robocasa365/bin/python"

# One [[account]] block per account you own. They run side by side.
[[account]]
name = "claude-1"
kind = "claude"               # claude (Claude Code), codex, or chat (any OpenAI-compatible API)
model = "claude-opus-5-6"
effort = "medium"
reset = "sun 09:00"           # when your weekly allowance resets, in local time; corrected by itself once known
start_before = "24h"          # start this long before the reset
keep = 10                     # leave this many percent of the week for yourself

[[account]]
name = "codex-1"
kind = "codex"
model = "gpt-6.3-astra"
effort = "medium"
reset = "sun 09:00"
start_before = "24h"
keep = 10

# [[account]]
# name = "my-api"
# kind = "chat"
# model = "model-name"
# base_url = "https://.../v1"
# key_env = "MY_API_KEY"      # the environment variable that holds the key, never the key itself
'''


@dataclass
class Account:
    name: str
    kind: str
    model: str
    effort: str = "medium"
    reset: str = "sun 09:00"
    start_before: str = "24h"
    keep: int = 10
    jobs: int = 1
    auth: str = "plan"  # plan: the client's own sign-in; apikey: OPENAI_API_KEY / ANTHROPIC_API_KEY from key_env
    base_url: str = ""
    key_env: str = ""
    home: str = ""

    def __post_init__(self):
        if self.kind not in ("claude", "codex", "chat"): raise ValueError(f"{self.name}: kind must be claude, codex or chat")
        if self.name in (".","..") or not re.fullmatch(r"[\w.-]+", self.name): raise ValueError(f"account name {self.name!r}: use letters, digits, - and _")
        if not 0 <= self.keep < 100: raise ValueError(f"{self.name}: keep is a percentage from 0 to 99")
        if type(self.jobs) is not int or self.jobs < 1: raise ValueError(f"{self.name}: jobs must be a positive integer")
        if self.auth not in ("plan", "apikey"): raise ValueError(f"{self.name}: unknown auth method")
        if self.kind != "chat" and self.auth == "plan" and self.jobs != 1: raise ValueError("use one job per subscription account")
        if not self.model.strip(): raise ValueError(f"{self.name}: missing model")
        parse_reset(self.reset); hours(self.start_before)
        self.home = str(Path(self.home).expanduser() if self.home else HOME / "accounts" / self.name)

    def env(self) -> dict[str, str]:
        """What selects this account for a child process."""
        out = {"claude": {"CLAUDE_CONFIG_DIR": self.home}, "codex": {"CODEX_HOME": self.home}, "chat": {}}[self.kind]
        key = os.environ.get(self.key_env, "") if self.key_env else ""
        if self.kind == "chat": return out | ({"ETB_CHAT_KEY": key} if key else {})
        if self.auth == "apikey": return out | {"ETB_AUTH": "apikey", {"claude": "ANTHROPIC_API_KEY", "codex": "OPENAI_API_KEY"}[self.kind]: key}
        return out


@dataclass
class Settings:
    contributor: dict
    simulators: dict
    accounts: list[Account] = field(default_factory=list)
    runs: Path = HOME / "runs"

    def account(self, name: str) -> Account:
        found = next((a for a in self.accounts if a.name == name), None)
        if not found: raise SystemExit(f"no account called {name}; you have: {', '.join(a.name for a in self.accounts)}")
        return found


def load(path: Path | None = None) -> Settings:
    path = path or HOME / "config.toml"
    if not path.exists(): raise SystemExit("no settings yet: run `etb init` first")
    raw = tomllib.loads(path.read_text())
    accounts = [Account(**a) for a in raw.get("account", [])]
    if len({a.name for a in accounts}) != len(accounts): raise ValueError("two accounts have the same name")
    homes = [Path(a.home).resolve() for a in accounts if a.kind != "chat"]
    if len(set(homes)) != len(homes): raise ValueError("each CLI account needs a separate home")
    for a in accounts: a.home = str(Path(a.home).resolve())
    sims = {k: os.path.expanduser(v) for k, v in raw.get("simulators", {}).items()}
    if py := sims.get("libero"):
        config = Path(py).absolute().parent.parent.parent / "plus-config"
        if (config / "config.yaml").is_file():
            os.environ.setdefault("LIBERO_CONFIG_PATH", str(config))
    return Settings(raw.get("contributor", {}), sims, accounts, Path(raw.get("runs", HOME / "runs")).expanduser().resolve())


def parse_reset(text: str) -> tuple[int, int, int]:
    m = re.fullmatch(r"\s*([A-Za-z]{3})[a-z]*\s+(\d{1,2}):(\d{2})\s*", text)
    if not m or m[1].lower() not in DAYS or int(m[2]) > 23 or int(m[3]) > 59: raise ValueError(f"reset {text!r}: write it like 'sun 09:00'")
    return DAYS.index(m[1].lower()), int(m[2]), int(m[3])


def hours(text: str) -> float:
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([hd])\s*", str(text))
    if not m: raise ValueError(f"start_before {text!r}: write it like '24h' or '2d'")
    n = float(m[1]) * (24 if m[2] == "d" else 1)
    if not 0 < n <= 168: raise ValueError("start_before must be between 0 and 7 days")
    return n


@contextmanager
def state():
    """The shared state file, locked while it is open: quotas, claimed tasks, finished tasks."""
    HOME.mkdir(parents=True, exist_ok=True); path = HOME / "state.json"
    with (HOME / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        s = json.loads(path.read_text()) if path.exists() else {}
        for k in ("accounts", "done", "claimed"): s.setdefault(k, {})
        yield s
        tmp = path.with_suffix(".tmp"); tmp.write_text(json.dumps(s, indent=1)); tmp.replace(path)
