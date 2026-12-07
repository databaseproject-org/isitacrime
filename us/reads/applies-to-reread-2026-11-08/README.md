# Scope of penalties, second read

The files below show what was saved for this read. Repeating it requires the original inputs.

The model reread statutory penalties where the first review found gaps in who or what they cover.

| Field | Record |
| --- | --- |
| Date | 2026-11-08 |
| Model | GPT-6-Astra |
| Items read | 369 |
| Used for | Penalty limits |

- [Read the prompt](prompt.txt). The original checksum is `7398d5f8a08fb4724267f5428cf46f9fc722174dce77ef42d0665f2232e25734` and this copy’s SHA-256 is `7398d5f8a08fb4724267f5428cf46f9fc722174dce77ef42d0665f2232e25734`. The copies match byte for byte.
- [See how the material was packed](pack_builder.py). The original checksum is `9e2d576e01907bce8babb3bc4939a065c5c064b2cc4529376b6ae3b5781b52cb` and this copy’s SHA-256 is `c0e19dd6cd61fa3a73dee49d3cfab2df23fa1ef82abd694ce6ab3cc99f28e0f6`. Use the inputs described below.
- The [grading review](grading.csv) marked 34 tiers right, 10 with minor errors and one with a material error.
- [Review grading from the prompt trials](grading_trials.csv).

The download identifies this read as `applies-to-reread-2026-11-08`.

## Repeating the read

The saved grades cover the original review and prompt trials. To rebuild the packets, you need the selected tier IDs and the historical rules snapshot with node attributes (`nodes.attrs`), including paragraph order and headings. The released rules database omits those attributes.

The preparation script expects `penalty_tiers_flat` from the original snapshot. For the current download, see `flat_penalty_tiers` and `flat_penalty_steps`.
