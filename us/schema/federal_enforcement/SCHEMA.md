# Enforcement schema

Each entry gives the record type, row counts and field meanings. The companion data description gives the sources and how the records were made.

## action_case_links

one row per (agency action, court case) link: an agency action that names the docket of a federal court case.

The federal release contains 2,289 rows for this table.

Record keys: action_id, case_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `case_id` | VARCHAR | court case id, &lt;court&gt;:&lt;office&gt;:&lt;year&gt;:&lt;type&gt;:&lt;number&gt;; office - when the case number names none (home: enforcement cases). |
| `confidence` | VARCHAR | high, medium or low. |
| `link_method` | VARCHAR | Link method, as recorded for this relation. |
| `evidence` | VARCHAR | quote or note that supports the row. |

## action_datasets

One row per source record in action datasets.

The release contains 55 of 55 source rows (0 withheld under the reuse policy).

Record keys: source_id. Keys are descriptive; uniqueness is checked only where the validation record states it

| Column | Type | Meaning |
| --- | --- | --- |
| `source_id` | VARCHAR | the outside dataset the row came from (enforcement sources.source_id: msha, epa_icis_fec, fjc_criminal ...) |
| `dataset` | VARCHAR | the agency's dataset the row came from |
| `action_source_label` | VARCHAR | the label the loader wrote on the dataset's actions (an agency abbreviation, sometimes with the dataset: FDA citations, DOL WHD) |
| `fetched_date` | DATE | the day the source file was fetched |
| `n_actions` | BIGINT | number of actions |

Stored aggregate counts describe the source snapshot; they weren't recomputed after release exclusions.

## agency_actions

Records for agency actions.

The federal release contains 11,318,117 rows for this table.

Record keys: action_id, source_id, case_id, entity_id, event_id, agency_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `source_id` | VARCHAR | the outside dataset the row came from (enforcement sources.source_id: msha, epa_icis_fec, fjc_criminal ...). |
| `dataset` | VARCHAR | the agency's dataset the row came from. |
| `respondent_org` | VARCHAR | Withheld in full. |
| `state` | VARCHAR | U.S. state or territory as printed (two-letter code where the source uses one). |
| `docket_printed` | VARCHAR | Printed docket. We keep structured locators and withhold entries that can carry captions or notes. |
| `case_id` | VARCHAR | court case id, &lt;court&gt;:&lt;office&gt;:&lt;year&gt;:&lt;type&gt;:&lt;number&gt;; office - when the case number names none (home: enforcement cases). |
| `opened_date` | DATE | the opened date. |
| `opened_date_precision` | VARCHAR | how much of opened_date the source gives: day, month or year (a month or year is stored as its first day). |
| `closed_date` | DATE | the closed date. |
| `closed_date_precision` | VARCHAR | how much of closed_date the source gives: day, month or year (a month or year is stored as its first day). |
| `penalty_proposed_usd` | DOUBLE | penalty proposed, in U.S. dollars. |
| `penalty_assessed_usd` | DOUBLE | penalty assessed, in U.S. dollars. |
| `penalty_paid_usd` | DOUBLE | penalty paid, in U.S. dollars. |
| `source_url` | VARCHAR | Public source locator when recorded. |
| `is_respondent_individual` | BOOLEAN | flag: respondent individual (true or false; NULL where unknown). |
| `entity_id` | BIGINT | enforcement entity (respondent organization) id (home: enforcement entities). |
| `penalty_kind` | VARCHAR | which money fields the source gives, and so which penalty columns can be filled (proposed_assessed_paid, proposed_and_current, no_money_fields ...; penalty_definitions). |
| `redress_usd` | DOUBLE | redress, in U.S. dollars. |
| `penalty_best_usd` | DOUBLE | penalty best, in U.S. dollars. |
| `penalty_best_basis` | VARCHAR | which column penalty_best_usd was taken from: assessed, else paid, else proposed. |
| `penalty_best_year` | BIGINT | the penalty best year. |
| `penalty_best_in_2025_usd` | DOUBLE | penalty best in 2025, in U.S. dollars. |
| `event_id` | VARCHAR | event group id: rows of several sources that describe one enforcement event share it (enforcement event_group_members). |
| `is_event_primary` | BOOLEAN | flag: event primary (true or false; NULL where unknown). |
| `agency_id` | VARCHAR | agency id, the slug (home: federal_reference.agencies). |
| `action_type` | VARCHAR | Category from the source or the type of record reported by the source. |
| `case_link_method` | VARCHAR | Case link method, as recorded for this relation. |
| `case_link_confidence` | VARCHAR | Case link confidence, as recorded for this relation. |
| `source_url_kind` | VARCHAR | Whether the link opens a collection, an individual source page or an edition of a report. |
| `source_record_locator` | VARCHAR | Publisher’s record number or row in a dated publisher listing, where available. |
| `report_page` | BIGINT | Page of the source report as recorded by the loader. |
| `enforcement_classification_id` | VARCHAR | Enforcement classification id. |
| `action_number` | INTEGER | Action number within this download. Use `action_id` to join across releases. |

## agency_parent_links

pass-through view of federal_reference.agency_parent_links

The release contains 317 of 317 source rows (0 withheld under the reuse policy).

Record keys: agency_id, parent_agency_id. Keys are descriptive; uniqueness is checked only where the validation record states it

| Column | Type | Meaning |
| --- | --- | --- |
| `agency_id` | VARCHAR | agency id, the slug (home: federal_reference.agencies) |
| `parent_agency_id` | VARCHAR | parent: agency id, the slug |
| `link_kind` | VARCHAR | Link kind, as recorded by the source |


Fields left out: `cfr_heading_parent`, `ecfr_parent`, `federal_register_parent`, `note`, `parent_source`

## archive_files

one row per Internet Archive capture of an agency file this database holds (the files no longer on the agency site): the address, capture time and whether it was loaded.

The federal release contains 99 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `captured_at` | TIMESTAMP | when (date and time): captured. |
| `n_bytes` | BIGINT | number of bytes. |
| `is_loaded` | BOOLEAN | flag: loaded (true or false; NULL where unknown). |
| `series` | VARCHAR | Series, as recorded for this relation. |
| `original_url` | VARCHAR | Original url, as recorded for this relation. |
| `archive_url` | VARCHAR | Archive url, as recorded for this relation. |

## bis_details

one row per Bureau of Industry and Security export enforcement order: the order PDF and how many cites were read from it.

The federal release contains 1,128 rows for this table.

Record keys: action_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `order_date` | DATE | the order date. |
| `penalty_in_text_usd` | DOUBLE | penalty in text, in U.S. dollars. |
| `n_cfr_cites` | BIGINT | number of CFR cites. |
| `n_statute_cites` | BIGINT | number of statute cites. |
| `bis_case_number` | VARCHAR | Bis case number, as recorded for this relation. |
| `pdf_url` | VARCHAR | Pdf url, as recorded for this relation. |
| `order_kind` | VARCHAR | Order kind, as recorded for this relation. |
| `text_status` | VARCHAR | Text status, as recorded for this relation. |

## case_number_schemes

Records for case number schemes.

The federal release contains 3,975 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `court` | VARCHAR | federal district court code (FJC district code, two or three characters). |
| `case_type` | VARCHAR | cr (criminal), mj (magistrate), cv (civil). |
| `docket_year` | BIGINT | the year in the case number. |
| `n_numbers` | BIGINT | number of numbers. |
| `n_multi_office_numbers` | BIGINT | number of multi office numbers. |
| `mode` | VARCHAR | Mode, as recorded for this relation. |

## case_relevances

Records for case relevances.

The federal release contains 266,662 rows for this table.

Record keys: case_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `case_id` | VARCHAR | court case id, &lt;court&gt;:&lt;office&gt;:&lt;year&gt;:&lt;type&gt;:&lt;number&gt;; office - when the case number names none (home: enforcement cases). |
| `statute_ids` | VARCHAR[] | list of statute ids. |
| `reason` | VARCHAR | Reason, as recorded for this relation. |

## case_source_methods

one row per way a court case was found in a source (the national case index, the FJC file, PACER): the source and the day it was fetched.

The federal release contains 5 rows for this table.

Record keys: source_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `method` | VARCHAR | how the record was derived. |
| `source_id` | VARCHAR | the outside dataset the row came from (enforcement sources.source_id: msha, epa_icis_fec, fjc_criminal ...). |
| `fetched_date` | DATE | Date the source records were fetched, where recorded. |
| `source_printed` | VARCHAR | Source printed, as recorded for this relation. |

## case_sources

One row for each source record that identifies a court case. Join to cases for the district, filing year, case type and docket number. Use those details and the source office code to find the record in the Federal Judicial Center Integrated Database.

The federal release contains 7,947,831 rows for this table.

Record keys: case_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `case_id` | VARCHAR | Court case identifier. Joins to the case and its docket details. |
| `method` | VARCHAR | how the record was derived. |
| `source_office` | VARCHAR | Office code from the Federal Judicial Center record. Some courts number cases across all offices. |

## caseload_measures

Records for caseload measures.

The federal release contains 35 rows for this table.

Record keys: source_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `source_id` | VARCHAR | the outside dataset the row came from (enforcement sources.source_id: msha, epa_icis_fec, fjc_criminal ...). |
| `measure` | VARCHAR | the measure (charged, convicted, sole_fine_only, all_fine_only, conv_unknown ...). |
| `fetched_date` | DATE | Date the source records were fetched, where recorded. |
| `note` | VARCHAR | Note, as recorded for this relation. |

## cases

One row per source record in cases.

The release contains 3,381,975 of 3,381,975 source rows (0 withheld under the reuse policy).

Record keys: case_id. Keys are descriptive; uniqueness is checked only where the validation record states it

| Column | Type | Meaning |
| --- | --- | --- |
| `case_id` | VARCHAR | court case id, &lt;court&gt;:&lt;office&gt;:&lt;year&gt;:&lt;type&gt;:&lt;number&gt;; office - when the case number names none (home: enforcement cases) |
| `court` | VARCHAR | federal district court code (FJC district code, two or three characters) |
| `office` | VARCHAR | court office (division) code |
| `case_type` | VARCHAR | cr (criminal), mj (magistrate), cv (civil) .. |
| `docket_year` | BIGINT | the year in the case number |
| `docket_number` | BIGINT | the number part of the case number |
| `docket_display` | VARCHAR | the case number as courts print it (2:15-cv-05890) |
| `numbering` | VARCHAR | court or office: whether the case number is unique within the court or within one office (case_number_schemes) |
| `n_courtlistener_records` | BIGINT | number of courtlistener records |
| `is_fjc_verified` | BOOLEAN | flag: FJC verified (true or false; NULL where unknown) |
| `is_pacer_seen` | BOOLEAN | flag: pacer seen (true or false; NULL where unknown) |
| `pacer_first_seen_at` | TIMESTAMP | when (date and time): pacer first seen |

Stored aggregate counts describe the source snapshot; they weren't recomputed after release exclusions.

## cfr_cite_crosswalks

One row per source record in cfr cite crosswalks.

The release contains 41,410 of 41,410 source rows (0 withheld under the reuse policy).

Record keys: source_id, cfr_part_id, cfr_section_id. Keys are descriptive; uniqueness is checked only where the validation record states it

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_printed` | VARCHAR | CFR as the source printed it (evidence, beside the id it resolves to where available) |
| `source_id` | VARCHAR | the outside dataset the row came from (enforcement sources.source_id: msha, epa_icis_fec, fjc_criminal ...) |
| `cfr_part_id` | VARCHAR | CFR part id, us:cfr:&lt;title&gt;:&lt;part&gt; (home: rules nodes) |
| `cfr_section_id` | VARCHAR | CFR section id, us:cfr:&lt;title&gt;:&lt;section&gt; (home: rules nodes) |
| `cfr_paragraph` | VARCHAR | paragraph designation after the section, as printed |
| `method` | VARCHAR | how the record was derived |
| `n_charges` | BIGINT | number of charges |

Stored aggregate counts describe the source snapshot; they weren't recomputed after release exclusions.

## cfr_cite_successors

Records for cfr cite successors.

The federal release contains 428 rows for this table.

Record keys: cfr_section_id, cfr_successor_id, new_cfr_section_id, current_cfr_section_id, change_fr_document_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_section_id` | VARCHAR | CFR section id, us:cfr:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `cfr_successor_id` | BIGINT | Cfr successor id, as recorded by the source. |
| `change_kind` | VARCHAR | Change kind, as recorded by the source. |
| `successor_status` | VARCHAR | Successor status, as recorded by the source. |
| `new_cfr_section_id` | VARCHAR | New cfr node id, as recorded by the source. |
| `current_cfr_section_id` | VARCHAR | Current cfr node id, as recorded by the source. |
| `chain_outcome` | VARCHAR | Chain outcome, as recorded by the source. |
| `change_date` | DATE | the change date. |
| `change_fr_document_id` | VARCHAR | Federal Register document for the change. |
| `applies_after_date` | DATE | the applies after date. |
| `applies_through_date` | DATE | the applies through date. |
| `is_last_change` | BOOLEAN | flag: last change (true or false; NULL where unknown). |
| `old_paragraph` | VARCHAR | Old paragraph, as recorded for this relation. |
| `change_document_number` | VARCHAR | Change document number, as recorded for this relation. |

## cfr_part_cite_resolutions

one row per CFR part some charge cites as a part only and the rules database holds as a part node: whether the citation resolves to the part’s only section that states a duty.

The federal release contains 616 rows for this table.

Record keys: cfr_part_id, cfr_section_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_part_id` | VARCHAR | CFR part id, us:cfr:&lt;title&gt;:&lt;part&gt; (home: rules nodes). |
| `n_charges` | BIGINT | number of charges. |
| `n_sections` | BIGINT | number of sections. |
| `n_sections_read` | BIGINT | number of sections read. |
| `n_duty_sections` | BIGINT | number of duty sections. |
| `cfr_section_id` | VARCHAR | CFR section id, us:cfr:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `resolution` | VARCHAR | Resolution, as recorded for this relation. |

## charge_counts

Records for charge counts.

The federal release contains 8,211 rows for this table.

Record keys: cfr_part_id, cfr_section_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_printed` | VARCHAR | CFR as the source printed it (evidence, beside the id it resolves to where available). |
| `cfr_part_id` | VARCHAR | CFR part id, us:cfr:&lt;title&gt;:&lt;part&gt; (home: rules nodes). |
| `cfr_section_id` | VARCHAR | CFR section id, us:cfr:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `calendar_year` | BIGINT | the calendar year. |
| `n_violations` | BIGINT | number of violations. |
| `n_out_of_service` | BIGINT | number of out of service. |
| `cfr_method` | VARCHAR | how cfr_raw was resolved to rule_node_id (method_def lists the values). |

## charge_doubts

One row per charge and reason its citation is uncertain. The check compares the printed citation with the statute or regulation it appears to name. The charges aren't changed; a count reads the marks to say "up to".

The federal release contains 9,550 rows for this table.

Record keys: charge_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `charge_id` | BIGINT | the charge (charges.charge_id). |
| `doubt_kind` | VARCHAR | Doubt kind, as recorded for this relation. |

## charge_paragraphs

Records for charge paragraphs.

The federal release contains 10,596,540 rows for this table.

Record keys: charge_id, paragraph_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `charge_id` | BIGINT | charge id (home: enforcement charges). |
| `paragraph_id` | VARCHAR | CFR paragraph identifier. Some identifiers end in eight hexadecimal characters derived from the section identifier and normalized paragraph text. |
| `method` | VARCHAR | how the record was derived. |
| `paragraph_address` | VARCHAR | Paragraph address, as recorded for this relation. |

## charge_wrapper_objects

Records for charge wrapper objects.

The federal release contains 2,052,593 rows for this table.

