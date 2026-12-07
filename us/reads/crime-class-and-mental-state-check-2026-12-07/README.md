# Crime class and mental state check

You can check every key, every settled split and the outcome for each of the 60 rules. Repeating the read requires the rule and statute texts, which are in the rules download.

Two readers, working blind, gave the class of a plain first violation, the class of the worst case and the least mental state for 60 crime rules. A third model settled every split with the texts in front of it. We then scored the database and the site against the settled answers.

| Field | Record |
| --- | --- |
| Date | 2026-12-07 (keys first written 2026-11-27) |
| Model | Readers: Claude Sonnet. Settling: Claude Opus. Versions not recorded |
| Items read | 60 crime rules |
| Used for | Method page figures for crime class and mental state |

## Results

| Measure | Right | Share | 95% range |
| --- | --- | --- | --- |
| Class on a plain first violation | 54 of 60 | 90.0% | 79.9% to 95.3% |
| Class in the worst case, exact | 46 of 60 | 76.7% | 64.6% to 85.6% |
| Worst case, felony or misdemeanor or infraction | 55 of 60 | 91.7% | 81.9% to 96.4% |
| Least mental state, site | 59 of 60 | 98.3% | 91.1% to 99.7% |
| Least mental state, database | 57 of 60 | 95.0% | 86.3% to 98.3% |

Class scores are the same in the database and on the site. The two differ on mental state for two export rules under 50 U.S.C. 4819: the site shows "willful", as the key does, and the database shows "none stated".

Most worst-case misses arise because the key counts a higher step that needs a dangerous weapon, an injury or a prior conviction. The database keeps those as steps and leaves them out of its worst-case class. The first-violation misses are routes that reach a rule they shouldn't (26 U.S.C. 7203 on two rules that create no filing duty, 15 U.S.C. 78ff on a savings and loan rule), the fine-only clause of 47 U.S.C. 502 against the one-year clause of 501, and one rule where the database grades the negligent tier, while the key takes the longest tier a plain violation can reach.

Weighted to the whole list (rules the November 27 corrections changed were drawn at a higher rate), the first-violation class is right for about 86.0% of rules (71.8% to 93.4%) and the site's mental state for about 97.7% (86.9% to 99.6%). Each row of the outcomes file gives its weight.

## How the sample and keys were made

- The 60 rules are the November 27, 2026 draw: 20 from rules the November 27 corrections changed and 40 from the rest, `random.Random(20261127)` over sorted section IDs. One rule (40 CFR 1066.955) is no longer on the crime list. Its replacement, 14 CFR 221.160, is the first rule not already drawn when today's "other crime rules" stratum is shuffled with the same seed.
- Rule and statute texts haven't changed since November 27, so the mental-state key from then stands. Readers saw the rule, its authority line and every statute on its criminal routes, and nothing from the database or the site.
- The site now grades a plain first violation without tiers that need a further intent or purpose, such as an intent to defraud. The November 27 key counted those tiers. Both readers keyed the first-violation class again for all 60 rules under the current definition, and the third model settled the 9 splits.
- The worst-case key is the November 27 readers' "highest class" answer, with 6 splits settled now.
- Every key file was hashed before any database or site value was compared. The files here are byte for byte the ones hashed. Their SHA-256 values are in [checksums](checksums.sha256).

## Files

- [First-violation prompt](prompt_first_violation.txt) (SHA-256 `0e0ac0bbde3103462f3c76518cb682ff9f5720a6e2c0b6e95c67d74d9c4724cf`).
- [November 27 prompt](prompt_class_and_mental_state.txt) for mental state and the worst case (SHA-256 `0d4b0e04122db2658c900e30ab53453c68779812e524d00473d7de7e96021043`).
- [Settling prompt](prompt_settler.txt) (SHA-256 `4695ff8b7b558cdacecc136b4932ca98b95f301045f98840e8cbe9af96256de4`).
- Keys: `reader_one_*` and `reader_two_*` (November 27 class and mental state, the replacement rule, and the first-violation keys), `settled_class_november.json`, `auditor_override_november.json` (one agreed mental-state key corrected on November 27, with its reason) and `settled_first_violation_and_worst_case.json`.
- [Outcomes for each rule](item_outcomes.csv): the keys, both readers' answers, the settling reasons, and the database's and site's values with right or wrong for each.
- [Grading summary](grading.json).

This check is identified as `crime-class-and-mental-state-check-2026-12-07`.

## Repeating the read

The outcomes file lets you check every grade against the keys. To rebuild a packet, take the rule's text and its part's authority line from `nodes`, and the full text of each statute in the rule's `penalty_statute_ids` and criminal routes. The database values are `federal_crime_sections.class_first_violation`, `offense_class` and `mental_state`.
