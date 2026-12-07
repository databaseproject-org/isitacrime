# Additional prohibition read

The grading summary gives group totals and lists 14 misses. The original inputs needed to repeat the read are outside the release.

The model read additional regulations for prohibitions and links to penalties.

| Field | Record |
| --- | --- |
| Date | 2026-12-03 |
| Model | GPT-6.2-Sol |
| Items read | 1,127 |
| Used for | Prohibition sections, prohibition items, prohibition route answers |

- [Read the prompt](prompt.txt). The original checksum is `71ef77c78c1073425c988024e67040271b4f4a52a44034b28d81364f9dbef8ce` and this copy’s SHA-256 is `25c5e636b005674173d0e17e413fea87f0191a57b8afe82e301ec51d433ab499`.
- [See how the material was packed](pack_builder.py). Original file SHA-256 wasn’t recorded. Published copy SHA-256 `9e8427dd25f038fcde973ea814154b5a7b33941fe24d2347479ed8f0ff3dde55`. The published script takes local inputs. Its original checksum is unavailable for an exact rerun.
- [See the model’s conduct decisions for the 1,127 sections](saved_decisions.csv).
- [Read the grading summary](grading.json).

The download identifies this read as `prohibition-read-sol-2026-12-03`.

## Repeating the read

The full grading selection and its individual decisions are unavailable. Rebuilding the packets requires the original set of sections and extracted questions, including the enforcement-based selection when used. The builder uses node attributes (`nodes.attrs`) omitted from the released rules database.

The saved decisions and the grading summary let you check the recorded results and totals. The full selection used for grading is marked “not available in this release.”

- [See the saved misses with rule and statute locators](grading_missed_routes.csv). SHA-256 `6aef3f797e607f54229408cb5a72a984124e10c0702ec4366a0a771972119b0b`.
