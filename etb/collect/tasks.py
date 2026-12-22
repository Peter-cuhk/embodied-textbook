"""Which episode comes next. Two contributors get different seeds, and nobody gets a benchmark's test scenes."""
from __future__ import annotations

import hashlib
import json
import time

from .settings import REPO, Settings, state

# Seeds that no published protocol evaluates. LIBERO seeds pick one of 50 official start states; XSteer evaluates 0-24.
RULES = {"libero": lambda n: n - n % 50 + 25 + n % 25, "robocasa365": lambda n: n}
STALE = 6 * 3600


def seed_for(platform: str, entry: str, who: str, k: int) -> int:
    h = int(hashlib.sha256(f"{who}|{platform}|{entry}|{k}".encode()).hexdigest()[:12], 16)
    return RULES[platform](1000 + h % 98000)


def open_tasks() -> dict[str, list[str]]:
    return json.loads((REPO / "etb/collect/open_tasks.json").read_text())


def claim(cfg: Settings, platform: str | None = None) -> dict | None:
    """The open task you have recorded least often, on a simulator you installed."""
    who = cfg.contributor.get("name", "anonymous"); now = time.time()
    with state() as s:
        s["claimed"] = {k: t for k, t in s["claimed"].items() if now - t < STALE}
        best = None
        for plat, entries in open_tasks().items():
            if plat not in cfg.simulators or (platform and plat != platform): continue
            for e in entries:
                k = sum(key.startswith(f"{plat}|{e}|") for key in (*s["done"], *s["claimed"]))
                if best is None or k < best[0]: best = (k, plat, e)
        if best is None: return None
        k, plat, e = best
        while f"{plat}|{e}|{seed_for(plat, e, who, k)}" in s["done"] | s["claimed"]: k += 1
        task = {"platform": plat, "entry": e, "seed": seed_for(plat, e, who, k)}; key = f"{plat}|{e}|{task['seed']}"
        s["claimed"][key] = now
        return task | {"key": key}


def close(key: str, result: str | None) -> None:
    """result: where the episode is, or None to put the task back."""
    with state() as s:
        s["claimed"].pop(key, None)
        if result: s["done"][key] = result
