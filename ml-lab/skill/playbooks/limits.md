# How often these tools are wrong

Measured on planted cases that the makers of the tools wrote themselves. Real work is messier, so expect worse. No finding is no proof.

| Tool | Caught | False alarms |
| :--- | :--- | :--- |
| `torchdoctor.py check` | 19 of 19 planted bugs | 0 of 10 sound trainings. Small models only (MLP, CNN, transformer, with dropout, batch norm, frozen parts), on CPU and on a real GPU |
| `leak.py data` | 9 of 9 planted leaks | 0 of 5 clean splits |
| `leak.py shuffled`, 3 seeds | 100% of leaks that score twice chance | 0.4% |
| `compare`, no real gain | | says REAL in 2.7% (5 seeds) and 3.1% (3 seeds) of 1500 tries |
| `compare`, best of 10 equal versions | | 1.8%. Without counting versions it would be 17% |
| `compare`, looking after each seed from 3 to 10 | | 3.5%. Without counting looks 8% |
| `compare`, gain twice the spread of one run | 89% with 5 seeds, 47% with 3 | |
| `compare`, gain as big as the spread | 40% with 5 seeds, 79% with 10 | |
| Curves: climbs again, overfitting, slower | 100% of 300 each | 0 of 300 healthy curves |
| Curves: flat | 82% | 18% of healthy curves, whose end really is nearly flat. So only a hint, never a warning |
| `exp similar` | 12 of 12 earlier tries told in other words | 0 of 6 new ideas |
| `sweep.py`, ranking what mattered | 8 of 8 | With under 15 runs don't trust it |
| `fit`, transformers | Torch's peak on 8 runs it never saw: 0.96 to 1.08 of the truth, and 1.18 with checkpointing | Llama-like models up to 1536 wide, one card, one torch version |
| The team's check: is a line a claimed gain? | 8 of 8 | 2 of 15 other lines |

## What they can't do

- **doctor**: it sees what the adapter gives it. Bugs that need hours to show, several GPUs, and wrong ideas stay hidden. An adapter with a healthy copy of the code proves nothing.
- **leak**: near-duplicates of tables need numbers; texts are compared by their words, pictures by a rough small copy, so a strong crop or a translation gets through. Without the group and time column it can't know about them.
- **compare**: a t-test. With 3 seeds one odd run decides a lot. It knows no noise that all seeds share, such as one lucky test set.
- **similar**: words only, no synonyms.
- **ledger**: only what goes through `run`, `sweep.py` or `exp add` is counted. Tries nobody wrote down make every verdict too kind.
- **leases**: an agreement between agents that use this tool. Nothing stops a program that doesn't ask, or one that takes more than it reserved.
- **GPU peak of a job**: how much more the whole card held meanwhile, because Windows doesn't tell it for each program. Others that start in that time count too. Print `gpu_peak_gb: <x>` for the true one.
- **run**: the job survives the end of a session and of the lab itself, not a restart of the computer. It then stands in the ledger as failed. On Windows it is started through WMI; where a company forbids that, it falls back to a plain start, which some tools end together with your session.
- **Money**: counted while MnM looks. What ran and ended while MnM was closed is missing, Colab units are priced at 10 cents each, and prices without tax. RunPod's bill is the truth.
- **Idle**: known only for RunPod, from its own GPU numbers over half an hour. Colab doesn't tell, so nothing there is called idle.
- **Staying awake**: only against falling asleep by itself, not against a closed lid. Off until the user turns it on.
- NVIDIA only. Logs on another computer are read at most once a minute, and only as long as the user's ssh needs no password.
- **The team's check** recomputes hashes and verdicts, so it stops mistakes. Somebody who wants to cheat could invent the runs.

Check it yourself: `torchdoctor.py selftest` (20 seconds), `leak.py selftest` (10), `sweep.py selftest` (20).
