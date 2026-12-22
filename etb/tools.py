"""The agent's five tools. Every call becomes one line of turns.jsonl (the decision clock).

Standard library plus Pillow. Nothing is truncated in the log; images the agent saw are stored
once by content hash, with the camera, frame, box and purpose they were shown for.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import time
import urllib.request
from pathlib import Path
from typing import Any

VIEW = {
    "type": "object",
    "properties": {
        "image": {"type": "string", "description": "a camera name (its newest image) or an image path such as obs/s00012_move_eef_wrist.jpg"},
        "box": {"type": "array", "items": {"type": "number"}, "description": "optional zoom: [x0, y0, x1, y1] in pixels of the original image"},
    },
    "required": ["image"], "additionalProperties": False,
}
NOTE = {
    "type": "object",
    "description": "a short note for this step, one plain sentence per field",
    "properties": {
        "seen": {"type": "string", "description": "what the latest images and state show that matters now"},
        "last_result": {"type": "string", "enum": ["first_move", "as_expected", "partly", "no_effect", "went_wrong"], "description": "how the previous motion turned out"},
        "subtask": {"type": "string", "description": "id of the subtask this serves"},
        "why": {"type": "string", "description": "why this command, with these numbers"},
        "expect": {"type": "string", "description": "what should be different afterwards"},
        "aim": {"type": "object", "description": "what the command heads for, if visible", "properties": {
            "camera": {"type": "string"}, "pixel": {"type": "array", "items": {"type": "number"}, "description": "[u, v] in the original image"},
            "what": {"type": "string"}}, "required": ["camera", "pixel", "what"], "additionalProperties": False},
    },
    "required": ["seen", "last_result", "subtask", "why", "expect"], "additionalProperties": False,
}
TOOLS = [
    {"name": "plan", "description": "Write or update the subtasks and the estimated overall progress. Does not move the robot and costs no robot command.",
     "inputSchema": {"type": "object", "properties": {
         "subtasks": {"type": "array", "items": {"type": "object", "properties": {
             "id": {"type": "string"}, "goal": {"type": "string", "description": "a result that can be checked by looking"},
             "state": {"type": "string", "enum": ["todo", "doing", "done", "failed"]}}, "required": ["id", "goal", "state"], "additionalProperties": False}},
         "progress": {"type": "integer", "minimum": 0, "maximum": 100, "description": "your estimate of how much of the task is done, in percent"},
         "reason": {"type": "string", "description": "what changed since the last plan, and what shows it"}},
         "required": ["subtasks", "progress", "reason"], "additionalProperties": False}},
    {"name": "robot", "description": "Run one motion command and get the robot's report. `show` attaches new camera images to the reply.",
     "inputSchema": {"type": "object", "properties": {
         "command": {"type": "string", "description": "e.g. move_eef x=0.12 z=0.95 gripper=open"}, "note": NOTE,
         "show": {"type": "array", "items": VIEW, "description": "images to return after the motion (camera names; box optional)"}},
         "required": ["command", "note"], "additionalProperties": False}},
    {"name": "look", "description": "See up to 6 images, whole or zoomed into a box.",
     "inputSchema": {"type": "object", "properties": {
         "views": {"type": "array", "items": VIEW}, "looking_for": {"type": "string", "description": "the question these images should answer"}},
         "required": ["views", "looking_for"], "additionalProperties": False}},
    {"name": "shell", "description": "Run a bash command in your workspace (python3 with numpy, scipy, Pillow; no network; it cannot control the robot; 60 s limit).",
     "inputSchema": {"type": "object", "properties": {"command": {"type": "string"}, "purpose": {"type": "string", "description": "what this computes, in a few words"}},
         "required": ["command", "purpose"], "additionalProperties": False}},
    {"name": "finish", "description": "End the episode.",
     "inputSchema": {"type": "object", "properties": {
         "claim": {"type": "string", "enum": ["success", "failure", "unsure"]}, "evidence": {"type": "string", "description": "what shows it"}},
         "required": ["claim", "evidence"], "additionalProperties": False}},
]
NAMES = tuple(t["name"] for t in TOOLS)
MAX_VIEWS, FULL_SCALE, ZOOM_SIDE = 6, 2, 640


class Robot:
    def __init__(self, url: str, token: str):
        self.url, self.token = url, token

    def _open(self, body: dict | None = None) -> dict[str, Any]:
        r = urllib.request.Request(self.url, data=None if body is None else json.dumps(body).encode(), headers={"Authorization": f"Bearer {self.token}"})
        with urllib.request.urlopen(r, timeout=900) as f:
            return json.loads(f.read())

    def info(self) -> dict[str, Any]: return self._open()
    def command(self, text: str) -> dict[str, Any]: return self._open({"command": text})


class Toolbox:
    def __init__(self, robot: Robot, episode: Path, max_calls: int):
        self.robot, self.episode, self.max_calls = robot, Path(episode), max_calls
        self.ws = self.episode / "workspace"
        self.log = self.episode / "turns.jsonl"
        (self.episode / "images").mkdir(parents=True, exist_ok=True)
        self.frame, self.calls, self.finished = 0, 0, False
        self.plan: dict[str, str] = {}  # subtask id -> state, from the last accepted plan
        self.asked = False
        self.latest: dict[str, str] = {}
        self.made: dict[str, dict] = {}  # image path -> camera and frame
        info = robot.info()
        self.cameras = info["cameras"]
        for cam in self.cameras:
            self._made(cam, f"obs/s00000_start_{cam}.jpg", 0)

    def _made(self, camera: str, path: str, frame: int) -> None:
        self.latest[camera] = path
        self.made[path] = {"camera": camera, "frame": frame}

    # ---------------------------------------------------------------- calls

    def call(self, name: str, args: dict[str, Any]) -> tuple[list[dict], bool]:
        t0, before = time.time(), self.frame
        row: dict[str, Any] = {"turn": self.calls, "t_start": t0, "tool": name, "args": args, "frame_before": before}
        if self.finished or self.calls >= self.max_calls:
            content, error = [_text("The episode is over. Stop and write a one-line summary.")], True
        else:
            self.calls += 1
            try:
                content, error = getattr(self, "_" + name)(args, row) if name in NAMES else ([_text(f"unknown tool {name}")], True)
            except (KeyError, TypeError, ValueError) as err:
                content, error = [_text(f"bad arguments: {type(err).__name__}: {err}")], True
            if self.calls >= self.max_calls and not self.finished:
                self._send('finish reason="tool-call budget used up"', row)
                content.append(_text("The tool-call budget is used up; the episode is over."))
        row.update(t_end=time.time(), frame_after=self.frame, is_error=error, reply=[c["text"] for c in content if c["type"] == "text"], finished=self.finished)
        with self.log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        return content, error

    def _send(self, command: str, row: dict) -> dict[str, Any]:
        out = self.robot.command(command)
        meta = out["meta"]
        self.frame = meta.get("frame_after", self.frame)
        for cam, path in (meta.get("images") or {}).items():
            self._made(cam, path, self.frame)
        row["report"] = meta.get("full_reply")
        self.finished = out["finished"]
        return out["view"]

    def _plan(self, a, row):
        bad = [s for s in a["subtasks"] if not (s.get("id") and s.get("goal") and s.get("state") in ("todo", "doing", "done", "failed"))]
        if bad or not isinstance(a.get("progress"), int):
            return [_text("not saved: every subtask needs id, goal and state (todo, doing, done, failed), and progress is a whole number")], True
        self.plan = {str(s["id"]): s["state"] for s in a["subtasks"]}
        return [_text("noted")], False

    def _robot(self, a, row):
        command = str(a["command"]).strip()
        if command.split()[:1] in (["finish"], ["done"], ["give_up"]):
            return [_text("use the `finish` tool to end the episode")], True
        view = self._send(command, row)
        content = [_text(json.dumps(view))]
        now = str((a.get("note") or {}).get("subtask", ""))
        if not self.finished and self.plan.get(now) != "doing":  # some models plan once and never look back
            content.append(_text(f"Your plan does not show subtask {now!r} as doing. Call `plan` with the current states and progress." if self.plan else "You have no plan yet. Call `plan`."))
        if a.get("show") and not self.finished:
            content += self._images(a["show"], row, (a.get("note") or {}).get("expect", ""))
        return content, not view.get("ok", True)

    def _look(self, a, row):
        content = self._images(a["views"], row, a.get("looking_for", ""))
        return content, not any(c["type"] == "image" for c in content)

    def _shell(self, a, row):
        from xsteer.agents.e2e_tools import run_shell
        code, out = run_shell(self.ws, str(a["command"]))
        row["exit_code"] = code
        return [_text(f"exit code {code}\n{out}")], code != 0

    def _finish(self, a, row):
        left = [k for k, v in self.plan.items() if v in ("todo", "doing")]
        if left and not self.asked:
            self.asked = True
            return [_text(f"Before you finish, call `plan` once more: subtasks {', '.join(left)} are still open. Mark each done or failed, then call `finish` again.")], True
        self._send(f"finish reason={json.dumps(a['claim'] + ': ' + a['evidence'])}", row)
        self.finished = True
        return [_text("The episode is over. Stop and write a one-line summary.")], False

    # ---------------------------------------------------------------- images

    def _images(self, views: list, row: dict, purpose: str) -> list[dict]:
        from PIL import Image
        out, shown = [], row.setdefault("images", [])
        for v in views[:MAX_VIEWS]:
            v = {"image": v} if isinstance(v, str) else v
            path = self.latest.get(v["image"], v["image"])
            full = (self.ws / path).resolve()
            if self.ws.resolve() not in full.parents or not full.is_file() or full.suffix.lower() not in (".jpg", ".jpeg", ".png"):
                out.append(_text(f"no such image: {v['image']} (cameras: {', '.join(self.cameras)})"))
                continue
            im = Image.open(full).convert("RGB")
            box, text = v.get("box"), f"{path} ({im.width}x{im.height})"
            if box:
                x0, y0, x1, y1 = (float(b) for b in box)
                x0, x1 = sorted((max(0, min(im.width, x0)), max(0, min(im.width, x1))))
                y0, y1 = sorted((max(0, min(im.height, y0)), max(0, min(im.height, y1))))
                if x1 - x0 < 4 or y1 - y0 < 4:
                    out.append(_text(f"box {box} is empty or too small for {path}"))
                    continue
                box = [round(x0), round(y0), round(x1), round(y1)]
                im = im.crop(box)
                k = ZOOM_SIDE / max(im.size)
                text += f", zoomed to box {box}, {k:.1f}x"
            else:
                k = FULL_SCALE if max(im.size) <= 384 else 1
                text += f", shown at {k}x" if k != 1 else ""
            if k != 1:
                im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
            buf = io.BytesIO(); im.save(buf, "JPEG", quality=92); data = buf.getvalue()
            sha = hashlib.sha256(data).hexdigest()[:24]
            keep = self.episode / "images" / f"{sha}.jpg"
            if not keep.exists(): keep.write_bytes(data)
            shown.append({"file": f"images/{sha}.jpg", "source": path, "box": box, "scale": round(k, 3), "purpose": purpose, **self.made.get(path, {"camera": None, "frame": None})})
            out += [_text(text), {"type": "image", "mimeType": "image/jpeg", "data": base64.b64encode(data).decode()}]
        return out


def _text(t: str) -> dict[str, str]:
    return {"type": "text", "text": t}
