# Reference schema

Each entry gives the record type, row counts and field meanings. The companion data description gives the sources and how the records were made.

## activities

Records for activities.

The federal release contains 100 rows for this table.

Record keys: activity_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `activity_id` | VARCHAR | activity id, a slug (home: federal_reference.activities). |
| `name` | VARCHAR | the name as the source prints it. |
| `activity_group` | VARCHAR | Activity group, as recorded by the source. |
| `description` | VARCHAR | description text from the source. |
| `question` | VARCHAR | Question, as recorded for this relation. |
| `synonyms` | VARCHAR[] | Synonyms, as recorded for this relation. |
| `merged_from` | VARCHAR | ids merged into this row. |

## activity_match_methods

Records for activity match methods.

The federal release contains 4 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `method` | VARCHAR | how the record was derived. |
| `route` | VARCHAR | how the link was made. |
| `description` | VARCHAR | description text from the source. |

## activity_matches

Records for activity matches.

The release contains 65,675 of 66,565 source rows.

Record keys: place_rule_id, restriction_type_id, activity_id, read_id, load_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `place_rule_id` | VARCHAR | place rule id, us:pentry:... in the shapes it was loaded with (home: federal_reference.place_rules). |
| `restriction_type_id` | VARCHAR | restriction type id, us:rtype:... (home: federal_reference.restriction_types). |
| `activity_id` | VARCHAR | activity id, a slug (home: federal_reference.activities). |
| `method` | VARCHAR | how the record was derived. |
| `provenance_kind` | VARCHAR | how the row was made: official source, script, model read or hand fix, or several joined with " + " in the order the row passed through them. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `evidence` | VARCHAR | quote or note that supports the row. |

## agencies

Records for agencies.

The federal release contains 674 rows for this table.

Record keys: agency_id, legacy_agency_id, parent_agency_id, department_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `agency_id` | VARCHAR | agency id, the slug (home: federal_reference.agencies). |
| `legacy_agency_id` | VARCHAR | Agency identifier in the older graph format. Use the agency identifier for new joins. |
| `agency_name` | VARCHAR | the agency name (federal_reference.agencies). |
| `short_name` | VARCHAR | Short name, as recorded by the source. |
| `parent_agency_id` | VARCHAR | parent: agency id, the slug. |
| `mission_category` | VARCHAR | Mission category, as recorded by the source. |
| `org_type` | VARCHAR | Org type, as recorded by the source. |
| `level` | INTEGER | Level, as recorded by the source. |
| `department_id` | VARCHAR | Department id, as recorded by the source. |
| `is_independent` | BOOLEAN | flag: independent (true or false; NULL where unknown). |
| `rollup_group` | VARCHAR | Rollup group, as recorded by the source. |
| `end_date` | DATE | the end date. |
| `end_date_precision` | VARCHAR | how much of end_date the source gives: day, month or year (a month or year is stored as its first day). |
| `chain` | VARCHAR[] | Chain, as recorded by the source. |
| `public_lists` | VARCHAR[] | Public lists, as recorded by the source. |
| `in_agency_table_build` | BOOLEAN | flag: in agency table build (true or false; NULL where unknown). |
| `is_cfr_issuer` | BOOLEAN | flag: CFR issuer (true or false; NULL where unknown). |
| `head_kind` | VARCHAR | Head kind, as recorded by the source. |
| `successor_status` | VARCHAR | Successor status, as recorded by the source. |
| `branch` | VARCHAR | Branch, as recorded by the source. |
| `description` | VARCHAR | description text from the source. |
| `description_source` | VARCHAR | Description source, as recorded for this relation. |
| `federal_register_slug` | VARCHAR | Federal register slug, as recorded for this relation. |
| `ecfr_slug` | VARCHAR | Ecfr slug, as recorded for this relation. |
| `end_date_source` | VARCHAR | End date source, as recorded for this relation. |
| `identity_source` | VARCHAR | Identity source, as recorded for this relation. |
| `parent_source` | VARCHAR | Parent source, as recorded for this relation. |
| `statutory_head_office` | VARCHAR | Statutory head office, as recorded for this relation. |
| `statutory_head_short` | VARCHAR | Statutory head short, as recorded for this relation. |
| `statutory_head_basis` | VARCHAR | Statutory head basis, as recorded for this relation. |
| `statutory_head_source` | VARCHAR | Statutory head source, as recorded for this relation. |
| `statutory_head_cite_text` | VARCHAR | Statutory head cite text, as recorded for this relation. |
| `executive_schedule_level` | VARCHAR | Executive schedule level, as recorded for this relation. |
| `administrative_head_office` | VARCHAR | Administrative head office, as recorded for this relation. |
| `administrative_head_short` | VARCHAR | Administrative head short, as recorded for this relation. |
| `administrative_head_basis` | VARCHAR | Administrative head basis, as recorded for this relation. |
| `administrative_head_source` | VARCHAR | Administrative head source, as recorded for this relation. |
| `administrative_head_cite_text` | VARCHAR | Administrative head cite text, as recorded for this relation. |
| `head_relation` | VARCHAR | Head relation, as recorded for this relation. |
| `head_note` | VARCHAR | Head note, as recorded for this relation. |
| `deputy_office` | VARCHAR | Deputy office, as recorded for this relation. |
| `deputy_source` | VARCHAR | Deputy source, as recorded for this relation. |
| `successor_basis` | VARCHAR | Successor basis, as recorded for this relation. |
| `successor_source` | VARCHAR | Successor source, as recorded for this relation. |
| `successor_note` | VARCHAR | Successor note, as recorded for this relation. |
| `branch_basis` | VARCHAR | Branch basis, as recorded for this relation. |
| `branch_source` | VARCHAR | Branch source, as recorded for this relation. |
| `oversight_relation` | VARCHAR | Oversight relation, as recorded for this relation. |
| `oversight_by` | VARCHAR | Oversight by, as recorded for this relation. |
| `oversight_source` | VARCHAR | Oversight source, as recorded for this relation. |
| `check_status` | VARCHAR | Check status, as recorded for this relation. |
| `check_note` | VARCHAR | Check note, as recorded for this relation. |
| `branch_rule` | VARCHAR | Branch rule, as recorded for this relation. |

