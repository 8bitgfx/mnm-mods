# Can the score be trusted?

`LEAK` is `uv run --locked --script <skill folder>/leak.py`. No uv? Tell the user it is one of the lab's optional programs.

**The files.** Name everything you know about the rows; each name turns on a check.

`LEAK data --train train.csv --test test.csv --label y --group patient_id --time date --ignore row_id`

| It finds | Why it matters |
| :--- | :--- |
| the same rows on both sides | The model has seen the answers |
| nearly the same rows, texts or pictures | Same again: crops, resaves, edited texts |
| a group on both sides | It learns the patient or speaker, not the illness or word |
| test rows older than training rows | It knows the future |
| a column that gives the label away | It was filled in after the fact |
| the same rows with other labels | The ceiling is lower than you think |

Also works on folders of pictures, on `.txt`, `.jsonl`, `.parquet` and `.npz`. Exit code 2: something was found.

**The pipeline.** Preprocessing fitted on everything, features made from labels: files don't show that. Train with shuffled training labels; then nothing can be learned, so the score has to be chance.

`LEAK shuffled --metric val_acc --chance 0.1 --runs 3 -- python train.py --shuffle-labels {shuffle} --seed {seed}`

The script needs a switch that shuffles the training labels only, at the very start of the pipeline and before any feature is made. `--chance` is the score of always guessing the most common class.

**Looked at too often.** Each choice made by a test score wears the test set out. `LAB heldout touch --set imagenet-v2 --n 10000 --score 0.81 --why "final"`, and `LAB heldout list` says how much of the best score could be luck. Choose on validation data. Look at the test set once, at the end.

**Found something?** Fix the split (by group, by time, without duplicates) and retrain everything, the baseline too: old numbers don't compare with new ones. Tell the user which earlier results fall.
