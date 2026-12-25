# Which solver, and what to do when it is slow

`solve` picks one and says why. Change it with `--solver`.

| `--solver` | Takes | Proof |
| :--- | :--- | :--- |
| `highs` | Sums; whole numbers or not | Yes. Without whole numbers also the price of each rule |
| `cpsat` | Whole numbers only: yes/no choices, order, overlap, rounds, if-then, products | Yes |
| `race` | Both at once, when both can. The best answer of one is tested against the best limit of the other, so it can end sooner than either | Yes |
| `convex` | Sums that bend the right way: squares, exp, log, sqrt | Yes, from the dual |
| `smooth` | Any smooth formula: 40 starts, plus boxes for a proven limit | A limit, if every variable has a smallest and largest value. Good to about 6 variables; with only products (x*y, x**2) somewhat more |
| `blackbox` | A program as the score, or whole numbers with curves | None for a program |

## It is slow, or the gap won't close
1. **Is it good enough?** 2% on a guess of the demand means nothing. Look at `noise` before you burn an hour.
2. `--time 1800 --bg --start <plan>`; the plan of the last run is in the panel's data and in the output as `plan_file`.
3. `--solver race`.
4. Make the model tighter, not longer:
   - the smallest largest value for every variable;
   - `x <= open` for each customer instead of one `sum(x) <= 1000 * open`;
   - say what is sure: "at least 4 vans are needed", from total load over capacity;
   - break mirror images: order equal vans, people, bins.
5. Coarser numbers: minutes to 5 minutes, euros instead of cents. Say so.
6. Cut it up: days, districts, or fix what everybody agrees on. The proof is then only for the parts; say that too.
7. `O improve <input> --plan best.json --search --time 600`: large neighbourhood search. It keeps most of the plan and solves the rest again and again. Good for big ones, gives no limit.

## Sizes that work here (8 threads)
Proven within a minute: about 50 stops for one vehicle, 15 to 30 stops with several, rosters of 20 people by 28 days without fairness, 10 by 10 job shops, projects of 30 to 60 tasks, linear problems with tens of thousands of terms (20,000 arcs: 2 seconds). Above that expect a good answer with a gap. These are orders of magnitude, not promises: two problems of the same size can differ a thousand times.

## Stuck in the panel
"Nothing better for 20 minutes": the answer is probably good and the limit is what lags. `O stop <name>` keeps the plan. "No plan yet that keeps every rule": likely impossible or very tight. Run `O why` on it.