Record keys: charge_id, wrapper_statute_id, object_charge_id, object_statute_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `charge_id` | BIGINT | charge id (home: enforcement charges). |
| `wrapper_statute_id` | VARCHAR | wrapper: U.S. Code section id, us:usc:&lt;title&gt;:&lt;section&gt;. |
| `object_charge_id` | BIGINT | Object charge id, as recorded by the source. |
| `object_statute_id` | VARCHAR | object: U.S. Code section id, us:usc:&lt;title&gt;:&lt;section&gt;. |
| `is_same_stage` | BOOLEAN | flag: same stage (true or false; NULL where unknown). |
| `is_object_felony` | BOOLEAN | Object is felony, as recorded by the source. |
| `object_statute_sub` | VARCHAR | Object statute sub, as recorded for this relation. |
| `note` | VARCHAR | Note, as recorded for this relation. |

## charges

Records for charges.

The federal release contains 21,386,007 rows for this table.

Record keys: charge_id, case_id, action_id, document_id, source_id, statute_id, cfr_part_id, cfr_section_id, count_group_id, offense_group_id, rule_version_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `charge_id` | BIGINT | charge id (home: enforcement charges). |
| `subject_kind` | VARCHAR | Subject kind, as recorded by the source. |
| `case_id` | VARCHAR | court case id, &lt;court&gt;:&lt;office&gt;:&lt;year&gt;:&lt;type&gt;:&lt;number&gt;; office - when the case number names none (home: enforcement cases). |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `document_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `source_id` | VARCHAR | the outside dataset the row came from (enforcement sources.source_id: msha, epa_icis_fec, fjc_criminal ...). |
| `stage` | VARCHAR | Stage, as recorded by the source. |
| `seq` | BIGINT | order within its parent, from 1. |
| `statute_id` | VARCHAR | U.S. Code section id, us:usc:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `statute_sub` | VARCHAR | subsection part of the cite, apart from the section. |
| `cfr_printed` | VARCHAR | CFR as the source printed it (evidence, beside the id it resolves to where available). |
| `cfr_part_id` | VARCHAR | CFR part id, us:cfr:&lt;title&gt;:&lt;part&gt; (home: rules nodes). |
| `cfr_section_id` | VARCHAR | CFR section id, us:cfr:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `cfr_paragraph` | VARCHAR | paragraph designation after the section, as printed. |
| `offense_level` | VARCHAR | Offense level, as recorded by the source. |
| `disposition_code` | VARCHAR | the FJC disposition code of the count (court charges). |
| `prison_months` | DOUBLE | the prison term the FJC record gives for the count, in months. |
| `probation_months` | DOUBLE | the probation term the FJC record gives, in months. |
| `fine_usd` | DOUBLE | fine, in U.S. dollars. |
| `charge_date` | DATE | the charge date. |
| `charge_date_precision` | VARCHAR | how much of charge_date the source gives: day, month or year (a month or year is stored as its first day). |
| `charge_date_kind` | VARCHAR | which date of the source charge_date is (inspection_date, mur_open_date, findings_end_date, decided (year) ...). |
| `count_group_id` | BIGINT | count group: the charge rows of several sources that describe one count (case, party, statute, CFR section) share it. |
| `offense_group_id` | BIGINT | offense group: the charge rows that describe one offense (case, statute, CFR section) across sources share it. |
| `link_level` | VARCHAR | how deep the charge reaches into the rules: act, part, section or paragraph (the calculation). |
| `link_basis` | VARCHAR | what link_level rests on: the cite, a part or subpart code, an act column, a family code, other. |
| `rule_version_id` | VARCHAR | CFR section version id, &lt;section id&gt;@&lt;YYYY-MM-DD&gt; (home: rules rule_versions). |
| `statute_printed` | VARCHAR | Statute printed, as recorded for this relation. |
| `statute_method` | VARCHAR | how statute_raw was resolved to statute_id (method_def lists the values). |
| `cfr_method` | VARCHAR | how cfr_raw was resolved to rule_node_id (method_def lists the values). |
| `source_rule_code` | VARCHAR | Source rule code, as recorded for this relation. |
| `charge_text` | VARCHAR | Charge text, as recorded for this relation. |
| `disposition` | VARCHAR | Outcome as the source records it. Null means the release has no outcome. |
| `penalty_text` | VARCHAR | Penalty text, as recorded for this relation. |
| `case_link_method` | VARCHAR | Case link method, as recorded for this relation. |

## cite_readings

Each row records a citation that a source document resolves. It gives the source, action, printed citation, identified statute and supporting quotation.

The federal release contains 24 rows for this table.

Record keys: source_id, action_id, statute_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `source_id` | VARCHAR | the outside dataset the row came from (enforcement sources.source_id: msha, epa_icis_fec, fjc_criminal ...). |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `statute_id` | VARCHAR | U.S. Code section id, us:usc:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `statute_sub` | VARCHAR | subsection part of the cite, apart from the section. |
| `statute_printed` | VARCHAR | Statute printed, as recorded for this relation. |
| `quote` | VARCHAR | Quote, as recorded for this relation. |

## column_sources

One row per field and recorded source.

The federal release contains 1,401 rows for this table.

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

## cpi_annual_averages

one row per calendar year: the Consumer Price Index average used to state penalties in one year's dollars.

The federal release contains 76 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `calendar_year` | BIGINT | the calendar year. |
| `cpi_u` | DOUBLE | the CPI-U annual average (Bureau of Labor Statistics, 1982-84 = 100). |
| `n_months` | BIGINT | number of months. |
| `note` | VARCHAR | Note, as recorded for this relation. |

## cpsc_nov_details

one row per Consumer Product Safety Commission letter of advice or notice of violation, as its spreadsheet row gives it.

The federal release contains 41,648 rows for this table.

Record keys: action_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `sheet_row` | BIGINT | the row of the CPSC spreadsheet. |
| `nov_date` | DATE | the nov date. |
| `nov_date_precision` | VARCHAR | how much of nov_date the source gives: day, month or year (a month or year is stored as its first day). |
| `product_name` | VARCHAR | Product name, as recorded for this relation. |
| `model_number` | VARCHAR | Model number, as recorded for this relation. |
| `violation_description` | VARCHAR | Violation description, as recorded for this relation. |
| `violation_cite_printed` | VARCHAR | Violation cite printed, as recorded for this relation. |
| `action_requested` | VARCHAR | Action requested, as recorded for this relation. |
| `firm_country` | VARCHAR | Firm country, as recorded for this relation. |

## document_agencies

Records for document agencies.

The federal release contains 40,900 rows for this table.

Record keys: document_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `document_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `position` | BIGINT | order within its parent, from 1. |
| `code` | VARCHAR | Code, as recorded for this relation. |

## document_agency_codes

one row per code of an investigating or prosecuting agency named in Justice Department press releases, with its level and agency.

The federal release contains 72 rows for this table.

Record keys: agency_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `agency_id` | VARCHAR | agency id, the slug (home: federal_reference.agencies). |
| `level` | VARCHAR | department or agency. |
| `code` | VARCHAR | Code, as recorded for this relation. |

## document_cases

One row per source record in document cases.

The release contains 1,721,134 of 1,721,134 source rows (0 withheld under the reuse policy).

Record keys: document_id, case_id. Keys are descriptive; uniqueness is checked only where the validation record states it

| Column | Type | Meaning |
| --- | --- | --- |
| `document_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name |
| `case_id` | VARCHAR | court case id, &lt;court&gt;:&lt;office&gt;:&lt;year&gt;:&lt;type&gt;:&lt;number&gt;; office - when the case number names none (home: enforcement cases) |
| `docket_printed` | VARCHAR | Docket locator kept without the caption or notes. |
| `method` | VARCHAR | how the record was derived |
| `confidence` | VARCHAR | high, medium or low |
| `n_candidates` | BIGINT | how many candidate cases an untied LIONS matter has (NULL when the matter is tied, and for other sources) |

Stored aggregate counts describe the source snapshot; they weren't recomputed after release exclusions.

## document_kinds

one row per kind of document (press_release, court_filing, opinion, docket) and the outside dataset it comes from.

The federal release contains 5 rows for this table.

Record keys: source_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `source_id` | VARCHAR | the outside dataset the row came from (enforcement sources.source_id: msha, epa_icis_fec, fjc_criminal ...). |
| `document_kind` | VARCHAR | Document kind, as recorded for this relation. |
| `source_printed` | VARCHAR | Source printed, as recorded for this relation. |

## documents

Records for documents.

The federal release contains 1,718,828 rows for this table.

Record keys: document_id, agency_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `document_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `source_url` | VARCHAR | Public source locator when recorded. |
| `document_date` | DATE | the document date. |
| `document_date_precision` | VARCHAR | how much of document_date the source gives: day, month or year (a month or year is stored as its first day). |
| `court` | VARCHAR | federal district court code (FJC district code, two or three characters). |
| `court_level` | VARCHAR | supreme, appellate or district, for court documents. |
| `stage` | VARCHAR | Stage, as recorded by the source. |
| `is_regulatory` | BOOLEAN | flag: regulatory (true or false; NULL where unknown). |
| `n_individuals` | BIGINT | number of individuals. |
| `n_organizations` | BIGINT | number of organizations. |
| `agency_id` | VARCHAR | agency id, the slug (home: federal_reference.agencies). |
| `reporter_cite` | VARCHAR | Reporter citation when recorded. |
| `document_kind` | VARCHAR | Document kind, as recorded for this relation. |

## enforcement_tier_rules

Records for enforcement tier rules.

The federal release contains 936 rows for this table.

Record keys: source_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `source_id` | VARCHAR | the outside dataset the row came from (enforcement sources.source_id: msha, epa_icis_fec, fjc_criminal ...). |
| `dataset` | VARCHAR | the agency's dataset the row came from. |
| `enforcement_tier` | VARCHAR | the enforcement classification: criminal, civil_judicial, administrative_penalty, administrative_order, warning, inspection_finding, no_violation_found, other (enforcement_tier_rules). |
| `penalty_test` | VARCHAR | which money columns must be above zero for enforcement_tier_with_penalty to apply. |
| `is_tier_settled` | BOOLEAN | true where the tier follows from the definition without judgment. |
| `source_url` | VARCHAR | Public source locator when recorded. |
| `definition_fetched_date` | DATE | the definition fetched date. |
| `record_table` | VARCHAR | Record table, as recorded for this relation. |
| `record_type` | VARCHAR | Category from the source or the type of record reported by the source. |
| `record_stage` | VARCHAR | For SNAP, match this to the decision status when looking up a rule for a case type. Other stages are as recorded. |
| `enforcement_tier_with_penalty` | VARCHAR | Enforcement tier with penalty, as recorded for this relation. |
| `tier_rule` | VARCHAR | Tier rule, as recorded for this relation. |
| `tier_basis` | VARCHAR | Tier basis, as recorded for this relation. |
| `tier_reason` | VARCHAR | Tier reason, as recorded for this relation. |
| `instrument_key` | VARCHAR | Instrument key, as recorded for this relation. |
| `source_term` | VARCHAR | Source term, as recorded for this relation. |
| `source_definition` | VARCHAR | Source definition, as recorded for this relation. |
| `source_definition_note` | VARCHAR | Source definition note, as recorded for this relation. |
| `enforcement_classification_id` | VARCHAR | Enforcement classification id. |

## entities

One row per source record in entities.

The release contains 774,444 of 774,444 source rows (0 withheld under the reuse policy).

Record keys: entity_id. Keys are descriptive; uniqueness is checked only where the validation record states it

| Column | Type | Meaning |
| --- | --- | --- |
| `entity_id` | BIGINT | enforcement entity (respondent organization) id (home: enforcement entities) |
| `entity_name` | VARCHAR | Withheld in full |
| `entity_type` | VARCHAR | firm_or_facility or vessel |
| `country` | VARCHAR | country as printed |
| `state` | VARCHAR | U.S. state or territory as printed (two-letter code where the source uses one) |
| `n_actions` | BIGINT | number of actions |
| `n_agencies` | BIGINT | number of agencies |
| `agency_names` | VARCHAR[] | the agencies whose records name the entity (LIST) |

Stored aggregate counts describe the source snapshot; they weren't recomputed after release exclusions.

## entity_identifiers

Records for entity identifiers.

The federal release contains 558,534 rows for this table.

Record keys: entity_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `entity_id` | BIGINT | enforcement entity (respondent organization) id (home: enforcement entities). |
| `id_system` | VARCHAR | Id system, as recorded for this relation. |
| `source_agency` | VARCHAR | Source agency, as recorded for this relation. |

## epa_case_details

one row per EPA enforcement case (ICIS federal enforcement and compliance data): the case fields the shared tables don't hold.

The federal release contains 137,026 rows for this table.

Record keys: action_id, icis_activity_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `icis_activity_id` | VARCHAR | Icis activity id, as recorded by the source. |
| `case_number` | VARCHAR | the case number as the agency prints it. |
| `fiscal_year` | BIGINT | the federal fiscal year (October to September) the source files the row under. |
| `region` | VARCHAR | the agency's region as printed. |
| `status_date` | DATE | the status date. |
| `federal_penalty_usd` | DOUBLE | federal penalty, in U.S. dollars. |
| `state_local_penalty_usd` | DOUBLE | state local penalty, in U.S. dollars. |
| `supplemental_project_usd` | DOUBLE | supplemental project, in U.S. dollars. |
| `compliance_action_cost_usd` | DOUBLE | compliance action cost, in U.S. dollars. |
| `federal_cost_recovery_usd` | DOUBLE | federal cost recovery, in U.S. dollars. |
| `state_local_cost_recovery_usd` | DOUBLE | state local cost recovery, in U.S. dollars. |
| `penalty_collected_usd` | DOUBLE | penalty collected, in U.S. dollars. |
| `total_penalty_assessed_usd` | DOUBLE | total penalty assessed, in U.S. dollars. |
| `n_law_sections` | BIGINT | number of law sections. |
| `referred_doj_date` | DATE | the referred Justice Department date. |
| `complaint_filed_date` | DATE | the complaint filed date. |
| `concluded_date` | DATE | the concluded date. |
| `activity_type_code` | VARCHAR | Activity type code, as recorded for this relation. |
| `status` | VARCHAR | Status, as recorded for this relation. |
| `outcome` | VARCHAR | Outcome, as recorded for this relation. |
| `doj_docket_printed` | VARCHAR | Doj docket printed, as recorded for this relation. |
| `doj_docket_kind` | VARCHAR | Doj docket kind, as recorded for this relation. |
| `regional_docket` | VARCHAR | Regional docket, as recorded for this relation. |
| `primary_statute_printed` | VARCHAR | Primary statute printed, as recorded for this relation. |

## epa_law_section_crosswalks

Records for epa law section crosswalks.

The federal release contains 373 rows for this table.

Record keys: statute_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `statute_id` | VARCHAR | U.S. Code section id, us:usc:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `cfr_part_printed` | VARCHAR | CFR part as the source printed it (evidence, beside the id it resolves to where available). |
| `n_charges` | BIGINT | number of charges. |
| `statute_code` | VARCHAR | Statute code, as recorded for this relation. |
| `law_section_code` | VARCHAR | Law section code, as recorded for this relation. |
| `law_section_description` | VARCHAR | Law section description, as recorded for this relation. |
| `usc_title` | VARCHAR | Usc title, as recorded for this relation. |
| `usc_section` | VARCHAR | Usc section, as recorded for this relation. |
| `usc_sub` | VARCHAR | Usc sub, as recorded for this relation. |
| `statute_method` | VARCHAR | how statute_raw was resolved to statute_id (method_def lists the values). |
| `crosswalk_rule` | VARCHAR | Crosswalk rule, as recorded for this relation. |

## event_group_members

Records for event group members.

The release contains 7,994 of 11,263 source rows.

