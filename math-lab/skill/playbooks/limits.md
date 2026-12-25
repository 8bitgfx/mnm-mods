# What the tools get right, and what they can't

Measured with the planted cases in each `selftest` (run them: `uv run --locked --script hunt.py selftest`, `node extremal.mjs selftest`). The cases were chosen by us and are small, so read this as "no known fault", not as a rate for the world.

| Tool | Wrong things caught | Right things called wrong |
| :--- | :--- | :--- |
| `hunt.py` | 15 of 15 false claims, first counterexamples up to n = 1435390 | 0 of 10 true claims |
| `duel.py` | 18 of 18 derivations, at the right step | 0 of 18, branches and holes among them |
| `certify.py` | 8 of 8 wrong inequalities | 0 of 11 |
| `logic.py` | 6 of 6 contradictions, with their exact core | 0 of 6 rule sets |
| `seq.py` | names nothing in 13 of 13 noise or too short inputs | finds 15 of 15 known sequences and constants |
| `extremal.mjs` | 91 of 91 spoilt certificates refused | 23 of 23 published values settled |
| `lab.mjs lean` | 5 of 5 planted holes (Lean 4.30), two of them hidden in macros | 0 of 3 |

## What "proof" means here

- `hunt.py`, all cases: ordinary Python did your claim right for each case. A mistake in the claim's code is not seen. With `iso=True` graphs are taken once for each shape, on the word that names of vertices don't matter.
- `logic.py`: Z3 says so. It is widely used and has had faults. The second run with other settings is the same program.
- `duel.py`, "exact": SymPy's arithmetic with fractions and polynomials.
- `certify.py`: the Arb library, whose error bounds are proved on paper. The way from your formula to it is ours, tested against published digits.
- `extremal.mjs`: a second program builds the problem anew and follows the proof step by step. The symmetry shortcuts it accepts are listed at the top of `lib/verify.mjs`: a reader can check them, the computer doesn't.
- `lab.mjs lean`: Lean's kernel. The strongest here, for the formal statement. The bridge to the claim in words is a person's or a second agent's reading.

None of this is a paper's referee. For a result that matters use two kinds, or Lean.

## What they can't do

- **Hunting has a horizon.** gcd(n^17+9, (n+1)^17+9) = 1 first fails at a number of 52 digits. The planted case expects "No counterexample found", and that is what comes. "Pólya's conjecture" fails first at 906150257: too far for a slow claim too.
- A hit that used floats is only "maybe broken". The scan for floats reads your code; what an imported module does inside it can't see.
- `duel.py` samples 60 points: a step that is wrong only on a thin set (one value, a curve) can pass as "only at points". Rational poles and 0, 1, -1 are tried on purpose. Integrals and endless sums it can't evaluate come out as "could not tell".
- `certify.py bound` never settles a bound that is touched inside the box. With more than three or four variables it soon takes too long.
- `logic.py`: products of unknown whole numbers can run for ever. Division by an unknown that may be 0 gives an arbitrary value there: add `!= 0`.
- `seq.py`: OEIS shows at most ten entries. Rules with many parts need many terms. The chance of a false match is an estimate that treats digits as random.
- `extremal.mjs`: small sizes. R(3,5) and W(3,3,3) take a second, R(4,4) = 18 took under 2 minutes on a desktop with a proof of 82225 steps, too long to keep; R(4,5) stayed at 25 to 35 in 20 seconds. 3 million forbidden sets are the end. A proof over about 3 MB packed is checked when it is made but not kept, so that bound can't be checked again from the evidence. A cited bound is only as good as its source.
- **The map** can't tell whether the evidence is about your lemma: `--match` is a sentence by whoever sets it. That is why a second reader matters.
- **The team's check** finds evidence that is old, missing, failing or edited. Somebody who writes files with fitting seals gets through. `lab.mjs verify` does the work again. A hunt or a Lean file is a program: one that came with the project is only run again with `--trust`, so read it first.
- Doing work again on a slower or busier computer can end in "not settled" where it was settled before. Raise `--seconds` and make new evidence.
