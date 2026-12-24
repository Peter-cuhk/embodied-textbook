"""Run a model against the toolbox.

codex, claude: GPT and Claude inside their makers' own command line clients, with only our tools. The
       client's session record is kept: messages, whatever reasoning the provider shows, token counts.
chat:  any OpenAI-compatible endpoint. Every request and response is kept word for word, including
       reasoning_content, so a training sample is exactly what was sent.
"""
from __future__ import annotations

import json, os, shutil, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path

from . import models
from .tools import NAMES, TOOLS, Robot, Toolbox

PREAMBLE = "Complete the robot task below with the tools you have. When the episode is over, stop calling tools and reply with one line.\n\n"


def run_cli(kind: str, model: str, effort: str, guide: str, mcp: list[str], out: Path, timeout: float) -> dict:
    """Run Codex or Claude Code with only our tools.

    CODEX_HOME / CLAUDE_CONFIG_DIR select the account. The client is the unmodified official one, signed in by its
    owner; we never read a password. ETB_AUTH=apikey uses OPENAI_API_KEY / ANTHROPIC_API_KEY instead.
    """
    apikey = os.environ.get("ETB_AUTH") == "apikey"
    home = Path(os.environ.get({"codex": "CODEX_HOME", "claude": "CLAUDE_CONFIG_DIR"}[kind]) or Path.home() / {"codex": ".codex", "claude": ".claude"}[kind])
    if kind == "codex" and not apikey and not (home / "auth.json").exists(): raise models.Unavailable(model, "login", "not signed in", time.time() + 6 * 3600)
    if kind == "codex": os.environ["XSTEER_CODEX_AUTH_HOME"] = str(home)  # read when the module is imported
    from xsteer.agents import cli_harness as ch
    ch.TOOL_NAMES, ch.MCP_NAME = NAMES, "textbook"
    ch.CLAUDE_TOOLS = [f"mcp__textbook__{n}" for n in NAMES]
    dirs = ch._state_dirs()
    if kind == "claude" and not apikey: os.environ["XSTEER_CLAUDE_OAUTH_TOKEN"] = "unused"  # replaced by the owner's own sign-in below
    auth = "apikey" if apikey else {"codex": "chatgpt", "claude": "oauth"}[kind]
    run = ch.CLIRun({"codex": "codex", "claude": "claude_code"}[kind], model, effort, auth, mcp, PREAMBLE + guide, out, timeout)
    argv, env = (ch.codex_command if kind == "codex" else ch.claude_command)(run, dirs)
    if kind == "codex": argv[-1:-1] = ["-c", 'model_reasoning_summary="detailed"']
    if kind == "claude" and not apikey:
        for k in ("CLAUDE_CODE_OAUTH_TOKEN", "XSTEER_CLAUDE_OAUTH_TOKEN"): env.pop(k, None)
        env["CLAUDE_CONFIG_DIR"] = str(home)
    (out / "prompt.txt").write_text(run.first_message)
    rec: dict = {"driver": kind, "version": ch.cli_version(argv[0]), "model": model, "effort": effort}
    t0, stream = time.time(), out / "stream.jsonl"
    try:
        with stream.open("w") as so, (out / "stderr.txt").open("w") as se:
            try: rec["exit_code"] = subprocess.run(argv, env=env, cwd=dirs["work"], stdin=subprocess.DEVNULL, stdout=so, stderr=se, timeout=timeout).returncode
            except subprocess.TimeoutExpired: rec["timed_out"] = True
        rec["wall_s"] = round(time.time() - t0, 1)
        windows = {}
        if kind == "codex":
            rec.update(ch.parse_codex_stream(stream))
            for f in (dirs["config"] / "sessions").rglob("*.jsonl"): shutil.copy2(f, out / "session.jsonl")
            if not apikey: ch.codex_write_back(dirs)
            for r in _lines(out / "session.jsonl"): windows |= models.codex_windows(r)
            trouble = json.dumps(rec.get("errors") or "") + ("" if rec.get("tool_calls") else (out / "stderr.txt").read_text(errors="replace")[-2000:])
        else:
            rec.update(ch.parse_claude_stream(stream))
            for r in _lines(stream): windows |= models.claude_windows(r)
            trouble = str(rec.get("final_text")) if rec.get("is_error") else ""
            if rec.get("exit_code") != 0:
                trouble += (out / "stderr.txt").read_text(errors="replace")[-2000:]
        rec["quota"] = windows
        if trouble and (bad := models.account_trouble(model, trouble, windows)):
            bad.quota = windows
            raise bad
        if rec.get("exit_code") != 0 or rec.get("is_error"):
            raise RuntimeError(f"{kind} failed or timed out, see model logs")
    finally:
        shutil.rmtree(dirs["root"], ignore_errors=True)  # Codex: holds a copy of the sign-in
    return rec


