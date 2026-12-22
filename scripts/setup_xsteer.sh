#!/usr/bin/env bash
# Get the simulator platforms: the public XSteer benchmark (Apache-2.0) at the commit this harness was tested with.
set -euo pipefail
cd "$(dirname "$0")/.."
COMMIT=0726ea81d2d51fb87bc7b4f08854c9500d62a0ae
mkdir -p third_party
[ -d third_party/xsteer/.git ] || git clone --filter=blob:none --no-checkout https://github.com/CoCoMatrix/XSteer.git third_party/xsteer
git -C third_party/xsteer checkout --quiet --detach "$COMMIT"
echo "XSteer is ready in third_party/xsteer. Next: install a simulator, see README."
