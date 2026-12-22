"""MCP (stdio) front of the toolbox, for CLI agents such as Codex."""
import argparse, json, sys, traceback
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(ROOT), str(ROOT / "third_party/xsteer")]
from etb.tools import TOOLS, Robot, Toolbox  # noqa: E402

p = argparse.ArgumentParser(); p.add_argument("--url"); p.add_argument("--token-file", type=Path); p.add_argument("--episode", type=Path); p.add_argument("--max-calls", type=int)
a = p.parse_args(); box = Toolbox(Robot(a.url, a.token_file.read_text().strip()), a.episode, a.max_calls)
def send(o): sys.stdout.write(json.dumps(o) + "\n"); sys.stdout.flush()
for line in sys.stdin:
    if not line.strip(): continue
    m = json.loads(line); i, method, q = m.get("id"), m.get("method"), m.get("params") or {}
    if i is None: continue
    try:
        if method == "initialize": r = {"protocolVersion": q.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {"listChanged": False}}, "serverInfo": {"name": "textbook", "version": "0.1"}}
        elif method == "ping": r = {}
        elif method == "tools/list": r = {"tools": TOOLS}
        elif method == "tools/call": c, e = box.call(q.get("name"), q.get("arguments") or {}); r = {"content": c, "isError": e}
        else: send({"jsonrpc": "2.0", "id": i, "error": {"code": -32601, "message": f"no method {method}"}}); continue
        send({"jsonrpc": "2.0", "id": i, "result": r})
    except Exception as err:
        print(traceback.format_exc(), file=sys.stderr); send({"jsonrpc": "2.0", "id": i, "error": {"code": -32603, "message": str(err)}})