Record keys: event_id, member_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `event_id` | VARCHAR | event group id: rows of several sources that describe one enforcement event share it (enforcement event_group_members). |
| `member_id` | VARCHAR | the member row's id. |
| `is_primary` | BOOLEAN | flag: primary (true or false; NULL where unknown). |
| `rule` | VARCHAR | the rule that grouped the rows (noaa_same_case_number, fda_letter_list_to_api ...). |
| `member_kind` | VARCHAR | what kind of row the member is (agency action, document, case_index, an FDA letter list row ...). |
| `member_source` | VARCHAR | Member source, as recorded for this relation. |
| `evidence` | VARCHAR | quote or note that supports the row. |

## fdic_orders

one row per FDIC enforcement decision or order on orders.fdic.gov.

The federal release contains 10,818 rows for this table.

Record keys: action_id, fdic_document_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `fdic_document_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `category` | VARCHAR | the FDIC category. |
| `role` | VARCHAR | not an enforcement act (a termination, withdrawal, dismissal or modification); NULL otherwise. |
| `issued_date` | DATE | the issued date. |
| `terminated_date` | DATE | the terminated date. |
| `n_respondents` | BIGINT | number of respondents. |
| `civil_money_penalty_usd` | DOUBLE | civil money penalty, in U.S. dollars. |
| `restitution_usd` | DOUBLE | restitution, in U.S. dollars. |
| `n_rows_merged` | BIGINT | number of rows merged. |
| `n_map_cites` | BIGINT | number of map cites. |
| `n_pdf_cites` | BIGINT | number of pdf cites. |
| `pdf_http_status` | BIGINT | the HTTP status of the order file when fetched (0: no answer). |
| `n_pdf_bytes` | BIGINT | number of pdf bytes. |
| `order_title` | VARCHAR | Order title, as recorded for this relation. |
| `action_type` | VARCHAR | Action type, as recorded for this relation. |
| `dockets` | VARCHAR[] | Dockets, as recorded for this relation. |
| `docket_suffixes` | VARCHAR | Docket suffixes, as recorded for this relation. |
| `bank_city` | VARCHAR | Bank city, as recorded for this relation. |
| `bank_state` | VARCHAR | Bank state, as recorded for this relation. |
| `file_url` | VARCHAR | File url, as recorded for this relation. |
| `other_file_urls` | VARCHAR | Other file urls, as recorded for this relation. |
| `pdf_kind` | VARCHAR | Pdf kind, as recorded for this relation. |

## fec_mur_details

one row per Federal Election Commission Matter Under Review: the fields the shared tables don't hold.

The federal release contains 7,670 rows for this table.

Record keys: action_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `n_respondents` | BIGINT | number of respondents. |
| `has_knowing_willful_mention` | BOOLEAN | flag: knowing willful mention (true or false; NULL where unknown). |
| `n_documents` | BIGINT | number of documents. |
| `mur_type` | VARCHAR | Mur type, as recorded for this relation. |
| `outcome` | VARCHAR | Outcome, as recorded for this relation. |
| `document_urls` | VARCHAR[] | Document urls, as recorded for this relation. |

## fec_mur_respondents

one row per (Matter Under Review, respondent) from the openFEC legal search.

The federal release contains 36,167 rows for this table.

Record keys: action_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `is_respondent_individual` | BOOLEAN | flag: respondent individual (true or false; NULL where unknown). |
| `penalty_usd` | DOUBLE | penalty, in U.S. dollars. |
| `is_penalty_counted` | BOOLEAN | flag: penalty counted (true or false; NULL where unknown). |
| `disposition` | VARCHAR | Outcome as the source records it. Null means the release has no outcome. |

## ferc_actions

one row per Federal Energy Regulatory Commission civil penalty action on its enforcement list.

The federal release contains 185 rows for this table.

Record keys: action_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `docket` | VARCHAR | the docket number as printed. |
| `order_date` | DATE | the order date. |
| `closed_date` | DATE | the closed date. |
| `civil_penalty_text_total_usd` | DOUBLE | civil penalty text total, in U.S. dollars. |
| `civil_penalty_usd` | DOUBLE | civil penalty, in U.S. dollars. |
| `disgorgement_text_total_usd` | DOUBLE | disgorgement text total, in U.S. dollars. |
| `other_payment_text_total_usd` | DOUBLE | other payment text total, in U.S. dollars. |
| `unclassified_amount_total_usd` | DOUBLE | unclassified amount total, in U.S. dollars. |
| `has_cfr_named` | BOOLEAN | flag: CFR named (true or false; NULL where unknown). |
| `has_statute_named` | BOOLEAN | flag: statute named (true or false; NULL where unknown). |
| `has_reliability_standard_named` | BOOLEAN | flag: reliability standard named (true or false; NULL where unknown). |
| `has_tariff_named` | BOOLEAN | flag: tariff named (true or false; NULL where unknown). |
| `has_other_text_named` | BOOLEAN | flag: other text named (true or false; NULL where unknown). |
| `in_list_of_2026` | BOOLEAN | flag: in list of 2026 (true or false; NULL where unknown). |
| `n_rows_merged` | BIGINT | number of rows merged. |
| `action_key` | VARCHAR | Action key, as recorded for this relation. |
| `subject` | VARCHAR | Subject, as recorded for this relation. |
| `order_cites` | VARCHAR[] | Order cites, as recorded for this relation. |
| `sanctions_text` | VARCHAR | Sanctions text, as recorded for this relation. |
| `findings_text` | VARCHAR | Findings text, as recorded for this relation. |

## ferc_cite_bases

one row per (FERC action, cited rule or tariff): what the violation rests on.

The federal release contains 317 rows for this table.

Record keys: charge_id, action_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `charge_id` | BIGINT | charge id (home: enforcement charges). |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `seq` | BIGINT | order within its parent, from 1. |
| `cite_text` | VARCHAR | Cite text, as recorded for this relation. |
| `basis` | VARCHAR | Basis, as recorded for this relation. |

## ferc_procedure_cites

one row per (FERC action, procedural cite): procedural citations.

The federal release contains 29 rows for this table.

Record keys: action_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `cite_text` | VARCHAR | Cite text, as recorded for this relation. |

## fmcsa_cases

one row per Federal Motor Carrier Safety Administration closed enforcement case (the yearly closed-case workbooks).

The federal release contains 58,476 rows for this table.

Record keys: action_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `fiscal_year` | BIGINT | the federal fiscal year (October to September) the source files the row under. |
| `case_number` | VARCHAR | the case number as the agency prints it. |
| `state` | VARCHAR | U.S. state or territory as printed (two-letter code where the source uses one). |
| `country` | VARCHAR | country as printed. |
| `closed_date` | DATE | the closed date. |
| `settled_usd` | DOUBLE | settled, in U.S. dollars. |
| `n_sections` | BIGINT | number of sections. |
| `n_cfr_cites` | BIGINT | number of CFR cites. |
| `n_other_cites` | BIGINT | number of other cites. |
| `is_dot_number_invalid` | BOOLEAN | flag: dot number invalid (true or false; NULL where unknown). |
| `sheet_row` | BIGINT | the row of the workbook. |
| `city` | VARCHAR | City, as recorded for this relation. |
| `subject_type` | VARCHAR | Subject type, as recorded for this relation. |
| `sections_printed` | VARCHAR | Sections printed, as recorded for this relation. |

## fmcsa_closed_case_summaries

one row per (fiscal year, subject type) of FMCSA's closed-case summary: cases and amounts as published.

The federal release contains 105 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `fiscal_year` | BIGINT | the federal fiscal year (October to September) the source files the row under. |
| `n_cases` | BIGINT | number of cases. |
| `settled_usd` | DOUBLE | settled, in U.S. dollars. |
| `is_total` | BOOLEAN | flag: total (true or false; NULL where unknown). |
| `snapshot_date` | DATE | the snapshot date. |
| `subject_type` | VARCHAR | Subject type, as recorded for this relation. |

## fra_case_links

One row per railroad case and mapped legal target; the family code establishes a part-level link.

The release contains 159,615 of 159,615 source rows (0 withheld under the reuse policy).

Record keys: action_id with link_kind and the target identifier

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Opaque action identifier; joins to agency actions |
| `family_code` | VARCHAR | Violation-family code printed in the report |
| `link_kind` | VARCHAR | Kind of legal provision reached by the family-code mapping |
| `target_printed` | VARCHAR | Legal citation printed in the family-code mapping |
| `cfr_part_id` | VARCHAR | Code of Federal Regulations part identifier |
| `statute_id` | VARCHAR | U.S. Code section identifier |
| `confidence` | VARCHAR | Confidence assigned to the family-code mapping |

The case joins to the report URL and PDF page citation in agency actions. Respondent names and free text are withheld.

## fra_cases

One row per railroad case in an annual enforcement report.

The federal release contains 63,231 rows for this table.

Record keys: action_id

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Opaque action identifier; joins to agency actions. |
| `fiscal_year` | BIGINT | Fiscal year of the annual report. |
| `report_page` | BIGINT | PDF page number recorded by the report parser; starts at one. |
| `case_year` | BIGINT | Year printed in the railroad case identifier. |
| `case_number` | VARCHAR | Case number as parsed from the annual report. |
| `family_code` | VARCHAR | Violation-family code printed in the report. |
| `family_name` | VARCHAR | Violation-family description from the report legend. |
| `case_no` | VARCHAR | Withheld in full. |
| `n_violations` | BIGINT | Number of violations stated for the case. |
| `proposed_penalty_usd` | DOUBLE | Proposed civil penalty in U.S. dollars. |
| `claim_usd` | DOUBLE | Claim amount in U.S. dollars. |
| `settlement_usd` | DOUBLE | Settlement amount in U.S. dollars. |
| `settlement_date` | DATE | Recorded settlement date. |
| `termination_status` | VARCHAR | Termination status printed in the report, or null. |
| `is_paired_by_order` | BOOLEAN | Whether the parser paired the record with an order. |
| `is_in_other_fiscal_year` | BOOLEAN | Whether the report also identifies the case in another fiscal year. |
| `is_individual_case` | BOOLEAN | Whether the source identifies the respondent as an individual. |
| `comment` | VARCHAR | Comment, as recorded for this relation. |

## fsis_admin_actions

one row per Food Safety and Inspection Service administrative action against an establishment in the quarterly enforcement reports.

The federal release contains 7,304 rows for this table.

Record keys: action_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `noie_date` | DATE | the noie date. |
| `deferral_date` | DATE | the deferral date. |
| `suspension_effective_date` | DATE | the suspension effective date. |
| `suspension_abeyance_date` | DATE | the suspension abeyance date. |
| `closure_letter_of_warning_date` | DATE | the closure letter of warning date. |
| `n_reports` | BIGINT | number of reports. |
| `report_table` | BIGINT | the report table the row is from. |
| `location` | VARCHAR | Location, as recorded for this relation. |
| `establishment_size` | VARCHAR | Establishment size, as recorded for this relation. |
| `basis_marks` | VARCHAR | Basis marks, as recorded for this relation. |
| `report_note` | VARCHAR | Report note, as recorded for this relation. |
| `first_report_quarter` | VARCHAR | First report quarter, as recorded for this relation. |
| `last_report_quarter` | VARCHAR | Last report quarter, as recorded for this relation. |

## fsis_basis_codes

one row per basis code of the FSIS reports, with the CFR level it points to.

The federal release contains 6 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `level` | VARCHAR | section, part or text: how far the code reaches into the CFR. |
| `cfr_node_ids` | VARCHAR[] | list of CFR node ids. |
| `basis_code` | VARCHAR | Basis code, as recorded for this relation. |
| `meaning` | VARCHAR | Meaning, as recorded for this relation. |
| `charge_level_printed` | VARCHAR | Charge level printed, as recorded for this relation. |
| `cfr_method` | VARCHAR | how cfr_raw was resolved to rule_node_id (method_def lists the values). |
| `evidence_in_rules_of_practice` | VARCHAR | Evidence in rules of practice, as recorded for this relation. |
| `sections_in_rules_printed` | VARCHAR | Sections in rules printed, as recorded for this relation. |

## fsis_court_actions

one row per FSIS civil or criminal court action in the quarterly enforcement reports.

The federal release contains 469 rows for this table.

Record keys: action_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `n_reports` | BIGINT | number of reports. |
| `report_table` | VARCHAR | Report table, as recorded for this relation. |
| `location` | VARCHAR | Location, as recorded for this relation. |
| `summary` | VARCHAR | Summary, as recorded for this relation. |
| `dates_by_event` | JSON | Dates by event, as recorded for this relation. |
| `first_report_quarter` | VARCHAR | First report quarter, as recorded for this relation. |
| `last_report_quarter` | VARCHAR | Last report quarter, as recorded for this relation. |

## fsis_notices

one row per FSIS notice of warning or similar notice in the quarterly enforcement reports.

The federal release contains 19,048 rows for this table.

Record keys: action_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `state` | VARCHAR | U.S. state or territory as printed (two-letter code where the source uses one). |
| `notice_date` | DATE | the notice date. |
| `n_reports` | BIGINT | number of reports. |
| `report_table` | VARCHAR | Report table, as recorded for this relation. |
| `city` | VARCHAR | City, as recorded for this relation. |
| `first_report_quarter` | VARCHAR | First report quarter, as recorded for this relation. |
| `last_report_quarter` | VARCHAR | Last report quarter, as recorded for this relation. |

## magistrate_case_links

Records for magistrate case links.

The federal release contains 610,726 rows for this table.

Record keys: criminal_case_id, magistrate_case_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `criminal_case_id` | VARCHAR | criminal: court case id, &lt;court&gt;:&lt;office&gt;:&lt;year&gt;:&lt;type&gt;:&lt;number&gt;; office - when the case number names none. |
| `magistrate_case_id` | VARCHAR | magistrate: court case id, &lt;court&gt;:&lt;office&gt;:&lt;year&gt;:&lt;type&gt;:&lt;number&gt;; office - when the case number names none. |
| `court` | VARCHAR | federal district court code (FJC district code, two or three characters). |
| `office` | VARCHAR | court office (division) code. |
| `magistrate_docket_printed` | VARCHAR | Magistrate docket printed, as recorded for this relation. |

## msha_details

one row per Mine Safety and Health Administration citation or order: the MSHA fields the shared tables don't hold.

The federal release contains 3,106,828 rows for this table.

Record keys: action_id, mine_id, violator_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `mine_id` | VARCHAR | Mine id, as recorded by the source. |
| `violator_id` | VARCHAR | Violator id, as recorded by the source. |
| `violator_type` | VARCHAR | Operator or Contractor. |
| `is_significant_and_substantial` | BOOLEAN | flag: significant and substantial (true or false; NULL where unknown). |
| `n_affected` | BIGINT | number of affected. |
| `assessment_case_number` | VARCHAR | the assessment case number. |
| `assessment_type` | VARCHAR | Regular, Special or Single. |
| `assessment_status` | VARCHAR | the assessment status (Printed, Received, Closed ...). |
| `assessment_status_date` | DATE | the assessment status date. |
| `proposed_penalty_usd` | DOUBLE | proposed penalty, in U.S. dollars. |
| `current_assessment_usd` | DOUBLE | current assessment, in U.S. dollars. |
| `paid_usd` | DOUBLE | paid, in U.S. dollars. |
| `docket_original_penalty_usd` | DOUBLE | docket original penalty, in U.S. dollars. |
| `docket_decision_penalty_usd` | DOUBLE | docket decision penalty, in U.S. dollars. |
| `n_docket_rows` | BIGINT | number of docket rows. |
| `is_contested` | BOOLEAN | flag: contested (true or false; NULL where unknown). |
| `mine_state` | VARCHAR | Mine state, as recorded for this relation. |
| `mine_type` | VARCHAR | Mine type, as recorded for this relation. |
| `coal_metal` | VARCHAR | Coal metal, as recorded for this relation. |
| `negligence` | VARCHAR | Negligence, as recorded for this relation. |
| `likelihood` | VARCHAR | Likelihood, as recorded for this relation. |
| `injury_illness` | VARCHAR | Injury illness, as recorded for this relation. |
| `section_of_act` | VARCHAR | Section of act, as recorded for this relation. |
| `docket_decision_type` | VARCHAR | Docket decision type, as recorded for this relation. |

## nhtsa_cite_roles

one row per (NHTSA consent order, cite): what role the cite plays in the order.

The federal release contains 200 rows for this table.

Record keys: charge_id, action_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `charge_id` | BIGINT | charge id (home: enforcement charges). |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `seq` | BIGINT | order within its parent, from 1. |
| `role` | VARCHAR | duty_described, violation_alleged, authority or performance_context. |
| `cite_printed` | VARCHAR | Cite printed, as recorded for this relation. |
| `paragraphs` | VARCHAR[] | Paragraphs, as recorded for this relation. |

## nhtsa_orders

one row per NHTSA consent order held.

The federal release contains 13 rows for this table.

Record keys: action_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `order_date` | DATE | the order date. |
| `total_penalty_usd` | DOUBLE | total penalty, in U.S. dollars. |
| `paid_up_front_usd` | DOUBLE | paid up front, in U.S. dollars. |
| `deferred_or_contingent_usd` | DOUBLE | deferred or contingent, in U.S. dollars. |
| `performance_obligation_usd` | DOUBLE | performance obligation, in U.S. dollars. |
| `term` | VARCHAR | how long the order runs. |
| `is_parts_sum_equal` | BOOLEAN | flag: parts sum equal (true or false; NULL where unknown). |
| `query_number` | VARCHAR | Query number, as recorded for this relation. |
| `recall_numbers` | VARCHAR[] | Recall numbers, as recorded for this relation. |
| `order_date_kind` | VARCHAR | Order date kind, as recorded for this relation. |
| `order_date_note` | VARCHAR | Order date note, as recorded for this relation. |
| `penalty_note` | VARCHAR | Penalty note, as recorded for this relation. |
| `admission` | VARCHAR | Admission, as recorded for this relation. |
| `document_kind` | VARCHAR | Document kind, as recorded for this relation. |
| `performance_obligations_brief` | VARCHAR | Performance obligations brief, as recorded for this relation. |

## noaa_cases

one row per NOAA enforcement case (charged or resolved) in its monthly or periodic civil administrative reports.

The federal release contains 3,890 rows for this table.

Record keys: action_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `case_number` | VARCHAR | the case number as the agency prints it. |
| `stage` | VARCHAR | charged or resolved. |
| `region` | VARCHAR | the agency's region as printed. |
| `nova_usd` | DOUBLE | nova, in U.S. dollars. |
| `settlement_usd` | DOUBLE | settlement, in U.S. dollars. |
| `amended_amount_usd` | DOUBLE | amended amount, in U.S. dollars. |
| `has_written_warning` | BOOLEAN | flag: written warning (true or false; NULL where unknown). |
| `has_nops` | BOOLEAN | flag: nops (true or false; NULL where unknown). |
| `report_period` | VARCHAR | Report period, as recorded for this relation. |
| `statutes_named_printed` | VARCHAR | Statutes named printed, as recorded for this relation. |
| `conduct` | VARCHAR | Conduct, as recorded for this relation. |
| `outcome` | VARCHAR | Outcome, as recorded for this relation. |
| `case_group` | VARCHAR | Case group, as recorded for this relation. |

## noaa_statute_maps

one row per statute name NOAA reports print: the U.S. Code section it maps to.

The federal release contains 16 rows for this table.

Record keys: statute_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `statute_id` | VARCHAR | U.S. Code section id, us:usc:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `n_actions_naming_it` | BIGINT | number of actions naming it. |
| `statute_named` | VARCHAR | Statute named, as recorded for this relation. |
| `statute_printed` | VARCHAR | Statute printed, as recorded for this relation. |
| `statute_kind` | VARCHAR | Statute kind, as recorded for this relation. |
| `rules_text_start` | VARCHAR | Rules text start, as recorded for this relation. |
| `basis` | VARCHAR | Basis, as recorded for this relation. |

## nrc_actions

one row per Nuclear Regulatory Commission significant enforcement action on its list.

The federal release contains 236 rows for this table.

Record keys: action_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `category` | VARCHAR | reactor, materials, individual or non-licensee. |
| `calendar_year` | BIGINT | the calendar year. |
| `severity` | VARCHAR | the severity level printed (I to IV). |
| `color` | VARCHAR | the significance color (white, yellow ...). |
| `penalty_total_usd` | DOUBLE | penalty total, in U.S. dollars. |
| `letter_http_status` | INTEGER | the HTTP status of the letter when fetched. |
| `n_page_cites` | BIGINT | number of page cites. |
| `n_letter_cfr` | BIGINT | number of letter CFR. |
| `n_letter_aea` | BIGINT | number of letter aea. |
| `is_individual` | BOOLEAN | flag: individual (true or false; NULL where unknown). |
| `n_letter_chars` | BIGINT | number of letter chars. |
| `ea_numbers` | VARCHAR[] | Ea numbers, as recorded for this relation. |
| `id_printed` | VARCHAR | Id printed, as recorded for this relation. |
| `forms` | VARCHAR[] | Forms, as recorded for this relation. |
| `penalty_amounts_printed` | VARCHAR | Penalty amounts printed, as recorded for this relation. |
| `other_amounts_printed` | VARCHAR | Other amounts printed, as recorded for this relation. |
| `page_url` | VARCHAR | Page url, as recorded for this relation. |
| `letter_url` | VARCHAR | Letter url, as recorded for this relation. |
| `letter_note` | VARCHAR | Letter note, as recorded for this relation. |
| `letter_accession` | VARCHAR | Letter accession, as recorded for this relation. |
| `letter_document_types` | VARCHAR[] | Letter document types, as recorded for this relation. |
| `letter_cfr_printed` | VARCHAR[] | Letter cfr printed, as recorded for this relation. |
| `procedural_cites_printed` | VARCHAR[] | Procedural cites printed, as recorded for this relation. |
| `letter_usc_printed` | VARCHAR[] | Letter usc printed, as recorded for this relation. |
| `letter_aea_sections` | VARCHAR[] | Letter aea sections, as recorded for this relation. |
| `letter_severity` | VARCHAR | Letter severity, as recorded for this relation. |
| `letter_color` | VARCHAR | Letter color, as recorded for this relation. |
| `letter_penalties_printed` | VARCHAR | Letter penalties printed, as recorded for this relation. |
| `penalty_basis` | VARCHAR | Penalty basis, as recorded for this relation. |
| `other_named_cites_printed` | VARCHAR[] | Other named cites printed, as recorded for this relation. |

## nrc_search_actions

one row per NRC enforcement action found by the ADAMS search, not on the significant actions list.

The federal release contains 110 rows for this table.

Record keys: action_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `category` | VARCHAR | reactor, materials or other, individual. |
| `calendar_year` | BIGINT | the calendar year. |
| `severity` | VARCHAR | the severity level. |
| `color` | VARCHAR | the significance color. |
| `penalty_total_usd` | DOUBLE | penalty total, in U.S. dollars. |
| `letter_http_status` | BIGINT | the HTTP status of the letter. |
| `n_page_cites` | BIGINT | number of page cites. |
| `n_letter_cfr` | BIGINT | number of letter CFR. |
| `n_letter_aea` | BIGINT | number of letter aea. |
| `is_individual` | BOOLEAN | flag: individual (true or false; NULL where unknown). |
| `n_letter_chars` | BIGINT | number of letter chars. |
| `document_date` | DATE | the document date. |
| `is_category_inferred` | BOOLEAN | flag: category inferred (true or false; NULL where unknown). |
| `ea_numbers` | VARCHAR[] | Ea numbers, as recorded for this relation. |
| `forms` | VARCHAR[] | Forms, as recorded for this relation. |
| `letter_url` | VARCHAR | Letter url, as recorded for this relation. |
| `letter_accession` | VARCHAR | Letter accession, as recorded for this relation. |
| `letter_document_types` | VARCHAR[] | Letter document types, as recorded for this relation. |
| `letter_cfr_printed` | VARCHAR[] | Letter cfr printed, as recorded for this relation. |
| `procedural_cites_printed` | VARCHAR[] | Procedural cites printed, as recorded for this relation. |
| `letter_usc_printed` | VARCHAR[] | Letter usc printed, as recorded for this relation. |
| `letter_aea_sections` | VARCHAR[] | Letter aea sections, as recorded for this relation. |
| `letter_severity` | VARCHAR | Letter severity, as recorded for this relation. |
| `letter_color` | VARCHAR | Letter color, as recorded for this relation. |
| `letter_penalties_printed` | VARCHAR | Letter penalties printed, as recorded for this relation. |
| `penalty_basis` | VARCHAR | Penalty basis, as recorded for this relation. |
| `other_named_cites_printed` | VARCHAR[] | Other named cites printed, as recorded for this relation. |
| `document_kind` | VARCHAR | Document kind, as recorded for this relation. |
| `other_letters_same_ea` | VARCHAR | Other letters same ea, as recorded for this relation. |

## ofac_details

one row per Office of Foreign Assets Control enforcement action: the action document and how many cites were read from it.

The federal release contains 1,067 rows for this table.

Record keys: action_id, media_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `media_id` | VARCHAR | Media id, as recorded by the source. |
| `release_date` | DATE | the release date. |
| `n_penalties` | BIGINT | number of penalties. |
| `amount_usd` | DOUBLE | amount, in U.S. dollars. |
| `n_pdf_rows_sharing` | BIGINT | number of pdf rows sharing. |
| `n_cfr_cites` | BIGINT | number of CFR cites. |
| `n_statute_cites` | BIGINT | number of statute cites. |
| `release_date_note` | VARCHAR | Release date note, as recorded for this relation. |
| `release_kind` | VARCHAR | Release kind, as recorded for this relation. |
| `text_status` | VARCHAR | Text status, as recorded for this relation. |

## opinion_links

Records for opinion links.

The federal release contains 4,365 rows for this table.

Record keys: document_id, statute_id, cfr_section_id, read_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `document_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `statute_id` | VARCHAR | U.S. Code section id, us:usc:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `cfr_section_id` | VARCHAR | CFR section id, us:cfr:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `link_route` | VARCHAR | which read made the link: caselaw_holding, caselaw_candidate, cited_in_criminal_opinion, site_panel. |
| `link_kind` | VARCHAR | what the opinion does with the provision: crime, mental state, challenge, cited. |
| `target_kind` | VARCHAR | statute or rule. |
| `position` | INTEGER | order within its parent, from 1. |
| `is_agreeing_with_registry` | BOOLEAN | flag: agreeing with registry (true or false; NULL where unknown). |
| `is_quote_verified` | BOOLEAN | flag: quote verified (true or false; NULL where unknown). |
| `is_quote_scrubbed_of_party_names` | BOOLEAN | flag: quote scrubbed of party names (true or false; NULL where unknown). |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `match_basis` | VARCHAR | how the opinion identifies the cited law. |
| `target_printed` | VARCHAR | Target printed, as recorded for this relation. |
| `relevance` | VARCHAR | Relevance, as recorded for this relation. |
| `cfr_cited_printed` | VARCHAR | Cfr cited printed, as recorded for this relation. |
| `outcome` | VARCHAR | Outcome, as recorded for this relation. |
| `challenge_type` | VARCHAR | Challenge type, as recorded for this relation. |
| `holding_or_dicta` | VARCHAR | Holding or dicta, as recorded for this relation. |
| `printed_with_link` | STRUCT(url VARCHAR, caption VARCHAR, cite VARCHAR, published VARCHAR, "year" VARCHAR, court VARCHAR) | Printed citation, caption, court, year and publisher link with private-party names withheld. |
| `holding_or_dicta_as_read` | VARCHAR | Holding or dicta as read, as recorded for this relation. |
| `mention_location` | VARCHAR | Mention location, as recorded for this relation. |
| `link_strength` | VARCHAR | Link strength, as recorded for this relation. |
| `holding` | VARCHAR | Summary of the holding, with names withheld. |
| `quote` | VARCHAR | Words recorded by the read in support of the link, with names withheld. |
| `evidence` | VARCHAR | Words from the official text or supporting material recorded by the read. |
| `question` | VARCHAR | Question. |

