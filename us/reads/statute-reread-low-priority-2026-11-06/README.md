# Short statutory excerpts

You can audit the saved decisions for sections with retained answers. Repeating the read requires the original selection and legal extracts.

The model reread statutory sections whose penalty provisions had received a shorter excerpt.

| Field | Record |
| --- | --- |
| Date | 2026-11-06 |
| Model | Claude Opus (version unrecorded) |
| Items read | 82 |
| Used for | Penalty sections, penalty offenses, penalty grades, penalty ladders, penalty tiers, penalty enhancements |

- [Read the prompt](prompt.txt). Original script SHA-256 `3507c89f5425e5d84839239241cd5425de441cb494d37c902c6e0475ff337196`. Published copy SHA-256 `4c2dbd8372662d4363cc2a6151785cb00444c3a0efbff69af8c95141e32177b7`. The published prompt contains the model instructions extracted from the original script. Repeat the read with those instructions and the original inputs.
- [saved pack builder](pack_builder.py). Original file SHA-256 wasn’t recorded. Published copy SHA-256 `f677bc88f723ab89b1f34380abe588fdb2f33b274e45ada955bd33e380386721`. The published script takes local inputs. Its original checksum is unavailable for an exact rerun.

The download identifies this read as `statute-reread-low-priority-2026-11-06`.

## Repeating the read

The section list identifies answers retained from this reread. Rebuilding the original packets requires the initial section list, the shorter excerpt settings and a historical rules snapshot with node attributes (`nodes.attrs`). The released rules database omits those attributes. No separate grade accompanies this reread.

- [Sections with retained answers](retained_answer_sections.txt)

- [Saved classifications for the retained sections](saved_decisions.csv)
