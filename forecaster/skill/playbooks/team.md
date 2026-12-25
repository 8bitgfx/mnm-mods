# A team forecast

Several forecasts only help when they are made apart. Talk first, and you get one opinion several times.

1. The question is in the book, and nobody has said a number yet.
2. `team open Q3 --members "opus/base-rates,gpt/insider,gemini/sceptic"`: names as they stand in the record. Different models and different angles beat many copies of one.
3. Each member, alone, gets the question and its rules, not the others' views: `team add R1 --by "opus/base-rates" --p 0.4 --why "..."`. The first number stands. Until the last one is in, `show`, `list` and the dashboard give no number at all.
4. The last one opens the round. The result is the mean of the log odds (choices likewise; numbers and dates: the mean of each quantile), kept under the name `team:pool` and scored like everybody else.
   - Weights are equal. `--weights history` uses past gains over the base rate, pulled hard towards equal, once everybody has 20 resolved.
   - It is only stretched away from 50% when 40 resolved rounds of this book show that the team is too careful.
5. **Disagreement is the useful part.** `high`: let the two ends answer each other's best reason, then open a second round. Don't average it away silently; tell the user the range.
6. Somebody doesn't answer: `team close R1 --why "gemini has no quota"`. The missing names are kept.

The sealing stops accidents. Someone with access to this computer who wants to look can. What the hash does show is that a number wasn't changed after the others were known.