## opinion_panels

Records for opinion panels.

The federal release contains 979 rows for this table.

Record keys: statute_id, cfr_section_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `statute_id` | VARCHAR | U.S. Code section id, us:usc:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `cfr_section_id` | VARCHAR | CFR section id, us:cfr:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `n_appellate_opinions` | INTEGER | number of appellate opinions. |
| `n_criminal_opinions` | INTEGER | number of criminal opinions. |
| `cite_printed` | VARCHAR | Cite printed, as recorded for this relation. |
| `panel_key` | VARCHAR | Panel key, as recorded for this relation. |
| `coverage` | VARCHAR | Coverage, as recorded for this relation. |

## opinions

Records for opinions.

The federal release contains 1,563 rows for this table.

Record keys: document_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `document_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `court_printed` | VARCHAR | court as the source printed it (evidence, beside the id it resolves to where available). |
| `court_level` | VARCHAR | supreme, appellate or district. |
| `decision_year` | INTEGER | the decision year. |
| `is_published` | BOOLEAN | flag: published (true or false; NULL where unknown). |
| `is_criminal_case` | BOOLEAN | flag: criminal case (true or false; NULL where unknown). |
| `n_cited_by` | INTEGER | number of cited by. |
| `source_url` | VARCHAR | Public source locator when recorded. |
| `cite_printed` | VARCHAR | Government parties retained. Private-party names are withheld. |
| `caption` | VARCHAR | Government parties retained. Private-party names are withheld. |
| `opinion_locator` | VARCHAR | CourtListener numeric opinion identifier. |

## penalty_owners

One row per source record in penalty owners.

The release contains 635 of 635 source rows (0 withheld under the reuse policy).

Record keys: owner_id, penalty_statute_id. Keys are descriptive; uniqueness is checked only where the validation record states it

| Column | Type | Meaning |
| --- | --- | --- |
| `owner_id` | VARCHAR | the offense (offense_id) or section (statute_id) that owns a penalty target |
| `owner_level` | VARCHAR | offense or section |
| `penalty_statute_id` | VARCHAR | penalty: U.S. Code section id, us:usc:&lt;title&gt;:&lt;section&gt; |

## phmsa_cases

one row per Pipeline and Hazardous Materials Safety Administration pipeline enforcement case.

The federal release contains 5,089 rows for this table.

Record keys: action_id, phmsa_operator_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `cpf_number` | VARCHAR | the CPF case number. |
| `phmsa_operator_id` | VARCHAR | the operator id. |
| `region` | VARCHAR | the agency's region as printed. |
| `pipeline_type` | VARCHAR | the pipeline type. |
| `how_discovered` | VARCHAR | how the violation was found (inspection program, incident ...). |
| `case_type` | VARCHAR | cr (criminal), mj (magistrate), cv (civil). |
| `proposed_penalty_usd` | DOUBLE | proposed penalty, in U.S. dollars. |
| `assessed_penalty_usd` | DOUBLE | assessed penalty, in U.S. dollars. |
| `collected_penalty_usd` | DOUBLE | collected penalty, in U.S. dollars. |
| `case_status` | VARCHAR | OPEN or CLOSED. |
| `latest_order_type` | VARCHAR | the latest order. |
| `opened_date` | DATE | the opened date. |
| `latest_order_date` | DATE | the latest order date. |
| `closed_date` | DATE | the closed date. |
| `notice_sent_date` | DATE | the notice sent date. |
| `operator_response_date` | DATE | the operator response date. |
| `operator_request_hearing_date` | DATE | the operator request hearing date. |
| `hearing_date` | DATE | the hearing date. |
| `final_order_date` | DATE | the final order date. |
| `petition_for_reconsideration_date` | DATE | the petition for reconsideration date. |
| `decision_on_petition_date` | DATE | the decision on petition date. |
| `consent_order_date` | DATE | the consent order date. |
| `corrective_action_order_date` | DATE | the corrective action order date. |
| `order_direct_amendment_date` | DATE | the order direct amendment date. |
| `safety_order_date` | DATE | the safety order date. |
| `penalty_collected_date` | DATE | the penalty collected date. |
| `region_withdrawn_date` | DATE | the region withdrawn date. |
| `opened_year` | BIGINT | the opened year. |
| `closed_year` | BIGINT | the closed year. |
| `has_order_issued` | BOOLEAN | flag: order issued (true or false; NULL where unknown). |
| `has_final_order` | BOOLEAN | flag: final order (true or false; NULL where unknown). |
| `has_petition_for_reconsideration` | BOOLEAN | flag: petition for reconsideration (true or false; NULL where unknown). |
| `has_decision_on_petition` | BOOLEAN | flag: decision on petition (true or false; NULL where unknown). |
| `has_consent_order` | BOOLEAN | flag: consent order (true or false; NULL where unknown). |
| `has_corrective_action_order` | BOOLEAN | flag: corrective action order (true or false; NULL where unknown). |
| `has_order_direct_amendment` | BOOLEAN | flag: order direct amendment (true or false; NULL where unknown). |
| `has_safety_order` | BOOLEAN | flag: safety order (true or false; NULL where unknown). |
| `has_penalty_collected` | BOOLEAN | flag: penalty collected (true or false; NULL where unknown). |
| `has_case_closure` | BOOLEAN | flag: case closure (true or false; NULL where unknown). |
| `has_proposed_civil_penalty` | BOOLEAN | flag: proposed civil penalty (true or false; NULL where unknown). |
| `has_proposed_compliance_order` | BOOLEAN | flag: proposed compliance order (true or false; NULL where unknown). |
| `has_penalty_reduction` | BOOLEAN | flag: penalty reduction (true or false; NULL where unknown). |
| `report_type` | VARCHAR | the incident report type, where the case follows one. |
| `notice_actions` | VARCHAR[] | Notice actions, as recorded for this relation. |
| `cited_regulations_printed` | VARCHAR | Cited regulations printed, as recorded for this relation. |
| `violation_category` | VARCHAR | Violation category, as recorded for this relation. |
| `basis_for_penalty_reduction` | VARCHAR | Basis for penalty reduction, as recorded for this relation. |
| `report_number` | VARCHAR | Report number, as recorded for this relation. |
| `wms_activity_seq` | VARCHAR | Wms activity seq, as recorded for this relation. |
| `data_source` | VARCHAR | Data source, as recorded for this relation. |

## phmsa_hazmat_cases

one row per PHMSA hazardous materials civil penalty case or ticket in its annual reports.

The federal release contains 5,464 rows for this table.

Record keys: action_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `report_year` | BIGINT | the year of the report the row was read from. |
| `report_page` | BIGINT | the page of the report the row was read from. |
| `case_number` | VARCHAR | the case number as the agency prints it. |
| `state` | VARCHAR | U.S. state or territory as printed (two-letter code where the source uses one). |
| `penalty_collected_usd` | DOUBLE | penalty collected, in U.S. dollars. |
| `n_cfr_cites` | BIGINT | number of CFR cites. |
| `n_other_cites` | BIGINT | number of other cites. |
| `case_kind` | VARCHAR | Case kind, as recorded for this relation. |
| `location` | VARCHAR | Location, as recorded for this relation. |
| `opened_year_printed` | VARCHAR | Opened year printed, as recorded for this relation. |
| `type_code` | VARCHAR | Type code, as recorded for this relation. |
| `region_code` | VARCHAR | Region code, as recorded for this relation. |
| `cites_printed` | VARCHAR | Cites printed, as recorded for this relation. |
| `duplicate_of_case_number` | VARCHAR | Duplicate of case number, as recorded for this relation. |

## phmsa_hazmat_orders

one row per PHMSA hazardous materials order file (final, compromise and appeal decisions) held.

The federal release contains 19 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `case_number` | VARCHAR | the case number as the agency prints it. |
| `order_date` | DATE | the order date. |
| `in_annual_reports` | BOOLEAN | flag: in annual reports (true or false; NULL where unknown). |
| `order_type` | VARCHAR | Order type, as recorded for this relation. |

## phmsa_hazmat_other_cites

one row per (PHMSA hazmat case, cite that isn't a CFR section): special permits, approvals, other text.

The federal release contains 1,066 rows for this table.

Record keys: action_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `cite_text` | VARCHAR | Cite text, as recorded for this relation. |
| `basis` | VARCHAR | Basis, as recorded for this relation. |

## reads

One row per model read credited in the database.

The federal release contains 3 rows for this table.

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

## rule_civil_penalties

One row per source record in rule civil penalties.

The release contains 249,189 of 249,189 source rows (0 withheld under the reuse policy).

Record keys: cfr_section_id, civil_owner_id. Keys are descriptive; uniqueness is checked only where the validation record states it

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_section_id` | VARCHAR | CFR section id, us:cfr:&lt;title&gt;:&lt;section&gt; (home: rules nodes) |
| `civil_owner_id` | VARCHAR | Civil owner id, as recorded by the source |
| `n_candidates` | BIGINT | number of candidates |
| `reach_status` | VARCHAR | Reach status, as recorded by the source |

