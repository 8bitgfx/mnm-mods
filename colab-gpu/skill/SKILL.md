---
name: colab-gpu
description: Check whether a Google Colab GPU is on and how many compute units are left, with the colab command. Use before starting GPU work on Colab, when a Colab job is done, or when the user asks what Colab costs.
---
# Colab GPU

Look first. Both commands only read:

- `colab sessions`: what is on. "No active sessions found on server." means nothing is.
- `colab usage`: the balance in compute units, the units used an hour, and how many machines are on.

(Not found? Try `~/.local/bin/colab`.)

- Hours left = balance / usage rate. Tell the user before you start something that needs more than that.
- A machine burns units while it is on, also when nothing runs on it. When your job is done, say so and offer to stop it.
- Hear when units burn for nothing: in the background, `node ~/.mnm/app/swarm/cli.mjs mods wait colab-gpu "level!=ok" --for 720`.
- Only start or stop a session when the user asked for it. One that is on may be somebody else's work.
