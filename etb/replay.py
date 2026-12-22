"""Exact replay: reset -> settling steps -> the recorded actions, in full precision.

Restoring a mid-episode physics state is not enough: the arm controller keeps its own memory, and
two of nine episodes ended differently that way. Starting from the reset and sending exactly the
same float64 actions gives the same physics bit for bit.
"""
from __future__ import annotations

import hashlib
import json
import platform as py
from pathlib import Path
from typing import Any

import numpy as np


def raw_env(adapter) -> Any | None:
    """The robosuite environment behind a MuJoCo platform adapter, else None."""
    env = getattr(adapter, "env", None)
    env = getattr(env, "env", None) or env
    return env if hasattr(getattr(env, "sim", None), "get_state") else None


def physics(adapter) -> np.ndarray | None:
    env = raw_env(adapter)
    return None if env is None else np.asarray(env.sim.get_state().flatten(), np.float64).copy()


def fingerprint(adapter) -> dict[str, str]:
    """What must match for a bit-exact replay. A different scene hash means different assets or code."""
    out = {"python": py.python_version(), "machine": py.machine()}
    for name in ("mujoco", "robosuite", "numpy", "sapien", "isaacsim"):
        try: out[name] = __import__(name).__version__
        except Exception: pass
    env = raw_env(adapter)
    if env is not None:
        m = env.sim.model._model
        h = hashlib.sha256()
        for field in ("body_mass", "body_inertia", "geom_size", "geom_friction", "geom_type", "jnt_type", "dof_damping", "actuator_gainprm", "mesh_vert", "opt"):
            v = getattr(m, field)
            h.update(np.asarray([v.timestep, *v.gravity, v.iterations, v.tolerance, v.integrator, v.cone, v.solver]).tobytes() if field == "opt" else np.ascontiguousarray(v).tobytes())
        out["scene_sha256"] = h.hexdigest()[:32]
    return out


class Tape:
    """Everything that was sent to the simulator, as it was sent."""

    def __init__(self, session):
        self.session, self.actions, self.states, self.settle = session, [], [], 0
        step = session.adapter.step

        def recorded(action):
            self.actions.append(np.array(action, np.float64))
            return step(action)

        session.adapter.step = recorded

    def started(self) -> None:
        self.settle = len(self.actions)
        self.states = [physics(self.session.adapter)]
        self.env = fingerprint(self.session.adapter)

    def stepped(self) -> None:
        self.states.append(physics(self.session.adapter))

    def save(self, folder: Path, about: dict) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        a = np.stack(self.actions)
        arrays = {"settle": a[:self.settle], "action": a[self.settle:]}
        if self.states[0] is not None: arrays["state"] = np.stack(self.states)
        np.savez_compressed(folder / "tape.npz", **arrays)
        (folder / "tape.json").write_text(json.dumps({**about, "environment": self.env, "frames": len(self.actions) - self.settle}, indent=1))


class Player:
    """Replays a tape. After `play(to=f)` the simulator is exactly at frame f, ready to continue."""

    def __init__(self, npz: Path, about: dict):
        from xsteer.check_task import _load_adapter
        from xsteer.evaluate import load_suite

        with np.load(npz) as z: self.data = {k: z[k] for k in z.files}
        self.about = about
        self.entry = next(e for e in load_suite(about["platform"], about["suite"]).entries if e.entry_id == about["entry"])
        self.adapter = _load_adapter(about["platform"])
        self.adapter.reset(self.entry, about["seed"])
        env = raw_env(self.adapter)
        if env is not None: env.horizon = 10**7
        now = fingerprint(self.adapter)
        self.differs = {k: (v, now.get(k)) for k, v in about["environment"].items() if now.get(k) != v}
        self._cameras(False)
        for a in self.data["settle"]: self._step(a)
        self.frame = 0

    def _cameras(self, on: bool) -> None:
        env = raw_env(self.adapter)
        for name, o in (getattr(env, "_observables", None) or {}).items():
            if name.endswith(("_image", "_depth")): o.set_enabled(on)

    def _step(self, action) -> None:
        env = raw_env(self.adapter)
        if env is None:
            self.adapter.step(action)
            return
        _, reward, *_ = env.step(action)  # skips the adapter's image handling, not its physics
        if hasattr(self.adapter, "_step_success"): self.adapter._step_success = bool(reward)

    def step(self, action) -> None:
        self._step(action)
        self.frame += 1

    def success(self) -> bool:
        return bool(self.adapter.check_success(self.entry)["success"])

    def error(self) -> float | None:
        """Largest difference to the recorded physics at the current frame."""
        return float(np.abs(physics(self.adapter) - self.data["state"][self.frame]).max()) if "state" in self.data else None

    def play(self, to: int | None = None, each=None) -> dict:
        end = len(self.data["action"]) if to is None else to
        errors, verdict = [self.error()], [self.success()]
        while self.frame < end:
            self.step(self.data["action"][self.frame])
            errors.append(self.error()); verdict.append(self.success())
            if each: each(self)
        known = [e for e in errors if e is not None]
        first = next((i for i, v in enumerate(verdict) if v), None)
        return {"frames": self.frame, "largest_error": max(known) if known else None, "identical_frames": sum(e == 0 for e in known), "of": len(known),
                "success_at_end": verdict[-1], "first_success_frame": first, "environment_differs": self.differs}