Stored aggregate counts describe the source snapshot; they weren't recomputed after release exclusions.

## rule_penalty_tiers

One row per source record in rule penalty tiers.

The release contains 193,899 of 193,899 source rows (0 withheld under the reuse policy).

Record keys: cfr_section_id, tier_id. Keys are descriptive; uniqueness is checked only where the validation record states it

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_section_id` | VARCHAR | CFR section id, us:cfr:&lt;title&gt;:&lt;section&gt; (home: rules nodes) |
| `tier_id` | VARCHAR | penalty tier id, &lt;statute id&gt;!tier:&lt;n&gt; (home: rules penalty_tiers) |
| `n_candidates` | INTEGER | number of candidates |
| `reach_status` | VARCHAR | Reach status, as recorded by the source |

Stored aggregate counts describe the source snapshot; they weren't recomputed after release exclusions.

## sec_admin_litigation_links

one row per (SEC administrative proceeding, litigation release) that names the same matter

The release contains 523 of 523 source rows (0 withheld under the reuse policy).

Record keys: admin_action_id, litigation_action_id. Keys are descriptive; uniqueness is checked only where the validation record states it

| Column | Type | Meaning |
| --- | --- | --- |
| `admin_action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name |
| `litigation_action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name |
| `docket` | VARCHAR | the docket number as printed |
| `method` | VARCHAR | how the record was derived |

## sec_admin_proceedings

one row per Securities and Exchange Commission administrative proceeding (file number): its documents, cites and link to a litigation release.

The federal release contains 6,409 rows for this table.

Record keys: action_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `order_date` | DATE | the order date. |
| `index_date` | DATE | the index date. |
| `fiscal_year` | BIGINT | the federal fiscal year (October to September) the source files the row under. |
| `n_documents` | BIGINT | number of documents. |
| `has_commission_opinion` | BOOLEAN | flag: commission opinion (true or false; NULL where unknown). |
| `n_respondents_listed` | BIGINT | number of respondents listed. |
| `is_caption_plural` | BOOLEAN | flag: caption plural (true or false; NULL where unknown). |
| `n_cites` | BIGINT | number of cites. |
| `file_number` | VARCHAR | File number, as recorded for this relation. |
| `proceeding_type` | VARCHAR | Proceeding type, as recorded for this relation. |
| `sec_category` | VARCHAR | Sec category, as recorded for this relation. |
| `settlement` | VARCHAR | Settlement, as recorded for this relation. |
| `release_numbers` | VARCHAR[] | Release numbers, as recorded for this relation. |
| `civil_penalty_amounts_usd` | DOUBLE[] | Civil penalties assessed by the order in U.S. dollars. |
| `disgorgement_amounts_usd` | DOUBLE[] | Disgorgement assessed by the order in U.S. dollars. |
| `prejudgment_interest_amounts_usd` | DOUBLE[] | Prejudgment interest assessed by the order in U.S. dollars. |

## statute_caseloads

Records for statute caseloads.

The federal release contains 42,927 rows for this table.

Record keys: statute_id, source_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `statute_id` | VARCHAR | U.S. Code section id, us:usc:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `source_id` | VARCHAR | the outside dataset the row came from (enforcement sources.source_id: msha, epa_icis_fec, fjc_criminal ...). |
| `measure` | VARCHAR | the measure (caseload_measures). |
| `fiscal_year` | INTEGER | the federal fiscal year (October to September) the source files the row under. |
| `value` | DOUBLE | the note. |
| `statute_printed` | VARCHAR | Statute printed, as recorded for this relation. |

## statute_cite_crosswalks

Records for statute cite crosswalks.

The federal release contains 46,932 rows for this table.

Record keys: source_id, statute_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `source_id` | VARCHAR | the outside dataset the row came from (enforcement sources.source_id: msha, epa_icis_fec, fjc_criminal ...). |
| `statute_id` | VARCHAR | U.S. Code section id, us:usc:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `statute_sub` | VARCHAR | subsection part of the cite, apart from the section. |
| `method` | VARCHAR | how the record was derived. |
| `n_charges` | BIGINT | number of charges. |
| `statute_printed` | VARCHAR | Statute printed, as recorded for this relation. |

## statute_civil_penalty_sections

Records for statute civil penalty sections.

The federal release contains 12,137 rows for this table.

Record keys: conduct_statute_id, civil_owner_id, target_id, penalty_statute_id, scope_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `conduct_statute_id` | VARCHAR | conduct: U.S. Code section id, us:usc:&lt;title&gt;:&lt;section&gt;. |
| `civil_owner_id` | VARCHAR | Civil owner id, as recorded by the source. |
| `target_id` | VARCHAR | penalty target id, &lt;statute id&gt;!target:&lt;n&gt; (home: rules penalty_targets). |
| `penalty_statute_id` | VARCHAR | penalty: U.S. Code section id, us:usc:&lt;title&gt;:&lt;section&gt;. |
| `match_basis` | VARCHAR | Match basis, as recorded by the source. |
| `scope_id` | VARCHAR | scope decision id, &lt;statute id&gt;!scope:&lt;n&gt; (home: rules penalty_scopes). |
| `conduct_subsection` | VARCHAR | Conduct subsection, as recorded for this relation. |
| `quote` | VARCHAR | Quote, as recorded for this relation. |

## statute_id_respellings

Records for statute id respellings.

The federal release contains 3,346 rows for this table.

Record keys: printed_statute_id, statute_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `printed_statute_id` | VARCHAR | printed: U.S. Code section id, us:usc:&lt;title&gt;:&lt;section&gt;. |
| `statute_id` | VARCHAR | U.S. Code section id, us:usc:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `how` | VARCHAR | How, as recorded for this relation. |

## statute_key_penalties

One row per source record in statute key penalties.

The release contains 5,831 of 5,831 source rows (0 withheld under the reuse policy).

Record keys: statute_id, penalty_statute_id. Keys are descriptive; uniqueness is checked only where the validation record states it

| Column | Type | Meaning |
| --- | --- | --- |
| `statute_id` | VARCHAR | U.S. Code section id, us:usc:&lt;title&gt;:&lt;section&gt; (home: rules nodes) |
| `statute_sub` | VARCHAR | subsection part of the cite, apart from the section |
| `penalty_statute_id` | VARCHAR | penalty: U.S. Code section id, us:usc:&lt;title&gt;:&lt;section&gt; |
| `match_basis` | VARCHAR | Match basis, as recorded by the source |
| `is_mental_state_needed` | BOOLEAN | flag: mental state needed (true or false; NULL where unknown) |

## statute_key_tiers

One row per source record in statute key tiers.

The release contains 5,296 of 5,296 source rows (0 withheld under the reuse policy).

Record keys: statute_id, tier_id. Keys are descriptive; uniqueness is checked only where the validation record states it

| Column | Type | Meaning |
| --- | --- | --- |
| `statute_id` | VARCHAR | U.S. Code section id, us:usc:&lt;title&gt;:&lt;section&gt; (home: rules nodes) |
| `statute_sub` | VARCHAR | subsection part of the cite, apart from the section |
| `tier_id` | VARCHAR | penalty tier id, &lt;statute id&gt;!tier:&lt;n&gt; (home: rules penalty_tiers) |
| `route` | VARCHAR | how the link was made |
| `match_basis` | VARCHAR | Match basis, as recorded by the source |
| `n_candidates` | INTEGER | number of candidates |
| `is_mental_state_needed` | BOOLEAN | flag: mental state needed (true or false; NULL where unknown) |

Stored aggregate counts describe the source snapshot; they weren't recomputed after release exclusions.

## statute_punishing_sections

Records for statute punishing sections.

The federal release contains 20,596 rows for this table.

Record keys: conduct_statute_id, owner_id, target_id, scope_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `conduct_statute_id` | VARCHAR | conduct: U.S. Code section id, us:usc:&lt;title&gt;:&lt;section&gt;. |
| `owner_id` | VARCHAR | Owner id, as recorded by the source. |
| `target_id` | VARCHAR | penalty target id, &lt;statute id&gt;!target:&lt;n&gt; (home: rules penalty_targets). |
| `match_basis` | VARCHAR | Match basis, as recorded by the source. |
| `scope_id` | VARCHAR | scope decision id, &lt;statute id&gt;!scope:&lt;n&gt; (home: rules penalty_scopes). |
| `conduct_subsection` | VARCHAR | Conduct subsection, as recorded for this relation. |
| `scope_rule` | VARCHAR | Scope rule, as recorded for this relation. |
| `quote` | VARCHAR | Quote, as recorded for this relation. |

## table_sources

One row per released table or view.

The federal release contains 131 rows for this table.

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

## tier_rungs

Records for tier rungs.

The federal release contains 239 rows for this table.

Record keys: tier_id, grade_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `tier_id` | VARCHAR | penalty tier id, &lt;statute id&gt;!tier:&lt;n&gt; (home: rules penalty_tiers). |
| `rung_step` | INTEGER | Rung step, as recorded by the source. |
| `grade_id` | VARCHAR | penalty grade id, &lt;statute id&gt;!grade:&lt;n&gt; (home: rules penalty_grades). |
| `max_term` | VARCHAR | Max term, as recorded by the source. |
| `offense_class` | VARCHAR | Offense class, as recorded by the source. |
| `grade_level` | VARCHAR | Grade level, as recorded by the source. |
| `fact_kind` | VARCHAR | Fact kind, as recorded by the source. |
| `deciding_fact` | VARCHAR | Deciding fact, as recorded for this relation. |
| `rung_paragraph` | VARCHAR | Rung paragraph, as recorded for this relation. |

## tsa_summary_rows

one row per case row of the TSA enforcement summary PDFs.

The federal release contains 811 rows for this table.

Record keys: action_id, cfr_section_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `report_year` | BIGINT | the year of the report the row was read from. |
| `cfr_printed` | VARCHAR | CFR as the source printed it (evidence, beside the id it resolves to where available). |
| `cfr_section_id` | VARCHAR | CFR section id, us:cfr:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `penalty_proposed_usd` | DOUBLE | penalty proposed, in U.S. dollars. |
| `penalty_assessed_usd` | DOUBLE | penalty assessed, in U.S. dollars. |
| `is_final_row` | BOOLEAN | flag: final row (true or false; NULL where unknown). |
| `case_printed` | VARCHAR | Case printed, as recorded for this relation. |
| `violation` | VARCHAR | Violation, as recorded for this relation. |
| `penalty_printed` | VARCHAR | Penalty printed, as recorded for this relation. |
| `outcome` | VARCHAR | Outcome, as recorded for this relation. |

## us_party_civil_cases

Records for us party civil cases.

The federal release contains 83,245 rows for this table.

Record keys: case_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `court` | VARCHAR | federal district court code (FJC district code, two or three characters). |
| `office` | VARCHAR | court office (division) code. |
| `docket` | VARCHAR | the docket number as printed. |
| `docket_year` | BIGINT | the year in the case number. |
| `docket_number` | BIGINT | the number part of the case number. |
| `filed_date` | DATE | the filed date. |
| `terminated_date` | DATE | the terminated date. |
| `disposition_code` | VARCHAR | the FJC disposition code. |
| `case_id` | VARCHAR | court case id, &lt;court&gt;:&lt;office&gt;:&lt;year&gt;:&lt;type&gt;:&lt;number&gt;; office - when the case number names none (home: enforcement cases). |
| `fjc_district` | VARCHAR | Fjc district, as recorded for this relation. |
| `nature_of_suit` | VARCHAR | Nature of suit, as recorded for this relation. |
| `amount_received_code` | VARCHAR | Amount received code, as recorded for this relation. |
| `fjc_tape_year` | VARCHAR | Fjc tape year, as recorded for this relation. |

## uscg_deficiencies

one row per Coast Guard port state control or inspection deficiency (MISLE).

The federal release contains 217,931 rows for this table.

Record keys: deficiency_id, action_id, misle_activity_id, vessel_misle_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `deficiency_id` | VARCHAR | the deficiency id. |
| `action_id` | VARCHAR | Source identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
| `misle_activity_id` | VARCHAR | the MISLE activity (inspection) id. |
| `activity_start_date` | DATE | the activity start date. |
| `vessel_misle_id` | VARCHAR | the vessel's MISLE id. |
| `is_foreign_flag` | BOOLEAN | flag: foreign flag (true or false; NULL where unknown). |
| `issued_date` | DATE | the issued date. |
| `due_date` | DATE | the due date. |
| `resolved_date` | DATE | the resolved date. |
| `source_year` | BIGINT | the source year. |
| `n_cfr_sections` | BIGINT | number of CFR sections. |
| `n_cfr_part_only` | BIGINT | number of CFR part only. |
| `n_cfr_range` | BIGINT | number of CFR range. |
| `n_usc` | BIGINT | number of U.S. Code. |
| `n_intl` | BIGINT | number of intl. |
| `n_subpart_refs` | BIGINT | number of subpart refs. |
| `has_cfr_33_46_49_named` | BOOLEAN | flag: CFR 33 46 49 named (true or false; NULL where unknown). |
| `vin_type` | VARCHAR | Vin type, as recorded for this relation. |
| `vessel_class` | VARCHAR | Vessel class, as recorded for this relation. |
| `vessel_type` | VARCHAR | Vessel type, as recorded for this relation. |
| `flag` | VARCHAR | Flag, as recorded for this relation. |
| `issuing_unit` | VARCHAR | Issuing unit, as recorded for this relation. |
| `system` | VARCHAR | System, as recorded for this relation. |
| `subsystem` | VARCHAR | Subsystem, as recorded for this relation. |
| `component` | VARCHAR | Component, as recorded for this relation. |
| `action_code` | VARCHAR | Action code, as recorded for this relation. |
| `action_text` | VARCHAR | Action text, as recorded for this relation. |
| `class_document` | VARCHAR | Class document, as recorded for this relation. |
| `smc` | VARCHAR | Smc, as recorded for this relation. |
| `issc` | VARCHAR | Issc, as recorded for this relation. |

## build_log

The release row gives the snapshot date and published table counts.

The federal release contains 1 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `build_number` | BIGINT | Build number for this database. |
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

## agency_coverage_rollups

Records for agency coverage rollups.

The federal release contains 79 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `dimension` | VARCHAR | Dimension, as recorded for this relation. |
| `label` | VARCHAR | Label, as recorded for this relation. |
| `population` | VARCHAR | Population, as recorded for this relation. |
| `n_agencies` | INTEGER | N agencies, as recorded for this relation. |
| `n_agency_data` | INTEGER | N agency data, as recorded for this relation. |
| `n_court_only` | INTEGER | N court only, as recorded for this relation. |
| `n_none` | INTEGER | N none, as recorded for this relation. |
| `n_sections_reached` | INTEGER | N sections reached, as recorded for this relation. |
| `n_sections_reached_agency_data` | INTEGER | N sections reached agency data, as recorded for this relation. |
| `n_sections_reached_court_only` | INTEGER | N sections reached court only, as recorded for this relation. |
| `n_sections_reached_none` | INTEGER | N sections reached none, as recorded for this relation. |
| `share_agencies_agency_data` | DOUBLE | Share agencies agency data, as recorded for this relation. |
| `share_sections_reached_agency_data` | DOUBLE | Share sections reached agency data, as recorded for this relation. |

## agency_coverages

Records for agency coverages.

The federal release contains 674 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `agency_id` | VARCHAR | agency id (federal_reference.agencies; the agency views of the rules and enforcement databases). |
| `n_sections` | INTEGER | N sections, as recorded for this relation. |
| `n_sections_reached` | INTEGER | N sections reached, as recorded for this relation. |
| `coverage` | VARCHAR | Coverage, as recorded for this relation. |
| `coverage_basis` | VARCHAR | Coverage basis, as recorded for this relation. |
| `own_sources` | VARCHAR[] | Own sources, as recorded for this relation. |
| `n_own_actions` | BIGINT | N own actions, as recorded for this relation. |
| `n_agency_source_charges_citing_its_rules` | BIGINT | N agency source charges citing its rules, as recorded for this relation. |
| `enforcing_sources_citing_its_rules` | VARCHAR[] | Enforcing sources citing its rules, as recorded for this relation. |
| `n_court_charges_citing_its_rules` | BIGINT | N court charges citing its rules, as recorded for this relation. |
| `n_doj_releases_naming_it` | BIGINT | N doj releases naming it, as recorded for this relation. |

## agency_enforcement_paths

Records for agency enforcement paths.

The federal release contains 1,009 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `path_id` | INTEGER | Path id, as recorded for this relation. |
| `agency_id` | VARCHAR | agency id (federal_reference.agencies; the agency views of the rules and enforcement databases). |
| `regime` | VARCHAR | Regime, as recorded for this relation. |
| `regime_statute_id` | VARCHAR | Regime statute id, as recorded for this relation. |
| `path` | VARCHAR | Path, as recorded for this relation. |
| `summary_label` | VARCHAR | Summary label, as recorded for this relation. |
| `used_in_practice` | VARCHAR[] | Used in practice, as recorded for this relation. |
| `source_note` | VARCHAR | Source note, as recorded for this relation. |
| `n_paper_sections` | INTEGER | N paper sections, as recorded for this relation. |
| `n_paper_sections_settled` | INTEGER | N paper sections settled, as recorded for this relation. |
| `n_paper_sections_unsettled` | INTEGER | N paper sections unsettled, as recorded for this relation. |
| `practice_sources` | VARCHAR[] | Practice sources, as recorded for this relation. |
| `practice_first_year` | INTEGER | Practice first year, as recorded for this relation. |
| `practice_last_year` | INTEGER | Practice last year, as recorded for this relation. |
| `n_court_documents_criminal` | INTEGER | N court documents criminal, as recorded for this relation. |
| `n_court_documents_civil_judicial` | INTEGER | N court documents civil judicial, as recorded for this relation. |
| `n_court_documents_other` | INTEGER | N court documents other, as recorded for this relation. |
| `court_sources` | VARCHAR[] | Court sources, as recorded for this relation. |
| `n_no_violation_found` | INTEGER | N no violation found, as recorded for this relation. |
| `n_inspection_finding` | INTEGER | N inspection finding, as recorded for this relation. |
| `n_warning` | INTEGER | N warning, as recorded for this relation. |
| `n_administrative_order` | INTEGER | N administrative order, as recorded for this relation. |
| `n_administrative_penalty` | INTEGER | N administrative penalty, as recorded for this relation. |
| `n_civil_judicial` | INTEGER | N civil judicial, as recorded for this relation. |
| `n_criminal` | INTEGER | N criminal, as recorded for this relation. |
| `n_exclusion_debarment` | INTEGER | N exclusion debarment, as recorded for this relation. |
| `n_other` | INTEGER | N other, as recorded for this relation. |
| `row_kind` | VARCHAR | Row kind, as recorded for this relation. |

## benchmark_coverages

Records for benchmark coverages.

The federal release contains 351 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `benchmark_id` | VARCHAR | Benchmark id, as recorded for this relation. |
| `agency_id` | VARCHAR | agency id (federal_reference.agencies; the agency views of the rules and enforcement databases). |
| `fiscal_year` | BIGINT | Fiscal year, as recorded for this relation. |
| `measure` | VARCHAR | Measure, as recorded for this relation. |
| `loaded_measure` | VARCHAR | Loaded measure, as recorded for this relation. |
| `loaded_measure_kind` | VARCHAR | Loaded measure kind, as recorded for this relation. |
| `rollup_tier` | VARCHAR | Rollup tier, as recorded for this relation. |
| `is_in_rollup` | BOOLEAN | Is in rollup, as recorded for this relation. |
| `n_benchmark` | BIGINT | N benchmark, as recorded for this relation. |
| `n_loaded` | HUGEINT | N loaded, as recorded for this relation. |
| `coverage_pct` | DOUBLE | Coverage pct, as recorded for this relation. |
| `match_quality` | VARCHAR | Match quality, as recorded for this relation. |
| `benchmark_match_quality` | VARCHAR | Benchmark match quality, as recorded for this relation. |
| `benchmark_year_basis` | VARCHAR | Benchmark year basis, as recorded for this relation. |
| `loaded_year_basis` | VARCHAR | Loaded year basis, as recorded for this relation. |
| `is_independent` | BOOLEAN | Is independent, as recorded for this relation. |
| `match_why` | VARCHAR | Match why, as recorded for this relation. |
| `loaded_note` | VARCHAR | Loaded note, as recorded for this relation. |
| `source_url` | VARCHAR | Public source locator when recorded. |

## charge_branches

Records for charge branches.

The federal release contains 20,370,970 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `charge_id` | BIGINT | charge row id (charge.charge_id). |
| `local_order` | BIGINT | Local order, as recorded for this relation. |
| `branch_kind` | VARCHAR | Branch kind, as recorded for this relation. |
| `charged_statute_id` | VARCHAR | Charged statute id, as recorded for this relation. |
| `conduct_statute_id` | VARCHAR | Conduct statute id, as recorded for this relation. |
| `penalty_statute_id` | VARCHAR | Penalty statute id, as recorded for this relation. |
| `cfr_section_id` | VARCHAR | Cfr section id, as recorded for this relation. |
| `n_links` | BIGINT | N links, as recorded for this relation. |

## charge_cfr_successors

Records for charge cfr successors.

The federal release contains 11,797 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `charge_id` | BIGINT | charge row id (charge.charge_id). |
| `cfr_section_id` | VARCHAR | Cfr section id, as recorded for this relation. |
| `cfr_paragraph` | VARCHAR | paragraph designation after the section, as printed. |
| `charge_date` | DATE | Charge date, as recorded for this relation. |
| `change_date` | DATE | Change date, as recorded for this relation. |
| `change_document_number` | VARCHAR | Change document number, as recorded for this relation. |
| `change_fr_document_id` | VARCHAR | Change fr document id, as recorded for this relation. |
| `change_kind` | VARCHAR | Change kind, as recorded for this relation. |
| `successor_status` | VARCHAR | Successor status, as recorded for this relation. |
| `old_paragraph` | VARCHAR | Old paragraph, as recorded for this relation. |
| `new_cfr_section_id` | VARCHAR | New cfr section id, as recorded for this relation. |
| `current_cfr_section_id` | VARCHAR | Current cfr section id, as recorded for this relation. |
| `chain_outcome` | VARCHAR | Chain outcome, as recorded for this relation. |
| `is_paragraph_match` | BOOLEAN | Is paragraph match, as recorded for this relation. |
| `cfr_successor_id` | BIGINT | Cfr successor id, as recorded for this relation. |

## charge_cites_not_in_rules

Records for charge cites not in rules.

The federal release contains 10,242 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `charge_id` | BIGINT | charge row id (charge.charge_id). |
| `id_kind` | VARCHAR | Id kind, as recorded for this relation. |
| `cited_provision_id` | VARCHAR | Cited provision id, as recorded for this relation. |
| `outcome` | VARCHAR | Outcome, as recorded for this relation. |
| `rule` | VARCHAR | Rule, as recorded for this relation. |
| `charge_date` | DATE | Charge date, as recorded for this relation. |
| `charge_date_precision` | VARCHAR | Charge date precision, as recorded for this relation. |
| `removed_date` | DATE | Removed date, as recorded for this relation. |
| `is_charged_before_removal` | BOOLEAN | Is charged before removal, as recorded for this relation. |
| `successor_provision_ids` | VARCHAR[] | Successor provision ids, as recorded for this relation. |
| `applies_through_cfr_section_id` | VARCHAR | Applies through cfr section id, as recorded for this relation. |

## charge_penalty_rungs

Records for charge penalty rungs.

The federal release contains 3,820,970 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `charge_id` | BIGINT | charge row id (charge.charge_id). |
| `tier_id` | VARCHAR | Tier id, as recorded for this relation. |
| `route` | VARCHAR | how the link was made. |
| `rung_step` | INTEGER | Rung step, as recorded for this relation. |
| `grade_id` | VARCHAR | Grade id, as recorded for this relation. |
| `max_term` | VARCHAR | Max term, as recorded for this relation. |
| `offense_class` | VARCHAR | Offense class, as recorded for this relation. |
| `grade_level` | VARCHAR | Grade level, as recorded for this relation. |
| `deciding_fact` | VARCHAR | Deciding fact, as recorded for this relation. |
| `record_grade` | VARCHAR | Record grade, as recorded for this relation. |
| `rung_basis` | VARCHAR | Rung basis, as recorded for this relation. |
| `n_candidates` | INTEGER | N candidates, as recorded for this relation. |

## charge_penalty_tiers

Records for charge penalty tiers.

The federal release contains 26,235,177 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `charge_id` | BIGINT | charge row id (charge.charge_id). |
| `tier_id` | VARCHAR | Tier id, as recorded for this relation. |
| `penalty_statute_id` | VARCHAR | Penalty statute id, as recorded for this relation. |
| `route` | VARCHAR | how the link was made. |
| `match_basis` | VARCHAR | Match basis, as recorded for this relation. |
| `n_candidates` | INTEGER | N candidates, as recorded for this relation. |
| `reach_status` | VARCHAR | Reach status, as recorded for this relation. |

## charge_statutes

Records for charge statutes.

The federal release contains 27,629,336 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `charge_id` | BIGINT | charge row id (charge.charge_id). |
| `statute_id` | VARCHAR | U.S. Code section id in the rules database (us:usc:&lt;title&gt;:&lt;section&gt;). |
| `role` | VARCHAR | Role, as recorded for this relation. |
| `method` | VARCHAR | how the row was made (method_def lists the values for each table). |

## cited_ids_not_in_rules

Records for cited ids not in rules.

The federal release contains 2,397 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cited_provision_id` | VARCHAR | Cited provision id, as recorded for this relation. |
| `id_kind` | VARCHAR | Id kind, as recorded for this relation. |
| `outcome` | VARCHAR | Outcome, as recorded for this relation. |
| `rule` | VARCHAR | Rule, as recorded for this relation. |
| `removed_date` | DATE | Removed date, as recorded for this relation. |
| `date_basis` | VARCHAR | Date basis, as recorded for this relation. |
| `successor_provision_ids` | VARCHAR[] | Successor provision ids, as recorded for this relation. |
| `applies_through_cfr_section_id` | VARCHAR | Applies through cfr section id, as recorded for this relation. |
| `heading` | VARCHAR | Heading, as recorded for this relation. |
| `reason` | VARCHAR | Reason, as recorded for this relation. |
| `evidence` | VARCHAR | quote or note that supports the row. |
| `n_charge_rows` | BIGINT | N charge rows, as recorded for this relation. |

