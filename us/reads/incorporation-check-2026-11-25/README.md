# Incorporation checks

You can audit the settled decisions against the saved sample. Repeating the draw requires the original population.

The readers checked whether the sampled regulations make the named standard mandatory, optional or informational.

| Field | Record |
| --- | --- |
| Date | 2026-11-25 |
| Model | Claude Sonnet (version unrecorded); Claude Opus (version unrecorded) |
| Items read | 30 links |
| Used for | Incorporation checks |

- [Read the prompt](prompt.txt). The original checksum is `00e7251f57cd2410fd4d6fb5cde11e3a12c15edd827dd6476f3520b398b9085c` and this copy’s SHA-256 is `f6862f4985c58afd9503fb2e17ee0a7ce98b1f937810b62831becd3a99fd75ab`.
- [See how the material was packed](pack_builder.py). The original checksum is `5c7b72d78b7afe864ed9d9b0dfde7060c9062593eb966a4aeda9e333ac15471c` and this copy’s SHA-256 is `93c1ce808e19cd775f6a8e296bfcc55593f1991a46e748cdf4718b76735b972b`. Use the inputs described below.

The download identifies this read as `incorporation-check-2026-11-25`.

## Repeating the read

The input links and settled decisions let you inspect the sample. Redrawing it needs the original eligible links and the historical rules snapshot. The builder uses node attributes (`nodes.attrs`) that the released rules database omits.

- [Sampled links](input_links.csv)
- [Settled decisions](settled_links.csv)
