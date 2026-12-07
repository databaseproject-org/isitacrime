# Penalty law names check

You can check both readers' verdicts and the settled verdict for each of the 136 names. Repeating the read requires the section headings and short-title notes, which are in the rules download.

The site gives each penalty law a short plain name. 136 of those names were first written from general knowledge. Two readers judged each one against what the Code itself says: the section heading, the title, chapter and subchapter headings, the short-title notes on the Acts codified there, and the opening of the section.

| Field | Record |
| --- | --- |
| Date | 2026-12-07 (128 verdicts first written 2026-11-27) |
| Model | Readers: Claude Sonnet. Settling: Claude Opus. Versions not recorded |
| Items read | 136 law names |
| Used for | Plain names of penalty laws on the site |

## Results

| Verdict | Names | Share | 95% range |
| --- | --- | --- | --- |
| Right | 135 | 99.3% | 95.9% to 99.9% |
| Wrong | 0 | 0% | 0% to 2.8% |
| Too vague | 1 | 0.7% | 0.1% to 4.1% |

On November 27, 128 names were right and 8 were wrong. The site replaced the 8. Both readers judged 7 of the replacements right. The eighth, "Gila Box conservation area rules" for 16 U.S.C. 460ddd, was settled as too vague: the section is headed "Establishment", and "rules" alone doesn't say what the section covers. A fuller name would be "Gila Box conservation area establishment and use limits".

The database download carries no plain law names, so only the site's names are scored.

## How the verdicts were made

- The 128 unchanged names keep their November 27 verdicts: their packets are the same, because headings, notes and Act names haven't changed.
- Two blind readers judged the 8 new names, and each first wrote its own name from the sources. They agreed on 7. A first settling pass on the eighth was given an added gloss on the definitions and was set aside. The verdict here comes from a second pass that was given only the prompt, the packet and both answers.
- Key files are byte for byte the ones hashed before scoring. Their SHA-256 values are in [checksums](checksums.sha256).

## Files

- [Read the prompt](prompt.txt). SHA-256 `1afb0926ba35c64b50cbe18405cbf7cb74e04b239b0d3be729ac6b5a12225c7b`.
- [Read the settling prompt](prompt_settler.txt). SHA-256 `3ffae70680e8c62c9dc795a1bce0baa2ce547d8ac66f630ab36ca3384c17bb2d`. File locations in it are given as file names.
- Keys: the `reader_one_*` and `reader_two_*` files, `settled_november.json` and `settled_changed_names.json`.
- [Verdicts for each name](item_outcomes.csv), with the name as of November 27 and now.
- [Grading summary](grading.json).

This check is identified as `penalty-law-names-check-2026-12-07`.

## Repeating the read

Each packet holds the section heading and text from `nodes`, the title, chapter and subchapter headings, `act_penalty_names`, and the short-title notes in `statute_notes` for the section and up to three other sections of its chapter or subchapter.
