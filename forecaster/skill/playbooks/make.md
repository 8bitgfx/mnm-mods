# Make a forecast

1. **Ask it so that a stranger could resolve it.** One event, one date, one source, and what counts if the source is silent (`--otherwise no` or `void`). Types: `--type yesno`, `choice --options "A|B|Other"`, `number --unit USD`, `date`. For "when" questions use `date`; its answer can be `after`, when it hadn't happened by the close.
   Exit code 3 lists what is missing. A vague word that belongs to a name: `--words-ok "part of the product's name"`.
   Questions about one and the same event get the same `--group`, or the record counts one lucky guess several times.
2. **Base rate before the story.** Find two or three classes of similar cases and count them: `base --class "name: k/n[:weight]"`. Can't count? Say so, and start from the widest class you can. Put it in the question with `--base` and `--base-why`: it is the baseline you will be scored against.
3. **Evidence.** Each piece: how much likelier would you see it if the answer were yes? `evidence Q3 --text ... --source ... --lr 2`, with `--same <cause>` for pieces that share one. Then `bayes Q3 --prior 0.3`. Look for the best piece against you.
   For amounts: `fermi`, which also says which input to look up first.
4. **Compare with a market, after your own number is written down:** `market search "<words>"`, read its rules with `market get`, keep the price with `market keep Q3 <site:id>` (`--flip` when its yes is your no). Far from the price? Say what you know that they don't, or move.
5. **Test it.** `premortem Q3 --way "...=0.1" --way "..."`. Exit code 3 means the ways to fail are more than your number leaves room for. `consistent` for questions that hang together, such as the same event with two deadlines.
6. **Write it down:** `forecast Q3 --by <model>/<role> --p 0.42 --why "..."`. Numbers and dates: `--quantiles "10=...,50=...,90=..."`. Be honest at the ends: 1 of 5 answers should fall outside your 10 to 90 range.
   With 40 or more resolved, add `--recalibrate` and give your own number: the correction is applied only if it is proven, and both numbers are kept.
7. **Come back.** News, or a quarter of the time gone: forecast again. Small steps are normal; a big one needs a big reason.
