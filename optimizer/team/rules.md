# Plans, schedules, budgets: proven, not guessed

- A plan that somebody could improve by moving things around is a job for the `optimizer` skill, not for reasoning in text. Its tool: `solve`, `why`, `whatif`, `noise`, `tradeoff`, `improve`, `check`.
- Before the model: write down which rules are hard and which are wishes with a price. What the user didn't say is a question for the user, not a guess. The numbers come from the user's files, never from memory.
- Use a ready kind when one fits (`kinds`). With a model of your own, somebody else in the team writes the checker (`def check(data, plan)`), from the user's words and not from the model.
- Words that need proof:
  - "optimal", "the best", "the cheapest": only when `solve` says PROVEN BEST.
  - "best found, at most 3% better is possible": when there is a limit but not a full proof. Always say both numbers.
  - "impossible": only when it says so, together with the clashing rules from `why`.
- Every answer that goes in the work is made with `--evidence <project>`. The check of the team runs the independent checker again and refuses plans that fail, plans whose input changed, and "optimal" without a limit. An answer you don't use: `reject`.
- Compare with what the user does today: check their own plan with `check --plan`, and say the difference.
- Before you hand over a plan: `noise`, if any number is an estimate; `why`, for what the dearest rule costs. One line each.
- A plan that was working yesterday is repaired (`improve --plan old.json`), not made anew. People have to live with every change.
