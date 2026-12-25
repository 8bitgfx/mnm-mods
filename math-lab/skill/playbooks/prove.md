# Prove

**Order.** Statement, hunt, plan on the map, weakest lemma first (`map next`), then write.

**Which kind of proof for which lemma**

| The lemma | Proof | State |
| :--- | :--- | :--- |
| finitely many cases | `hunt.py` with a finite domain: "Holds in every case" | proved |
| linear or polynomial facts, order, propositional logic | `logic.py prove` | proved |
| an identity of fractions and powers | `duel.py`: "exact, by arithmetic" | proved |
| an identity with roots, logs, sines | `duel.py`, and a reason for each step in words | argued |
| an inequality on a bounded box | `certify.py bound "f" --on x=0..1 --show ">= 0"` | proved |
| impossible at size n | `extremal.mjs`, with a proof that is kept | proved |
| the rest | words, read by somebody else; or Lean | argued, proved |

An endless range splits into a box (a tool) and a tail (an argument). Write both as lemmas.

**Reading a proof as an enemy.** For each step: which lemma or fact, are its conditions met here? Divided by something that can be 0? A square root or log of what sign? A sum and a limit swapped? In an induction: does the step work from the base to the next one (n = 1 to 2 is where all horses get one colour)? "Without loss of generality": which symmetry? "Clearly": hunt it.

**A second reader** gets the lemma and what it needs, not your view of it: `map read <map> <id> --by <their name> "what I checked"`.

**Lean 4.** Worth it for the lemma on which everything rests, or for a proof with many cases.
- `lab.mjs lean file.lean --theorem Name --claim "in words"`, with `--folder <Lake project>` when it imports Mathlib or your own files.
- It refuses `sorry`, `admit`, `native_decide`, own axioms, and whatever else the finished theorem rests on besides `propext`, `Classical.choice`, `Quot.sound`. It loads the compiled proof from a second program, so a file can't answer for itself.
- Lean can't know whether the statement is yours. A second reader compares the two lines the tool prints. Usual traps: `n - 1` in Nat is 0 at 0, `x / 0 = 0`, `1 / 2 = 0` in Nat, a condition that nothing fulfils, `<` for `<=`, a type that is empty.
- No Lean: the tool says how to install it. Go on without; "argued and read" is honest.
