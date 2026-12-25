<img alt="Mods for MnM: watchdogs, trackers, screens and skills" src=".github/social.jpg" width="820">

# MnM mods

The official library of mods for [MnM](https://github.com/8bitgfx/mnm), a team of AIs that tries to prove its own answer wrong. Here are watchdogs, trackers, screens, buttons and skills to add to it. Every mod here was read before it went in.

## Packs

A pack turns MnM into a specialist: a dashboard for you, tools and playbooks for your agents, and trackers that warn by themselves. With an MnM that knows packs, one also joins a job in its field: it brings experts and rules, and its check blocks work that doesn't hold up.

| Pack | What it does |
| :--- | :--- |
| `quant-desk` | Finds trading ideas and tries to kill them: honest backtests, real edge or luck, options, arbitrage, sizing, risk and a paper book. It can't place real orders |
| `math-lab` | A live map of what is proved, tested or broken, with a hunter for counterexamples, checked derivations, logic, bounds and Lean |
| `optimizer` | Routes, shifts, schedules, packing and budgets: the best answer, with proof or with how much better it could still be |
| `forecaster` | Keeps every forecast, scores it, shows who is overconfident, and helps to decide |
| `data-detective` | Messy files to findings that can be worked out again: quality, A/B tests, cause or coincidence, leaks |
| `ml-lab` | Trainings, GPU reservations, experiments, sweeps, RunPod and Colab in one place, and whether a gain is real or noise |
| `docker-deck` | Why a container is broken, locked-down sandboxes for agents, throwaway databases, smaller and safer images |

They look like the rest of MnM, and each has the drawing its craft needs. How often each referee is right and wrong, on planted cases, is in its `skill/playbooks/limits.md`.

<img alt="The seven packs, each with its own screen, and the list of mods with their icons" src=".github/packs.png" width="820">

## Small mods

| Mod | What it does |
| :--- | :--- |
| `disk-room` | Shows how much room your disks have and what the caches of AI and coding tools take, with three buttons to clean up |
| `stay-awake` | Keeps the computer from falling asleep while MnM works |

`long-jobs`, `gpu-watch`, `colab-gpu` and `runpod` are part of `ml-lab` now. If you have them, they go on working. Turn them off once you have `ml-lab`; it doesn't take over their old records.

## Get one

You need [MnM](https://github.com/8bitgfx/mnm#set-it-up) first. `mnm` below is short for `npx -y github:8bitgfx/mnm`.

In the MnM panel under **⋯ > Mods**, or `mnm swarm mods get <id>`. Your agent can get one for you, or ask with a popup.

**One that isn't here:** paste its git link under **⋯ > Mods > From anywhere else**, or `mnm swarm mods add <git link>`. Nobody checked those, so MnM shows what it would run and waits for your click.

A mod is code that runs on your computer with your rights. Approved means that somebody read it, not that it can't have a bug.

## Add one

1. `mnm swarm mods new <folder>` writes a starter, `mnm swarm mods check <folder>` tries it. One folder for each mod, with a `mod.json` and a test.
2. It needs a key, a command or an MCP server? Say so under `needs` in `mod.json`: MnM checks it, asks the user for the key and gives it to the mod's commands. `mnm swarm mods help` explains it.
3. A pack with tabs? Take MnM's own look, parts (`title`, `group`, `row`, `chart`) and engine in `kit/`, and bring only your layout, no theme: `node kit/build.mjs <folder>` puts it in your `panel.html`, and `node kit/look.mjs <panel.html> <status.json> --steady` fails when something jumps. An icon is one white symbol everybody knows on a tile of one colour that no other mod has.
4. Open a pull request. No keys, no personal data, and no code fetched from the internet, with one exception: Python packages through `uv`, with exact versions and a committed lock file with their hashes, and `uv` named under `needs`.

For whoever merges: what is on `main` can be installed by an agent without asking the user. Read every command and every line first.

[MIT licence](LICENSE)

The symbols in the icons are from [Phosphor](https://phosphoricons.com), [Tabler](https://tabler.io/icons) and [Pictogrammers](https://pictogrammers.com).
