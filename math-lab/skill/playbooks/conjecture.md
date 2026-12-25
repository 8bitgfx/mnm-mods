# Attack a conjecture

1. **Write it exactly.** Every variable with its domain, every "for all" and "there is". Start a map: `map new`. If two readings are possible, take both as lemmas.
2. **Break it.** `hunt.py claim ... --seconds 60`.
   - Leave out degenerate cases with `--given`, not in your head, and look whether they break it: 0, 1, equal, empty, disconnected.
   - An inequality gets `--margin "right - left"`, so that the hunt can climb to where it is tight.
   - Big first counterexamples are real (n^5-5 and (n+1)^5-5 share a factor first at n = 1435390). A cheap claim deserves `--only-small --seconds 600`; most time goes into the claim, so make it fast (whole numbers, `pow(a,b,m)`).
   - Hunt where theory says trouble is: pseudoprimes, squares, highly composite numbers, regular graphs, near-equality. Put that in `--given`.
3. **It broke.** Read the case. What does it share with the next few? Usually a condition is missing. Reword, and hunt again. The repaired claim is often the real theorem.
4. **It held.** Compute a table by two different programs and ask `seq.py terms`: a formula or an OEIS entry often names the theorem you need. Ask `extremal.mjs` when the claim is a bound.
5. **Restate it** (`morph.md`) in at least two other languages and hunt there too. A hunt over graphs finds other things than one over numbers.
6. **Split it.** Lemmas small enough that each can be hunted by itself. Hunt every lemma before anybody proves it. `map next` says where to go on.
7. **Know when to stop.** Three failed ways that share a reason: write the reason as a lemma ("no proof of this kind works because ..."). Report the map as it is; "tested to 10^7, two lemmas open" is a good result.

With several people: one breaks, one builds the map, one restates. The breaker never defends the claim.
