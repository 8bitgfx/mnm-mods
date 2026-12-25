---
name: runpod
description: Check which RunPod pods are on, what they cost and how much money is left, and start, use or stop pods, with the key MnM keeps. Use before starting GPU work on RunPod, when a RunPod job is done, or when the user asks what RunPod costs.
---
# RunPod

MnM keeps the key. Every command gets it this way, and you never see, print or save it:

`node ~/.mnm/app/swarm/cli.mjs keys run RUNPOD_API_KEY -- <command>` (short: `KEYS <command>`)

No key there? `node ~/.mnm/app/swarm/cli.mjs keys ask RUNPOD_API_KEY --why "<what for>" --url https://console.runpod.io/user/credentials` asks the user in a small card. Never ask in the chat.

**With runpodctl**, if it is installed (it reads the key from the environment):
- `KEYS runpodctl user`: the balance and what is spent an hour
- `KEYS runpodctl pod list --all`: all pods. `pod get|start|stop <id>`: one
- `KEYS runpodctl gpu list`, then `pod create --help`

**With curl** 8.3 or newer (the REST API v2; v1 is gone):
- `KEYS curl -sS --variable %RUNPOD_API_KEY --expand-header "Authorization: Bearer {{RUNPOD_API_KEY}}" https://api.runpod.io/v2/pods`
- Same way: `/billing/balance`, `/catalog/gpus` (prices), `/pods/<id>` (`runtime` has uptime and GPU use)
- Stop or start: add `--json '{"action":"stop"}'` and use `/pods/<id>/action`
- All of it: https://api.runpod.io/v2/openapi.json. A pod's `env` can hold secrets: don't repeat it.

**Hear when money burns**: in the background, `node ~/.mnm/app/swarm/cli.mjs mods wait runpod "level!=ok" --for 720` ends when a pod is on for nothing or the balance gets low. `"count=0"`: when all pods are off.

Rules:
- Look at what is on and at the balance before you start anything. Hours left = balance / the `cost` of all pods that are on.
- Tell the user the price an hour before you start a pod.
- Only start, stop or terminate what the user asked for. A pod that is on may be somebody else's work.
- When your pod's work is done, save the results off its container disk, check that they are there, then stop it and say so.
- Stopping keeps only mounted volumes, usually `/workspace`. A stopped volume disk still costs, at double the price, and the GPU may be taken when you start the pod again. Terminating also deletes the volume disk for good.