## agency_aliases

Records for agency aliases.

The federal release contains 1,053 rows for this table.

Record keys: agency_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `agency_id` | VARCHAR | agency id, the slug (home: federal_reference.agencies). |
| `alias` | VARCHAR | Alias, as recorded by the source. |
| `alias_source` | VARCHAR | Alias source, as recorded for this relation. |

## agency_parent_links

one row per agency with a parent link from a public list: agency_parents without the agencies added from a public list on 10/27/26 (the set the enforcement views showed before an earlier release).

The federal release contains 317 rows for this table.

Record keys: agency_id, parent_agency_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `agency_id` | VARCHAR | agency id, the slug (home: federal_reference.agencies). |
| `parent_agency_id` | VARCHAR | parent: agency id, the slug. |
| `link_kind` | VARCHAR | Link kind, as recorded by the source. |
| `federal_register_parent` | VARCHAR | Federal register parent, as recorded for this relation. |
| `ecfr_parent` | VARCHAR | Ecfr parent, as recorded for this relation. |
| `cfr_heading_parent` | VARCHAR | Cfr heading parent, as recorded for this relation. |
| `parent_source` | VARCHAR | Parent source, as recorded for this relation. |
| `note` | VARCHAR | Note, as recorded for this relation. |

## agency_parents

Records for agency parents.

The federal release contains 674 rows for this table.

Record keys: agency_id, parent_agency_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `agency_id` | VARCHAR | agency id, the slug (home: federal_reference.agencies). |
| `parent_agency_id` | VARCHAR | parent: agency id, the slug. |
| `link_kind` | VARCHAR | Link kind, as recorded by the source. |
| `federal_register_parent` | VARCHAR | Federal register parent, as recorded for this relation. |
| `ecfr_parent` | VARCHAR | Ecfr parent, as recorded for this relation. |
| `cfr_heading_parent` | VARCHAR | Cfr heading parent, as recorded for this relation. |
| `parent_source` | VARCHAR | Parent source, as recorded for this relation. |
| `note` | VARCHAR | Note, as recorded for this relation. |

