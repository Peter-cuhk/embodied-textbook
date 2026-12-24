"""Offline model fixture with real LIBERO physics. No credentials or upload."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from fake_model import H, ThreadingHTTPServer  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("python", type=Path, nargs="?", default=ROOT / "third_party/libero/plus-env/bin/python")
    py = parser.parse_args().python.absolute()
    with TemporaryDirectory(prefix="etb-smoke-") as tmp, ThreadingHTTPServer(("127.0.0.1", 0), H) as server:
        home = Path(tmp)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        env = dict(os.environ, ETB_HOME=tmp, NO_PROXY="localhost,127.0.0.1", no_proxy="localhost,127.0.0.1")

        def etb(*args):
            subprocess.run([sys.executable, "-m", "etb.collect", *args], env=env, check=True, cwd=ROOT)

        config = f'[contributor]\nname = "etb-smoke"\n[simulators]\nlibero = {json.dumps(str(py))}\n'
        for name in ("a", "b"):
            config += f'''[[account]]
name = "script-{name}"
model = "fixture-{name}"
kind = "chat"
base_url = "http://127.0.0.1:{server.server_port}/v1"
'''
        (home / "config.toml").write_text(config)
        try:
            etb("run", "--now", "--episodes", "2")
            etb("check")
            etb("pack")
            batch, = (home / "batches").iterdir()
            manifest = json.loads((batch / "manifest.json").read_text())
            eps = manifest["episodes"]
            if len(eps) != 2 or {e["model"] for e in eps} != {"fixture-a", "fixture-b"}:
                raise RuntimeError("Expected an episode from each worker")
            etb("review", str(batch), "--replay", "--ledger", str(home / "ledger"))
            for key, digest in manifest["files"].items():
                if hashlib.sha256((batch / key).read_bytes()).hexdigest() != digest:
                    raise RuntimeError(f"Review changed {key}")
        except Exception:
            for log in sorted((home / "runs").rglob("*.log"))[:4]:
                print(log.read_text(errors="replace")[-1400:], file=sys.stderr)
            raise
        finally:
            server.shutdown()
        print("PASS: two workers, two recordings, two independent replays. No upload.")


if __name__ == "__main__":
    main()
