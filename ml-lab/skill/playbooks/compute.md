# GPU, cloud and long jobs

## This computer

`LAB gpu`: memory, load, heat, power, who reserved what, and how much can still be had. Several agents and the user share the card, so free memory alone isn't the answer: a job that starts now takes its part later.

- `LAB run --gb 6 [--wait 120] ...` reserves, sets `CUDA_VISIBLE_DEVICES` and gives it back. `--whole` for speed tests.
- For work without `run`, such as a notebook or a local model: `LAB lease take --gb 6 --who "ollama for captions" --pid <n>`, at the end `LAB lease free <id>`. Without `--pid` it holds for 30 minutes: renew it.
- A lease ends by itself when its process dies. It is an agreement, no wall: programs that don't ask are only seen by the memory they take.
- 85 °C or more, or "slows itself down because of heat": tell the user before you add work.
- Wait for a card used by others, in the background: `node ~/.mnm/app/swarm/cli.mjs mods wait ml-lab "rooms[0].free>10" "gpus[0].load<20" --for 240`.
- In a container the job sees no other process: put `docker run ...` behind `LAB run --gb`, and stop the container by name if you stop the job.

`LAB fit`: will it fit? `--mode train|lora|infer`, `--params 7b` or better `--config config.json`, `--dtype`, `--batch`, `--context`, `--checkpointing`. TIGHT means it may run out.

## Long jobs that something else started

`LAB add --name refiner --log train.log --pid <n> --total 5000 --quiet 15`. The log needs the errors too (`> train.log 2>&1`), and Python `-u`. In Git Bash on Windows `$!` is the wrong number: `$(cat /proc/$!/winpid)`. Over? `LAB done refiner`, else it is reported as dead.

**On another computer**, only when the user asked: `LAB add --name big --host <name in ~/.ssh/config> --log /home/x/train.log --pid <n>`. It uses the user's own ssh, only reads, and never asks for a password.

## RunPod

MnM keeps the key. Every command gets it this way (below `KEYS`), and you never see, print or save it:

`node ~/.mnm/app/swarm/cli.mjs keys run RUNPOD_API_KEY -- <command>`

No key? `node ~/.mnm/app/swarm/cli.mjs keys ask RUNPOD_API_KEY --why "<what for>" --url https://console.runpod.io/user/credentials` asks the user in a small card. Never in the chat.

- `KEYS node <skill folder>/lab.mjs cloud --fresh`: what is on, what it costs, what does nothing, how long the money lasts.
- With runpodctl: `KEYS runpodctl user`, `pod list --all`, `pod get|start|stop <id>`, `gpu list`, `pod create --help`.
- With curl 8.3 or newer (REST v2; v1 is gone): `KEYS curl -sS --variable %RUNPOD_API_KEY --expand-header "Authorization: Bearer {{RUNPOD_API_KEY}}" https://api.runpod.io/v2/pods`. Same way `/billing/balance`, `/catalog/gpus`, `/pods/<id>`. Stop or start: `--json '{"action":"stop"}'` to `/pods/<id>/action`. All of it: https://api.runpod.io/v2/openapi.json. A pod's `env` can hold secrets: don't repeat it.
- Tell the price an hour before you start one. Give your job its pod: `--pod <id>`, so its cost lands in the ledger.
- Done? Save the results off the container disk, check them, stop the pod and say so. Only mounted volumes (`/workspace`) stay, and a stopped volume costs double. Terminating deletes that too.

## Colab

- `colab sessions`, `colab usage` (or `~/.local/bin/colab`): what is on, units left, units an hour. Hours left = balance / rate.
- A machine burns units while it is on, also when nothing runs. Your job is done? Say so and offer to stop it.
- `IDLE` only means that no command runs there. A training in the background looks the same.

## Money

`LAB budget --usd 50 --per month`, only with the user's number. It warns from 80% on and stops nothing. Hear when money burns: `node ~/.mnm/app/swarm/cli.mjs mods wait ml-lab "level!=ok" --for 720`; all pods off: `"runpod.data.count=0"`.

Only start, stop or terminate what the user asked for. What is on may be somebody else's work. The panel's Stop buttons are for the user.
