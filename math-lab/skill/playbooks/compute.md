# Compute with certainty

**Numbers.** `certify.py` uses balls: every result holds the true value for certain.
- `value "gamma_e + 0.1" --digits 50`. `0.1` means one tenth.
- `compare "e**pi" ">" "pi**e"`. Two equal numbers stay "not settled", whatever the precision: equality is `duel.py`'s work.
- `roots "cos(x)-x" --on x=0..1` lists all roots and says that none is missing. A double root or a pole is reported as a place it can't decide.
- `integral "exp(-x**2)" --on x=0..1`. Endless ranges: cut, and bound the tail in words. A singular end: change the variable.
- `bound "x*exp(-x)" --on x=0..10` gives certain bounds for the least and greatest value; `--show "< 0.368"` proves or refutes. Where the bound is touched, factor by hand: `(x-1)**2 >= 0` is clear, `x*x-2*x+1` near 1 is not.

**Formulas.** `duel.py check steps.txt`. Write the domain first: `var x real`, `where x > 0`. Then one step a line.
- "BROKEN at" comes with a point. Put it in by hand once.
- "yes, by algebra" is SymPy's word and all points agreed. "only at points" is a test: find the reason.
- "x is not 0" under "Rests on": the step divides by it. It belongs in the claim.
- Everything is principal branch: `(-8)**(1/3)` is complex, `cbrt(-8)` is -2; `sqrt(x**2)` is `abs(x)`; `log(x*y)` splits for positive x, y only.
- Each step is checked from the line before it, so a derivation can have right steps and answer the wrong question. Compare the first and last line with what was asked.

**A number from a program.** Two programs that share no code, or one program and a published value (OEIS, a table, a small case by hand). Say which.

**Naming a number.** `seq.py constant` wants every digit you are sure of, 15 or more. It says how many relations of that size chance would give. A hit is a guess to prove: get 15 more digits and look whether it survives.

**Sequences.** 8 terms or more. Look at the offset ("from its term 2"). A rule is made from the first terms and tried on the held-back ones; still, 1, 2, 4, 8, 16 goes on with 31 when you count the regions of a circle.
