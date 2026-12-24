#!/usr/bin/env bash
# Rollouts need Plus only. Use the same revision, patch and lock files as XSteer.
set -euo pipefail
cd "$(dirname "$0")/.."
bench="$PWD/third_party/xsteer"
here="$bench/platforms/libero/env"
test -f "$here/plus-assets.lock.json" || { echo "Run bash scripts/setup_xsteer.sh first" >&2; exit 1; }
dest=${1:-"$PWD/third_party/libero"}
mkdir -p "$dest"
dest=$(realpath "$dest")
rev=4976dc30028e805ff8094b55501d532c48fec182
if [[ ! -d "$dest/plus/.git" ]]; then
    git clone --no-checkout https://github.com/sylvestf/LIBERO-plus "$dest/plus"
fi
git -C "$dest/plus" checkout --detach "$rev"
if git -C "$dest/plus" apply --check "$here/plus-numpy.patch" 2>/dev/null; then
    git -C "$dest/plus" apply "$here/plus-numpy.patch"
else
    git -C "$dest/plus" apply --reverse --check "$here/plus-numpy.patch"
fi
touch "$dest/plus/libero/__init__.py"
py="$dest/plus-env/bin/python"
[[ -x "$py" ]] || uv venv --python 3.10.16 "$dest/plus-env"
uv pip install --python "$py" --index-url https://download.pytorch.org/whl/cpu 'torch==2.5.1+cpu'
uv pip install --python "$py" -r "$here/plus-requirements.txt"
uv pip install --python "$py" --no-deps -e "$dest/plus" -e "$bench"
"$py" - "$dest" "$here/plus-assets.lock.json" <<'PY'
import hashlib, json, os, subprocess, sys, tempfile, zipfile
from pathlib import Path
import yaml

dest = Path(sys.argv[1])
lock = json.loads(Path(sys.argv[2]).read_text())
base = dest / "plus/libero/libero"
assets = base / "assets"
if os.getenv("ETB_LIBERO_ASSETS"):
    cached = Path(os.environ["ETB_LIBERO_ASSETS"]).resolve(strict=True)
    if not assets.exists(): assets.symlink_to(cached, target_is_directory=True)
    if assets.resolve() != cached: sys.exit("A different assets folder is already installed")
elif not assets.exists():
    archive = dest / "assets.zip"
    if not archive.exists() or archive.stat().st_size < lock["bytes"]:
        subprocess.run(["curl", "-fL", "--retry", "3", "-C", "-", "-o", str(archive), lock["url"]], check=True)
    h = hashlib.sha256()
    with archive.open("rb") as src:
        for block in iter(lambda: src.read(2**20), b""): h.update(block)
    if h.hexdigest() != lock["sha256"]: sys.exit(f"Checksum mismatch. Check {archive} before retrying.")
    with tempfile.TemporaryDirectory(dir=base) as tmp, zipfile.ZipFile(archive) as z:
        z.extractall(tmp)
        roots = [p.parent for p in Path(tmp).rglob("serving_region.xml") if p.parent.name == "assets"]
        if len(roots) != 1: sys.exit("Unexpected LIBERO asset layout")
        roots[0].rename(assets)
if not (assets / "serving_region.xml").is_file(): sys.exit(f"Missing assets in {assets}")
config = dest / "plus-config"
config.mkdir(exist_ok=True)
(config/"config.yaml").write_text(yaml.safe_dump(dict(
    benchmark_root=str(base), assets=str(assets), bddl_files=str(base/"bddl_files"),
    init_states=str(base/"init_files"), datasets=str(dest/"plus/datasets"))))
PY
printf 'Set [simulators] libero = "%s"\n' "$py"
