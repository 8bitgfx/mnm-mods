# Say it again in another language

Stuck means: wrong language. Write the problem in two others before you push harder. Each new form becomes a lemma "A is the same as B" on the map, and that lemma gets hunted like any other.

| It is about | Say it as | Then |
| :--- | :--- | :--- |
| pairs that go together or clash | a graph: clique, colouring, matching, path | `hunt.py` over `graphs(..)`, `extremal.mjs chromatic` |
| choices with rules | SAT: one yes/no for each choice | `logic.py`, `extremal.mjs largest sets.txt` |
| counting | a sequence, a generating function, a bijection | `seq.py terms`, then prove its recurrence |
| divisibility, last digits | remainders mod p; a finite check | `hunt.py` with `ints(0, m-1)`: every case, a proof |
| a process that goes on | an invariant or something that only falls | `hunt.py`: does it hold after one step from any state? |
| an inequality | a sum of squares, a convex function, a box and a tail | `certify.py bound`, `logic.py prove` |
| moves, turns | a game: who wins small ones? | compute small ones, `seq.py terms` |
| lengths, angles | coordinates, complex numbers, polynomials | `duel.py`, `logic.py prove` with squares instead of roots |
| the biggest without something | extremal: bound from both sides | `extremal.mjs` |
| probability | counting over all cases, or a weight that has to stay below 1 | `hunt.py` on small sizes, exact with `Fraction` |
| a recursion | a matrix power, roots of its polynomial | `certify.py roots` |

**Ways to see it anew.** Take the smallest counterexample and look what it must be like. Take the biggest or extreme object. Count one thing in two ways. Add a parameter, or drop a condition: is it still so? Turn it round: what would make it false? Look for the symmetry, and fix one thing by it.

**Is it the same?** Say both ways: a solution of the old gives one of the new, and back. If only one way holds, write which: it is still good for a bound. `logic.py puzzle` compares two finite forms; for others compare the counts for small sizes.
