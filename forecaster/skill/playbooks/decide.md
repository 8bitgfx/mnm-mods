# Decide with a forecast

`decide example > choice.json` gives a file to change. Then `decide choice.json --keep`.

- **options**: at least two. "Do nothing" and "wait for news" belong in it.
- **outcomes**: what can happen, once each, chances adding up to 1. `"from": "Q3 yes"` and `"from": "Q3 no"` instead of `p` follow a question in the book; the dashboard then warns when the best choice changes.
- **payoff**: for each option and outcome one number in one unit (money, hours, or points from 0 to 100). Let the user say them; guess only with them.
- **range** (optional): `{ "Serious bug": [0.05, 0.35] }`, how far a chance could be off.
- **risk** (optional): the loss that wouldn't hurt much, in the same unit. Then big losses count for more than in proportion.
- **info** (optional): what could be found out first, its `cost`, and `signals`: how likely each result is under each outcome.

Read the answer in this order:
1. *Does the forecast matter?* If one option is best everywhere in the range, stop forecasting and act.
2. *Where does it flip?* "Flips above 43%, now 40%": the numbers are close, so the choice is mostly about the payoffs and what can be undone.
3. *Is something worth finding out?* Only when it is worth more than it costs. No information can be worth more than knowing the outcome itself.
4. *Regret.* Expected value is right for choices you make often. For one that can't be repeated or undone, look at the worst case and the least regret too, and say so.

When it is done: `decide close D1 --chose "..." --how "..."`. A good choice can end badly; judge it by what was known.