## agency_successors

One row per source record in agency successors.

The release contains 30 of 30 source rows (0 withheld under the reuse policy).

Record keys: agency_id, successor_agency_id. Keys are descriptive; uniqueness is checked only where the validation record states it

| Column | Type | Meaning |
| --- | --- | --- |
| `agency_id` | VARCHAR | agency id, the slug (home: federal_reference.agencies) |
| `successor_agency_id` | VARCHAR | successor: agency id, the slug |
| `position` | BIGINT | order within its parent, from 1 |

## cfr_chapter_agencies

Records for cfr chapter agencies.

The federal release contains 499 rows for this table.

Record keys: cfr_node_id, agency_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `chapter` | VARCHAR | the CFR chapter (roman numeral, or a number in a few titles). |
| `subtitle` | VARCHAR | the CFR subtitle, for a title with no chapters. |
| `part` | VARCHAR | the CFR part, where a chapter is split between agencies by part. |
| `cfr_node_id` | VARCHAR | CFR unit id whose level varies: a section, part, subpart or chapter (home: rules nodes). |
| `agency_id` | VARCHAR | agency id, the slug (home: federal_reference.agencies). |
| `role` | VARCHAR | Role, as recorded by the source. |
| `in_rules_database` | BOOLEAN | flag: in rules database (true or false; NULL where unknown). |
| `n_sections` | INTEGER | number of sections. |
| `nonreserved_sections_at_agency_build` | INTEGER | Nonreserved sections at agency build, as recorded by the source. |
| `title` | VARCHAR | Title, as recorded for this relation. |
| `basis` | VARCHAR | Basis, as recorded for this relation. |
| `issuer_source` | VARCHAR | Issuer source, as recorded for this relation. |
| `chapter_heading` | VARCHAR | Chapter heading, as recorded for this relation. |
| `agency_heading` | VARCHAR | Agency heading, as recorded for this relation. |

## column_sources

One row per field and recorded source.

The federal release contains 482 rows for this table.

Record keys: table_name, column_name. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `table_name` | VARCHAR | a typed table (penalty, linking or registry). |
| `column_name` | VARCHAR | its column. |
| `provenance_kind` | VARCHAR | Official source, shipped script or model read with a published prompt. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `script` | VARCHAR | Path to the public script used for the load or export. |
| `note` | VARCHAR | Note, as recorded for this relation. |

## designation_lists

Each row summarizes one federal designation list as of the date shown. These lists change often, so please check the official list before relying on the summary.

The federal release contains 6 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `list_code` | VARCHAR | List code, as recorded by the source. |
| `list_name` | VARCHAR | List name, as recorded by the source. |
| `list_publisher` | VARCHAR | List publisher, as recorded by the source. |
| `authorities` | VARCHAR[] | Federal statutes and regulations that govern the effect of a listing. |
| `legal_effect` | VARCHAR | What listing triggers, including the circumstances in which a license or authorization is required. |
| `entity_type_counts` | STRUCT(entity_type VARCHAR, n_entries BIGINT)[] | Number of list entries by entity type. The classification may be unavailable. |
| `program_counts` | STRUCT("program" VARCHAR, n_entries BIGINT)[] | Number of entries per recorded sanctions program. An entry can appear in several programs. |
| `as_of_date` | DATE | Date represented by these counts. |
| `list_page_url` | VARCHAR | Official page for the current list. |

## place_aliases

Records for place aliases.

The federal release contains 7,223 rows for this table.

Record keys: place_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `place_id` | VARCHAR | place id, us:place:&lt;id&gt; (home: federal_reference.places). |
| `alias` | VARCHAR | Alias, as recorded by the source. |
| `alias_kind` | VARCHAR | Alias kind, as recorded for this relation. |
| `alias_source` | VARCHAR | Alias source, as recorded for this relation. |

## place_rule_items

Records for place rule items.

The federal release contains 58,221 rows for this table.

