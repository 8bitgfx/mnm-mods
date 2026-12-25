---
name: gpu-watch
description: Check how much memory is free on this computer's NVIDIA GPU, and how busy and hot it is. Use before starting a training, a local model or other GPU work here, or when the user asks what the GPU is doing.
---
# This computer's GPU

Look first. It takes a moment and only reads:

`nvidia-smi --query-gpu=index,name,memory.free,memory.total,utilization.gpu,temperature.gpu --format=csv`

- Compare `memory.free` with what your job needs, and leave about 1 GB over. Too little? Take a smaller batch or model, or ask the user. Don't start and hope.
- Busy already? Something else is at work, and both would get slower. Tell the user before you start.
- 85 °C or more is hot. Say so before you add work.
- Several GPUs: pick one with `CUDA_VISIBLE_DEVICES=<index>`, and set `CUDA_DEVICE_ORDER=PCI_BUS_ID` so the numbers match.
- What holds the memory: `nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv`. On Windows the memory is often `[N/A]`.
- Never stop a program to free memory unless the user says so. It may be somebody else's work.
- The card is taken? Wait instead of asking again and again, in the background: `node ~/.mnm/app/swarm/cli.mjs mods wait gpu-watch "gpus[0].free>10" "gpus[0].load<20" --for 240`. It ends when 10 GB are free and it is hardly busy; exit code 2 means not yet.
- When your job is done, check that its memory is free again.
