# Embodied Textbook

Embodied Textbook records what a robot agent saw, planned and expected alongside what happened in the simulator. Each episode includes tool calls, observations, actions, physical outcomes and replay checks.

**Harness v0.6.0** is the first source release. This is the collector and review toolkit. The combined dataset and central merge are still in preparation.

## Run a complete local check

Start with Linux x86-64, Git, curl and [uv](https://docs.astral.sh/uv/). For the CPU path on Ubuntu, install `libosmesa6` and `libgl1`. Allow room for the 6.4 GB LIBERO-Plus archive, extracted assets and Python environments. No GPU or model credentials are required for this check.

```bash
git clone --branch v0.6.0 https://github.com/Peter-cuhk/embodied-textbook.git
cd embodied-textbook
uv venv --python 3.12 .venv
source .venv/bin/activate
uv pip install -e ".[upload,dev]"
bash scripts/setup_xsteer.sh
bash scripts/setup_libero.sh
export MUJOCO_GL=osmesa PYOPENGL_PLATFORM=osmesa
python scripts/smoke_libero.py
```

If you downloaded the release ZIP, extract it, open the source directory and start at `uv venv`. Keep the checkout and editable install together. The CLI uses Python 3.11+ and runs the simulator in a separate Python 3.10 environment.

The check uses two local scripted agents with real LIBERO physics. Both deliberately end with a failed task. Look for **PASS** after two recordings, packing, an independent replay of each episode and a final checksum check. It uses a temporary directory, makes no model requests outside localhost and never uploads.

The installer uses the pinned XSteer and LIBERO-Plus revisions, NumPy patch and dependency files. It verifies the downloaded asset archive against XSteer's SHA-256 lock before extraction. If you already have the matching extracted assets, set `ETB_LIBERO_ASSETS` to the absolute path of the trusted `assets/` directory before setup. For headless CPU sessions, set both graphics variables above in each new shell.

## Collect with your own models

Run `etb init`, then edit `~/.etb/config.toml`. The default setup fills in the LIBERO interpreter automatically. Set your contributor name and replace the example account blocks with accounts you own and are allowed to use. The public queue covers LIBERO-Plus and RoboCasa365. For the latter, follow `third_party/xsteer/platforms/robocasa365/README.md`, install Pillow and SciPy there and configure its interpreter separately. This release's end-to-end check covers LIBERO-Plus.

Example for two independent OpenAI-compatible **Chat Completions** endpoints. Replace both addresses and model IDs. Models must support images and function calls. Omit `key_env` for an unauthenticated local endpoint.

```toml
[[account]]
name = "worker-a"
kind = "chat"
base_url = "http://127.0.0.1:8000/v1"
model = "your-model-a"
key_env = "MODEL_A_KEY"

[[account]]
name = "worker-b"
kind = "chat"
base_url = "http://127.0.0.1:8001/v1"
model = "your-model-b"
key_env = "MODEL_B_KEY"
```

For Codex or Claude Code, install the official client on your PATH. Use one block per account with its own name and home directory. For API access add `auth = "apikey"` and `key_env = "YOUR_KEY_VARIABLE"`. Supply the key through the environment. For a provider-authorized subscription, use the client's sign-in through `etb login codex-1` or `etb login claude-1`. Only keep accounts you intend to run.

```toml
[[account]]
name = "codex-1"
kind = "codex"            # or "claude"
model = "your-model-id"
reset = "sun 09:00"       # local time, fallback until a weekly report arrives
start_before = "24h"
keep = 10                 # stop starting episodes at 90% reported weekly use
```

```bash
etb status
etb run --platform libero --now --episodes 2
etb check
etb status
```

Each configured account gets its own worker. Use `--account NAME` to select one, or repeat it to select several. The episode count applies across all workers. Claims are locked per `ETB_HOME` (default `~/.etb`). A failed robot task can be useful training data. Interrupted runs and failed validation go to `runs/<platform>/unfinished/`. An unmet episode count in immediate mode, a worker crash or an empty check returns a nonzero exit status.

## Quota monitoring

`etb status` shows the last reported weekly and five-hour windows, reset times and account pauses. The client reports are snapshots from collection. Missing or expired measurements show as `unknown`. Chat endpoints generally provide no subscription windows. Check your provider's dashboard before the first run and use finite episode counts for metered APIs.

- `etb run` waits for the configured window. `--now` skips the calendar wait. Both respect known blocks, weekly reserves and the 95% five-hour threshold.
- The scheduler checks **between episodes**. The first episode can start without a report, and a running episode can cross a threshold. A subscription worker stops if it finishes without a valid weekly report. External use of the account may change the balance.
- Rate limits and authentication failures pause the affected account. A chat endpoint's numeric HTTP 429 Retry-After is honored. Sign in again after a login failure. Never use multiple accounts to circumvent a provider's limits.

## Pack, inspect and upload

```bash
etb pack
# Set BATCH to the exact directory printed by etb pack.
etb review "$BATCH" --replay
hf auth login
etb upload "$BATCH"
```

Install the upload extra above and use a Hugging Face identity with dataset write access. Older Hub clients use `huggingface-cli login`. Inspect the files **before** uploading. Packing selects the expected episode files, excludes checkpoints, logs and scratch files, filters client records and scans text for common secrets. Automated scans can miss sensitive material in images or free text.

By default the upload creates a **private** dataset in your namespace. It verifies the manifest and refuses a repository with a different visibility. A retry uses the same folder. To make a new upload public, explicitly choose `--public` on the first upload. For an existing private batch, manage access on Hugging Face. Grant reviewers access before opening the printed GitHub issue link. Uploading never merges a batch into the dataset or files an issue automatically.

Maintainers can run `etb review USER/REPO --replay --ledger ledger.jsonl` and add `--merge` only after approval. Use an isolated environment to replay submissions. Review checks file hashes, metadata, duplicates and episode consistency. Rejected batches leave the ledger unchanged.

The ten people with the most merged episodes will be offered authorship on the paper. The closing date and final counting rule are not set yet.

## Before you share

Use only accounts you own and outputs you have permission to contribute. Check the [OpenAI terms](https://openai.com/policies/terms-of-use/) or [Claude Code terms](https://code.claude.com/docs/en/legal-and-compliance) as applicable. Confirm that your provider permits automated collection, training and redistribution. An API key or open model may suit your project better.

## For researchers

- [docs/format.md](docs/format.md): what an episode contains.
- `scripts/replay.py`: run an episode's actions again and compare every simulator state.
- `scripts/branch.py`: return to one turn and try a different action.
- `scripts/render.py` and `scripts/export.py`: build a LeRobot v3 dataset with the `textbook/` layer.
- `etb review` and `etb rank`: check batches, keep the ledger, rank contributors.

## Tests

```bash
pytest -q      # no simulator, no model, no network
```

## License

Code: Apache-2.0. XSteer, the simulators and their assets have their own licenses. The dataset's license is not decided yet.