Record keys: place_rule_id and the classification source (read_id or load_id). Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `place_rule_id` | VARCHAR | place rule id, us:pentry:... in the shapes it was loaded with (home: federal_reference.place_rules). |
| `line_printed` | VARCHAR | line as the source printed it (evidence, beside the id it resolves to where available). |
| `item_kind` | VARCHAR | Item kind, as recorded by the source. |
| `is_counted` | BOOLEAN | flag: counted (true or false; NULL where unknown). |
| `read_id` | VARCHAR | Identifier for the model read, when used. When the prompt is available this is the read directory name. |
| `quote` | VARCHAR | Quotation from the source. |
| `subject` | VARCHAR | Subject, as recorded for this relation. |
| `load_id` | VARCHAR | Source record for the rule-based classification of BLM web orders. |
| `provenance_kind` | VARCHAR | How the passage was classified. |

## place_rule_places

Records for place rule places.

The release contains 86,580 of 87,555 source rows.

Record keys: place_rule_id, place_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `place_rule_id` | VARCHAR | place rule id, us:pentry:... in the shapes it was loaded with (home: federal_reference.place_rules). |
| `place_id` | VARCHAR | place id, us:place:&lt;id&gt; (home: federal_reference.places). |
| `link_basis` | VARCHAR | Link basis, as recorded by the source. |
| `matched_text` | VARCHAR | Matched text, as recorded for this relation. |
| `link_source` | VARCHAR | Link source, as recorded for this relation. |

## place_rule_readings

Records for place rule readings.

The release contains 70,971 of 71,836 source rows.

Record keys: place_rule_id, read_cfr_section_id and the classification source (read_id or load_id). Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `place_rule_id` | VARCHAR | place rule id, us:pentry:... in the shapes it was loaded with (home: federal_reference.place_rules). |
| `has_restriction` | BOOLEAN | flag: restriction (true or false; NULL where unknown). |
| `read_cfr_section_id` | VARCHAR | read: CFR section id, us:cfr:&lt;title&gt;:&lt;section&gt;. |
| `cfr_relation` | VARCHAR | Cfr relation, as recorded by the source. |
| `n_counted_items` | BIGINT | number of counted items. |
| `n_acts` | BIGINT | number of acts. |
| `n_acts_listed` | BIGINT | number of acts listed. |
| `n_new_conduct_acts` | BIGINT | number of new conduct acts. |
| `read_id` | VARCHAR | Identifier for the model read, when used. When the prompt is available this is the read directory name. |
| `is_cfr_text` | BOOLEAN | flag: CFR text (true or false; NULL where unknown). |
| `in_headline_section` | BOOLEAN | flag: in headline section (true or false; NULL where unknown). |
| `binds` | VARCHAR | Who must comply as described in the reading. |
| `not_restriction_kind` | VARCHAR | Not restriction kind, as recorded for this relation. |
| `condition_text` | VARCHAR | Condition text, as recorded for this relation. |
| `cite_fit` | VARCHAR | Cite fit, as recorded for this relation. |
| `new_conduct_text` | VARCHAR | New conduct text, as recorded for this relation. |
| `repeats_cfr_entry` | VARCHAR | Repeats cfr entry, as recorded for this relation. |
| `load_id` | VARCHAR | Source record for the rule-based classification of BLM web orders. |
| `provenance_kind` | VARCHAR | How the passage was classified. |
| `matched_cfr_section` | VARCHAR | Exact CFR citation used to classify the BLM web passage, including any subsection. |

## place_rule_type_methods

Records for place rule type methods.

The federal release contains 3 rows for this table.

Record keys: read_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `method` | VARCHAR | how the record was derived. |
| `route` | VARCHAR | how the link was made. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `description` | VARCHAR | description text from the source. |

## place_rule_types

Records for place rule types.

