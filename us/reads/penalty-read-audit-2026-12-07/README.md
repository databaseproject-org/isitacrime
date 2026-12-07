# Penalty read audit

You can check the key, the database's score on every field and every remaining error for the 100 penalty laws. Repeating the read requires the statute texts, which are in the rules download.

This check compares how the database reads 100 U.S. Code penalty laws (prison terms, fines, graded steps, mental state, and what each crime reaches) with answers written blind from the law's text. The same 100 laws were scored on November 15 and November 27, 2026.

| Field | Record |
| --- | --- |
| Date | 2026-12-07 (key written 2026-11-15, 20 laws keyed again 2026-11-27) |
| Model | Key: Claude Opus 5.5. November 27 keys: Claude Sonnet. Settling and scoring: Claude Opus. Versions not recorded |
| Items read | 100 penalty laws, 298 criminal tiers |
| Used for | Method page figure for the penalty read |

## Results

| Measure | November 15 | November 27 | December 7 | December 7 range (95%) |
| --- | --- | --- | --- | --- |
| Read without a substantive error | 82 | 92 | 99 | 94.6% to 99.8% |
| Fully right | 52 | 58 | 60 | 50.2% to 69.1% |
| Substantive error outside what crimes reach | 5 | 0 | 0 | 0% to 3.7% |

Since November 27 only 8 laws changed in the database, all in what their crimes reach, and they're the 8 that had a substantive error then. Seven are fixed. In 18 U.S.C. 2252A(g) every target now points to the right place, but the targets were relabelled from conduct to predicate. The law reads "if the person violates section 1591 ... or chapter 109A", which makes them the defendant's own conduct under the key's rules, so this remains a substantive error. It's listed in [errors](errors.json).

On the fine floor of 18 U.S.C. 3571: a court may fine up to the greater of the law's own amount and 3571's amount for the crime's class. Among the 277 tiers in these laws where the text settles it, the fine as the law states it respects that floor for 247 (89.2%; 85.0% to 92.3%), as before. The 3571 fine column the database now carries respects it for 269 (97.1%; 94.4% to 98.5%). Across the whole database the column respects it for 2,744 of 2,843 settled tiers (96.5%). It still falls short for 99 tiers in 68 laws: 79 have no 3571 figure (77 of them graded across a range of classes, such as "Class A misdemeanor to Class C felony"), and 20 carry a figure below the class amount. Every tier in the 100 laws is in [the fine floor list](fine_floor_tiers.csv).

## How the key and scores were made

- The sample is the November 15 draw (seed 20261115: 50 laws weighted by criminal charges, 50 uniform), in [sample](sample.json).
- The statute text hasn't changed since November 15, so the key stands. The November 15 key, written by Claude Opus 5.5, scores 80 of the laws. For the other 20 laws whose stored answer changed before November 27, two blind Claude Sonnet readers keyed them again then, and Claude Opus settled their splits.
- We compared the database's stored answer for each law field by field with the November 27 export. The 92 unchanged laws keep their November 27 scores. Claude Opus rescored the 8 changed laws with the key, the statute text and the stored answer in front of it.
- The November 15 key is the combined file saved that day. Its six batch files were hashed before comparison, but the combined file's checksum wasn't recorded. The November 27 key files are byte for byte the ones hashed then. All values are in [checksums](checksums.sha256).

## Files

- [Read the key prompt](prompt_key.txt). SHA-256 `a50d8c80cd8715fc1d1c2d16bc9ef11bfea5ce88f4f926233d3f6f45996b9167`.
- [Read the compare prompt](prompt_compare.txt). The original checksum is `9a682749cfd4ccbc6406bfd80a824fd2835b325954c110f1ae9137ea15d725e9` and this copy's SHA-256 is `7399d3a5a4b88f537a085986305840f0f1d96dcd69afad89c734bc86c58cddb0`. Its opening comment now names the check by date. Nothing else changed.
- [Read the rescoring prompt](prompt_rescore.txt). SHA-256 `9b1099a26923c23d924162b8fc843beb2a5db52ed194d0325651b53149867613`. The two links below give the scores and remaining errors described in the prompt.
- Keys: [key_november.json](key_november.json) and the `reader_one_november_*` and `reader_two_november_*` files.
- [Scores for each law](item_outcomes.csv), with each field, the cause of each substantive error and the November 15 and November 27 results.
- [Grading summary](grading.json) and [remaining errors](errors.json).
- [Fine floor list](fine_floor_tiers.csv) and [fine floor summary](fine_floor_summary.json).

This check is identified as `penalty-read-audit-2026-12-07`.

## Repeating the read

The stored answers come from `penalty_sections`, `flat_penalty_tiers`, `flat_penalty_steps`, `penalty_tier_rungs`, `penalty_tier_targets` and `penalty_enhancements`. The fine floor uses `flat_penalty_tiers`, `penalty_tier_fines` and `penalty_fine_schedules`. Nine laws that name 3571 and set their own amount count as respecting it.
