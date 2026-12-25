# Train a model

`LAB` is `node <skill folder>/lab.mjs`. In this order; each step is cheap next to a wasted night.

**1. Look at what is there.** `LAB exp similar "<idea>"`, `LAB board`. Then name it before any result exists:

`LAB exp new --name warmup --metric val_acc --goal max --baseline <id> --useful 0.005 --hypothesis "The loss jumps in the first steps" --change "500 steps of warmup"`

`--useful` is the smallest gain that would be worth it. Fixing it now keeps you honest later.

**2. The data.** `leak.py data --train ... --test ...` ([leaks.md](leaks.md)). Look at twenty examples yourself, inputs with their labels.

**3. The training code.** `torchdoctor.py check adapter.py` ([debug.md](debug.md)). It takes a minute or two and finds what a loss curve hides.

**4. The room.** `LAB fit --mode train --config config.json --batch 8 --context 1024`. For models that aren't transformers: run two batch sizes for a few steps, print `torch.cuda.max_memory_allocated()`, then `LAB fit --peaks 8:3.1,16:5.2 --batch 32`.

**5. A short run first.** Some hundred steps with everything on: validation, saving, loading the checkpoint again. Most crashes are there.

**6. The real one.**

```
LAB run --name warmup-s1 --exp <id> --seed 1 --metric val_acc --gb 6 --config cfg.yaml --data data/train --ckpt out/ckpt --ckpt-every 30 -- python -u train.py --config cfg.yaml --seed 1
```

- The script prints progress as `step 1200/5000 loss: 0.12`, a tqdm bar or JSON lines, and the metric as `val_acc: 0.91`. The last one counts; `--take best` takes the best, which flatters both sides, so use the same for both.
- `MNM_LAB_SEED` is in the environment too. The seed has to reach the start values, the data order and the augmentation.
- `--gb` is what it reserves. When it is full: `--wait 120` queues.
- A print of `gpu_peak_gb: 5.3` at the end gives the exact peak; else the lab takes the growth of the whole card.
- `--quiet` longer than the longest silence, such as a validation round. `--total` when the log doesn't say it.

**7. Wait without looking.** `LAB wait warmup-s1` in the background, or an early stop: `node ~/.mnm/app/swarm/cli.mjs mods wait ml-lab "jobs[name=warmup-s1].loss<0.05"`. A curve that climbs, overfits or slows down turns the job yellow and says why.

**8. More seeds, then judge.** The same command with seeds 2 to 5 finds the same experiment by itself. Then [compare.md](compare.md).

**9. Write down what was learned**, also when it failed: `LAB exp verdict <id> rejected --note "No gain, twice the time"`.

## Good first choices

- Start from a setup that is known to work and change one thing at a time.
- Learning rate first: it matters more than anything else. Then batch size, regularization, size.
- Fine-tuning: LoRA before everything, lower learning rate than from scratch, stop when validation turns.
- Same number of steps and the same data on both sides, or the comparison says nothing.
- bf16 rather than fp16 on cards from 2020 on: it doesn't overflow and needs no loss scaler.
