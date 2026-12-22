"""What the simulator knows and the agent does not: object poses, contacts, goals, boxes.

One row per control step (the physics clock). Nothing here is ever shown to the agent.
Files written by `Truth.close()`:
    frames.npz      object_pose (T+1, N, 7: xyz + wxyz), goal (T+1, G), per-step arrays
    contacts.jsonl  {"frame", "event": "begin" | "end", "a", "b"}
    views.jsonl     per decision and camera: K, T_world_cam, visible box of every object
    truth.json      object names, goal names, frame rate
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np


class Truth:
    def __init__(self, directory: Path):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.names: list[str] = []
        self.poses: list[np.ndarray] = []
        self.goals: list[list[bool]] = []
        self.robot: list[np.ndarray] = []
        self.robot_fields: list[str] = []
        self.tcp: list[np.ndarray] = []  # grasp point of every arm in the world frame, like object_pose
        self.goal_names: list[str] = []
        self.contacts: set[tuple[str, str]] = set()
        self.events: list[dict] = []
        self.views: list[dict] = []
        self.closed = False

    # ---------------------------------------------------------------- platform access

    def _raw(self, session) -> tuple[Any, Any, Any] | None:
        """(robosuite env, MjModel, MjData) on MuJoCo platforms, else None."""
        env = getattr(getattr(session.adapter, "env", None), "env", None) or getattr(session.adapter, "env", None)
        sim = getattr(env, "sim", None)
        if sim is None or not hasattr(sim.model, "_model"):
            return None
        return env, sim.model._model, sim.data._data

    def _owners(self, session) -> None:
        """Name the owner of every geom: a task object, a finger, the robot, or the scene."""
        import mujoco

        env, model, _ = self._raw(session)
        ids = {int(v): k for k, v in getattr(env, "obj_body_id", {}).items()}
        self.owner = []
        for g in range(model.ngeom):
            body, name = int(model.geom_bodyid[g]), None
            chain = []
            while body > 0:
                chain.append(mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, body) or "")
                if body in ids:
                    name = ids[body]
                    break
                body = int(model.body_parentid[body])
            text = " ".join(chain)
            if name is None:
                if "finger" in text:
                    name = "finger_left" if ("left" in chain[0] or "joint1" in chain[0]) else "finger_right"
                elif "robot0" in text or "gripper0" in text:
                    name = "robot"
                else:
                    name = "scene:" + (chain[-1] if chain else "floor")
            self.owner.append(name)

    def _goal(self, session) -> list[bool]:
        """Every goal condition on its own, where the platform can report them (LIBERO)."""
        raw = self._raw(session)
        env = raw[0] if raw else None
        goal = (getattr(env, "parsed_problem", None) or {}).get("goal_state")
        if goal and hasattr(env, "_eval_predicate"):
            if not self.goal_names:
                self.goal_names = [" ".join(map(str, g)) for g in goal]
            return [bool(env._eval_predicate(g)) for g in goal]
        self.goal_names = self.goal_names or ["task"]
        return [bool(session.adapter.check_success(session.entry)["success"])]

    # ---------------------------------------------------------------- recording

    def start(self, session) -> None:
        self.names = sorted(session.adapter.privileged_state().object_pose)
        if self._raw(session):
            self._owners(session)
        self.step(session)
        self.look(session)

    def step(self, session) -> None:
        world = session.adapter.privileged_state()
        poses = world.object_pose
        self.tcp.append(np.stack([np.asarray(v, np.float64) for v in world.ee_pose.values()]))
        self.poses.append(np.stack([np.asarray(poses[n], np.float64) for n in self.names]) if self.names else np.zeros((0, 7)))
        self.goals.append(self._goal(session))
        parts, fields = [], []
        state = session._observation()["state"]
        for arm in session.arms:
            tag = f"{arm}." if len(session.arms) > 1 else ""
            tcp = session._to_tcp(state[session._key(arm, "ee_pose")])
            joints = state.get(session._key(arm, "joint_pos"))
            for name, v in (("grasp_point", tcp), ("joint", joints if joints is not None else []), ("gripper", [session._gripper_measured(arm, state)])):
                parts.append(np.asarray(v, np.float64)); fields += [f"{tag}{name}.{i}" for i in range(len(v))]
        self.robot.append(np.concatenate(parts)); self.robot_fields = fields
        raw = self._raw(session)
        if raw is None:
            return
        _, _, data = raw
        now = set()
        for i in range(data.ncon):
            c = data.contact[i]
            if c.dist > 0:
                continue
            a, b = sorted((self.owner[int(c.geom1)], self.owner[int(c.geom2)]))
            if a != b and not (a.startswith("scene:") and b.startswith("scene:")):
                now.add((a, b))
        for kind, pairs in (("begin", now - self.contacts), ("end", self.contacts - now)):
            self.events += [{"frame": session.step, "event": kind, "a": a, "b": b} for a, b in sorted(pairs)]
        self.contacts = now

    def look(self, session) -> None:
        """Camera geometry and the visible box of every object, at a frame the agent can see."""
        state = session.adapter.privileged_state()
        raw = self._raw(session)
        for name, cam in state.cameras.items():
            row = {"frame": session.step, "camera": name, "size": [cam.width, cam.height], "K": cam.K, "T_world_cam": cam.T_world_cam}
            if raw is not None:
                sim = raw[0].sim
                geoms = _geom_image(sim, name, cam.width, cam.height)
                boxes = {}
                owner = np.array(self.owner)
                for g in np.unique(geoms):
                    if g < 0:
                        continue
                    who = str(owner[g])
                    if who.startswith("scene:"):
                        continue
                    ys, xs = np.nonzero(geoms == g)
                    b = boxes.setdefault(who, [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()), 0])
                    b[:] = [min(b[0], int(xs.min())), min(b[1], int(ys.min())), max(b[2], int(xs.max())), max(b[3], int(ys.max())), b[4] + len(xs)]
                row["boxes_xyxy_px"] = boxes  # x0, y0, x1, y1, visible pixels
            self.views.append(row)

    def close(self, session, replay_steps: Path | None = None) -> None:
        if self.closed:
            return
        self.closed = True
        arrays = {"object_pose": np.stack(self.poses).astype(np.float32), "goal": np.array(self.goals, bool), "robot": np.stack(self.robot).astype(np.float32), "tcp_world": np.stack(self.tcp).astype(np.float32)}
        np.savez_compressed(self.dir / "frames.npz", **arrays)
        for name, rows in (("contacts", self.events), ("views", self.views)):
            (self.dir / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        info = {"objects": self.names, "goals": self.goal_names, "robot_fields": self.robot_fields, "control_hz": session.io.embodiment.control_hz, "frames": len(self.poses), "contacts_recorded": self._raw(session) is not None}
        (self.dir / "truth.json").write_text(json.dumps(info, indent=1))


def _geom_image(sim, camera: str, width: int, height: int) -> np.ndarray:
    """Which geom each pixel shows (-1: none). robosuite 1.4's own version overflows on numpy 2."""
    import mujoco

    ctx = sim._render_context_offscreen
    ctx.render(width=width, height=height, camera_id=sim.model.camera_name2id(camera), segmentation=True)
    rgb = np.asarray(ctx.read_pixels(width, height), np.int64)
    index = rgb[..., 0] + (rgb[..., 1] << 8) + (rgb[..., 2] << 16)
    table = np.full(ctx.scn.ngeom + 2, -1)
    for i in range(ctx.scn.ngeom):
        g = ctx.scn.geoms[i]
        if g.segid != -1 and g.objtype == mujoco.mjtObj.mjOBJ_GEOM:
            table[g.segid + 1] = g.objid
    return table[np.where(index > ctx.scn.ngeom, 0, index)][::-1]
