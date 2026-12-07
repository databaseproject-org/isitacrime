# Issuing agency check

You can check every key and the outcome for each of the 60 rules. Repeating the read requires the eCFR title files for the part headings, authority and source lines.

Two readers, working blind, named the agency that issues each of 60 crime rules from the CFR's chapter heading, part heading, and authority and source lines. We scored the database's issuing agency, the agency row the site counts each rule under, and the agency each part's own page names.

| Field | Record |
| --- | --- |
| Date | 2026-12-07 (keys first written 2026-11-27) |
| Model | Readers: Claude Sonnet. Settling: Claude Opus. Versions not recorded |
| Items read | 60 crime rules |
| Used for | Method page figure for the issuing agency |

## Results

| Where | Names the issuer | 95% range | Names it by itself | 95% range |
| --- | --- | --- | --- | --- |
| Database (`section_agencies`) | 60 of 60 | 94.0% to 100% | 56 of 60 | 84.1% to 97.4% |
| Site agency row | 60 of 60 | 94.0% to 100% | 57 of 60 | 86.3% to 98.3% |
| Site part page | 60 of 60 | 94.0% to 100% | 57 of 60 | 86.3% to 98.3% |

The rules not credited "by itself" are three joint rules (44 CFR part 402, from Commerce and Transportation, and 50 CFR parts 402 and 453, from the Fish and Wildlife Service and the National Marine Fisheries Service). Both readers named the same first issuer and co-issuer. The database records both issuers. The site counts each rule under its first issuer, and the joint chapter's own page forwards to that row. The database also credits one international fisheries rule (50 CFR 300.24) to NOAA, while the key names NOAA's National Marine Fisheries Service. The site names the Fisheries Service there, which corrects the part page error found on November 27.

The 37 agencies that hold 95% of the site's crimes are the same 37, with the same departments, as on November 27. All 37 departments were checked then against the U.S. Government Manual and the Federal Register's agency list ([departments](departments.csv)).

## How the sample and keys were made

- The 60 rules are the November 27, 2026 draw, `random.Random(20261128)`: 20 from CFR chapters the site splits across agencies, 20 from parts that hand corrections moved, and 20 at random. Two rules (18 CFR 385.715 and 40 CFR 1065.225) are no longer on the crime list. Their replacements, 40 CFR 60.112a and 21 CFR 117.35, are the first two rules not already drawn when today's shared-chapter stratum is shuffled with the same seed.
- The packet texts haven't changed since November 27, so those keys stand. The two new rules were keyed blind by both readers, who agreed on both.
- Key files are byte for byte the ones hashed before scoring. Their SHA-256 values are in [checksums](checksums.sha256).

## Files

- [Read the prompt](prompt.txt). SHA-256 `572efb814451f6579b1286496b86798ce3d2e1f33fdbe434e47fc90f71a64364`.
- Keys: `reader_one_november.json`, `reader_two_november.json`, `settled_november.json` and the two `*_replacements.json` files.
- [Outcomes for each rule](item_outcomes.csv), with each reader’s verdict and the reason for every verdict judged by hand.
- [Grading summary](grading.json).
- [Departments of the agencies holding 95% of crimes](departments.csv).

This check is identified as `issuing-agency-check-2026-12-07`.

## Repeating the read

Each packet holds the section heading, the chapter heading, and the part's heading, `AUTH` and `SOURCE` lines from the eCFR title XML of November 3 to 12, 2026. The database value is `section_agencies.agency_id` with `co_issuer_agency_ids`.
