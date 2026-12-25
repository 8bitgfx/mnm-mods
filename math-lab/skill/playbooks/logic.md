# Logic and rules

A rules file, one statement a line:

```
enum Person: ann, bob, cy
func boss(Person): Person
int days
bool paid, member
rule late: days > 14 -> paid
rule members: member -> not paid
rule no-own-boss: all(boss(p) != p for p in Person)
intent early-is-free: days < 5 -> not paid
```

`and or not -> <->`, `= != < <= > >=`, `+ - * // %`, `all/any/count/sum(... for p in Person if ...)`, `distinct(...)`, `x in (a, b)`, `a if c else b`. `->` binds weakest and goes to the right.

**Rules, contracts, policies**
1. One rule for each sentence, named after its place in the text (`sec-4.2`). Don't repair on the way: write what it says.
2. `logic.py check`. A contradiction comes with the fewest sentences that clash. "Never bite": a condition that can't happen, often a slip.
3. Write what the text is *for* as `intent` lines. `logic.py loophole` finds a case that keeps every rule and breaks an intent. Then ask whether the case can happen in life; if not, a rule is missing in the file, and perhaps in the text.
4. Close the hole, check again: a new rule can clash with an old one.

**Does it follow?** `logic.py prove` names the assumptions it needed and those it didn't. "Worthless: what is given contradicts itself" means that anything would follow.

**Word problems**
1. Two people encode, each from the original text, without talking. Agree only on the names in `answer`.
2. `logic.py puzzle a.txt b.txt`. A case that one allows and the other forbids points at the sentence that was read in two ways.
3. One solution in both: answer, and put it back into the original sentences one by one. Several: a sentence was left out (often "different people", "at least one", "exactly").

**When the solver can't decide**: bound the whole numbers, take products of two unknowns apart, replace reals by whole numbers where it's true to the text, or split into cases. Real functions such as sin and exp belong to `certify.py`.