The release contains 7 of 79 source rows.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `place_rule_id` | VARCHAR | place rule id, us:pentry:... in the shapes it was loaded with (home: federal_reference.place_rules). |
| `restriction_type_id` | VARCHAR | restriction type id, us:rtype:... (home: federal_reference.restriction_types). |
| `method` | VARCHAR | how the record was derived. |
| `model` | VARCHAR | Recorded model name. Some findings carry a more specific model attribution. |
| `confidence` | VARCHAR | high, medium or low. |
| `provenance_kind` | VARCHAR | how the row was made: official source, script, model read or hand fix, or several joined with " + " in the order the row passed through them. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `evidence` | VARCHAR | quote or note that supports the row. |
| `reader_agreement` | VARCHAR | Reader agreement, as recorded for this relation. |
| `is_unverified` | BOOLEAN | True if the archived prompt is unavailable and the official evidence fails to support the finding. False if the evidence supports it. Null for reads outside this check. |

## place_rules

Records for place rules.

The release contains 75,361 of 76,297 source rows.

Record keys: place_rule_id, source_id, issuing_agency_id, cfr_section_id, read_id, load_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `place_rule_id` | VARCHAR | place rule id, us:pentry:... in the shapes it was loaded with (home: federal_reference.place_rules). |
| `source_url` | VARCHAR | Public source locator when recorded. |
| `source_id` | VARCHAR | the outside dataset the row came from (enforcement sources.source_id: msha, epa_icis_fec, fjc_criminal ...). |
| `fetched_date` | DATE | Date the source records were fetched, where recorded. |
| `issuing_agency_id` | VARCHAR | issuing: agency id, the slug. |
| `cfr_section_id` | VARCHAR | CFR section id, us:cfr:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `effective_start_date` | DATE | the effective start date. |
| `effective_start_date_precision` | VARCHAR | how much of effective_start_date the source gives: day, month or year (a month or year is stored as its first day). |
| `effective_end_date` | DATE | the effective end date. |
| `provenance_kind` | VARCHAR | how the row was made: official source, script, model read or hand fix, or several joined with " + " in the order the row passed through them. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `title` | VARCHAR | Title of the rule or notice. |
| `text` | VARCHAR | Text as held from the source. |
| `place_name_printed` | VARCHAR | Place name as printed. |
| `issuing_agency_printed` | VARCHAR | Issuing agency as printed. |
| `cfr_cite_printed` | VARCHAR | Regulation citation as printed. |
| `place_basis` | VARCHAR | Place basis, as recorded for this relation. |
| `state_printed` | VARCHAR | State printed, as recorded for this relation. |
| `restriction_type` | VARCHAR | Restriction type, as recorded for this relation. |
| `source_url_kind` | VARCHAR | Whether the link opens a collection, an individual source page or an edition of a report. |

## places

Records for places.

The federal release contains 1,917 rows for this table.

Record keys: place_id, managing_agency_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `place_id` | VARCHAR | place id, us:place:&lt;id&gt; (home: federal_reference.places). |
| `name` | VARCHAR | the name as the source prints it. |
| `place_category` | VARCHAR | Place category, as recorded by the source. |
| `place_type` | VARCHAR | Place type, as recorded by the source. |
| `state` | VARCHAR | U.S. state or territory as printed (two-letter code where the source uses one). |
| `managing_agency_id` | VARCHAR | managing: agency id, the slug. |
| `source_url` | VARCHAR | Public source locator when recorded. |
| `is_site_listed` | BOOLEAN | flag: site listed (true or false; NULL where unknown). |
| `n_site_rules` | INTEGER | number of site rules. |
| `member_place_ids` | VARCHAR[] | list of member place ids. |
| `list_source` | VARCHAR | List source, as recorded for this relation. |
| `nps_unit` | JSON | Nps unit, as recorded for this relation. |

## reads

One row per model read credited in the database.

The federal release contains 12 rows for this table.