def _lines(path: Path):
    for x in path.read_text(errors="replace").splitlines() if path.exists() else []:
        if x.startswith("{"):
            try: yield json.loads(x)
            except ValueError: pass


def chat_keys() -> list[str]:
    key = os.environ.get("ETB_CHAT_KEY")
    return [key] if key else []


def chat(model: str, base_url: str, guide: str, robot: Robot, episode: Path, max_calls: int, timeout: float, keys: list[str] | None = None, extra: dict | None = None) -> dict:
    out = episode / "model"
    box = Toolbox(robot, episode, max_calls)
    tools = [{"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["inputSchema"]}} for t in TOOLS]
    messages: list[dict] = [{"role": "system", "content": PREAMBLE.strip()}, {"role": "user", "content": guide}]
    rec: dict = {"driver": "chat", "model": model, "usage": {"input_tokens": 0, "output_tokens": 0}, "requests": 0}
    (out / "prompt.txt").write_text(PREAMBLE + guide); (out / "tools.json").write_text(json.dumps(tools))
    t0 = time.time(); log = (out / "requests.jsonl").open("w"); session = f"etb-{os.getpid()}-{int(t0)}"; keys = list(keys or [])
    while time.time() - t0 < timeout:
        body = {"model": model, "messages": messages, "tools": tools, **(extra or {})}
        t = time.time(); answer = _post(base_url.rstrip("/") + "/chat/completions", body, keys, model, session)
        choice, u = answer["choices"][0], answer.get("usage") or {}
        m = choice["message"]
        # The request is messages[:n]; storing n instead of the messages keeps the log small and exact.
        log.write(json.dumps({"request": rec["requests"], "messages_before": len(messages), "t": t, "latency_s": round(time.time() - t, 2), "finish_reason": choice.get("finish_reason"), "usage": u, "first_turn": box.calls}) + "\n"); log.flush()
        rec["requests"] += 1; rec["usage"]["input_tokens"] += u.get("prompt_tokens", 0); rec["usage"]["output_tokens"] += u.get("completion_tokens", 0)
        messages.append({k: v for k, v in m.items() if v is not None})
        if not m.get("tool_calls"): rec["final_text"] = m.get("content"); break
        for c in m["tool_calls"]:
            try: args = json.loads(c["function"]["arguments"] or "{}")
            except ValueError: args = {}
            content, _ = box.call(c["function"]["name"], args)
            messages.append({"role": "tool", "tool_call_id": c["id"], "content": [{"type": "text", "text": x["text"]} if x["type"] == "text" else {"type": "image_url", "image_url": {"url": f"data:{x['mimeType']};base64,{x['data']}"}} for x in content]})
        if box.finished: break
    else:
        raise TimeoutError("chat model timed out")
    log.close()
    (out / "messages.jsonl").write_text("".join(json.dumps(m, ensure_ascii=False) + "\n" for m in messages))
    rec["wall_s"] = round(time.time() - t0, 1)
    return rec


def _post(url: str, body: dict, keys: list[str], model: str, session: str) -> dict:
    """One request, retried on server and network errors."""
    data, wait = json.dumps(body).encode(), 0
    while True:
        head = {"Content-Type": "application/json", "User-Agent": "embodied-textbook/0.6"}
        if keys: head["Authorization"] = f"Bearer {keys[0]}"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=head), timeout=600) as r: return json.loads(r.read())
        except urllib.error.HTTPError as err:
            text = f"{err.code} {err.read()[:600].decode(errors='replace')}"
            if err.code == 429:
                retry = err.headers.get("Retry-After", "")
                delay = max(1, int(retry)) if retry.isdigit() else 3600
                raise models.Unavailable(model, "quota", "rate limited", time.time() + delay)
            if err.code in (401, 403):
                raise models.Unavailable(model, "login", "access denied", time.time() + 3600)
            if err.code < 500 or wait > 60: raise RuntimeError(text)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as err:
            if wait > 60: raise RuntimeError(f"network: {err}")
        wait = 2 * wait + 5; time.sleep(wait)
