<img alt="Mods for MnM: watchdogs, trackers, screens and skills" src=".github/social.png" width="820">

# MnM mods

The official library of mods for [MnM](https://github.com/8bitgfx/mnm), a team of AIs that tries to prove its own answer wrong. Here are watchdogs, trackers, screens, buttons and skills to add to it. Every mod here was read before it went in.

| Mod | What it does |
| :--- | :--- |
| `colab-gpu` | Shows whether a Colab GPU is on and how many units are left, and warns when one burns for nothing |
| `disk-room` | Shows how much room your disks have and what the caches of AI and coding tools take, with three buttons to clean up |
| `gpu-watch` | Shows how full, busy and hot this computer's NVIDIA card is |
| `long-jobs` | Reads the logs of trainings and other long jobs, shows how far they are, and warns when one is stuck or dead |
| `runpod` | Shows your RunPod pods, what they cost and your balance, and stops them with one click |
| `stay-awake` | Keeps the computer from falling asleep while MnM works |

## Get one

You need [MnM](https://github.com/8bitgfx/mnm#set-it-up) first. `mnm` below is short for `npx -y github:8bitgfx/mnm`.

In the MnM panel under **⋯ > Mods**, or `mnm swarm mods get <id>`. Your agent can get one for you, or ask with a popup.

**One that isn't here:** paste its git link under **⋯ > Mods > From anywhere else**, or `mnm swarm mods add <git link>`. Nobody checked those, so MnM shows what it would run and waits for your click.

A mod is code that runs on your computer with your rights. Approved means that somebody read it, not that it can't have a bug.

## Add one

1. `mnm swarm mods new <folder>` writes a starter, `mnm swarm mods check <folder>` tries it. One folder for each mod, with a `mod.json` and a test.
2. It needs a key, a command or an MCP server? Say so under `needs` in `mod.json`: MnM checks it, asks the user for the key and gives it to the mod's commands. `mnm swarm mods help` explains it.
3. Open a pull request. No keys, no personal data, nothing to install, and no code fetched from the internet.

For whoever merges: what is on `main` can be installed by an agent without asking the user. Read every command and every line first.

[MIT licence](LICENSE)