Record keys: read_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `folder` | VARCHAR | Path to the published read material. |
| `prompt_file` | VARCHAR | Path from the repository root to a prompt, or the reason the prompt is unavailable. |
| `model` | VARCHAR | Recorded model name. Some findings carry a more specific model attribution. |
| `effort` | VARCHAR | Recorded reasoning effort, when available. |
| `read_date` | DATE | the date of the read. |
| `n_items` | BIGINT | Number of items read, when recorded. Items and grading samples may have different units. |
| `grading_file` | VARCHAR | Path to the first published grading file, if available. |
| `prompt_files` | VARCHAR[] | Paths to the released prompts for this read. |
| `grading_files` | VARCHAR[] | Paths to all grading files included with the published read. |
| `pack_builders` | VARCHAR[] | Paths to the scripts that prepared the input where available. |
| `answers_files` | VARCHAR[] | Paths to saved decisions or results included with the read. |
| `prompt_sha256` | VARCHAR | SHA-256 of the published prompt text. |
| `grading_status` | VARCHAR | Whether grading exists, the read was ungraded, or the grading record is unavailable. |
| `model_details_status` | VARCHAR | Which model details or effort settings were recorded. |
| `selection_files` | VARCHAR[] | Selection files. |

## restriction_types

Records for restriction types.

The federal release contains 3,983 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `restriction_type_id` | VARCHAR | restriction type id, us:rtype:... (home: federal_reference.restriction_types). |
| `name` | VARCHAR | the name as the source prints it. |
| `parent_restriction_type_id` | VARCHAR | Parent restriction type id, as recorded by the source. |
| `level` | VARCHAR | Level, as recorded by the source. |
| `general_restriction_type_id` | VARCHAR | General restriction type id, as recorded by the source. |
| `cfr_node_id` | VARCHAR | CFR unit id whose level varies: a section, part, subpart or chapter (home: rules nodes). |
| `paragraph_id` | VARCHAR | CFR paragraph identifier. Some identifiers end in eight hexadecimal characters derived from the section identifier and normalized paragraph text. |
| `provenance_kind` | VARCHAR | how the row was made: official source, script, model read or hand fix, or several joined with " + " in the order the row passed through them. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `description` | VARCHAR | description text from the source. |

## table_sources

One row per released table or view.

The federal release contains 35 rows for this table.

Record keys: table_name. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `table_name` | VARCHAR | the table. |
| `provenance_kind` | VARCHAR | Official source, shipped script or model read with a published prompt. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `script` | VARCHAR | Path to the public script used for the load or export. |
| `note` | VARCHAR | plain words, with the script. |

## build_log

The release row gives the snapshot date and published table counts.

The federal release contains 1 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `build_number` | INTEGER | Build number for this database. |
| `build_date` | DATE | Recorded build date. |
| `what_changed` | VARCHAR | How this release uses the snapshot. |
| `row_counts` | JSON | Public table counts for the release. |

## sources

Each row gives the reuse decision and restrictions for one source.

The federal release contains 85 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `source_id` | VARCHAR | Identifier for joining records to their source. |
| `publisher` | VARCHAR | Who publishes the source. |
| `url` | VARCHAR | Publisher's page or download. |
| `reuse_status` | VARCHAR | Recorded reuse decision. |
| `terms_url` | VARCHAR | Where to read the publisher's terms. |
| `terms_read_date` | DATE | When the terms were read. |
| `use_restriction_kind` | VARCHAR | Where a restriction comes from. |
| `use_restriction_text` | VARCHAR | What use is restricted. |
| `use_restriction_cite` | VARCHAR | Citation for the restriction. |
| `use_restriction_barred_uses` | VARCHAR[] | Uses the source restricts. |
| `pointer_kind` | VARCHAR | Pointer kind, as recorded for this relation. |

## agency_structure_checks

Records for agency structure checks.

The federal release contains 752 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `agency_id` | VARCHAR | agency id (federal_reference.agencies; the agency views of the rules and enforcement databases). |
| `field` | VARCHAR | Field, as recorded for this relation. |
| `old_value` | VARCHAR | Old value, as recorded for this relation. |
| `new_value` | VARCHAR | New value, as recorded for this relation. |
| `verdict` | VARCHAR | Verdict, as recorded for this relation. |
| `basis_cite_printed` | VARCHAR | Basis cite printed, as recorded for this relation. |
| `statute_id` | VARCHAR | U.S. Code section id in the rules database (us:usc:&lt;title&gt;:&lt;section&gt;). |
| `cfr_section_id` | VARCHAR | Cfr section id, as recorded for this relation. |
| `basis_quote` | VARCHAR | Basis quote, as recorded for this relation. |
| `url` | VARCHAR | official URL. |
| `check_source_kind` | VARCHAR | Check source kind, as recorded for this relation. |
| `rule_test` | VARCHAR | Rule test, as recorded for this relation. |
| `provenance_kind` | VARCHAR | Provenance kind, as recorded for this relation. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `is_unverified` | BOOLEAN | True if the archived prompt is unavailable and the official evidence fails to support the finding. False if the evidence supports it. Null for reads outside this check. |