## count_groups

Records for count groups.

The federal release contains 3,186,704 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `count_group_id` | BIGINT | Count group id, as recorded for this relation. |
| `offense_group_id` | BIGINT | Offense group id, as recorded for this relation. |
| `case_id` | VARCHAR | Case id, as recorded for this relation. |
| `statute_id` | VARCHAR | U.S. Code section id in the rules database (us:usc:&lt;title&gt;:&lt;section&gt;). |
| `cfr_section_id` | VARCHAR | Cfr section id, as recorded for this relation. |
| `source_groups` | VARCHAR[] | Source groups, as recorded for this relation. |
| `n_source_groups` | BIGINT | N source groups, as recorded for this relation. |
| `n_charge_rows` | BIGINT | N charge rows, as recorded for this relation. |

## dropped_opinion_links

Records for dropped opinion links.

The federal release contains 949 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `document_id` | VARCHAR | Opinion document identifier. CourtListener opinions use `cl-opinion:<opinion id>`. FindLaw opinions use `opinion:findlaw-<page id>`. |
| `statute_id` | VARCHAR | U.S. Code section id in the rules database (us:usc:&lt;title&gt;:&lt;section&gt;). |
| `cfr_section_id` | VARCHAR | Cfr section id, as recorded for this relation. |
| `link_route` | VARCHAR | Link route, as recorded for this relation. |
| `link_kind` | VARCHAR | Link kind, as recorded for this relation. |
| `target_kind` | VARCHAR | Target kind, as recorded for this relation. |
| `target_printed` | VARCHAR | Target printed, as recorded for this relation. |
| `position` | INTEGER | Position, as recorded for this relation. |
| `relevance` | VARCHAR | Relevance, as recorded for this relation. |
| `cfr_cited_printed` | VARCHAR | Cfr cited printed, as recorded for this relation. |
| `outcome` | VARCHAR | Outcome, as recorded for this relation. |
| `challenge_type` | VARCHAR | Challenge type, as recorded for this relation. |
| `holding_or_dicta` | VARCHAR | Holding or dicta, as recorded for this relation. |
| `is_agreeing_with_registry` | BOOLEAN | Is agreeing with registry, as recorded for this relation. |
| `is_quote_verified` | BOOLEAN | Is quote verified, as recorded for this relation. |
| `is_quote_scrubbed_of_party_names` | BOOLEAN | Is quote scrubbed of party names, as recorded for this relation. |
| `printed_with_link` | STRUCT(url VARCHAR, caption VARCHAR, cite VARCHAR, published VARCHAR, "year" VARCHAR, court VARCHAR) | Printed citation, caption, court, year and publisher link with private-party names withheld. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `holding_or_dicta_as_read` | VARCHAR | Holding or dicta as read, as recorded for this relation. |
| `match_basis` | VARCHAR | Match basis, as recorded for this relation. |
| `mention_location` | VARCHAR | Mention location, as recorded for this relation. |
| `link_strength` | VARCHAR | Link strength, as recorded for this relation. |
| `drop_reason` | VARCHAR | Drop reason, as recorded for this relation. |
| `holding` | VARCHAR | Summary of the holding, with names withheld. |
| `quote` | VARCHAR | Words recorded by the read in support of the link, with names withheld. |
| `evidence` | VARCHAR | Words from the official text or supporting material recorded by the read. |

