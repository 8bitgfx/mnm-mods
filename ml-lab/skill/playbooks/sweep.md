# Search settings

`SWEEP` is `uv run --locked --script <skill folder>/sweep.py`. First: is the training sound ([debug.md](debug.md)), and is there a baseline with a few seeds? A sweep over a bug finds the best bug.

```
LAB run --name lr-sweep --no-ledger -- uv run --locked --script <skill folder>/sweep.py run --name lr1 --metric val_loss --goal min \
  --param lr=log:1e-5..1e-2 --param width=int:64..512 --param act=cat:relu,gelu \
  --baseline lr=1e-3,width=128,act=relu --max-runs 40 --max-hours 6 --gb 4 --workers 2 --confirm 5 --useful 0.01 \
  -- python -u train.py --lr {lr} --width {width} --act {act} --seed {seed}
```

- The training prints `val_loss: 0.31` after each epoch. Weak runs are stopped by that: of three runs at the same epoch, about the best one goes on. Without it nothing can be stopped early.
- **The budget is hard**: `--max-runs`, `--max-hours`, and `--max-usd` with `--usd-per-hour`. It includes the confirmation. Ask the user when money is involved.
- `--gb` reserves for each worker, so `--workers 2 --gb 4` takes 8 GB. Workers without room wait.
- The same command again goes on where it stopped, also after a crash.
- `SWEEP show --name lr1`: the best runs, and which settings mattered.

**Choosing the space:** learning rates and weight decay on `log:`, sizes on `intlog:`. Three settings at a time at most; 10 runs each is little, 20 is fine. The winner is at the edge of a range? Widen it and go on.

**The end is what counts.** The best number of a sweep is flattered: among 40 runs somebody is lucky. So the winner and the baseline are trained again on seeds nobody used, and `compare` judges those. Report that mean and its interval, never the sweep's best. Verdict noise: keep the baseline.

By hand: all variants into the ledger with the same `--baseline`. `compare` then counts them and asks for more proof.