## id_changes

Records for id changes.

The federal release contains 104,821 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `old_id` | VARCHAR | Old id, as recorded for this relation. |
| `new_id` | VARCHAR | New id, as recorded for this relation. |
| `id_kind` | VARCHAR | Id kind, as recorded for this relation. |
| `old_name` | VARCHAR | Old name, as recorded for this relation. |
| `evidence_text` | VARCHAR | Evidence text, as recorded for this relation. |
| `note` | VARCHAR | Note, as recorded for this relation. |

## loads

One row per script load credited in the database.

The federal release contains 9 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `script` | VARCHAR | Path to the public script used for the load or export. |
| `publisher` | VARCHAR | Publisher, as recorded for this relation. |
| `dataset` | VARCHAR | the agency's dataset the row came from. |
| `source_url` | VARCHAR | Public source locator when recorded. |
| `fetched_date` | DATE | Date the source records were fetched, where recorded. |
| `source_urls` | VARCHAR[] | Public input addresses for this load. |
| `input_load_ids` | VARCHAR[] | Other loads that supplied records used by this load. |
| `input_read_ids` | VARCHAR[] | Model reads that supplied findings used by this load. |
| `input_edition` | VARCHAR | Input edition or date of the source snapshot. |
| `loader_status` | VARCHAR | Whether the original ingestion script is available. |
| `loader_scripts` | VARCHAR[] | Published scripts for the recorded loader and export. |

## local_rule_slices

Records for local rule slices.

The federal release contains 5 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `reach_group` | VARCHAR | Reach group, as recorded for this relation. |
| `sort_order` | INTEGER | Sort order, as recorded for this relation. |
| `source` | VARCHAR | who or what produced the row (a pipeline step, a model, a ruling, a dataset). |
| `n_place_rules` | BIGINT | N place rules, as recorded for this relation. |
| `n_new_conduct_acts` | HUGEINT | N new conduct acts, as recorded for this relation. |

## place_rule_counts

Records for place rule counts.

The federal release contains 23 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `source_id` | VARCHAR | Source id, as recorded for this relation. |
| `is_cfr_text` | BOOLEAN | Is cfr text, as recorded for this relation. |
| `cfr_relation` | VARCHAR | Cfr relation, as recorded for this relation. |
| `n_place_rules` | BIGINT | N place rules, as recorded for this relation. |
| `n_counted_items` | HUGEINT | N counted items, as recorded for this relation. |
| `n_acts` | HUGEINT | N acts, as recorded for this relation. |
| `n_new_conduct_acts` | HUGEINT | N new conduct acts, as recorded for this relation. |
| `n_acts_already_in_headline` | HUGEINT | N acts already in headline, as recorded for this relation. |
| `n_cfr_sections` | BIGINT | N cfr sections, as recorded for this relation. |

## place_rule_signer_gaps

Records for place rule signer gaps.

The federal release contains 1,433 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `document_id` | VARCHAR | document id: doj:&lt;uuid&gt;, cl-opinion:&lt;cluster id&gt;, pacer-docket:&lt;hash&gt;, recap-doc:&lt;docket&gt;:&lt;entry&gt;. |
| `source_group` | VARCHAR | Source group, as recorded for this relation. |
| `document_url` | VARCHAR | Document url, as recorded for this relation. |
| `not_printed_reason` | VARCHAR | Not printed reason, as recorded for this relation. |
| `looked_in` | VARCHAR | Looked in, as recorded for this relation. |
| `provenance_kind` | VARCHAR | Provenance kind, as recorded for this relation. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |

