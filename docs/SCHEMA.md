# Public data schema

Each DuckDB download contains the tables for one part of the collection. The detailed guides give the kinds of records, field meanings, source information and row counts.

| Subject | Detailed schema |
| --- | --- |
| Laws, penalties and counts | [Rules](../us/schema/federal_rules/SCHEMA.md) |
| Agencies, places and designations | [Reference](../us/schema/federal_reference/SCHEMA.md) |
| Cases, charges and agency actions | [Enforcement](../us/schema/federal_enforcement/SCHEMA.md) |

## Linking records

Use the shared identifiers in the two tables. A regulation section looks like `us:cfr:36:2.13` and a statute section looks like `us:usc:18:1865`. Case identifiers, courts and canonical docket numbers keep their recorded values. The release uses the source's action and document identifiers where they can be shared. When an identifier contains a private name, a neutral key links the related records.

| To link | Use |
| --- | --- |
| Charges, source records or action and document links to cases | `case_id` |
| Charges or action details to agency actions | `action_id` |
| Charge details and citations to charges | `charge_id` |
| Opinion links or document case links to documents | `document_id` |
| Agency actions to agencies or enforcement records to entities | `agency_id` or `entity_id` |
| Place rule links to rules and places | `place_rule_id` and `place_id` |
| U.S. Code crime items to the offenses that supply their penalties | `offense_id` |
| Penalty tiers to statutes or regulations | `tier_id`, `statute_id` and `cfr_section_id`, as applicable |

CFR paragraph identifiers start with the section or section version identifier, followed by `#` and the paragraph path. Flat, unaddressed or repeated paths can end in `~t` and eight hexadecimal characters from a BLAKE2b digest of the section identifier and normalized paragraph text. Identical text on the same path can add a suffix such as `-2`.

## Names and source text

The detailed guides identify fields withheld in full, including the names of people and companies charged or named as respondents. Legal text stays in the downloads. Opinion citations keep the government side, reporter citation, court and year, with private parties’ names withheld. They also identify fields where the source mixed printed docket numbers with captions or descriptions. The canonical court and docket in the case table are available for lookup. Agencies, courts, places and publishers are still named.

Money is in U.S. dollars unless the field description says otherwise. Dates keep the precision of the source. Some summaries reflect the full set of records we collected. Count the published fact records when you need totals for the release.

| If you need | Look here |
| --- | --- |
| Federal Register lookup records | `fr_documents` gives the official document number, dates, links, cited editions of the List of CFR Sections Affected and the document numbers considered for a match. |
| Reading inputs, saved answers and grades | `reads.pack_builders`, `reads.answers_files` and `reads.grading_files` list the available materials. `reads.grading_status` says whether a grading record is available. |
| A court opinion link's recorded method and reading | Use `opinion_links.link_route` and join `reads` on `read_id`. |
| A designation list's publisher and date | `designation_lists` gives the official list address, date and summary. |
| An enforcement record's locator | See the [source guide](SOURCES.md#how-to-follow-the-records). |

## Trace a finding to its evidence

For a finding about false statements under 18 U.S.C. 1001, this query gives the prompt, model, effort and grading. Paths start at the repository root. A grade describes the sample used to assess the read. Open the rules download first.

```sh
duckdb -readonly /path/to/federal_rules.duckdb
```

If you followed the three-database walkthrough, run `USE rules;` in that DuckDB session before the query.

```sql
SELECT finding.statute_id, finding.creates_crime, reads.model, reads.effort,
       reads.read_date, reads.prompt_file, reads.grading_file, reads.grading_files
FROM statute_crime_sections AS finding
JOIN reads USING (read_id)
WHERE finding.statute_id = 'us:usc:18:1001';
```

The load record gives the published script, the input edition, and links to the publisher where available. A derived load lists the loads and reads that supplied its inputs. The catalog also identifies ungraded readings and readings with unrecorded model details.
