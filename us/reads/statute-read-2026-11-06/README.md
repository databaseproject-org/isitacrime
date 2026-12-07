# Statutory penalties

You can audit the saved grades for the 30-section spot check. Repeating the full read requires the original selection and legal extracts.

The model read U.S. Code sections for penalty tiers, offenses, repeat-violation steps and enhancements.

| Field | Record |
| --- | --- |
| Date | 2026-11-06 |
| Model | GPT-6-Astra |
| Items read | 2,372 |
| Used for | Penalty sections, penalty offenses, penalty grades, penalty ladders, penalty tiers, penalty enhancements |

- [Read the prompt](prompt.txt). Original script SHA-256 `3507c89f5425e5d84839239241cd5425de441cb494d37c902c6e0475ff337196`. Published copy SHA-256 `4c2dbd8372662d4363cc2a6151785cb00444c3a0efbff69af8c95141e32177b7`. The published prompt contains the model instructions extracted from the original script. Repeat the read with those instructions and the original inputs.
- [saved pack builder](pack_builder.py). Original file SHA-256 wasn’t recorded. Published copy SHA-256 `87a375dbf696bb4386271203426076559bc25b9280118e280c6283d07e585157`. The published script takes local inputs. Its original checksum is unavailable for an exact rerun.

The download identifies this read as `statute-read-2026-11-06`.

## Repeating the read

The section list identifies answers retained from this read. Rebuilding the original packets requires the initial candidate list and a historical rules snapshot with node attributes (`nodes.attrs`), including paragraph order and continuation text. The released rules database omits those attributes. The saved spot check grades 26 of 30 sections fully right.

- [Sections with retained answers](retained_answer_sections.txt)

- [Saved classifications for the retained sections](saved_decisions.csv)
- [Individual grades from the 30-section spot check](grading.csv)
- [Sections selected for the spot check](grading_selection.csv)