## place_rule_signers

Records for place rule signers.

The federal release contains 1,844 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `document_id` | VARCHAR | document id: doj:&lt;uuid&gt;, cl-opinion:&lt;cluster id&gt;, pacer-docket:&lt;hash&gt;, recap-doc:&lt;docket&gt;:&lt;entry&gt;. |
| `source_group` | VARCHAR | Source group, as recorded for this relation. |
| `document_url` | VARCHAR | Document url, as recorded for this relation. |
| `signer_number` | INTEGER | Signer number, as recorded for this relation. |
| `official_name_printed` | VARCHAR | Official name printed, as recorded for this relation. |
| `official_title_printed` | VARCHAR | Official title printed, as recorded for this relation. |
| `is_approving_official` | BOOLEAN | Is approving official, as recorded for this relation. |
| `signed_date_printed` | VARCHAR | Signed date printed, as recorded for this relation. |
| `signed_date` | DATE | Signed date, as recorded for this relation. |
| `signed_date_precision` | VARCHAR | Signed date precision, as recorded for this relation. |
| `where_found` | VARCHAR | Where found, as recorded for this relation. |
| `quote` | VARCHAR | Quote, as recorded for this relation. |
| `provenance_kind` | VARCHAR | Provenance kind, as recorded for this relation. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |

## standard_access_checks

Records for standard access checks.

The federal release contains 5,073 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `standard_id` | VARCHAR | Standard id, as recorded for this relation. |
| `access_status` | VARCHAR | Access status, as recorded for this relation. |
| `status_basis` | VARCHAR | Status basis, as recorded for this relation. |
| `source_url` | VARCHAR | Public source locator when recorded. |
| `checked_date` | DATE | Checked date, as recorded for this relation. |
| `provenance_kind` | VARCHAR | Provenance kind, as recorded for this relation. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |

## standard_incorporation_checks

Records for standard incorporation checks.

The federal release contains 30 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_section_id` | VARCHAR | Cfr section id, as recorded for this relation. |
| `standard_id` | VARCHAR | Standard id, as recorded for this relation. |
| `link_routes` | VARCHAR[] | Link routes, as recorded for this relation. |
| `is_incorporated` | BOOLEAN | Is incorporated, as recorded for this relation. |
| `binding` | VARCHAR | Binding, as recorded for this relation. |
| `quote` | VARCHAR | Quote, as recorded for this relation. |
| `key_basis` | VARCHAR | Key basis, as recorded for this relation. |
| `provenance_kind` | VARCHAR | Provenance kind, as recorded for this relation. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |

## standard_prices

Records for standard prices.

The federal release contains 50 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `standard_id` | VARCHAR | Standard id, as recorded for this relation. |
| `price_usd` | DOUBLE | Price usd, as recorded for this relation. |
| `price_kind` | VARCHAR | Price kind, as recorded for this relation. |
| `edition_priced` | VARCHAR | Edition priced, as recorded for this relation. |
| `is_incorporated_edition` | BOOLEAN | Is incorporated edition, as recorded for this relation. |
| `format` | VARCHAR | Format, as recorded for this relation. |
| `source_url` | VARCHAR | Public source locator when recorded. |
| `read_date` | DATE | Read date, as recorded for this relation. |
| `price_quote` | VARCHAR | Price quote, as recorded for this relation. |
| `note` | VARCHAR | Note, as recorded for this relation. |
| `provenance_kind` | VARCHAR | Provenance kind, as recorded for this relation. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |

### Older agency and place findings

When the original prompt is unavailable, we check the official quotation or a locator that supports the finding. We flag the finding when we lack that evidence.

## load_inputs

One row per public input used by a recorded load.

The federal release contains 13 rows for this table.

| Column | Type | Meaning |
| --- | --- | --- |
| `load_id` | VARCHAR | Load id. |
| `source_id` | VARCHAR | Source id. |
| `publisher` | VARCHAR | Publisher. |
| `dataset` | VARCHAR | Dataset. |
| `source_url` | VARCHAR | Source url. |
