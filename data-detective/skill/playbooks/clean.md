# Clean, and keep it clean

1. `D clean suggest sales.csv --out recipe.json` writes a draft from what `look` found, and lists what only a person can decide.
2. Read and change the recipe. `D clean run --help` lists the steps. Settle the DECIDE lines with the user when they change the result.
3. `D clean run recipe.json`

```json
{ "source": "sales.csv", "output": "sales.clean.csv", "steps": [
  { "do": "missing", "columns": ["price"], "values": [-999], "why": "-999 stands for unknown" },
  { "do": "number", "columns": ["amount"], "decimal": "." },
  { "do": "date", "columns": ["ordered"], "order": "dmy" },
  { "do": "dedupe", "by": ["order_id"], "keep": "last", "order": "updated_at", "why": "later edits replace earlier ones" },
  { "do": "drop_rows", "where": "shipped < ordered", "why": "shipped before it was ordered" } ] }
```

- Paths are seen from the recipe's folder. Output is `.csv` or `.parquet`.
- Beside the output lies `<name>.dropped.<csv or parquet>`: every row that went out, with step and reason. Rows in = kept + dropped, or nothing is saved.
- A value that can't be read stops the step. `"else": "null"` lets it go, and the count says how many.
- `fill` marks each filled value in a second column. A filled value isn't a measured one: leave it out of tests.
- Outliers aren't mistakes by themselves. Drop one only with a reason from the outside, and give the result with and without.
- The same recipe on the same file gives the same bytes. Put the recipe in the repo, not the cleaned file.

## New versions of the same data

`D contract learn good_jan.csv good_feb.csv` learns columns, gaps, ranges, categories, volume, freshness and distributions. Several good files teach it how much is normal. Then for each new version: `D contract check new.csv --contract <file>`; exit code 2 means don't use it.

- With `--contract contract.json` it lives in the project. It is meant to be read and changed: remove `"soft": true` from a column to make its range strict.
- Drift is a size, not a p-value: 0.1 is worth a look, 0.25 is big. With a million rows everything is "significant".
- A file that is overwritten in place is checked again by the dashboard when it changes.
- A breach is a question to the source, not a reason to loosen the contract.
