# Embodied Textbook

An open dataset of AI agents operating robots. Each episode keeps two records side by side: what the agent saw, planned and expected, and what physically happened.

This repository holds the recording harness and `etb`, a tool that lets anyone record episodes with the Claude Code or Codex plan they already have, and share them.

**Status, December 2026.** The harness and `etb` work. The dataset itself is not released yet, and the central merge has not started. Expect changes.

## How contributing works

1. **Sign in** with the official Claude Code or Codex client, on your own machine. You can add several accounts of your own.
2. **Pick a window.** `etb` starts shortly before your weekly allowance resets and leaves the share you want to keep.
3. **Let it run.** Accounts work side by side. Every episode is labelled and replayed automatically.
4. **Upload.** `etb upload` removes private data, sends the batch to your Hugging Face account and gives you a link to ask for a merge.
5. **Review.** We check every batch again before it is merged.

The ten people with the most merged episodes will be offered authorship on the paper. The closing date and final counting rule are not set yet.

## Install

You need Linux, Python 3.11 or newer, [uv](https://docs.astral.sh/uv/), and Claude Code or Codex.

```bash
git clone https://github.com/Peter-cuhk/embodied-textbook.git
cd embodied-textbook
bash scripts/setup_xsteer.sh
pip install -e ".[upload]"
```

Then install at least one simulator. They come from [XSteer](https://github.com/CoCoMatrix/XSteer), which has its own guides and download sizes:

| Simulator | Guide | Tested with this harness |
|---|---|---|
| LIBERO-Plus | `third_party/xsteer/platforms/libero/README.md` | yes |
| RoboCasa365 | `third_party/xsteer/platforms/robocasa365/README.md` | yes, with a scripted agent |

The harness also needs Pillow and SciPy in the simulator's Python. Without a GPU, set `MUJOCO_GL=osmesa` and `PYOPENGL_PLATFORM=osmesa`.

## Use

```bash
etb init                    # writes ~/.etb/config.toml; edit it
etb login claude-1          # opens the official sign-in; repeat for each account
etb login codex-1
etb run --now --episodes 1  # try one episode right away
etb check
etb run                     # leave it running; each account waits for its window
etb upload --public         # share, then open the printed link to ask for a merge
```

`etb status` shows how much of each week is used, when it resets and when the account will start.

A minimal account block:

```toml
[[account]]
name = "codex-1"
kind = "codex"              # or claude, or chat for any OpenAI-compatible API
model = "gpt-6.3-astra"
reset = "sun 09:00"         # corrected by itself after the first episode
start_before = "24h"
keep = 10                   # percent of the week that stays yours
```

How `etb` treats your accounts:

- It runs the unmodified official clients. It never asks for a password or a token.
- Each account has its own folder under `~/.etb/accounts`, and no account sees another one's sign-in.
- An account stops at your reserve, at its 5-hour limit, or when its sign-in expires. The interrupted attempt is kept out of the data and the task goes back to the queue.

## Before you share: accounts and terms

Use only accounts that belong to you, and read your provider's terms. As of December 2026:

- [OpenAI's terms](https://openai.com/policies/terms-of-use/) do not allow extracting output automatically, circumventing rate limits, or using output to develop competing models.
- [Anthropic's Claude Code terms](https://code.claude.com/docs/en/legal-and-compliance) say plan limits assume ordinary, individual use.

We cannot tell you that automated runs on a subscription are allowed. If you are unsure, use an API key (`auth = "apikey"` with `key_env`) or an open model (`kind = "chat"`), and check that you may publish the output.

## What is shared, and what is not

`etb upload` sends the dialogue, the images the agent saw, the actions, the simulator's records and the labels. Before that it removes account ids, client settings, encrypted reasoning, local paths, logs and scratch files, then scans the result for keys, tokens, e-mail addresses and home folders. A batch with a finding is not uploaded. Please still look at your batch before you make it public.

## For researchers

- [docs/format.md](docs/format.md): what an episode contains.
- `scripts/replay.py`: run an episode's actions again and compare every simulator state.
- `scripts/branch.py`: return to one turn and try a different action.
- `scripts/render.py` and `scripts/export.py`: build a LeRobot v3 dataset with the `textbook/` layer.
- `etb review` and `etb rank`: check batches, keep the ledger, rank contributors.

## Tests

```bash
pip install -e ".[dev]" && pytest -q      # no simulator, no model, no network
```

## License

Code: Apache-2.0. XSteer, the simulators and their assets have their own licenses. The dataset's license is not decided yet.
