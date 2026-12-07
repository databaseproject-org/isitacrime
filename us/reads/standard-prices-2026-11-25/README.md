# Standards prices

You can audit the recorded prices against the standards list. Repeating the price check requires the original publisher pages.

The model looked up list prices and editions on publishers’ pages for the standards most often incorporated by rules with criminal penalties.

| Field | Record |
| --- | --- |
| Date | 2026-11-25 |
| Model | Claude Sonnet (version unrecorded) |
| Items read | 50 standards |
| Used for | Incorporated standards prices |

- [Read the prompt](prompt.txt). Original file SHA-256 wasn’t recorded. Published copy SHA-256 `93701cfea5fe74f75fe6f7784877bcb14a992b94180533908b19d379dc159759`. We recovered the prompt from the record of the assignment. Its original bytes can’t be verified for an exact rerun.
- [See how the material was packed](pack_builder.py). The original checksum is `0b8a2152d902822c02b7c19525bf0dd13fecb8d3307e411d4ff963c039396b52` and this copy’s SHA-256 is `3c0a1808312ee8df17376e45cf88ff6df901de62ac6bf5dc535eece2cff61618`. Use the inputs described below.

Each price carries the publisher’s address and the words shown. The read register gives no grade.

The download identifies this read as `standard-prices-2026-11-25`.

## Repeating the read

The input list gives the standards that were checked. Recreating the original shortlist requires the snapshot that linked standards to counted rules. Repeating the price check requires the publisher pages as they appeared then. The read has no separate grade.

- [Standards checked](input_standards.txt)

- [Recorded price results and publisher links](saved_prices.csv)
