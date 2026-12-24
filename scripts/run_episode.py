"""Record one episode: simulator server -> agent -> replay check -> labels.

    python scripts/run_episode.py --platform libero --entry <id> --seed 1030 \\
        --driver codex --model <name> --effort medium --out runs/try1
CODEX_HOME / CLAUDE_CONFIG_DIR choose the account. Exit code 3: the account ended the run, not the agent;
the attempt is moved to <out>/unfinished and the last line of output says why.
"""
import argparse, json, os, secrets, subprocess, sys, threading, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(ROOT), str(ROOT / "third_party/xsteer")]
from etb import drivers, label, models  # noqa: E402
from etb.collect import check
from etb.tools import Robot  # noqa: E402
VERSION = "embodied-textbook 0.6"


def record(a, m: dict, ep: Path) -> dict:
    """One episode with one model. Raises models.Unavailable when the account, not the agent, ended it."""
    (ep / "model").mkdir(parents=True); (ep / "workspace").mkdir()
    token = secrets.token_hex(16); tf = ep / ".token"; tf.touch(0o600); tf.write_text(token)
    log = (ep / "server.log").open("w")
    srv = subprocess.Popen([sys.executable, str(ROOT / "scripts/robot_server.py"), "--platform", a.platform, "--suite", a.suite, "--entry", a.entry, "--seed", str(a.seed), "--episode", str(ep), "--motion-scale", str(a.motion_scale)],
                           env=dict({k: v for k, v in os.environ.items() if k not in ("ETB_CHAT_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "CODEX_HOME", "CLAUDE_CONFIG_DIR")}, ETB_ROBOT_TOKEN=token), stdout=subprocess.PIPE, stderr=log, text=True)
    rec = {"entry": a.entry, "seed": a.seed, "platform": a.platform, "started": time.time(), "harness": VERSION, "suite": a.suite}
    try:
        ready = None
        for line in srv.stdout:
            if line.startswith('{"ready"'): ready = json.loads(line); break
            log.write(line)
        if not ready: raise RuntimeError(f"the simulator did not start; see {ep / 'server.log'}")
        threading.Thread(target=lambda: [log.write(x) for x in srv.stdout], daemon=True).start()
        robot = Robot(ready["ready"], token); calls = 4 * ready["max_commands"]; guide = robot.info()["guide"]
        if m["driver"] == "chat":
            keys = drivers.chat_keys()
            rec["model"] = drivers.chat(m["model"], m["base_url"], guide, robot, ep, calls, a.timeout, keys)
        else:
            mcp = [sys.executable, str(ROOT / "scripts/mcp_server.py"), "--url", ready["ready"], "--token-file", str(tf), "--episode", str(ep), "--max-calls", str(calls)]
            rec["model"] = drivers.run_cli(m["driver"], m["model"], m["effort"], guide, mcp, ep / "model", a.timeout)
        if not robot.info()["finished"]: robot.command('finish reason="the agent stopped without finishing"')
    finally:
        srv.send_signal(2)
        try: srv.wait(60)
        except subprocess.TimeoutExpired: srv.kill()
        tf.unlink(missing_ok=True); log.close()
    return rec


def need_space(folder: Path, mb: int = 200) -> None:
    """Really write to the disk: a full quota does not show in the free-space number, and it empties files."""
    folder.mkdir(parents=True, exist_ok=True); probe = folder / f".space.{os.getpid()}"
    try:
        with probe.open("wb") as f:
            for _ in range(mb): f.write(b"\1" * 2**20)
            f.flush(); os.fsync(f.fileno())
        if probe.stat().st_size != mb * 2**20: raise OSError("short write")
    except OSError as err: sys.exit(f"{folder} cannot take {mb} MB more ({err}); nothing was recorded")
    finally: probe.unlink(missing_ok=True)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for k in ("platform", "entry"): p.add_argument("--" + k, required=True)
    p.add_argument("--suite", default="standard"); p.add_argument("--seed", type=int, default=0); p.add_argument("--motion-scale", type=float, default=2.0)
    p.add_argument("--driver", choices=("codex", "claude", "chat"), required=True); p.add_argument("--model", required=True); p.add_argument("--effort", default="medium")
    p.add_argument("--base-url", help="chat: an OpenAI-compatible endpoint")
    p.add_argument("--timeout", type=float, default=2400); p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(); ep = (a.out / f"{a.entry}__{a.seed}").resolve()
    if ep.exists(): sys.exit(f"{ep} exists; choose another --out")
    need_space(a.out)
    m = {"model": a.model, "driver": a.driver, "effort": a.effort, "base_url": a.base_url}
    def quarantine():
        if ep.exists():
            aside = a.out / "unfinished" / f"{ep.name}.{time.time_ns()}"
            aside.parent.mkdir(parents=True, exist_ok=True)
            ep.rename(aside)
            print(f"Attempt moved to {aside}", file=sys.stderr)

    try:
        finish_episode(a, m, ep)
    except models.Unavailable as err:
        quarantine()
        print(json.dumps({"stopped": err.kind, "reason": err.reason, "until": err.until, "quota": err.quota}), flush=True)
        sys.exit(3)
    except BaseException:
        quarantine()
        raise


def finish_episode(a, m, ep):
    rec = record(a, m, ep)
    rec["outcome"] = json.loads((ep / "outcome.json").read_text())
    done = subprocess.run([sys.executable, str(ROOT / "scripts/replay.py"), str(ep)], capture_output=True, text=True, timeout=900)  # in a fresh process
    if not (ep / "replay_check.json").exists(): (ep / "replay_check.json").write_text(json.dumps({"exact": False, "error": done.stderr[-600:]}))
    try:
        summary = label.label_episode(ep)
    except Exception as exc:
        err = models.Unavailable(m["model"], "error", f"labelling failed ({type(exc).__name__})", 0)
        err.quota = rec["model"].get("quota") or {}
        raise err from exc
    (ep / "episode.json").write_text(json.dumps(rec, indent=1, default=str))
    problems, _ = check.episode(ep)
    if done.returncode or problems:
        print("Episode failed validation: " + str(problems[:3]), file=sys.stderr)
        err = models.Unavailable(m["model"], "error", "episode failed validation: " + str(problems[:2]), 0)
        err.quota = rec["model"].get("quota") or {}
        raise err

    print(json.dumps({"episode": str(ep), "model": m["model"], "success": rec["outcome"]["success"], "wall_s": rec["model"].get("wall_s"), "usage": rec["model"].get("usage"), "quota": rec["model"].get("quota"), "errors": rec["model"].get("errors"), **summary}, default=str))


if __name__ == "__main__": main()
