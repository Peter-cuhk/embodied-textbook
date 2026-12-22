"""Serve one episode over local HTTP, in the simulator's own Python environment."""
from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "third_party/xsteer")]

from etb.session import TextbookSession  # noqa: E402
from xsteer.agents.e2e_harness import E2EConfig  # noqa: E402
from xsteer.check_task import _load_adapter  # noqa: E402
from xsteer.evaluate import load_suite  # noqa: E402
from xsteer.interface.policy_eval import _json_safe  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--platform", required=True); p.add_argument("--suite", default="standard")
    p.add_argument("--entry", required=True); p.add_argument("--seed", type=int, required=True)
    p.add_argument("--episode", type=Path, required=True); p.add_argument("--motion-scale", type=float, default=2.0)
    a = p.parse_args()
    token = os.environ["ETB_ROBOT_TOKEN"]
    entry = next(e for e in load_suite(a.platform, a.suite).entries if e.entry_id == a.entry)
    s = TextbookSession(
        _load_adapter(a.platform), entry, a.seed, a.episode / "workspace",
        E2EConfig(max_steps=None, max_commands=None, motion_scale=a.motion_scale),
        log_path=a.episode / "hidden/commands.jsonl", replay_dir=a.episode / "hidden/replay", truth_dir=a.episode / "hidden/truth",
    )
    s.start()

    def close() -> None:
        if s.truth.closed:
            return
        s.close_replay(); s.truth.close(s)
        s.tape.save(a.episode / "hidden/tape", {"platform": a.platform, "suite": a.suite, "entry": a.entry, "seed": a.seed, "instruction": s.instruction,
                                                "success_at_end": bool(s.outcome.rubric.get("success_at_finish")), "first_success_frame": s.first_success_step})
        (a.episode / "outcome.json").write_text(json.dumps(_json_safe({
            "success": s.outcome.success, "success_at_finish": s.outcome.rubric.get("success_at_finish"),
            "first_success_frame": s.first_success_step, "ended_by": s.record.finish_reason, "frames": s.step,
            "max_frames": s.config.max_steps, "robot_commands": s.commands_used, "max_commands": s.config.max_commands,
            "instruction": s.instruction, "settle_steps": s.settle_steps, "platform": a.platform, "entry": a.entry, "seed": a.seed,
        }), indent=1))

    class H(BaseHTTPRequestHandler):
        def log_message(self, *_): pass
        def reply(self, code, body):
            data = json.dumps(_json_safe(body)).encode()
            self.send_response(code); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
        def allowed(self):
            ok = self.headers.get("Authorization") == f"Bearer {token}"
            if not ok: self.reply(401, {"error": "unauthorized"})
            return ok
        def do_GET(self):
            if self.allowed():
                self.reply(200, {"guide": s.guide(), "finished": s.finished, "max_commands": s.config.max_commands, "cameras": list(s.io.embodiment.cameras)})
        def do_POST(self):
            if not self.allowed(): return
            command = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))["command"]
            try:
                view, meta = s.run(command)
            except Exception as err:  # the simulator failed, not the agent
                traceback.print_exc()
                if not s.finished: s._finish(f"infrastructure: {type(err).__name__}: {err}")
                view, meta = {"ok": False, "error": "the simulator failed; the episode is over", "episode_over": True}, {"infrastructure": str(err)}
            if s.finished: close()
            self.reply(200, {"view": view, "meta": meta, "finished": s.finished})

    server = HTTPServer(("127.0.0.1", 0), H)
    print(json.dumps({"ready": f"http://127.0.0.1:{server.server_port}", "max_commands": s.config.max_commands, "max_steps": s.config.max_steps, "instruction": s.instruction}), flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass


if __name__ == "__main__": main()