## ed_clery_documents

Records for ed clery documents.

The federal release contains 388 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | enforcement action id, &lt;agency&gt;:&lt;dataset&gt;:&lt;native id&gt;. |
| `list_year` | BIGINT | List year, as recorded for this relation. |
| `source_url` | VARCHAR | Public source locator when recorded. |
| `is_fine_document` | BOOLEAN | Is fine document, as recorded for this relation. |

## enforcement_benchmarks

Records for enforcement benchmarks.

The federal release contains 646 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `benchmark_id` | VARCHAR | Benchmark id, as recorded for this relation. |
| `agency_id` | VARCHAR | agency id (federal_reference.agencies; the agency views of the rules and enforcement databases). |
| `fiscal_year` | BIGINT | Fiscal year, as recorded for this relation. |
| `year_basis` | VARCHAR | Year basis, as recorded for this relation. |
| `measure` | VARCHAR | Measure, as recorded for this relation. |
| `measure_group` | VARCHAR | Measure group, as recorded for this relation. |
| `n_benchmark` | BIGINT | N benchmark, as recorded for this relation. |
| `benchmark_usd` | DOUBLE | Benchmark usd, as recorded for this relation. |
| `unit_notes` | VARCHAR | Unit notes, as recorded for this relation. |
| `definition_quoted` | VARCHAR | Definition quoted, as recorded for this relation. |
| `source_title` | VARCHAR | Source title, as recorded for this relation. |
| `source_url` | VARCHAR | Public source locator when recorded. |
| `table_or_page` | VARCHAR | Table or page, as recorded for this relation. |
| `retrieved_date` | DATE | Retrieved date, as recorded for this relation. |
| `comparable_to` | VARCHAR | Comparable to, as recorded for this relation. |
| `match_quality` | VARCHAR | Match quality, as recorded for this relation. |
| `match_why` | VARCHAR | Match why, as recorded for this relation. |
| `reading` | VARCHAR | Reading, as recorded for this relation. |

## enforcement_coverage_matches

Records for enforcement coverage matches.

The federal release contains 43 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `match_id` | VARCHAR | Match id, as recorded for this relation. |
| `agency_id` | VARCHAR | agency id (federal_reference.agencies; the agency views of the rules and enforcement databases). |
| `measure` | VARCHAR | Measure, as recorded for this relation. |
| `loaded_measure` | VARCHAR | Loaded measure, as recorded for this relation. |
| `loaded_measure_kind` | VARCHAR | Loaded measure kind, as recorded for this relation. |
| `rollup_tier` | VARCHAR | Rollup tier, as recorded for this relation. |
| `is_independent` | BOOLEAN | Is independent, as recorded for this relation. |
| `loaded_year_basis` | VARCHAR | Loaded year basis, as recorded for this relation. |
| `is_in_rollup` | BOOLEAN | Is in rollup, as recorded for this relation. |
| `note` | VARCHAR | Note, as recorded for this relation. |

## fda_warning_letter_subjects

Records for fda warning letter subjects.

The federal release contains 6,035 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `letter_id` | BIGINT | Letter id, as recorded for this relation. |
| `action_ids` | VARCHAR[] | Action ids, as recorded for this relation. |
| `statute_printed` | VARCHAR | Statute printed, as recorded for this relation. |
| `statute_id` | VARCHAR | U.S. Code section id in the rules database (us:usc:&lt;title&gt;:&lt;section&gt;). |
| `product_class` | VARCHAR | Product class, as recorded for this relation. |

## fda_warning_letters

Records for fda warning letters.

The federal release contains 3,768 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `letter_id` | BIGINT | Letter id, as recorded for this relation. |
| `posted_date` | DATE | Posted date, as recorded for this relation. |
| `issued_date` | DATE | Issued date, as recorded for this relation. |
| `issuing_office` | VARCHAR | Issuing office, as recorded for this relation. |
| `response_letter_date` | DATE | Response letter date, as recorded for this relation. |
| `closeout_letter_date` | DATE | Closeout letter date, as recorded for this relation. |
| `match_level` | VARCHAR | Match level, as recorded for this relation. |
| `action_ids` | VARCHAR[] | Action ids, as recorded for this relation. |
| `n_api_actions` | BIGINT | N api actions, as recorded for this relation. |
| `product_class` | VARCHAR | Product class, as recorded for this relation. |

## fra_family_legends

Records for fra family legends.

The federal release contains 411 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `fiscal_year` | BIGINT | Fiscal year, as recorded for this relation. |
| `code` | VARCHAR | Code, as recorded for this relation. |
| `family_name` | VARCHAR | Family name, as recorded for this relation. |

## fra_family_maps

Records for fra family maps.

The federal release contains 36 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `family_code` | VARCHAR | Family code, as recorded for this relation. |
| `cfr_part_printed` | VARCHAR | Cfr part printed, as recorded for this relation. |
| `cfr_part_id` | VARCHAR | Cfr part id, as recorded for this relation. |
| `statute_printed` | VARCHAR | Statute printed, as recorded for this relation. |
| `statute_id` | VARCHAR | U.S. Code section id in the rules database (us:usc:&lt;title&gt;:&lt;section&gt;). |
| `confidence` | VARCHAR | high, medium or low. |
| `why` | VARCHAR | Why, as recorded for this relation. |

## fra_report_facts

Records for fra report facts.

The release contains 1,501 of 4,611 source rows.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `fiscal_year` | BIGINT | Fiscal year, as recorded for this relation. |
| `report_page` | BIGINT | Report page, as recorded for this relation. |
| `section` | VARCHAR | Section, as recorded for this relation. |
| `subsection` | VARCHAR | Subsection, as recorded for this relation. |
| `metric` | VARCHAR | Metric, as recorded for this relation. |
| `value` | DOUBLE | Value, as recorded for this relation. |
| `value_kind` | VARCHAR | Value kind, as recorded for this relation. |

## fsis_report_facts

Records for fsis report facts.

The federal release contains 18,539 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `fiscal_year` | BIGINT | Fiscal year, as recorded for this relation. |
| `quarter` | BIGINT | Quarter, as recorded for this relation. |
| `page` | BIGINT | Page, as recorded for this relation. |
| `report_table` | VARCHAR | Report table, as recorded for this relation. |
| `table_title` | VARCHAR | Table title, as recorded for this relation. |
| `column_label` | VARCHAR | Column label, as recorded for this relation. |
| `value_printed` | VARCHAR | Value printed, as recorded for this relation. |
| `value` | DOUBLE | Value, as recorded for this relation. |

## id_changes

Records for id changes.

The federal release contains 133,264 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `old_id` | VARCHAR | Earlier identifier. Action identifiers that contain a private name use a neutral key. |
| `new_id` | VARCHAR | Current identifier. Action identifiers that contain a private name use a neutral key. |
| `id_kind` | VARCHAR | Id kind, as recorded for this relation. |
| `why` | VARCHAR | Why, as recorded for this relation. |

## link_level_rule_enforcement_counts

Records for link level rule enforcement counts.

The federal release contains 16,353 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_section_id` | VARCHAR | Cfr section id, as recorded for this relation. |
| `link_level` | VARCHAR | Link level, as recorded for this relation. |
| `link_basis` | VARCHAR | Link basis, as recorded for this relation. |
| `source_id` | VARCHAR | Source id, as recorded for this relation. |
| `n_charges` | BIGINT | N charges, as recorded for this relation. |
| `n_actions` | BIGINT | N actions, as recorded for this relation. |

## loads

One row per script load credited in the database.

The federal release contains 106 rows for this table.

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

## method_definitions

Records for method definitions.

The federal release contains 255 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `table_name` | VARCHAR | Table name, as recorded for this relation. |
| `method` | VARCHAR | how the row was made (method_def lists the values for each table). |
| `meaning` | VARCHAR | Meaning, as recorded for this relation. |

## named_agency_coverages

Records for named agency coverages.

The federal release contains 674 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `agency_id` | VARCHAR | agency id (federal_reference.agencies; the agency views of the rules and enforcement databases). |
| `n_sections` | INTEGER | N sections, as recorded for this relation. |
| `n_sections_reached` | INTEGER | N sections reached, as recorded for this relation. |
| `coverage` | VARCHAR | Coverage, as recorded for this relation. |
| `coverage_basis` | VARCHAR | Coverage basis, as recorded for this relation. |
| `own_sources` | VARCHAR[] | Own sources, as recorded for this relation. |
| `n_own_actions` | BIGINT | N own actions, as recorded for this relation. |
| `n_agency_source_charges_citing_its_rules` | BIGINT | N agency source charges citing its rules, as recorded for this relation. |
| `enforcing_sources_citing_its_rules` | VARCHAR[] | Enforcing sources citing its rules, as recorded for this relation. |
| `n_court_charges_citing_its_rules` | BIGINT | N court charges citing its rules, as recorded for this relation. |
| `n_doj_releases_naming_it` | BIGINT | N doj releases naming it, as recorded for this relation. |
| `agency_name` | VARCHAR | Agency name, as recorded for this relation. |
| `mission_category` | VARCHAR | Mission category, as recorded for this relation. |
| `rollup_group` | VARCHAR | Rollup group, as recorded for this relation. |
| `org_type` | VARCHAR | Org type, as recorded for this relation. |

## offense_groups

Records for offense groups.

The federal release contains 1,697,078 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `offense_group_id` | BIGINT | Offense group id, as recorded for this relation. |
| `case_id` | VARCHAR | Case id, as recorded for this relation. |
| `statute_id` | VARCHAR | U.S. Code section id in the rules database (us:usc:&lt;title&gt;:&lt;section&gt;). |
| `cfr_section_id` | VARCHAR | Cfr section id, as recorded for this relation. |
| `n_counts` | BIGINT | N counts, as recorded for this relation. |
| `source_groups` | VARCHAR[] | Source groups, as recorded for this relation. |
| `n_source_groups` | BIGINT | N source groups, as recorded for this relation. |
| `n_charge_rows` | BIGINT | N charge rows, as recorded for this relation. |

## penalty_definitions

Records for penalty definitions.

The federal release contains 84 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_source_label` | VARCHAR | Action source label, as recorded for this relation. |
| `dataset_prefix` | VARCHAR | Dataset prefix, as recorded for this relation. |
| `column_name` | VARCHAR | Column name, as recorded for this relation. |
| `meaning` | VARCHAR | Meaning, as recorded for this relation. |
| `penalty_kind` | VARCHAR | Penalty kind, as recorded for this relation. |

## provision_case_counts

Records for provision case counts.

The federal release contains 2,829 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `provision_kind` | VARCHAR | Provision kind, as recorded for this relation. |
| `provision_id` | VARCHAR | Provision id, as recorded for this relation. |
| `n_cases` | BIGINT | N cases, as recorded for this relation. |
| `n_offenses` | BIGINT | N offenses, as recorded for this relation. |
| `n_lions_matters_not_tied` | BIGINT | N lions matters not tied, as recorded for this relation. |
| `n_releases_not_tied` | BIGINT | N releases not tied, as recorded for this relation. |
| `n_other_documents_not_tied` | BIGINT | N other documents not tied, as recorded for this relation. |

## rule_statute_chains

Records for rule statute chains.

