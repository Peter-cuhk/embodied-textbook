"""An OpenAI-compatible server that plays a fixed script: checks the whole recorder without a model."""
import json, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
N = lambda **k: {"seen": "s", "last_result": "first_move", "subtask": "1", "why": "w", "expect": "e", **k}
S = [("plan", {"subtasks": [{"id": "1", "goal": "bowl held", "state": "doing"}], "progress": 0, "reason": "start"}),
     ("look", {"views": [{"image": "agentview"}, {"image": "wrist", "box": [60, 60, 200, 200]}, {"image": "nope"}], "looking_for": "the bowl"}),
     ("robot", {"command": "move_eef z=1.10 gripper=open", "note": N(), "show": [{"image": "wrist"}]}),
     ("robot", {"command": "move_eef x=5", "note": N()}),
     ("robot", {"command": "move_eef gripper=close", "note": N(last_result="no_effect")}),
     ("shell", {"command": "python3 -c \"from PIL import Image; print(Image.open('obs/s00000_start_wrist.jpg').size)\"; ls /mnt | head -3", "purpose": "image size"}),
     ("finish", {"claim": "failure", "evidence": "too early, subtask 1 is open"}),
     ("plan", {"subtasks": [{"id": "1", "goal": "bowl held", "state": "failed"}], "progress": 0, "reason": "end"}),
     ("robot", {"command": "move_eef gripper=open", "note": N(last_result="as_expected")}),
     ("finish", {"claim": "failure", "evidence": "script ended"})]
class H(BaseHTTPRequestHandler):
    def log_message(self, *_): pass
    def do_POST(self):
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        k = sum(m["role"] == "assistant" for m in asked["messages"])  # stateless, so several episodes can run at once
        m = {"role": "assistant", "content": "done"}
        if k < len(S):
            n, a = S[k]; m = {"role": "assistant", "content": None, "reasoning_content": f"thinking {k}", "tool_calls": [{"id": f"c{k}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}]}
        d = json.dumps({"choices": [{"message": m, "finish_reason": "stop"}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)
if __name__ == "__main__": ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
