"""One robot episode: the platform's session plus the hidden record, and the text the agent reads."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from xsteer.agents import e2e_harness as base

from .replay import Tape
from .truth import Truth

GUIDE = """\
# Task
{instruction}

You control a robot in a physics simulation. {arms}
Work like a careful operator: look, decide on one small step, act, and compare what happened
with what you expected. The scene stands still while you think.

# Tools
- `plan`: write down the subtasks and your estimate of overall progress. Call it once before the
  first motion, and again whenever a subtask is finished, fails, or the plan changes.
- `robot`: run one motion command. Fill in `note` in a few plain words each: what you saw, how the
  last command went, which subtask this serves, why this command, and what should change. Write so
  that a reader who sees only this step understands it. When the command heads for something you
  can see, give `aim`: the camera, the pixel in the original image and what is there.
  `show` returns the new camera images with the reply, so no extra call is needed.
- `look`: see the current or an earlier image, whole or zoomed into a box. Say what you look for.
- `shell`: python3 with numpy, scipy and Pillow for your own calculations; images are in obs/.
- `finish`: end the episode, saying whether the task is done and how you know.

# Motion commands (the `command` of `robot`)
  move_eef {arm_arg}[x=..] [y=..] [z=..] {orientation_args} {move_args}
        move the grasp point to an absolute target in metres;
        {orientation_rule}
        omitted values keep their current value; gripper = open, close or an opening in [0, 1],
        applied after the motion; a target more than {max_move} m away is rejected and the arm
        does not move; {move_rule}
{mobility}Example: move_eef x=0.12 z=0.95 gripper=open

# Observations
Cameras: {cameras}. Positions are in {frame}.
- ee_position_m = [x, y, z] of the grasp point;
{orientation_obs}
- gripper_opening = measured opening, 0 closed to 1 open; fingers closed on an object stop above 0;
- arrived / stopped_from_target = whether the last move reached its target, and by how much it missed;
- stopped_early = the arm was pushed off course and the move was cut short.