The federal release contains 6,499,337 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_section_id` | VARCHAR | Cfr section id, as recorded for this relation. |
| `penalty_statute_id` | VARCHAR | Penalty statute id, as recorded for this relation. |
| `owner_id` | VARCHAR | Owner id, as recorded for this relation. |
| `target_id` | VARCHAR | Target id, as recorded for this relation. |
| `grant_statute_id` | VARCHAR | Grant statute id, as recorded for this relation. |
| `grant_basis` | VARCHAR | Grant basis, as recorded for this relation. |
| `scope_usc_node_id` | VARCHAR | Scope usc node id, as recorded for this relation. |
| `precision_rank` | INTEGER | Precision rank, as recorded for this relation. |
| `link_precision` | VARCHAR | Link precision, as recorded for this relation. |
| `unit_check` | VARCHAR | Unit check, as recorded for this relation. |
| `is_in_agency_chapters` | BOOLEAN | Is in agency chapters, as recorded for this relation. |
| `reach_status` | VARCHAR | Reach status, as recorded for this relation. |

## sec_admin_documents

Records for sec admin documents.

The federal release contains 8,807 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | enforcement action id, &lt;agency&gt;:&lt;dataset&gt;:&lt;native id&gt;. |
| `file_number` | VARCHAR | File number, as recorded for this relation. |
| `release_number` | VARCHAR | Release number, as recorded for this relation. |
| `order_date` | DATE | Order date, as recorded for this relation. |
| `index_date` | DATE | Index date, as recorded for this relation. |
| `document_type` | VARCHAR | Document type, as recorded for this relation. |
| `source_url` | VARCHAR | Public source locator when recorded. |
| `n_bytes` | BIGINT | N bytes, as recorded for this relation. |

## section_penalty_regimes

Records for section penalty regimes.

The federal release contains 122,276 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_section_id` | VARCHAR | Cfr section id, as recorded for this relation. |
| `agency_id` | VARCHAR | agency id (federal_reference.agencies; the agency views of the rules and enforcement databases). |
| `regime_statute_id` | VARCHAR | Regime statute id, as recorded for this relation. |
| `regime_cite` | VARCHAR | Regime cite, as recorded for this relation. |
| `reach_status` | VARCHAR | Reach status, as recorded for this relation. |

## section_rule_enforcement_counts

Records for section rule enforcement counts.

The federal release contains 12,788 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_section_id` | VARCHAR | Cfr section id, as recorded for this relation. |
| `source_id` | VARCHAR | Source id, as recorded for this relation. |
| `n_charges` | BIGINT | N charges, as recorded for this relation. |
| `n_actions` | BIGINT | N actions, as recorded for this relation. |
| `first_year` | BIGINT | First year, as recorded for this relation. |
| `last_year` | BIGINT | Last year, as recorded for this relation. |

## snap_case_type_provisions

Each provision supplies legal authority for a type of SNAP retailer decision. The agency’s decision list supplies no individual case citations.

The federal release contains 14 rows for this table.

| Column | Type | Meaning |
| --- | --- | --- |
| `case_type_raw` | VARCHAR | Type of decision as reported by the agency. |
| `statute_id` | VARCHAR | U.S. Code provision, when the row points to a statute. |
| `cfr_node_id` | VARCHAR | CFR provision, when the row points to a regulation. |
| `relation` | VARCHAR | How the provision governs the case type. |
| `source_url` | VARCHAR | Official text of the provision. |

## snap_decision_outcomes

Each row records the outcome for one SNAP retailer decision. Join by action identifier to get the decision date and agency case number.

The federal release contains 3,101 rows for this table.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Identifier of the agency action. |
| `outcome_raw_values` | VARCHAR[] | Outcomes as reported by the agency. An empty list means the source gave no outcome. |
| `outcome` | VARCHAR | Standard form when the agency gave a single outcome. |
| `has_conflicting_outcome` | BOOLEAN | Whether the agency reported different outcomes for the same decision. |
| `decision_status` | VARCHAR | Sustained, reversed, modified or unresolved. A blank or conflicting outcome is unresolved. |
| `is_resulting_action_unspecified` | BOOLEAN | The agency’s list leaves the resulting action unspecified after modification. |

## source_coverage_years

Records for source coverage years.

The federal release contains 1,798 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `dataset_label` | VARCHAR | Dataset label, as recorded for this relation. |
| `source_id` | VARCHAR | Source id, as recorded for this relation. |
| `calendar_year` | BIGINT | Calendar year, as recorded for this relation. |
| `n_months_covered` | BIGINT | N months covered, as recorded for this relation. |
| `n_rows` | BIGINT | N rows, as recorded for this relation. |
| `n_window_months` | BIGINT | N window months, as recorded for this relation. |
| `status` | VARCHAR | Status, as recorded for this relation. |

## source_discrepancies

Records for source discrepancies.

The federal release contains 306,144 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `case_id` | VARCHAR | Case id, as recorded for this relation. |
| `field` | VARCHAR | Field, as recorded for this relation. |
| `source_a` | VARCHAR | Source a, as recorded for this relation. |
| `source_b` | VARCHAR | Source b, as recorded for this relation. |
| `statute_id` | VARCHAR | U.S. Code section id in the rules database (us:usc:&lt;title&gt;:&lt;section&gt;). |
| `n_defendants_a` | BIGINT | N defendants a, as recorded for this relation. |
| `n_defendants_b` | BIGINT | N defendants b, as recorded for this relation. |
| `kind` | VARCHAR | Kind, as recorded for this relation. |

## source_summaries

Records for source summaries.

The release contains 70 of 71 source rows.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `source_id` | VARCHAR | Source id, as recorded for this relation. |
| `agency_name` | VARCHAR | Agency name, as recorded for this relation. |
| `status` | VARCHAR | Status, as recorded for this relation. |
| `enforcement_kind` | VARCHAR | Enforcement kind, as recorded for this relation. |
| `access_route` | VARCHAR | Access route, as recorded for this relation. |
| `pulled_date` | DATE | Pulled date, as recorded for this relation. |
| `period_first_date` | DATE | Period first date, as recorded for this relation. |
| `period_last_date` | DATE | Period last date, as recorded for this relation. |
| `n_actions_loaded` | BIGINT | N actions loaded, as recorded for this relation. |
| `n_charges_loaded` | BIGINT | N charges loaded, as recorded for this relation. |
| `link_cfr_pct` | DOUBLE | Link cfr pct, as recorded for this relation. |
| `link_statute_pct` | DOUBLE | Link statute pct, as recorded for this relation. |
| `link_paragraph_pct` | DOUBLE | Link paragraph pct, as recorded for this relation. |
| `gaps_left` | VARCHAR | Gaps left, as recorded for this relation. |
| `why` | VARCHAR | Why, as recorded for this relation. |
| `deeper_route` | VARCHAR | Deeper route, as recorded for this relation. |
| `deeper_how` | VARCHAR | Deeper how, as recorded for this relation. |

## statute_caseload_statuses

Records for statute caseload statuses.

The federal release contains 182 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `statute_id` | VARCHAR | U.S. Code section id in the rules database (us:usc:&lt;title&gt;:&lt;section&gt;). |
| `caseload_status` | VARCHAR | Caseload status, as recorded for this relation. |
| `scope_note` | VARCHAR | Scope note, as recorded for this relation. |
| `status_date` | DATE | Status date, as recorded for this relation. |

## tier_benchmark_coverages

Records for tier benchmark coverages.

The federal release contains 91 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `basis` | VARCHAR | Basis, as recorded for this relation. |
| `rollup_tier` | VARCHAR | Rollup tier, as recorded for this relation. |
| `loaded_measure_kind` | VARCHAR | Loaded measure kind, as recorded for this relation. |
| `fiscal_year` | BIGINT | Fiscal year, as recorded for this relation. |
| `n_measures` | BIGINT | N measures, as recorded for this relation. |
| `n_benchmark` | HUGEINT | N benchmark, as recorded for this relation. |
| `n_loaded` | HUGEINT | N loaded, as recorded for this relation. |
| `coverage_pct` | DOUBLE | Coverage pct, as recorded for this relation. |

## tiered_agency_actions

Agency actions classified by enforcement tier. The SNAP tiers count sustained disqualifications and penalties as sanctions and show reversed, modified and unresolved decisions separately.

The federal release contains 11,318,117 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | enforcement action id, &lt;agency&gt;:&lt;dataset&gt;:&lt;native id&gt;. |
| `source_id` | VARCHAR | Source id, as recorded for this relation. |
| `dataset` | VARCHAR | the agency's dataset the row came from. |
| `action_type` | VARCHAR | Category from the source or the type of record reported by the source. |
| `state` | VARCHAR | State, as recorded for this relation. |
| `docket_printed` | VARCHAR | Docket printed, as recorded for this relation. |
| `case_id` | VARCHAR | Case id, as recorded for this relation. |
| `case_link_method` | VARCHAR | Case link method, as recorded for this relation. |
| `opened_date` | DATE | Opened date, as recorded for this relation. |
| `opened_date_precision` | VARCHAR | Opened date precision, as recorded for this relation. |
| `closed_date` | DATE | Closed date, as recorded for this relation. |
| `closed_date_precision` | VARCHAR | Closed date precision, as recorded for this relation. |
| `penalty_proposed_usd` | DOUBLE | Penalty proposed usd, as recorded for this relation. |
| `penalty_assessed_usd` | DOUBLE | Penalty assessed usd, as recorded for this relation. |
| `penalty_paid_usd` | DOUBLE | Penalty paid usd, as recorded for this relation. |
| `source_url` | VARCHAR | Public source locator when recorded. |
| `is_respondent_individual` | BOOLEAN | Is respondent individual, as recorded for this relation. |
| `entity_id` | BIGINT | Entity id, as recorded for this relation. |
| `penalty_kind` | VARCHAR | Penalty kind, as recorded for this relation. |
| `redress_usd` | DOUBLE | Redress usd, as recorded for this relation. |
| `penalty_best_usd` | DOUBLE | Penalty best usd, as recorded for this relation. |
| `penalty_best_basis` | VARCHAR | Penalty best basis, as recorded for this relation. |
| `penalty_best_year` | BIGINT | Penalty best year, as recorded for this relation. |
| `penalty_best_in_2025_usd` | DOUBLE | Penalty best in 2025 usd, as recorded for this relation. |
| `case_link_confidence` | VARCHAR | Case link confidence, as recorded for this relation. |
| `event_id` | VARCHAR | Event id, as recorded for this relation. |
| `is_event_primary` | BOOLEAN | Is event primary, as recorded for this relation. |
| `agency_id` | VARCHAR | agency id (federal_reference.agencies; the agency views of the rules and enforcement databases). |
| `enforcement_tier` | VARCHAR | Enforcement category for the action. Vacated mine safety decisions are `reversed_decision`. Pipeline reconsideration decisions without a reported result are `unresolved_decision` unless a penalty was collected on or after the decision. Both categories are outside the sanction count. |
| `enforcement_tier_rule` | VARCHAR | Enforcement tier rule, as recorded for this relation. |
| `instrument_key` | VARCHAR | Instrument key, as recorded for this relation. |
| `respondent_type` | VARCHAR | Respondent type, as recorded for this relation. |
| `decision_status` | VARCHAR | SNAP decision status. Blank for other sources. |
| `is_resulting_action_unspecified` | BOOLEAN | The agency’s list leaves the resulting action unspecified after a SNAP decision was modified. Blank for other sources. |

## unresolved_case_candidates

Records for unresolved case candidates.

The federal release contains 376,113 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `document_id` | VARCHAR | document id: doj:&lt;uuid&gt;, cl-opinion:&lt;cluster id&gt;, pacer-docket:&lt;hash&gt;, recap-doc:&lt;docket&gt;:&lt;entry&gt;. |
| `case_id` | VARCHAR | Case id, as recorded for this relation. |
| `basis` | VARCHAR | Basis, as recorded for this relation. |

## load_inputs

One row per public input used by a recorded load.

The federal release contains 784 rows for this table.

| Column | Type | Meaning |
| --- | --- | --- |
| `load_id` | VARCHAR | Load id. |
| `source_id` | VARCHAR | Source id. |
| `publisher` | VARCHAR | Publisher. |
| `dataset` | VARCHAR | Dataset. |
| `source_url` | VARCHAR | Source url. |

## agency_action_records

Records in the public download.

The federal release contains 11,318,117 rows for this table.

| Column | Type | Meaning |
| --- | --- | --- |
| `action_id` | VARCHAR | Action id. |
| `source_id` | VARCHAR | Source id. |
| `dataset` | VARCHAR | Dataset. |
| `respondent_org` | VARCHAR | Respondent org. |
| `state` | VARCHAR | State. |
| `docket_printed` | VARCHAR | Docket printed. |
| `case_id` | VARCHAR | Case id. |
| `opened_date` | DATE | Opened date. |
| `opened_date_precision` | VARCHAR | Opened date precision. |
| `closed_date` | DATE | Closed date. |
| `closed_date_precision` | VARCHAR | Closed date precision. |
| `penalty_proposed_usd` | DOUBLE | Penalty proposed usd. |
| `penalty_assessed_usd` | DOUBLE | Penalty assessed usd. |
| `penalty_paid_usd` | DOUBLE | Penalty paid usd. |
| `source_url` | VARCHAR | Source url. |
| `is_respondent_individual` | BOOLEAN | Is respondent individual. |
| `entity_id` | BIGINT | Entity id. |
| `penalty_kind` | VARCHAR | Penalty kind. |
| `redress_usd` | DOUBLE | Redress usd. |
| `penalty_best_usd` | DOUBLE | Penalty best usd. |
| `penalty_best_basis` | VARCHAR | Penalty best basis. |
| `penalty_best_year` | BIGINT | Penalty best year. |
| `penalty_best_in_2025_usd` | DOUBLE | Penalty best in 2025 usd. |
| `event_id` | VARCHAR | Event id. |
| `is_event_primary` | BOOLEAN | Is event primary. |
| `agency_id` | VARCHAR | Agency id. |
| `action_type` | VARCHAR | Action type. |
| `case_link_method` | VARCHAR | Case link method. |
| `case_link_confidence` | VARCHAR | Case link confidence. |
| `source_url_kind` | VARCHAR | Whether the link opens a collection, an individual source page or an edition of a report. |
| `source_record_locator` | VARCHAR | Publisher’s record number or row in a dated publisher listing, where available. |
| `report_page` | BIGINT | Page of the source report as recorded by the loader. |
| `enforcement_classification_id` | VARCHAR | Enforcement classification id. |
| `action_number` | INTEGER | Action number within this download. Use `action_id` to join across releases. |

## charge_records

Records in the public download.

The federal release contains 21,386,007 rows for this table.

| Column | Type | Meaning |
| --- | --- | --- |
| `charge_id` | BIGINT | Charge id. |
| `subject_kind` | VARCHAR | Subject kind. |
| `case_id` | VARCHAR | Case id. |
| `document_id` | VARCHAR | Document id. |
| `source_id` | VARCHAR | Source id. |
| `stage` | VARCHAR | Stage. |
| `seq` | BIGINT | Seq. |
| `statute_id` | VARCHAR | Statute id. |
| `statute_sub` | VARCHAR | Statute sub. |
| `cfr_printed` | VARCHAR | Cfr printed. |
| `cfr_part_id` | VARCHAR | Cfr part id. |
| `cfr_section_id` | VARCHAR | Cfr section id. |
| `cfr_paragraph` | VARCHAR | Cfr paragraph. |
| `offense_level` | VARCHAR | Offense level. |
| `disposition_code` | VARCHAR | Disposition code. |
| `prison_months` | DOUBLE | Prison months. |
| `probation_months` | DOUBLE | Probation months. |
| `fine_usd` | DOUBLE | Fine usd. |
| `charge_date` | DATE | Charge date. |
| `charge_date_precision` | VARCHAR | Charge date precision. |
| `charge_date_kind` | VARCHAR | Charge date kind. |
| `count_group_id` | BIGINT | Count group id. |
| `offense_group_id` | BIGINT | Offense group id. |
| `link_level` | VARCHAR | Link level. |
| `link_basis` | VARCHAR | Link basis. |
| `rule_version_id` | VARCHAR | Rule version id. |
| `statute_printed` | VARCHAR | Statute printed. |
| `statute_method` | VARCHAR | Statute method. |
| `cfr_method` | VARCHAR | Cfr method. |
| `source_rule_code` | VARCHAR | Source rule code. |
| `charge_text` | VARCHAR | Charge text. |
| `disposition` | VARCHAR | Disposition. |
| `penalty_text` | VARCHAR | Penalty text. |
| `case_link_method` | VARCHAR | Case link method. |
| `action_number` | INTEGER | Action number within this download. Use `action_id` to join across releases. |
| `action_id` | VARCHAR | Source action identifier when it can be published. A neutral key replaces an identifier that could reveal a name. |
