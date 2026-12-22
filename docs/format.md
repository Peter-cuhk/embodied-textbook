# What an episode contains

A robot moves in small control steps, about 20 per second. An agent does not work that way: the simulation stands still while it looks, plans and calculates, and then one command moves the robot for many steps. So every episode has two clocks.

| | Physical clock | Decision clock |
|---|---|---|
| One row is | one control step | one turn of the agent |
| It holds | images, robot state, action | what the agent saw, wrote, called and got back |
| They meet in | `turn_index`: the turn that caused this frame | `frame_before`, `frame_after`: the frames this turn covered |

## Two records of the same moment

What the agent writes and what the simulator computes are stored separately and never overwrite each other.

| Written by the agent, before the motion | Computed by the simulator |
|---|---|
| `seen`: what the latest images show | `events`: grasp, slip, release, push, topple, goal met |
| `last_result`: how the previous motion went | `effect`: progress, setback, carrying, free motion |
| `why`: the reason for this command | `arrived`, `miss_cm`: did the arm get there |
| `expect`: what should change | `true_progress`: share of goal conditions met |
| `aim`: the pixel it heads for | the pose of every object at every frame |
| `progress` in each `plan` | contacts of the held object |

The notes are text the agent writes into the record. They are not its internal chain of thought. The computed values are never shown to the agent.

## The agent's tools

| Tool | What it does |
|---|---|
| `plan` | write or change subtasks and the progress estimate |
| `robot` | one motion command, with a note |
| `look` | see an image, whole or zoomed |
| `shell` | own calculations, without network or robot access |
| `finish` | end the episode and say whether the task is done |

## Files of a recorded episode

```
<task>__<seed>/
├── episode.json          task, seed, model, harness version
├── outcome.json          the benchmark's verdict
├── turns.jsonl           the decision clock, one line per call
├── images/               every image the agent saw, named by content hash
├── model/                the prompt and the dialogue
├── labels.json           events, effects and subtasks, computed after the run
├── replay_check.json     result of running all actions again
└── hidden/               simulator facts the agent never saw
    ├── tape/             every action in full precision and every physics state
    ├── truth/            object poses, goal conditions, contacts, camera boxes
    └── replay/           controller steps
```

`scripts/export.py` turns episodes into a [LeRobot v3](https://github.com/huggingface/lerobot) dataset with an extra `textbook/` folder for the decision clock.

## Replay

Reset the scene with the seed, send the recorded settling steps, then the recorded actions in full precision. On the machine that recorded them, this reproduces every physics state exactly. Restoring a saved state in the middle and continuing from there does not, because the controller has memory that the state does not hold. We have not tested other machines.

## Seeds

`etb` picks seeds that benchmarks do not use for their published tests, as far as we know: for LIBERO, start states 25 to 49 of the 50 official ones, because XSteer evaluates 0 to 24. If you report results on LIBERO's own 50 start states, exclude this data or say so.
