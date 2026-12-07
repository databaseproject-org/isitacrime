# Reclamation notices

You can audit the saved closure decisions against the selected entries. Repeating the read requires the original notice extracts.

The model read seven Bureau of Reclamation notices for closures and changes in permitted uses.

| Field | Record |
| --- | --- |
| Date | 2026-11-30 |
| Model | GPT-6.2-Sol |
| Items read | 47 entries across 7 packets |
| Used for | Readings of Reclamation closure notices |

- [Read the prompt](prompt.txt). The original checksum is `4e43da97e3cf1e4e8ae84602383a9120d0c1cfa31ed238427b40bf4d6467166e` and this copy’s SHA-256 is `bec3d89ab8544921e05ed3665c1b1d669cedb9cd965d2db930e6a8936eef1ece`.
- [See how the material was packed](pack_builder.py). The original checksum is `3441340b102e1b5f20a536fbe31bb22e8438f4a0ecb00ebcf9605dc0b254b1a0` and this copy’s SHA-256 is `af46f123bed4cb71534f7086ba1a6a1b22f24fe337c8054017c20dfdea595aa3`. Use the inputs described below.

The download identifies this read as `reclamation-notices-read-sol-2026-11-30`.

## Repeating the read

The input list gives the entries in each packet. Rebuilding the packets requires the saved notice text and node attributes (`nodes.attrs`) for paragraph order and headings. The released rules database omits those attributes. No separate grade accompanies this read.

- [Packet and entry list](input_entries.csv)

- [Saved decisions for the 47 entries](saved_decisions.csv)
