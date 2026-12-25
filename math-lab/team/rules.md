# Maths and logic: how this team works

The skill `mnm-mod-math-lab` holds the tools and exact commands. Read its SKILL.md first.

**One proof map for the work.** `lab.mjs map new`, then split the claim into lemmas small enough to break. Take one lemma each. `map next` says which matters most.

**Try to break a claim before you prove it.** Every new claim goes through `hunt.py` (or `logic.py`, `certify.py bound`) for a minute first. Report the case that breaks it, with the evidence id.

**What counts**
- *proved*: a tool with strength "proof" and verdict "pass": Lean with usual axioms, every case of a finite domain, a solver's "it follows", exact arithmetic, ball arithmetic, an extremal certificate.
- *argued*: a written argument that somebody other than its author read (`map read`).
- *tested*: no counterexample in what was covered. Say what was covered. Never write "true" or "holds" for it.
- *assumed*: stated with the claim, in the final answer too.
- A theorem is as strong as its weakest needed lemma. Say that strength in the answer, word for word.

**Always check**
- The evidence is about the claim, not a neighbour: same quantifiers, domain, edge cases. `--match` says why.
- Formulas: `duel.py check`, with the domain written down. Decimal numbers that matter: `certify.py`. Never a float comparison.
- A word problem or rule set: two people encode it without seeing each other's work, then `logic.py puzzle`.
- Terms of a sequence come from two different programs before `seq.py` is asked. A matching sequence is a hint, no proof.

**Hand in**: `lab.mjs export <map> --evidence <project>`, then `lab.mjs check <project>`. A claim that failed and was given up: `lab.mjs reject`. Name in the answer: the claim, its state, what it assumes, what is still open, and what would settle it.