# Budget
{budget}
Every reply starts with what is left. The episode ends when a budget is used up.
You get one attempt. The environment judges the result after the end and does not tell you.
"""


class TextbookSession(base.RobotSession):
    def __init__(self, *args: Any, truth_dir: Path, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self.truth = Truth(truth_dir)
        self.tape = Tape(self)
        self._halt, self._halted, self._best, self._worse = False, False, None, 0

    def start(self) -> dict[str, Any]:
        reset = self.adapter.reset
        self.adapter.reset = lambda entry, seed: self._settle(reset(entry, seed))
        try:
            reply = super().start()
        finally:
            self.adapter.reset = reset
        (self.workspace / "README.md").write_text(self.guide(), encoding="utf-8")
        self.truth.start(self)
        self.tape.started()
        return reply

    def _settle(self, native: dict[str, Any], limit: int = 40, still: int = 3) -> dict[str, Any]:
        """Hold still until the objects rest. LIBERO spawns them up to 7 cm above the table, so the
        first image would otherwise show places the objects are about to leave. Costs no budget."""
        self.settle_steps = 0
        if self.reach_steps:
            return native
        read = lambda: np.array([p[:3] for p in self.adapter.privileged_state().object_pose.values()])
        last, quiet = read(), 0
        while quiet < still and self.settle_steps < limit:
            native = self.adapter.step(self.adapter.noop_action())
            self.settle_steps += 1
            now = read()
            quiet = quiet + 1 if not len(now) or np.abs(now - last).max() < 5e-4 else 0
            last = now
        return native

    def _act(self, poses: dict[str, Any], *args: Any, **kwargs: Any) -> None:
        super()._act(poses, *args, **kwargs)
        self.truth.step(self)
        self.tape.stepped()
        self._watch(poses)

    def _watch(self, poses: dict[str, Any]) -> None:
        """Stop a move that is being pushed away from its target.

        A controller that keeps pushing after a collision can twist the wrist by 70 degrees in a
        second (round 1). Uses only the arm's own pose, so it tells the agent nothing hidden.
        """
        if self.reach_steps:
            return
        state = self._observation()["state"]
        err = [base._pose_error(np.asarray(poses[a]), np.asarray(state[self._key(a, "ee_pose")])) for a in self.arms]
        now = np.array([max(e[0] for e in err) / 0.02, max(e[1] for e in err) / 12.0])  # 2 cm or 12 degrees
        self._best = now if self._best is None else np.minimum(self._best, now)
        self._worse = self._worse + 1 if (now > self._best + 1).any() else 0
        if self._worse >= 3:
            self._halt = self._halted = True

    def _out_of_steps(self) -> bool:
        return self._halt or super()._out_of_steps()

    def _report(self, tag: str) -> dict[str, Any]:
        self._halt, self._best, self._worse = False, None, 0  # a new command starts afresh
        return super()._report(tag)

    def run(self, command: str) -> tuple[dict[str, Any], dict[str, Any]]:
        """-> (what the agent reads, what only the recorder keeps)"""
        before, self._halted = self.step, False
        full = super().handle(command)
        if self._halted:
            full["stopped_early"] = "the arm was being pushed away from its target, so the move was stopped; it probably touched something"
        if self.step != before:
            self.truth.look(self)
        images = full.get("images") if isinstance(full.get("images"), dict) else {}
        meta = {"frame_before": before, "frame_after": self.step, "images": images, "full_reply": full}
        return agent_view(full), meta

    def guide(self) -> str:
        c, mode = self.config, self.config.orientation
        hz = self.io.embodiment.control_hz
        budget = f"- at most {c.max_commands} robot commands;"
        if self.reach_steps:
            budget += f"\n- at most {c.max_steps} motion steps (a move takes 1 to {c.reach_attempts})."
        elif c.max_steps is not None:
            budget += (f"\n- at most {c.max_steps} control steps of motion ({hz:g} per second, {c.max_steps / hz:.0f} s). "
                       f"A move uses steps until it arrives or its duration ends (up to {c.move_timeout_s * hz:.0f}).")
        rule = (base.REACH_MOVE_RULE.format(attempts=c.reach_attempts) if self.reach_steps
                else base.TIMED_MOVE_RULE.format(timeout=f"{c.move_timeout_s:g}"))
        mobility = ""
        if self.mobile:
            low, high = self.io.mobility_limits()["torso_range_m"]
            mobility = base.MOBILITY_README.format(low=f"{low:g}", high=f"{high:g}", max_move=f"{c.max_base_move_m:g}",
                                                   max_turn=f"{c.max_base_turn_deg:g}", timeout=f"{c.base_timeout_s:g}")
        multi = len(self.arms) > 1
        return GUIDE.format(
            instruction=self.instruction, budget=budget, move_rule=rule, mobility=mobility,
            arms=f"Its arms are {', '.join(self.arms)}; name the arm in every move (arm=...)." if multi else "It has one arm with a parallel gripper.",
            arm_arg="arm=.. " if multi else "", max_move=f"{c.max_step_displacement:.2f}",
            orientation_args=" ".join(f"[{k}=..]" for k in base.ORIENTATION_ARGS[mode]),
            orientation_rule=base.ORIENTATION_RULE[mode], orientation_obs=base.ORIENTATION_OBS[mode],
            move_args="[gripper=..]" if self.reach_steps else "[gripper=..] [duration=..]",
            cameras=", ".join(self.io.embodiment.cameras), frame=getattr(self.io, "e2e_frame", None) or "the robot-base frame")


def agent_view(full: dict[str, Any]) -> dict[str, Any]:
    """The reply without what agents never used in earlier rollouts (joint angles, file paths).

    joint_pos_rad was read by none of the agents' scripts; it stays in the hidden record.
    """
    drop = {"joint_pos_rad"}
    out = {}
    for key, value in full.items():
        if key in ("images", "budget_left"):
            continue
        if key == "state" and isinstance(value, dict):
            value = {k: ({a: b for a, b in v.items() if a not in drop} if isinstance(v, dict) else v) for k, v in value.items() if k not in drop}
        out[key] = value
    return out
