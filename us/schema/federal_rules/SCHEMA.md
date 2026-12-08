# Rules schema

Each entry gives the record type, row counts and field meanings. The companion data description gives the sources and how the records were made.

CFR paragraph identifiers start with the section or section version identifier, followed by `#` and the paragraph path. Flat, unaddressed or repeated paths can end in `~t` and eight hexadecimal characters from a BLAKE2b digest of the section identifier and normalized paragraph text. Identical text on the same path can add a suffix such as `-2`.

## act_heading_cites

one row per (grant statute, CFR section) where the part or subpart heading names an Act whose sections the section cites, and the grant is outside that Act and cited only in the part line : regulation_reaches leaves such a route unsettled, "other law named (...)", unless the penalty is in act_penalty_names for the Act or a grant check said yes.

The federal release contains 149,788 rows for this table.

Record keys: grant_statute_id, cfr_section_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `grant_statute_id` | VARCHAR | the grant statute cited only in the part line. |
| `cfr_section_id` | VARCHAR | the CFR section. |
| `provenance_kind` | VARCHAR | official source, script, model read or hand fix, joined with + in the order the row passed through them. |
| `act_names` | VARCHAR[] | Names of the laws as cited. |
| `named_in` | VARCHAR | part heading or subpart heading. |

## act_penalty_names

one row per penalty statute exempt from the joint authority line rule for an Act: the penalty is a section of the Act, or its violation words name the Act ("in the same manner as a violation of" doesn't count).

The federal release contains 253 rows for this table.

Record keys: statute_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `statute_id` | VARCHAR | the penalty statute. |
| `provenance_kind` | VARCHAR | official source, script, model read or hand fix, joined with + in the order the row passed through them. |
| `act_names` | VARCHAR[] | Names of the laws as cited. |

## acts

one row per Public Law or older session law the U.S. Code credits or amendment notes name.

The federal release contains 10,434 rows for this table.

Record keys: law_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `law_id` | VARCHAR | law id: us:pl:&lt;congress_number&gt;-&lt;number&gt; for a Public Law, us:act:&lt;date&gt;:&lt;chapter or section&gt; for an older session law (home: rules acts). |
| `law_kind_detail` | VARCHAR | for a session law, the loader's words for the type of law. |
| `congress_number` | INTEGER | the Congress that passed a Public Law (NULL for a session law). |
| `law_number` | INTEGER | the Public Law number within its Congress (NULL for a session law). |
| `chapter` | VARCHAR | the session-law chapter or section designation (s2, ch152); NULL for a Public Law. |
| `enacted_date` | DATE | date of the law. |
| `statutes_at_large_cite` | VARCHAR | the first Statutes at Large page the Code cites for the law (83 Stat. 144). |
| `statutes_at_large_cites` | VARCHAR[] | every Statutes at Large page the Code cites for the law (LIST). |
| `n_sections_with_credit` | INTEGER | number of sections with credit. |
| `n_amendment_notes` | INTEGER | number of amendment notes. |
| `law_kind` | VARCHAR | public law or session law. |
| `n_sections_enacted` | BIGINT | Code sections whose source credit names it first. |
| `n_sections_amended` | BIGINT | Code sections it amended. |
| `n_amendment_links` | BIGINT | amendment notes naming it. |
| `label` | VARCHAR | Heading recorded in the official source. |
| `govinfo_link` | VARCHAR | Govinfo link, as recorded for this relation. |

## cfr_amendment_dates

one row per CFR unit and date the eCFR versioner says it changed (since its record began), the last change before the record, and removals.

The federal release contains 361,868 rows for this table.

Record keys: cfr_node_id, date_kind, change_date, seq. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_node_id` | VARCHAR | CFR unit id whose level varies: a section, part, subpart or chapter (home: rules nodes). |
| `date_kind` | VARCHAR | amended, last change before the record, removed. |
| `change_date` | DATE | the change date. |
| `seq` | INTEGER | order of the change among the unit's amendments. |
| `is_substantive` | BOOLEAN | flag: substantive (true or false; NULL where unknown). |
| `is_removed` | BOOLEAN | flag: removed (true or false; NULL where unknown). |
| `issue_dates` | DATE[] | the eCFR issue dates of the change. |
| `fr_match` | VARCHAR | whether the Federal Register record matches (lsa only, both, neither ...). |
| `ecfr_identifier` | VARCHAR | the versioner's identifier for the unit at that date. |
| `ecfr_name` | VARCHAR | the versioner's printed name at that date. |

## cfr_incorporations

one row per CFR section and standard it incorporates by reference.

The federal release contains 15,335 rows for this table.

Record keys: cfr_section_id, standard_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_section_id` | VARCHAR | CFR section id, us:cfr:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `standard_id` | VARCHAR | the standard incorporated (incorporated_standards.standard_id, us:ibr:<12 hex characters>). |
| `link_route` | VARCHAR | ibr_list, ibr_list_entry, inline_parser, inline_read (a model read: read_id). |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `evidence` | VARCHAR | Official regulation text that names the standard. Older findings without supporting text are marked unverified. |
| `is_unverified` | BOOLEAN | True if the archived prompt is unavailable and the official evidence fails to support the finding. False if the evidence supports it. Null for reads outside this check. |

## cfr_part_duty_labels

one row per CFR part the map labelled: whom its rules bind and the rule type, from the part heading. Orders reading; never decides it.

The federal release contains 9,649 rows for this table.

Record keys: cfr_part_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_part_id` | VARCHAR | the part node; the model's label resolved to the part of its unit with that number. |
| `rule_kind` | VARCHAR | safety or technical standard, licensing or approval, reporting or records, conduct on federal property, program or grant rules, procedure or hearings, agency organization or internal, fees, other. |
| `duties` | VARCHAR | private (binds people or businesses outside the government), internal (organizes the agency, its procedures, or its staff and grantees' paperwork), mixed (both), unclear. |

## cfr_section_changes

one row per link from a CFR unit to a Federal Register document that enacted or amended it (the eCFR source notes and the List of CFR Sections Affected); was the enacted_by and amended_by edges to us:fr ids.

The federal release contains 914,434 rows for this table.

Record keys: cfr_node_id, fr_document_id, change_role. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_node_id` | VARCHAR | the section, or the part, subpart or subchapter that prints its own note. |
| `fr_document_id` | VARCHAR | Opaque stable SHA-256 identifier; joins use the same transformation across tables. |
| `link_route` | VARCHAR | how the link was made. |
| `change_date` | DATE | the change date. |
| `position` | INTEGER | order within its parent, from 1. |
| `note_seq` | INTEGER | order of the citation within a source note that names several documents for one unit. |
| `inherited_from_cfr_node_id` | VARCHAR | where the section takes the cite from a source note printed higher up: the level that printed it (part, subpart, subject_group). |
| `confidence` | VARCHAR | high, medium or low. |
| `is_from_lsa_range` | BOOLEAN | flag: from lsa range (true or false; NULL where unknown). |
| `in_source_notes` | BOOLEAN | flag: in source notes (true or false; NULL where unknown). |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `change_role` | VARCHAR | enacted_by or amended_by. |
| `node_level` | VARCHAR | Node level, as recorded for this relation. |
| `verb` | VARCHAR | Verb, as recorded for this relation. |
| `verb_printed` | VARCHAR | Verb printed, as recorded for this relation. |
| `date_printed` | VARCHAR | Date printed, as recorded for this relation. |
| `note_level` | VARCHAR | Note level, as recorded for this relation. |
| `note_owner_printed` | VARCHAR | Note owner printed, as recorded for this relation. |
| `section_state` | VARCHAR | Section state, as recorded for this relation. |
| `parse` | VARCHAR | Parse, as recorded for this relation. |
| `cite_printed` | VARCHAR | Cite printed, as recorded for this relation. |
| `correction_outcome` | VARCHAR | Correction outcome, as recorded for this relation. |
| `correction_basis` | VARCHAR | Correction basis, as recorded for this relation. |
| `checks` | VARCHAR[] | Checks, as recorded for this relation. |
| `record` | VARCHAR | lsa (List of CFR Sections Affected: the annual issues 1997-2026, and the 1986-2000 compilation for 1986-1996, load_id govinfo-lsa-compilation-1986-2000-&lt;date&gt;) or the source note. |
| `lsa_document_confidence` | VARCHAR | Lsa document confidence, as recorded for this relation. |
| `lsa_entries` | JSON | JSON: the LSA entries behind the link (issue, granule, line_no, action, cite, raw_line; a compilation entry has the volume package LSA-COMP-1986-2000-vol&lt;n&gt; as issue and the calendar year as year). |
| `corrected` | JSON | JSON: the corrected cite where the printed one was wrong. |
| `evidence` | VARCHAR | quote or note that supports the row. |

## cfr_section_current_successors

one row per (row of cfr_section_successors, end of chain): the row's successor followed through every later redesignation or removal to a section in force today; a removal or a "not stated" row is its own end

The release contains 17,319 of 17,319 source rows (0 withheld under the reuse policy).

Record keys: cfr_successor_id, current_cfr_section_id. Keys are descriptive; uniqueness is checked only where the validation record states it

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_successor_id` | BIGINT | the row of cfr_section_successors the chain starts from (its old section, paragraph and change) |
| `current_cfr_section_id` | VARCHAR | the section in force today the chain ends at; null when it ends in a removal or the sources stop |
| `chain_outcome` | VARCHAR | current successor, no successor found (the chain ends at a removal where the script found no destination), not stated |
| `chain_cfr_section_ids` | VARCHAR[] | the old section and every successor on the way (LIST) |
| `n_changes` | INTEGER | changes followed |
| `last_change_date` | DATE | date of the last change followed |

Stored aggregate counts describe the source snapshot; they weren't recomputed after release exclusions.

## cfr_section_duties

one row per CFR section of the tree: the rule type, from its own heading and its subpart and part headings.

The federal release contains 227,882 rows for this table.

Record keys: cfr_section_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_section_id` | VARCHAR | the CFR section. |
| `duty_label` | VARCHAR | duties on the public (the section can tell a regulated party what it must or must not do), procedure or organization (how the agency is organized and works, procedure for proceedings before it), grant or program criteria (how the agency runs a benefit, grant, loan or payment program), definitions, purpose or scope (no duty of its own), empty ("[Reserved]", or no text). |
| `provenance_kind` | VARCHAR | model read (the duty map read labelled it) or script (the section prints no text: empty without a read). |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |

## cfr_section_successors

one row per (old CFR section, change, new section or none): what the List of CFR Sections Affected, the Federal Register document that made the change (its amendatory text, distribution and derivation tables, preamble) or the eCFR versioner says the section became.

The federal release contains 17,270 rows for this table.

Record keys: cfr_successor_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_successor_id` | BIGINT | row number (stable only within a build). |
| `old_cfr_section_id` | VARCHAR | the section as it was numbered before the change (most are no node of the current tree). |
| `change_kind` | VARCHAR | redesignated, transferred, moved (a table or sentence moves its requirements), removed, removed_and_reserved; null when no record of a change was found. |
| `successor_status` | VARCHAR | named (a source names what it became), no successor found (removed, and the script found no destination in the official text: no source of the same change names a successor, nor does any sentence of the document pair the section with words that move its content; it doesn't mean none exists), successor described, not mapped (the document says in words where the content went, quoted, but names no section the script can map) or the source leaves it unstated (the sources don't say). |
| `new_cfr_section_id` | VARCHAR | the section (or part) the source names as its successor, as numbered right after the change; null when none is named. |
| `change_date` | DATE | when the change took effect: the Federal Register document's effective date, else its publication date, else the LSA issue month or compilation year, else the eCFR versioner's removal date. |
| `change_date_precision` | VARCHAR | day, month or year. |
| `change_fr_document_id` | VARCHAR | Federal Register document for the change. |
| `source_url` | VARCHAR | Public source locator when recorded. |
| `is_document_text_checked` | BOOLEAN | true when the Federal Register document's text was read for the change and any successor. |
| `provenance_kind` | VARCHAR | official source + script, or model read (a read of the removal notice changed the row: its successor, or the quote that confirms no destination). |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `quote` | VARCHAR | Quotation from the source. |
| `lsa_line` | VARCHAR | Line from the List of CFR Sections Affected. |
| `old_paragraph` | VARCHAR | the paragraph of the old section the source maps, when it maps paragraphs ("75.383(a) ... 75.1505"); null for the whole section. |
| `new_paragraph` | VARCHAR | the paragraph of the new section the source names, if any. |
| `change_date_basis` | VARCHAR | which of the dates change_date is. |
| `change_document_number` | VARCHAR | the Federal Register document number of the document that made the change (null when no document is known). |
| `change_fr_citation` | VARCHAR | its citation (71 FR 71430). |
| `quote_kind` | VARCHAR | amendatory text, distribution table, derivation table, distribution table (other document), preamble, document sentence (the sentence that describes where the content went), model read (the words a model read of the notice quoted, checked by script to be in the notice), LSA entry, eCFR versioner. |
| `quote_document_number` | VARCHAR | the Federal Register document the quote is from (differs from change_document_number only for a table printed in another document). |
| `evidence_kinds` | VARCHAR[] | every kind of source that agrees with the row (LIST). |
| `mapping_note` | VARCHAR | how a range, part or table was read onto this section (range offset, section of the part ...), or why no record exists. |
| `conflict_note` | VARCHAR | where two sources disagree, what the other says; null when none. |

## cfr_unit_summaries

one row per CFR chapter, or per title for the parts under no chapter: what its rules cover and who must follow them, written by a model from its part headings (headings only).

The federal release contains 466 rows for this table.

Record keys: cfr_node_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_node_id` | VARCHAR | the chapter node (us:cfr:&lt;title&gt;:ch:&lt;chapter&gt;), or the title node (us:cfr:&lt;title&gt;) for the parts under no chapter. |
| `summary` | VARCHAR | one or two sentences: what the rules cover and who must follow them. |
| `shape` | VARCHAR | the kind of law: agency rules program, criminal code, tax, benefits, grants or spending, government organization or personnel, federal lands, waters or places, trade, customs or export control, financial regulation, national security or emergency powers, courts, procedure or remedies, ceremonial or charters, repealed or empty, or other: <the model's words>. |
| `also_shapes` | VARCHAR[] | other shapes it also takes (LIST). |
| `who_must_comply` | VARCHAR | who must comply, in a few words. |
| `notes` | VARCHAR | the model's note, often what the headings leave unclear; null when none. |

## civil_penalties

one row per civil penalty a section states: one conduct, one liable class, one way of imposing it; its amounts are rows of civil_penalty_amounts and what it punishes rows of civil_penalty_targets.

The federal release contains 1,241 rows for this table.

Record keys: civil_penalty_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `civil_penalty_id` | VARCHAR | &lt;statute id&gt;!civil:&lt;n&gt;, n in reading order and unique to this record. |
| `statute_id` | VARCHAR | the section stating it. |
| `position` | INTEGER | n. |
| `paragraph_id` | VARCHAR | the paragraph node the cite names, the finest the tree holds (script); null when the cite names none. |
| `mental_state` | VARCHAR | the mental-state words, or none stated. |
| `conduct_quote` | VARCHAR | Words describing the conduct. |
| `amount_quote` | VARCHAR | Words setting the amount. |
| `cite` | VARCHAR | the penalty's cite as read, with " sentence 2" where a paragraph holds two. |
| `liable` | VARCHAR | who's liable, as read. |
| `imposed_by` | VARCHAR | agency assessment, civil action, either; null when the section doesn't say. |
| `imposing_officials` | VARCHAR[] | the officials or agencies named, as printed (LIST). |

## civil_penalty_amounts

one row per amount rung of a civil penalty: rung 0 the base, then the higher or lower amounts for a circumstance in reading order.

The federal release contains 1,569 rows for this table.

Record keys: civil_penalty_id, rung. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `civil_penalty_id` | VARCHAR | the civil penalty. |
| `rung` | INTEGER | 0 the base amount; 1, 2 ... the graded rungs. |
| `max_amount_printed` | VARCHAR | Maximum amount as printed. |
| `max_usd` | DOUBLE | the maximum in dollars when the printed form is one dollar figure (script). |
| `min_amount_printed` | VARCHAR | Minimum amount as printed. |
| `min_usd` | DOUBLE | the minimum in dollars (script). |
| `amount_basis` | VARCHAR | per violation, per day, per violation per day, total, as printed. |
| `quote` | VARCHAR | Quotation from the source. |
| `amount_basis_printed` | VARCHAR | Basis for the amount as printed. |
| `condition` | VARCHAR | the circumstance of a graded rung; null for the base. |

## civil_penalty_pointers

one row per sentence that makes conduct liable to a civil penalty stated in another section; its targets are rows of civil_penalty_targets.

The federal release contains 74 rows for this table.

Record keys: civil_pointer_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `civil_pointer_id` | VARCHAR | &lt;statute id&gt;!civil_pointer:&lt;n&gt;. |
| `statute_id` | VARCHAR | the section holding the sentence. |
| `position` | INTEGER | n. |
| `penalty_statute_id` | VARCHAR | that section (script); null when the words name no Code section. |
| `quote` | VARCHAR | Quotation from the source. |
| `penalty_cite_printed` | VARCHAR | Penalty citation as printed. |
| `penalty_subsection` | VARCHAR | the subsection named (script). |

## civil_penalty_sections

one row per U.S. Code section the civil read read: whether it states a civil money penalty, only points to one stated elsewhere, or states none.

The federal release contains 760 rows for this table.

Record keys: statute_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `statute_id` | VARCHAR | the section. |
| `kind` | VARCHAR | civil penalty section, points elsewhere, no civil penalty (its penalties and pointers are rows of civil_penalties and civil_penalty_pointers). |
| `reader_notes` | VARCHAR | the read's notes; null when none. |

## column_sources

One row per field and recorded source.

The federal release contains 1,129 rows for this table.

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

## edges

one row per link between two units of the codes.

The federal release contains 7,343,950 rows for this table.

Record keys: src, dst, kind. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `src` | VARCHAR | node id the link starts from. |
| `dst` | VARCHAR | node id the link points to. |
| `kind` | VARCHAR | authorizes (statute -> CFR section, from the authority lines; precision rank in attrs), refers_to (paragraph -> paragraph of the same section or title), incorporates (CFR section -> CFR section). |
| `route` | VARCHAR | how the link was made. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `evidence` | VARCHAR | the printed words the link was read from, where kept. |

## federal_crime_counts

Counts for the U.S. Code and CFR, together and separately. The Baker-style U.S. Code count has its own row.

The release contains 4 of 4 source rows (0 withheld under the reuse policy).

Record keys: Source grain; no unique key asserted. Keys are descriptive; uniqueness is checked only where the validation record states it

| Column | Type | Meaning |
| --- | --- | --- |
| `reach_group` | VARCHAR | Reach group, as recorded by the source |
| `sort_order` | INTEGER | Sort order, as recorded by the source |
| `law_source` | VARCHAR | The body of law counted. Values are `USC and CFR`, `USC` and `CFR`. |
| `n_sections` | BIGINT | number of sections |
| `n_paragraph_items` | HUGEINT | Number of counted items. A CFR item marks a prohibition in the regulation. A U.S. Code item follows a penalty offense where one is recorded. |
| `n_acts` | HUGEINT | number of acts |
| `n_crimes_baker` | HUGEINT | U.S. Code crimes counted using the Baker method, which counts variants listed together once. |

Stored aggregate counts describe the source snapshot; they weren't recomputed after release exclusions.

## federal_crime_items

One row per counted crime item. A CFR item marks a prohibition in the regulation. A U.S. Code item follows a penalty offense when the penalty reading identifies one. Otherwise the item comes from the original crime reading.

The [offense item method](#building-offense-items) explains how we carry over acts and assign classes.

The release contains 303,974 of 303,974 source rows (0 withheld under the reuse policy).

Record keys: statute_id, offense_id, cfr_section_id, paragraph_id, item_number, agency_id. Keys are descriptive; uniqueness is checked only where the validation record states it

| Column | Type | Meaning |
| --- | --- | --- |
| `law_source` | VARCHAR | The body of law that supplies the item, `USC` or `CFR`. |
| `statute_id` | VARCHAR | United States Code section identifier, such as us:usc:18:1001 |
| `cfr_section_id` | VARCHAR | CFR section id, us:cfr:&lt;title&gt;:&lt;section&gt; (home: rules nodes) |
| `item_number` | INTEGER | Item number, as recorded by the source |
| `paragraph_printed` | VARCHAR | paragraph as the source printed it (evidence, beside the id it resolves to where available) |
| `paragraph_id` | VARCHAR | CFR paragraph identifier. Some identifiers end in eight hexadecimal characters derived from the section identifier and normalized paragraph text |
| `title_number` | INTEGER | Title number, as recorded by the source |
| `agency_id` | VARCHAR | agency id, the slug (home: federal_reference.agencies) |
| `offense_class` | VARCHAR | Offense class, as recorded by the source |
| `mental_state` | VARCHAR | Mental state, as recorded by the source |
| `conduct_quote` | VARCHAR | Words describing the conduct |
| `offense_id` | VARCHAR | Penalty offense for a U.S. Code item where one is recorded. Blank for CFR items and items from the original U.S. Code reading. |

## federal_crime_sections

Records for federal crime sections.

The federal release contains 44,678 rows for this table.

Record keys: statute_id, cfr_section_id, cfr_part_id, agency_id, top_tier_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `law_source` | VARCHAR | The body of law that supplies the section, `USC` or `CFR`. |
| `statute_id` | VARCHAR | United States Code section identifier, such as us:usc:18:1001. |
| `cfr_section_id` | VARCHAR | CFR section id, us:cfr:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `title_number` | INTEGER | Title number, as recorded by the source. |
| `cfr_part_id` | VARCHAR | CFR part id, us:cfr:&lt;title&gt;:&lt;part&gt; (home: rules nodes). |
| `agency_id` | VARCHAR | agency id, the slug (home: federal_reference.agencies). |
| `n_items` | BIGINT | Number of items counted in the section. Items and grading samples may have different units. |
| `n_acts` | HUGEINT | number of acts. |
| `n_crimes_baker` | BIGINT | number of crimes baker. |
| `offense_class` | VARCHAR | For CFR sections, the highest class across reaching penalties, including those that depend on intent, knowing endangerment, death or injury. For example, 21 U.S.C. 333(a)(2) reaches what 333(a)(1) reaches. For U.S. Code sections, the range from lowest to highest across applicable penalty tiers and grades, leaving out steps that require a prior conviction. Where the penalty reading supplies no class, the recorded basis explains the fallback. |
| `max_term_days` | INTEGER | Maximum term in days. For U.S. Code sections with penalty grades, this is the longest fixed term among the applicable grades, leaving out steps that require a prior conviction. |
| `is_life_term` | BOOLEAN | Whether the section can carry a life term, or blank if unknown. In the U.S. Code tally, this also covers grades that allow death. |
| `mental_state` | VARCHAR | Mental state as recorded for the section. The U.S. Code tally shows the least demanding state recorded for the counted items in the section. |
| `penalty_statute_ids` | VARCHAR[] | penalty: list of United States Code section identifier, us:usc:&lt;title&gt;:&lt;section&gt;. |
| `top_tier_id` | VARCHAR | The tier with the heaviest base term. Life comes first, then the longest term, then the largest fine where applicable. |
| `top_step_max_term_days` | INTEGER | the longest term after a prior conviction among the reaching tiers, in days. |
| `max_term_days_first_violation` | INTEGER | the longest term among those plain first-violation tiers, in days. |
| `mental_states` | VARCHAR[] | Mental states, as recorded for this relation. |
| `offense_class_basis` | VARCHAR | Offense class basis, as recorded for this relation. |
| `class_first_violation` | VARCHAR | Class first violation, as recorded for this relation. |
| `first_violation_note` | VARCHAR | First violation note, as recorded for this relation. |
| `offense_class_top` | VARCHAR | Highest class in the range, or the only class where one is recorded. |

## flat_penalty_steps

Records for flat penalty steps.

The federal release contains 1,720 rows for this table.

Record keys: tier_id, read_id, load_id, grade_id, ladder_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `tier_id` | VARCHAR | penalty tier id, &lt;statute id&gt;!tier:&lt;n&gt; (home: rules penalty_tiers). |
| `step` | INTEGER | the step number within the ladder. |
| `max_term` | VARCHAR | the most prison time at this step, in words. |
| `max_term_days` | INTEGER | the most prison time at this step, in days (NULL where not a number). |
| `is_life_term` | BOOLEAN | flag: life term (true or false; NULL where unknown). |
| `min_term` | VARCHAR | the least prison time at this step, in words. |
| `min_term_days` | INTEGER | the least prison time at this step, in days. |
| `fine_max_usd` | BIGINT | fine max, in U.S. dollars. |
| `provenance_kind` | VARCHAR | how the row was made: official source, script, model read or hand fix, or several joined with " + " in the order the row passed through them. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `offense_class` | VARCHAR | the offense class of 18 U.S.C. 3559(a) the step's maximum term falls in. |
| `fine_basis` | VARCHAR | where the fine comes from: amount (the section states one), schedule (18 U.S.C. 3571 by class), as read, none stated. |
| `grade_id` | VARCHAR | penalty grade id, &lt;statute id&gt;!grade:&lt;n&gt; (home: rules penalty_grades). |
| `ladder_id` | VARCHAR | step ladder id, &lt;statute id&gt;!ladder:&lt;n&gt; (home: rules penalty_ladders). |
| `quote` | VARCHAR | Quotation from the source. |
| `circumstance` | VARCHAR | Circumstance, as recorded for this relation. |
| `condition` | VARCHAR | Condition, as recorded for this relation. |
| `fine` | VARCHAR | Fine, as recorded for this relation. |

## flat_penalty_tiers

Records for flat penalty tiers.

The federal release contains 3,210 rows for this table.

Record keys: tier_id, statute_id, read_id, load_id, offense_id, base_grade_id, ladder_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `tier_id` | VARCHAR | penalty tier id, &lt;statute id&gt;!tier:&lt;n&gt; (home: rules penalty_tiers). |
| `statute_id` | VARCHAR | United States Code section identifier, such as us:usc:18:1001. |
| `position` | INTEGER | order within its parent, from 1. |
| `max_term` | VARCHAR | the most prison time, in words (the grade's, else the offense's, else the section's). |
| `max_term_days` | INTEGER | the most prison time in days (NULL where not a number). |
| `is_life_term` | BOOLEAN | flag: life term (true or false; NULL where unknown). |
| `min_term` | VARCHAR | the least prison time, in words. |
| `min_term_days` | INTEGER | the least prison time in days. |
| `fine_max_usd` | BIGINT | fine max, in U.S. dollars. |
| `is_fined_under_title_18` | BOOLEAN | flag: fined under title 18 (true or false; NULL where unknown). |
| `term_basis` | VARCHAR | Words or source basis for the term. |
| `mental_state` | VARCHAR | the mental state the tier requires (willful, knowing, negligent, none stated ...). |
| `is_also_willful` | BOOLEAN | flag: also willful (true or false; NULL where unknown). |
| `n_steps` | INTEGER | number of steps. |
| `is_hand_corrected` | BOOLEAN | flag: hand corrected (true or false; NULL where unknown). |
| `provenance_kind` | VARCHAR | how the row was made: official source, script, model read or hand fix, or several joined with " + " in the order the row passed through them. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `offense_class` | VARCHAR | the offense class of 18 U.S.C. 3559(a) the maximum term falls in. |
| `fine_basis` | VARCHAR | where the fine comes from: amount, schedule, as read, none stated. |
| `offense_id` | VARCHAR | penalty offense id, &lt;statute id&gt;!offense:&lt;n&gt; (home: rules penalty_offenses). |
| `base_grade_id` | VARCHAR | the grade the tier's values come from (penalty_grades). |
| `ladder_id` | VARCHAR | step ladder id, &lt;statute id&gt;!ladder:&lt;n&gt; (home: rules penalty_ladders). |
| `is_fact_keyed` | BOOLEAN | true when the tier's rungs are equal alternatives keyed to a fact (penalty_fact_rungs): max_term and offense_class are then the range over its rungs and max_term_days is NULL. |
| `max_term_days_low` | INTEGER | the lowest maximum (days) over the tier's rungs (a fact-keyed tier) or its maximum. |
| `max_term_days_high` | INTEGER | the highest maximum (days) likewise. |
| `grade_levels` | VARCHAR | felony, misdemeanor, infraction, or several joined by "or" for a fact-keyed tier whose rungs differ. |
| `act_quote` | VARCHAR | Words describing the act. |
| `term_quote` | VARCHAR | Words setting the term. |
| `mental_state_quote` | VARCHAR | Words stating the required mental state. |
| `cite` | VARCHAR | Cite, as recorded for this relation. |
| `paragraphs` | VARCHAR[] | Paragraphs, as recorded for this relation. |
| `fine` | VARCHAR | Fine, as recorded for this relation. |
| `alternatives` | VARCHAR[] | Alternatives, as recorded for this relation. |
| `further_intent` | VARCHAR | Further intent, as recorded for this relation. |
| `knowledge_of_law` | VARCHAR | Knowledge of law, as recorded for this relation. |
| `purpose_required` | VARCHAR | Purpose required, as recorded for this relation. |
| `pending` | VARCHAR | Pending, as recorded for this relation. |
| `lower_rung_of` | VARCHAR | Lower rung of, as recorded for this relation. |
| `lower_rung_of_tier` | VARCHAR | Lower rung of tier, as recorded for this relation. |
| `offense_class_rule` | VARCHAR | Offense class rule, as recorded for this relation. |

## fr_documents

one row per Federal Register document cited in a CFR source note or in the List of CFR Sections Affected, with its lookup: the Federal Register API for 1994 on, the index of GovInfo's scanned issues for 1936-1993 (every issue).

The federal release contains 183,437 rows for this table.

Record keys: fr_document_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `fr_document_id` | VARCHAR | Opaque stable SHA-256 identifier; joins use the same transformation across tables. |
| `volume` | INTEGER | Federal Register volume. |
| `cite_date` | DATE | the date printed with the cite. |
| `n_notes` | INTEGER | source notes printing it. |
| `n_sections_linked` | INTEGER | CFR units linked to it. |
| `agency_ids` | VARCHAR[] | agencies the API lists (federal_reference slugs). |
| `publication_date` | DATE | the publication date. |
| `effective_date` | DATE | the effective date. |
| `start_page` | INTEGER | the first page of the document. |
| `end_page` | INTEGER | the last page of the document. |
| `docket_ids` | VARCHAR[] | Recorded docket codes. We withhold entries that carry other text. |
| `match_basis` | VARCHAR | how the cited page was matched to the document (date and page range, the LSA page index with page range and CFR part ...; govinfo issue scan: page range + section mentioned ... for 1936-1993 source-note pages, lsa page index: govinfo issue scan: ... for 1986-1993 pages only the LSA compilation cites). |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `lookup_load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `lookup_fetched_date` | DATE | when the lookup ran. |
| `doc_type` | VARCHAR | Federal Register document type. |
| `title` | VARCHAR | Title when the document is a rule, proposed rule, correction or presidential document. |
| `citation` | VARCHAR | Federal Register citation. |
| `document_number` | VARCHAR | Federal Register document number. |
| `page` | VARCHAR | page as printed. |
| `cites_printed` | VARCHAR[] | every printing of the cite. |
| `lookup_status` | VARCHAR | found, not_found, ambiguous, not_done. |
| `lookup_reason` | VARCHAR | Lookup reason, as recorded for this relation. |
| `rins` | VARCHAR[] | Regulation Identifier Numbers. |
| `proposed_rule_document_numbers` | VARCHAR[] | document numbers of the proposed rules. |
| `proposed_rule_dates` | DATE[] | Proposed rule dates, as recorded for this relation. |
| `lookup_confidence` | VARCHAR | Lookup confidence, as recorded for this relation. |
| `html_url` | VARCHAR | Html url, as recorded for this relation. |
| `json_url` | VARCHAR | Json url, as recorded for this relation. |
| `cfr_references` | JSON | JSON as the API gives it. |
| `split_documents` | JSON | JSON: the documents a page held, by section. |

## law_units

one row per (law, unit of the law, U.S. Code section or unit): what each law is made of in the Code, from the source credits and References in Text notes of the OLRC USLM XML.

The federal release contains 170,874 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `law_id` | VARCHAR | the public_law node (us:pl:&lt;congress&gt;-&lt;number&gt; or us:act:&lt;date&gt;:&lt;chapter&gt;). |
| `subtitle` | VARCHAR | subtitle. |
| `part` | VARCHAR | part. |
| `statute_id` | VARCHAR | the statute the unit became or touched (null for a classified_to row naming a Code unit). |
| `usc_node_id` | VARCHAR | the Code chapter, subchapter or part a References in Text note classifies the law to. |
| `division` | VARCHAR | division of the law as printed (null when none). |
| `title` | VARCHAR | title of the law (II, IV ...). |
| `law_section` | VARCHAR | section of the law (406). |
| `law_subsection` | VARCHAR | the subsection printed after it ((b)(5)). |
| `unit_printed` | VARCHAR | the source credit entry without its date and Statutes at Large page. |
| `relation` | VARCHAR | unit_of (first source credit entry: the section is this unit of the law), added_by (the law that added the section to the Act named before it, as added), amended_by (a later entry), classified_to (a note: the law is classified generally to this Code unit; the weaker evidence). |
| `stat` | VARCHAR | first Statutes at Large page the entry prints. |
| `basis` | VARCHAR | source_credit, or references_in_text_note:<section the note sits under>. |

## nodes

one row per unit of the U.S. Code or the CFR: titles down to sections and paragraphs, the structure every other table hangs from.

The federal release contains 3,749,744 rows for this table.

Record keys: id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `id` | VARCHAR | node id (patterns under Identifiers). |
| `kind` | VARCHAR | CFR levels cfr_title, cfr_subtitle, cfr_chapter, cfr_subchapter, cfr_part, cfr_subpart, cfr_section, paragraph; U.S. Code levels usc_title, usc_subtitle, usc_division, usc_subdivision, usc_part, usc_subpart, usc_chapter, usc_subchapter, statute, usc_paragraph. |
| `source_url` | VARCHAR | Public source locator when recorded. |
| `parent` | VARCHAR | the containing unit (paragraph -> paragraph or section -> subpart or part -> ... -> title). |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `label` | VARCHAR | Heading recorded in the official source. |
| `text` | VARCHAR | Text as held from the source. |
| `address` | VARCHAR | the legal address of a paragraph or section as printed (49 CFR 571.108(a)(1)); was the address fact. |
| `address_note` | VARCHAR | for an implied level the build adds (a combined marker), the note saying so. |

## penalty_chains

one row per two-step chain: a U.S. Code section that defines or grounds a violation (statute_id), the prohibition that uses it in its own words (prohibition_statute_id: it cites the section with violation or requirement words, or uses the status the section defines), and the penalty the map gives that prohibition (penalty_statute_id, tier_ids); and one row per wrapper section whose tiers take the object offense's punishment (chain_kind object_offense). Script over the Code text, every quote checked.

The federal release contains 165 rows for this table.

Record keys: chain_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `chain_id` | VARCHAR | &lt;statute id&gt;!chain:&lt;n&gt;. |
| `statute_id` | VARCHAR | the section that defines or grounds the violation (or the wrapper section). |
| `prohibition_statute_id` | VARCHAR | the prohibition: a section a tier names as conduct, or a penalty section whose tier covers the paragraph. |
| `penalty_statute_id` | VARCHAR | the penalty section. |
| `penalty_target_id` | VARCHAR | the penalty target that names the prohibition (null when the prohibition is the penalty section itself). |
| `tier_ids` | VARCHAR[] | the tiers of the penalty owner (for object_offense: the wrapper tiers). |
| `term` | VARCHAR | the status the section defines (term_used_by_prohibition). |
| `object_paragraph_id` | VARCHAR | for object_offense: the scope decision of the wrapper target (where its object offense must come from). |
| `confidence` | VARCHAR | High. The legal text makes the link explicit. |
| `provenance_kind` | VARCHAR | script. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `definition_quote` | VARCHAR | Words defining the term. |
| `prohibition_quote` | VARCHAR | Words establishing the prohibition. |
| `penalty_quote` | VARCHAR | Words setting the penalty. |
| `chain_kind` | VARCHAR | cited_by_prohibition (the prohibition cites the section with violation or requirement words governing the cite), term_used_by_prohibition (the section defines a status, shall be deemed to be adulterated, that a prohibition of the same Code chapter uses), object_offense (a wrapper: attempt, conspiracy, aiding or causing, punished as the object offense). |
| `prohibition_route` | VARCHAR | named_section (a tier names the prohibition), own_tiers (the prohibition is a penalty section; the words sit in a paragraph its tiers cover). |
| `prohibition_paragraphs` | VARCHAR[] | the paragraphs of the prohibition holding the cite or the term. |
| `link_words` | VARCHAR | the violation or requirement words that govern the cite, the term, or the same-penalties words. |
| `object_domain` | VARCHAR | for object_offense: the Code unit of that scope, or any offense against the United States. |

## penalty_enhancements

one row per sentencing enhancement: a provision that raises the punishment of crimes defined in other sections.

The federal release contains 51 rows for this table.

Record keys: enhancement_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `enhancement_id` | VARCHAR | &lt;statute id&gt;!enhancement:&lt;n&gt;. |
| `statute_id` | VARCHAR | United States Code section identifier, such as us:usc:18:1001. |
| `position` | INTEGER | order within its parent, from 1. |
| `provenance_kind` | VARCHAR | model read, model read + script, model read + model decision, model read + hand fix, hand fix, script, official source. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `quote` | VARCHAR | Quotation from the source. |
| `cite` | VARCHAR | Cite, as recorded for this relation. |
| `applies_to` | VARCHAR | the crimes it applies to, as read. |
| `condition` | VARCHAR | when it applies. |
| `effect` | VARCHAR | what it does to the punishment. |

## penalty_fact_rungs

one row per rung of a fact-keyed ladder: a tier whose rungs the text gives as equal alternatives keyed to a fact (a value or amount, a prior record) instead of a general rule with exceptions; none is the base. The views give such a tier's term and class as a range over its rungs (flat_penalty_tiers, penalty_tier_rungs), and the charge's recorded facts identify the applicable rung.

The federal release contains 239 rows for this table.

Record keys: tier_id, rung_step. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `tier_id` | VARCHAR | the tier. |
| `rung_step` | INTEGER | 0 for the rung stored as the base grade, else the step of the tier's ladder. |
| `fact_kind` | VARCHAR | value or amount, prior record, or the step circumstance. |
| `rule` | VARCHAR | Rule as recorded. |
| `provenance_kind` | VARCHAR | script. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `quote` | VARCHAR | Quotation from the source. |
| `deciding_fact` | VARCHAR | the fact that selects the rung, as the read worded it (for step 0: none of the facts of the other rungs). |

## penalty_fine_schedules

the 18 U.S.C. 3571 fine for each offense class, for individuals and organizations.

The federal release contains 9 rows for this table.

Record keys: offense_class. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `offense_class` | VARCHAR | the offense class of 18 U.S.C. 3559(a) the fine applies to (Class A felony ... infraction). |
| `schedule_printed` | VARCHAR | schedule as the source printed it (evidence, beside the id it resolves to where available). |
| `individual_max_usd` | BIGINT | 3571(b). |
| `organization_max_usd` | BIGINT | 3571(c). |
| `individual_max_if_death_usd` | BIGINT | misdemeanor resulting in death, 3571(b)(4). |
| `organization_max_if_death_usd` | BIGINT | 3571(c)(4). |
| `schedule_statute_id` | VARCHAR | schedule: United States Code section identifier, us:usc:&lt;title&gt;:&lt;section&gt;. |
| `quote` | VARCHAR | Quotation from the source. |
| `alternative` | VARCHAR | the gain-or-loss alternative of 3571(d). |

## penalty_grades

one row per punishment rung (level 3): a base grade (a tier's base punishment, shared by the tiers of a section with the same one) or a step of a ladder.

The federal release contains 3,734 rows for this table.

Record keys: grade_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `grade_id` | VARCHAR | &lt;statute id&gt;!grade:&lt;n&gt;. |
| `statute_id` | VARCHAR | United States Code section identifier, such as us:usc:18:1001. |
| `ladder_id` | VARCHAR | for a step: its ladder. |
| `step` | INTEGER | for a step: its order in the ladder. |
| `max_term` | VARCHAR | maximum prison term as read ("5 years", "life", "no imprisonment stated", "as a court-martial may direct") (null = inherited from the level above). |
| `max_term_days` | INTEGER | max_term in days (a year 365, a month 30) when numeric (script). |
| `is_life_term` | BOOLEAN | true when the maximum is life (script). |
| `offense_class` | VARCHAR | the federal class (penalty_offense_classes): the section's own letter grade, else 18 U.S.C. 3559(a) by the maximum term (script). |
| `min_term` | VARCHAR | mandatory minimum as read (null = inherited from the level above). |
| `min_term_days` | INTEGER | min_term in days (script). |
| `fine_max_usd` | BIGINT | the fine in dollars when the text states one maximum amount (script). |
| `fine_basis` | VARCHAR | schedule ("under title 18": 18 U.S.C. 3571 by class, penalty_fine_schedules), amount, schedule or amount, none stated, as read (script). |
| `term_basis` | VARCHAR | Words or source basis for the term. |
| `provenance_kind` | VARCHAR | model read, model read + script, model read + model decision, model read + hand fix, hand fix, script, official source. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `quote` | VARCHAR | Quotation from the source. |
| `grade_kind` | VARCHAR | base or step. |
| `circumstance` | VARCHAR | for a step: prior conviction, injury, death, amount, weapon, victim, place, other. |
| `condition` | VARCHAR | for a step: the deciding facts. |
| `offense_class_rule` | VARCHAR | how offense_class was set, or why there's none ("no class: the maximum term isn't a number"). |
| `fine` | VARCHAR | fine as read (null = inherited from the level above). |

## penalty_ladders

one row per distinct ladder of graded steps in a section, shared by every tier whose steps read the same.

The federal release contains 545 rows for this table.

Record keys: ladder_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `ladder_id` | VARCHAR | &lt;statute id&gt;!ladder:&lt;n&gt;. |
| `statute_id` | VARCHAR | United States Code section identifier, such as us:usc:18:1001. |
| `position` | INTEGER | order within its parent, from 1. |
| `n_steps` | INTEGER | its steps (penalty_grades). |
| `n_tiers` | INTEGER | tiers using it. |
| `provenance_kind` | VARCHAR | model read, model read + script, model read + model decision, model read + hand fix, hand fix, script, official source. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |

## penalty_limits

one row per limit on a tier: the "applies to" reads (lands, waters, persons, when, excludes; none = read, no limit) and the sections a regulation basis excepts. One read per tier: the reread of 2026-11-08 for the 369 tiers it read, the first read of 2026-11-07 for the other 371.

The federal release contains 1,506 rows for this table.

Record keys: limit_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `limit_id` | VARCHAR | &lt;tier_id&gt;#limit:&lt;n&gt;. |
| `tier_id` | VARCHAR | penalty tier id, &lt;statute id&gt;!tier:&lt;n&gt; (home: rules penalty_tiers). |
| `is_authorization_restated` | BOOLEAN | true for an excludes row whose quote matches a quote the reach read gives the role authorization on the same tier ("except as authorized by this subchapter"): it only restates the permit or order the reach already carries; kept here, left out of the view penalty_limits (script). |
| `read_date` | DATE | date of the read. |
| `provenance_kind` | VARCHAR | model read, model read + script, model read + model decision, model read + hand fix, hand fix, script, official source. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `quote_from_statute_ids` | VARCHAR[] | quote from: list of United States Code section identifier, us:usc:&lt;title&gt;:&lt;section&gt;. |
| `definition_statute_ids` | VARCHAR[] | definition: list of United States Code section identifier, us:usc:&lt;title&gt;:&lt;section&gt;. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `limit_text` | VARCHAR | Text limiting what the provision covers. |
| `quote` | VARCHAR | Quotation from the source. |
| `limit_kind` | VARCHAR | lands, waters, persons, when, excludes (an exception the text states), none. |
| `covers` | VARCHAR | reread only: all (the limit governs the whole tier) or the paragraphs it's scoped to. |
| `quote_from_printed` | VARCHAR | Quote from printed, as recorded for this relation. |
| `defined_as` | VARCHAR | reread only: the definition of the limiting term, where the Code gives one. |
| `definition_cites_printed` | VARCHAR | Definition cites printed, as recorded for this relation. |
| `notes` | VARCHAR | the reader's notes for the tier. |

## penalty_offense_classes

the nine federal offense classes of 18 U.S.C. 3559(a) with their term bounds

The release contains 9 of 9 source rows (0 withheld under the reuse policy).

Record keys: offense_class. Keys are descriptive; uniqueness is checked only where the validation record states it

| Column | Type | Meaning |
| --- | --- | --- |
| `offense_class` | VARCHAR | the offense class (Class A felony to infraction) |
| `rank` | INTEGER | 1 (Class A felony) to 9 (infraction) |
| `term_more_than_days` | INTEGER | the maximum term must be more than this many days |
| `term_up_to_days` | INTEGER | ... and at most this many |
| `is_life_or_death` | BOOLEAN | Class A felony: life or death |
| `has_no_imprisonment` | BOOLEAN | infraction: also when no imprisonment is authorized |
| `quote` | VARCHAR | Quotation from the source |

## penalty_offenses

one row per offense: the tiers of a section with the same mental state and the same reach (level 2).

The federal release contains 3,034 rows for this table.

Record keys: offense_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `offense_id` | VARCHAR | &lt;statute id&gt;!offense:&lt;n&gt;. |
| `statute_id` | VARCHAR | United States Code section identifier, such as us:usc:18:1001. |
| `position` | INTEGER | order within its parent, from 1. |
| `n_tiers` | INTEGER | tiers of the offense. |
| `mental_state` | VARCHAR | act mental state: none stated, negligent, reckless, knowing, intentional, willful, malicious, corrupt, can't tell from the pack (null = inherited from the level above). |
| `is_also_willful` | BOOLEAN | a further-intent offense that also says willfully (null = inherited from the level above). |
| `provenance_kind` | VARCHAR | model read, model read + script, model read + model decision, model read + hand fix, hand fix, script, official source. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `alternatives` | VARCHAR[] | other mental states joined by "or" (null = inherited from the level above). |
| `further_intent` | VARCHAR | the further intent or purpose words (null = inherited from the level above). |
| `knowledge_of_law` | VARCHAR | none; none (text says not an element); general; specific; standard unclear (null = inherited from the level above). |
| `purpose_required` | VARCHAR | for "intentional": not settled, purpose (legislative history) (null = inherited from the level above). |

## penalty_raises

one row per enhancement and tier it raises, or per class of crimes it raises (scope).

The federal release contains 473 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `enhancement_id` | VARCHAR | sentencing enhancement id, &lt;statute id&gt;!enhancement:&lt;n&gt; (home: rules penalty_enhancements). |
| `tier_id` | VARCHAR | the tier raised; null for a scope row. |
| `scope` | VARCHAR | a class of crimes not expanded ("all felony tiers"). |
| `route` | VARCHAR | named (the enhancement names the section), reach (through the tiers that reach a named section), scope. |
| `provenance_kind` | VARCHAR | model read, model read + script, model read + model decision, model read + hand fix, hand fix, script, official source. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `quote` | VARCHAR | Quotation from the source. |
| `via` | VARCHAR | the linking rule or the applies-to words. |

## penalty_scope_sections

one row per decision and U.S. Code section in its scope or grant, or named apart from it.

The federal release contains 81,523 rows for this table.

Record keys: scope_id, statute_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `scope_id` | VARCHAR | scope decision id, &lt;statute id&gt;!scope:&lt;n&gt; (home: rules penalty_scopes). |
| `statute_id` | VARCHAR | United States Code section identifier, such as us:usc:18:1001. |
| `in_scope` | BOOLEAN | true: in the decided scope; false: named in the same words apart from the phrase, kept as the statute read resolved it. |
| `provenance_kind` | VARCHAR | official source + script, script, model read + script, model read. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |

## penalty_scopes

one row per decision of what a scope phrase ("this chapter", "this subchapter", "this part", "this title", "this Act", "hereunder", "herein") means in the words of a penalty target, for every unit target, and (scope_word grant, ) of what a regulation target's grant is where the statute read had expanded it to a whole law or unit.

The federal release contains 1,314 rows for this table.

Record keys: scope_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `scope_id` | VARCHAR | &lt;owner id&gt;#scope:&lt;n&gt;. |
| `owner_id` | VARCHAR | the offense or section owning the targets. |
| `statute_id` | VARCHAR | the section whose words carry the phrase. |
| `target_ids` | VARCHAR[] | the penalty_targets rows the decision covers (an Act the read expanded into one row per section is one decision). |
| `target_kind` | VARCHAR | unit, statute (route act), regulation, instrument, whole title. |
| `rule` | VARCHAR | Rule as recorded. |
| `law_id` | VARCHAR | the law when the scope is an Act or a unit of one. |
| `note_statute_id` | VARCHAR | the section the References in Text note used sits under. |
| `n_members` | INTEGER | sections in the decided scope. |
| `n_read_members` | INTEGER | sections the statute read had for the same words. |
| `n_named_apart` | INTEGER | sections the same words name apart from the phrase (kept as read). |
| `confidence` | VARCHAR | high (positive law, a note, the Internal Revenue Code, a named unit), medium (Code unit as printed, the Act rule). |
| `provenance_kind` | VARCHAR | official source + script, script, model read + script, model read. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `scope_statute_id` | VARCHAR | the Code unit when the scope is one (when it's a section). |
| `scope_usc_node_id` | VARCHAR | the Code unit when the scope is one (when it's a unit above the section). |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `phrase` | VARCHAR | Words that set the scope. |
| `scope_word` | VARCHAR | chapter, subchapter, part, subpart, title, subtitle, division, act; grant for a grant decision. |
| `scope_basis` | VARCHAR | the decision in plain words; copied to penalty_targets.scope_basis at build. |
| `law_unit` | VARCHAR | that unit (title II). |
| `note_text` | VARCHAR | the note; for a grant decision, the evidence the script checked (where: "quote"). |
| `agreement` | VARCHAR | same, decided_narrower, decided_wider, overlap, disjoint, read_empty. |

## penalty_sections

one row per U.S. Code section the statute read of 2026-11-06 read; with the values every tier of the section shares (level 1 of section -> offense -> grade).

The federal release contains 2,454 rows for this table.

Record keys: statute_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `statute_id` | VARCHAR | the section (nodes.id). |
| `kind` | VARCHAR | penalty section (holds tiers), conduct punished elsewhere, not a crime, sentencing enhancement; civil only and not a crime for sections classified after checking remaining penalty provisions. |
| `n_tiers` | INTEGER | tiers. |
| `n_offenses` | INTEGER | offenses. |
| `n_grades` | INTEGER | grades (base and step). |
| `n_ladders` | INTEGER | ladders. |
| `n_enhancements` | INTEGER | sentencing enhancements read in the section. |
| `mental_state` | VARCHAR | act mental state: none stated, negligent, reckless, knowing, intentional, willful, malicious, corrupt, can't tell from the pack when every tier shares it. |
| `is_also_willful` | BOOLEAN | a further-intent offense that also says willfully when every tier shares it. |
| `max_term` | VARCHAR | maximum prison term as read ("5 years", "life", "no imprisonment stated", "as a court-martial may direct") when every tier shares it. |
| `max_term_days` | INTEGER | max_term in days (a year 365, a month 30) when numeric (script). |
| `is_life_term` | BOOLEAN | true when the maximum is life (script). |
| `offense_class` | VARCHAR | the federal class (penalty_offense_classes): the section's own letter grade, else 18 U.S.C. 3559(a) by the maximum term (script). |
| `min_term` | VARCHAR | mandatory minimum as read when every tier shares it. |
| `min_term_days` | INTEGER | min_term in days (script). |
| `fine_max_usd` | BIGINT | the fine in dollars when the text states one maximum amount (script). |
| `fine_basis` | VARCHAR | schedule ("under title 18": 18 U.S.C. 3571 by class, penalty_fine_schedules), amount, schedule or amount, none stated, as read (script). |
| `term_basis` | VARCHAR | Words or source basis for the term. |
| `provenance_kind` | VARCHAR | model read, model read + script, model read + model decision, model read + hand fix, hand fix, script, official source. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `cite` | VARCHAR | the cite as read. |
| `kind_basis` | VARCHAR | the reader's reason, or the basis for the classification. |
| `kind_source` | VARCHAR | statute read, excerpt reread or a correction based on the provision. |
| `reader_notes` | VARCHAR | what the reader flagged (excerpts, omitted text). |
| `reread_reason` | VARCHAR | why the section was reread. |
| `shared_fields` | VARCHAR[] | the fields this row holds for every tier of the section ("targets" when every tier reaches the same things); lower levels hold null for them. |
| `alternatives` | VARCHAR[] | other mental states joined by "or" when every tier shares it. |
| `further_intent` | VARCHAR | the further intent or purpose words when every tier shares it. |
| `knowledge_of_law` | VARCHAR | none; none (text says not an element); general; specific; standard unclear when every tier shares it. |
| `purpose_required` | VARCHAR | for "intentional": not settled, purpose (legislative history) when every tier shares it. |
| `offense_class_rule` | VARCHAR | how offense_class was set, or why there's none ("no class: the maximum term isn't a number"). |
| `fine` | VARCHAR | fine as read when every tier shares it. |

## penalty_target_corrections

one row per scripted fix to a penalty target the linking layer found: a unit the words name that the statute read resolved to the wrong node (an en dash lost, a unit of the same number in the wrong title).

The federal release contains 3 rows for this table.

Record keys: target_id, field. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `target_id` | VARCHAR | penalty target id, &lt;statute id&gt;!target:&lt;n&gt; (home: rules penalty_targets). |
| `old_target_usc_node_id` | VARCHAR | the value the read gave. |
| `new_target_usc_node_id` | VARCHAR | the value applied. |
| `rule` | VARCHAR | Rule as recorded. |
| `field` | VARCHAR | the penalty_targets column corrected (target_node). |
| `words` | VARCHAR | the reader's words for the target. |
| `reason` | VARCHAR | why, in plain words. |

## penalty_targets

one row per thing an offense's conduct points to, owned by the offense, or by the section when every tier of it shares the same targets.

The federal release contains 7,524 rows for this table.

Record keys: target_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `target_id` | VARCHAR | &lt;owner id&gt;#&lt;n&gt;. |
| `owner_level` | VARCHAR | offense or section; since also civil penalty or civil pointer (the civil read, folded in by us/build/civil_routing.py). |
| `owner_id` | VARCHAR | the offense or section, or the civil penalty (&lt;statute&gt;!civil:&lt;n&gt;) or pointer (&lt;statute&gt;!civil_pointer:&lt;n&gt;). |
| `statute_id` | VARCHAR | United States Code section identifier, such as us:usc:18:1001. |
| `position` | INTEGER | order within its parent, from 1. |
| `target_kind` | VARCHAR | statute, unit (chapter, subchapter or part scope), whole title, regulation, instrument, body of law, treaty, old cite. |
| `route` | VARCHAR | for tree targets: section (named), unit, act (a section of the Act the words name), title, residue (a link found in the remaining penalty provisions). |
| `target_paragraph_id` | VARCHAR | that paragraph's node when the tree has it (script). |
| `role` | VARCHAR | conduct (the tier punishes violating it), predicate (dealing with proceeds of it), authorization (a crime only without a permit or order under it). |
| `issued_under_statute_ids` | VARCHAR[] | for regulations and instruments: the sections they're issued under. |
| `officer_definition_statute_id` | VARCHAR | the section holding the definition used. |
| `chapter_cfr_node_ids` | VARCHAR[] | CFR chapter or subtitle nodes of the agency and every agency under it. |
| `confidence` | VARCHAR | exact, high, medium, low: the weaker of the officer step and the issued-under step. |
| `provenance_kind` | VARCHAR | model read, model read + script, model read + model decision, model read + hand fix, hand fix, script, official source. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `target_statute_id` | VARCHAR | the statute, unit or title node (when it's a section). |
| `target_usc_node_id` | VARCHAR | the statute, unit or title node (when it's a unit above the section). |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `quote` | VARCHAR | Quotation from the source. |
| `officer_definition_quote` | VARCHAR | Words defining the issuing officer. |
| `target_text` | VARCHAR | Words describing what the penalty reaches. |
| `subsection` | VARCHAR | the designator the quote names on the target section ("(c)(3)") (script). |
| `subject_words` | VARCHAR | the reader's words for the target. |
| `resolved_by` | VARCHAR | how the reach read was resolved to tree ids, carried unchanged ("this chapter: 11 sections"). |
| `issued_under_rule` | VARCHAR | the rule that set issued_under. |
| `scope_basis` | VARCHAR | how a scope phrase in the words was decided, from penalty_scopes (filled at build, us/build/build.py fill_scope_basis); null when the words carry none. |
| `instrument_class` | VARCHAR | for open targets: regulation or general rule, individual instrument, court or investigative process. |
| `cfr_map` | VARCHAR | in map; in map, no CFR section cites it; agency has no CFR chapter; no agency named; outside: individual instrument; outside: court or investigative process. |
| `issuing_officer` | VARCHAR | the officer or agency that issues the regulation or instrument. |
| `issuing_agencies` | VARCHAR[] | agency ids (federal_reference.agencies). |
| `officer_rule` | VARCHAR | how the officer was found: named in full in the words; Act definition: &lt;level&gt;; sole officer of that title named in the section; model decision: &lt;reason&gt;; the President; a person or officer with no agency named; no issuer named. |
| `open_group` | VARCHAR | for the rows the read left open: the types officer_only, statute_named, court and other. |
| `other_kind` | VARCHAR | finer sort of the other group. |
| `flags` | VARCHAR[] | known problems marked for later review. |

## penalty_tier_retirements

one row per tier id a reread retired and each place its crime has now: a successor tier, a step or an enhancement, a tier or a whole section elsewhere, or none (not a crime). Tier numbers are never reused, so a retired id names no row of penalty_tiers; this is where a reader or a charge link holding one finds its crime.

The federal release contains 391 rows for this table.

Record keys: tier_id, now_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `tier_id` | VARCHAR | the retired tier id (&lt;statute id&gt;!tier:&lt;n&gt;). |
| `statute_id` | VARCHAR | its section. |
| `now_id` | VARCHAR | the tier, enhancement or section id (null for none). |
| `now_step` | INTEGER | for a step: its number in the tier. |
| `provenance_kind` | VARCHAR | script (crosswalk rules) or hand fix. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `quote` | VARCHAR | Quotation from the source. |
| `target_quote` | VARCHAR | Words identifying the provisions reached. |
| `cite` | VARCHAR | the old tier label. |
| `fate` | VARCHAR | successor tier (the crosswalk rules or a hand mapping), conduct punished elsewhere, enhancement, step of another tier, part of another tier, not a crime (the old tier was a reading error). |
| `now_kind` | VARCHAR | tier, step, enhancement, section or none. |
| `why` | VARCHAR | the reason, from the section text. |
| `quote_statute_id` | VARCHAR | Quote statute id, as recorded for this relation. |
| `target_quote_statute_id` | VARCHAR | the section quoted. |

## penalty_tier_rungs

Records for penalty tier rungs.

The federal release contains 239 rows for this table.

Record keys: tier_id, grade_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `tier_id` | VARCHAR | penalty tier id, &lt;statute id&gt;!tier:&lt;n&gt; (home: rules penalty_tiers). |
| `rung_step` | INTEGER | Rung step, as recorded by the source. |
| `fact_kind` | VARCHAR | Fact kind, as recorded by the source. |
| `rule` | VARCHAR | Rule as recorded. |
| `max_term` | VARCHAR | Max term, as recorded by the source. |
| `max_term_days` | INTEGER | Max term days, as recorded by the source. |
| `min_term` | VARCHAR | Min term, as recorded by the source. |
| `offense_class` | VARCHAR | Offense class, as recorded by the source. |
| `grade_level` | VARCHAR | Grade level, as recorded by the source. |
| `grade_id` | VARCHAR | penalty grade id, &lt;statute id&gt;!grade:&lt;n&gt; (home: rules penalty_grades). |
| `quote` | VARCHAR | Quotation from the source. |
| `deciding_fact` | VARCHAR | Deciding fact, as recorded for this relation. |
| `fine` | VARCHAR | Fine, as recorded for this relation. |

## penalty_tier_targets

Records for penalty tier targets.

The federal release contains 4,844 rows for this table.

Record keys: tier_id, target_id, owner_id, statute_id, target_paragraph_id, officer_definition_statute_id, read_id, target_statute_id, target_usc_node_id, load_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `tier_id` | VARCHAR | penalty tier id, &lt;statute id&gt;!tier:&lt;n&gt; (home: rules penalty_tiers). |
| `target_id` | VARCHAR | penalty target id, &lt;statute id&gt;!target:&lt;n&gt; (home: rules penalty_targets). |
| `owner_level` | VARCHAR | offense or section: whether the target belongs to one offense of the tier or to the whole section. |
| `owner_id` | VARCHAR | the offense (offense_id) or section (statute_id) that owns the target. |
| `statute_id` | VARCHAR | United States Code section identifier, such as us:usc:18:1001. |
| `position` | INTEGER | order within its parent, from 1. |
| `target_kind` | VARCHAR | what the target is: statute, regulation, whole title, body of law, order, other. |
| `route` | VARCHAR | how the link was made. |
| `target_paragraph_id` | VARCHAR | CFR paragraph identifier. Some identifiers end in eight hexadecimal characters derived from the section identifier and normalized paragraph text. |
| `role` | VARCHAR | conduct (a violation constitutes the crime), predicate (it must be violated first) or authorization (it grants the power to issue rules). |
| `issued_under_statute_ids` | VARCHAR[] | issued under: list of United States Code section identifier, us:usc:&lt;title&gt;:&lt;section&gt;. |
| `officer_definition_statute_id` | VARCHAR | officer definition: United States Code section identifier, us:usc:&lt;title&gt;:&lt;section&gt;. |
| `chapter_cfr_node_ids` | VARCHAR[] | list of chapter CFR node ids. |
| `confidence` | VARCHAR | high, medium or low. |
| `provenance_kind` | VARCHAR | how the row was made: official source, script, model read or hand fix, or several joined with " + " in the order the row passed through them. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `target_statute_id` | VARCHAR | target: United States Code section identifier, us:usc:&lt;title&gt;:&lt;section&gt;. |
| `target_usc_node_id` | VARCHAR | a Code unit above the section (chapter, subchapter) when the target is a whole unit. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `quote` | VARCHAR | Quotation from the source. |
| `officer_definition_quote` | VARCHAR | Words defining the issuing officer. |
| `target_text` | VARCHAR | Words describing what the penalty reaches. |
| `subsection` | VARCHAR | Subsection, as recorded for this relation. |
| `subject_words` | VARCHAR | Subject words, as recorded for this relation. |
| `resolved_by` | VARCHAR | Resolved by, as recorded for this relation. |
| `issued_under_rule` | VARCHAR | Issued under rule, as recorded for this relation. |
| `scope_basis` | VARCHAR | Scope basis, as recorded for this relation. |
| `instrument_class` | VARCHAR | Instrument class, as recorded for this relation. |
| `cfr_map` | VARCHAR | Cfr map, as recorded for this relation. |
| `issuing_officer` | VARCHAR | Issuing officer, as recorded for this relation. |
| `issuing_agencies` | VARCHAR[] | Issuing agencies, as recorded for this relation. |
| `officer_rule` | VARCHAR | Officer rule, as recorded for this relation. |
| `open_group` | VARCHAR | Open group, as recorded for this relation. |
| `other_kind` | VARCHAR | Other kind, as recorded for this relation. |
| `flags` | VARCHAR[] | Flags, as recorded for this relation. |

## penalty_tiers

one row per tier: one crime a section defines and punishes (one act or set of acts, one base punishment, one act mental state, one further intent); values live on its offense, base grade, ladder and section (flat_penalty_tiers resolves them, and flat_penalty_steps resolves individual steps).

The federal release contains 3,210 rows for this table.

Record keys: tier_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `tier_id` | VARCHAR | &lt;statute id&gt;!tier:&lt;n&gt; uses the section's reading order. For the 454 sections reread from longer excerpts, the penalty crosswalk keeps the number when the crime is the same and assigns new numbers above the highest one used. Numbers are never reused. The crosswalk is outside this release. |
| `statute_id` | VARCHAR | United States Code section identifier, such as us:usc:18:1001. |
| `position` | INTEGER | n. |
| `offense_id` | VARCHAR | its offense. |
| `base_grade_id` | VARCHAR | its base punishment. |
| `ladder_id` | VARCHAR | its steps, if graded. |
| `is_hand_corrected` | BOOLEAN | True when a correction based on the statute changed the reading. |
| `provenance_kind` | VARCHAR | model read, model read + script, model read + model decision, model read + hand fix, hand fix, script, official source. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `act_quote` | VARCHAR | Words describing the act. |
| `term_quote` | VARCHAR | Words setting the term. |
| `mental_state_quote` | VARCHAR | Words stating the required mental state. |
| `cite` | VARCHAR | the tier's cite as the reader gave it. |
| `paragraphs` | VARCHAR[] | the paragraphs the tier covers. |
| `pending` | VARCHAR | what the reader couldn't resolve. |
| `lower_rung_of` | VARCHAR | the cite of the tier this one is a lower rung of. |
| `lower_rung_of_tier` | VARCHAR | that tier's id (script). |

## place_rule_sections

one row per place rule and the CFR section it rests on.

The release contains 82,078 of 82,995 source rows.

Record keys: place_rule_id, cfr_section_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `place_rule_id` | VARCHAR | federal_reference.place_rules. |
| `cfr_section_id` | VARCHAR | CFR section id, us:cfr:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `link_route` | VARCHAR | cfr_cite, type_section. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `cite_printed` | VARCHAR | the cite as the rule prints it. |
| `source_column` | VARCHAR | the column of the source list it came from. |

## prohibition_items

one row per item the prohibition read named in a section: a duty, pointer, condition or government duty and its paragraph.

The federal release contains 592,352 rows for this table.

Record keys: cfr_section_id, paragraph_printed, item_kind, subject. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_section_id` | VARCHAR | CFR section id, us:cfr:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `paragraph_printed` | VARCHAR | the paragraph reference as the read wrote it. |
| `paragraph_id` | VARCHAR | that paragraph as its node id; null where no paragraph node holds it. |
| `item_kind` | VARCHAR | public duty, regulated duty (both counted), pointer, condition, government duty (not counted). |
| `is_counted` | BOOLEAN | a public duty or regulated duty item on a section the read says states a duty. |
| `n_acts` | BIGINT | the item's share of its paragraph's acts (the counter counts acts per paragraph; a paragraph's acts are split over its counted items so the section total holds); null for items not counted. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `provenance_kind` | VARCHAR | as on prohibition_sections. |
| `quote` | VARCHAR | Quotation from the source. |
| `subject` | VARCHAR | what the item requires or bans, as the read wrote it. |

## prohibition_route_answers

one row per route question the prohibition read answered: does this penalty (criminal or civil) reach at least one duty of the section.

The federal release contains 359,785 rows for this table.

Record keys: cfr_section_id, statute_id, penalty_kind, asked_as. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_section_id` | VARCHAR | CFR section id, us:cfr:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `statute_id` | VARCHAR | United States Code section identifier, such as us:usc:18:1001. |
| `penalty_kind` | VARCHAR | criminal or civil. |
| `is_reached` | BOOLEAN | the read's answer: true (yes), false (no), null (unclear); one answer per (section, statute, kind, asked as), a later answer set replacing an earlier one. |
| `has_conduct_in_pack` | BOOLEAN | for a link asked in a settled-only pack (sections charged 1 to 49 times), that pack's conduct call. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `provenance_kind` | VARCHAR | as on prohibition_sections. |
| `asked_as` | VARCHAR | open (an unsettled route question) or script-made link (a settled link the read was asked blind). |
| `reason` | VARCHAR | the read's reason, as written. |
| `link_check` | VARCHAR | on a script-made link, what the build does with it (us/build/views.py): kept (stays settled), no duty (excluded: the section imposes no duty), disputed (reach_status disputed). |

## prohibition_sections

one row per CFR section the prohibition read answered: whether it states a duty or ban binding a person outside government, who it binds, and its counted items and acts.

The federal release contains 119,792 rows for this table.

Record keys: cfr_section_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_section_id` | VARCHAR | CFR section id, us:cfr:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `has_conduct` | BOOLEAN | the read says the section states at least one duty or ban binding a person outside government (public duty, regulated duty, or a pointer that makes one comply); null where the read couldn't tell (no recoverable text). |
| `has_government_conduct` | BOOLEAN | the read says the section states a duty binding only government. |
| `n_counted_items` | BIGINT | paragraph-level count: the public duty and regulated duty items the read named (0 where the section states no duty). |
| `n_acts` | BIGINT | act-level count: Number of acts in those items. Zero where the text states no duty. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `provenance_kind` | VARCHAR | model read, or model read + script (three sections read in parts and merged by script). |
| `duty_kind_provisional` | VARCHAR | on a crime rule with no counted item, the provisional script call: no duty, pointer (a duty stated by pointing elsewhere) or missed duty (a duty the read didn't list); used by no count. |
| `binds` | VARCHAR | Who must comply as described in the reading. |
| `reader_notes` | VARCHAR | the read's notes, as written. |
| `duty_kind_basis` | VARCHAR | Duty kind basis, as recorded for this relation. |

## reach_decisions

One row per recorded decision about a regulation and the legal provision it reaches. Decisions are applied in priority order.

The federal release contains 76,099 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `statute_id` | VARCHAR | the penalty statute. |
| `target_id` | VARCHAR | Penalty target identifier. An empty value applies to every target of the statute. |
| `grant_statute_id` | VARCHAR | the grant (null: any). |
| `penalty_kind` | VARCHAR | criminal or civil (null: both). |
| `cfr_node_id` | VARCHAR | the CFR unit (null: every row of the statute). |
| `cfr_part_id` | VARCHAR | ensure rows: the part of the section. |
| `reach_rank` | INTEGER | the rank set (null: the engine rank when the status is unchanged, else settled 3, unsettled 5, excluded 9). |
| `priority` | INTEGER | higher wins when two decisions match one row. |
| `provenance_kind` | VARCHAR | official source, script, model read or hand fix, joined with + in the order the row passed through them. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `reach_status` | VARCHAR | the status set. |
| `grant_from` | VARCHAR | only rows reached that way (null: any). |
| `node_level` | VARCHAR | section, part, other (subpart or chapter) or all. |
| `when_status` | VARCHAR | only rows the engine gave this status (not settled: unsettled or excluded). |
| `when_basis` | VARCHAR | only rows whose engine basis is LIKE this. |
| `action` | VARCHAR | How the legal decision treats the route. |
| `reach_basis` | VARCHAR | Legal reason for the finding, with citations where recorded. |

## reach_routes

one row per route to CFR sections that a statute text opens apart from the authority line: place_definition (the regulations a target names are defined by their CFR place: the Export Administration Regulations, 15 CFR chapter VII subchapter C, 50 U.S.C. 4801) and general_rulemaking (a Title 26 target whose grant is its own section also reaches the rules issued under 26 U.S.C. 7805 whose 26 CFR section number names that section); since also additional routes and limits from the cited law : subsection limits and what shows them, note cites, false-representation targets, orders published in the CFR, statute routes and FDA statements; since the two-step chains from the cited provisions and the subsections shown after all based on the subsection text.

The federal release contains 6,683 rows for this table.

Record keys: target_id, route. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `target_id` | VARCHAR | the penalty target (a regulation target; for statute_grant and agency_statement the statute target or chained penalty target (or, for a section that names its grant, the regulation target); for order_place the order instrument target). |
| `route` | VARCHAR | place_definition, general_rulemaking; subsection_limit (the words name subsections of the grant), subsection_shown, subsection_other, subsection_not_issued (what the authority line or the agency says of them), note_cite (the line cites only "&lt;section&gt; note"), not_violation (the penalty punishes a false representation about the rules), order_place (a 7 CFR unit headed Order Regulating Handling), statute_grant and statute_grant_terms (a statute the penalty reaches makes violating rules under a section the offense; the grant heading words), agency_statement (an FDA text says failing it adulterates or misbrands, or is a prohibited act; since also a CFR section whose text says its rules apply pursuant to the grant), document_limit (the penalty reaches the rules only as the source of a document duty or a disclosure ban; settles only where the section text states one); chain_rule (the penalty punishes violating a prohibition whose words forbid failing to comply with rules issued under this grant; the id and words of the hand line in quote) and chain_limit (the CFR unit the words of the chain confine it to; rows outside are excluded). |
| `grant_statute_id` | VARCHAR | the defining section, 26 U.S.C. 7805, the grant the limit or route is about, or the Code section an agency statement names. |
| `cfr_node_id` | VARCHAR | the CFR place (chapter, subchapter, part, subpart or section node), or the CFR title for general_rulemaking; null for subsection_limit, not_violation, statute_grant. |
| `provenance_kind` | VARCHAR | script. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `quote` | VARCHAR | Quotation from the source. |
| `section_number` | VARCHAR | general_rulemaking: the Code section number the 26 CFR section number must name; subsection_limit: one subsection the words name, as (b) or (b)(3); agency_statement: the paragraph of the Act section named; document_limit: duty or ban. |

## reach_subject_terms

one row per regulation target or grant statute whose subject words limit the regulation reach: a target whose own words name a subject (notification or reporting requirements, anticollision lights, Form 8-K), a target whose scope is wide (a whole title or 300 sections or more: its words and the heading of the penalty section), or a grant statute of a wide scope (its heading). regulation_reaches settles such a row only where the words meet the CFR headings.

The federal release contains 2,616 rows for this table.

Record keys: owner_kind, owner_usc_node_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `owner_kind` | VARCHAR | target or grant. |
| `owner_usc_node_id` | VARCHAR | the penalty target id, or the grant statute id. |
| `provenance_kind` | VARCHAR | Calculated from the cited law or corrected after reading the law. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `why` | VARCHAR | subject_limited, wide_scope. |
| `terms` | VARCHAR[] | the subject words, lower case and stemmed as us/build/views.py STEM_SQL stems the CFR headings. |
| `required_terms` | VARCHAR[] | words with a digit (8-k): a match needs every one. |
| `match_level` | VARCHAR | the CFR headings compared: section, subpart or part heading (subject_limited); section heading (wide_scope). |
| `words` | VARCHAR | the words the terms came from. |

## reads

One row per model read credited in the database.

The federal release contains 44 rows for this table.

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
| `n_items_reported` | BIGINT | N items reported. |

## regulation_reaches

one row per (CFR section, regulation target, grant statute) reached through an authorizes link; stored and sorted by cfr_section_id.

The federal release contains 14,155,136 rows for this table.

Record keys: cfr_section_id, target_id, grant_statute_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_section_id` | VARCHAR | CFR section id, us:cfr:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `target_id` | VARCHAR | penalty target id, &lt;statute id&gt;!target:&lt;n&gt; (home: rules penalty_targets). |
| `owner_id` | VARCHAR | Owner id, as recorded by the source. |
| `statute_id` | VARCHAR | United States Code section identifier, such as us:usc:18:1001. |
| `role` | VARCHAR | Role, as recorded by the source. |
| `grant_statute_id` | VARCHAR | grant: United States Code section identifier, us:usc:&lt;title&gt;:&lt;section&gt;. |
| `scope_id` | VARCHAR | scope decision id, &lt;statute id&gt;!scope:&lt;n&gt; (home: rules penalty_scopes). |
| `cfr_part_id` | VARCHAR | CFR part id, us:cfr:&lt;title&gt;:&lt;part&gt; (home: rules nodes). |
| `precision_rank` | INTEGER | 1 (most exact) to 7: how exactly the CFR part's authority line cites the grant statute (an own note, a cite of the section, a parallel table, down to a chapter or "et seq." cite). |
| `is_cite_within_grants` | BOOLEAN | see us/build/views.py. |
| `in_agency_chapters` | BOOLEAN | flag: in agency chapters (true or false; NULL where unknown). |
| `is_subject_matched` | BOOLEAN | for a target in reach_subject_terms: whether its subject words (or, for a wide scope, the grant heading words) meet the CFR section, subpart or part heading words; NULL for a target with no subject limit. |
| `reach_rank` | INTEGER | 1 exact cite, 2 place definition, general rulemaking, order in the CFR or agency statement, 3 grant check yes, 4 broad cite within the grants (settled); 5 exact cite whose subject didn't match or whose named subsection isn't shown, 6 broad cite (range, et seq., chapter), 7 part line or note cite (unsettled); 8 disputed (the prohibition read answered no or unclear on this script-made link on a section with a duty); 9 excluded. |
| `penalty_kind` | VARCHAR | criminal or civil: whether the target belongs to a criminal penalty (an offense or section of the penalty map) or to a civil penalty or pointer of the civil read. |
| `is_pair_check_yes` | BOOLEAN | the grant check on this (target, grant) pair: true yes, false no, NULL unclear or not checked. |
| `reach_status` | VARCHAR | settled, unsettled, disputed (the prohibition read answered no or unclear on a script-made link on a section with a duty; neither settled nor excluded), excluded. |
| `precision` | VARCHAR | the words of precision_rank (own_note_section, section_confirmed_by_parallel_table, general_part_line_section_has_own_note, chapter ...). |
| `grant_from` | VARCHAR | scope, named apart from the scope, issued_under, place_definition, general_rulemaking, statute_grant, chain_rule (a two-step chain), decision. |
| `unit_check` | VARCHAR | Unit check, as recorded for this relation. |
| `reach_basis` | VARCHAR | Legal reason for the finding, with citations where recorded. |

## regulation_stated_penalties

one row per CFR section that states the penalty for violating rules no penalty statute in the database reaches . Not routed: regulation_reaches holds statute penalties only.

The federal release contains 1 rows for this table.

Record keys: cfr_section_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_section_id` | VARCHAR | the section that states the penalty. |
| `cfr_part_ids` | VARCHAR[] | the CFR parts whose rules it covers. |
| `max_term_days` | INTEGER | the longest imprisonment, in days. |
| `is_authority_text_read` | BOOLEAN | whether the law's own text was read for this row. |
| `penalty_statute_id` | VARCHAR | penalty: United States Code section identifier, us:usc:&lt;title&gt;:&lt;section&gt;. |
| `mental_state` | VARCHAR | the mental state the penalty words state. |
| `quote` | VARCHAR | Quotation from the source. |
| `mental_state_quote` | VARCHAR | Words stating the required mental state. |
| `fine_printed` | VARCHAR | the fine as the section prints it. |
| `authority_printed` | VARCHAR | that law as the authority line or decision cites it. |

## restriction_type_sections

one row per restriction type and the CFR section defining it (was an implements edge)

The release contains 3,678 of 3,678 source rows (0 withheld under the reuse policy).

Record keys: restriction_type_id, cfr_section_id. Keys are descriptive; uniqueness is checked only where the validation record states it

| Column | Type | Meaning |
| --- | --- | --- |
| `restriction_type_id` | VARCHAR | federal_reference.restriction_types |
| `cfr_section_id` | VARCHAR | CFR section id, us:cfr:&lt;title&gt;:&lt;section&gt; (home: rules nodes) |
| `link_route` | VARCHAR | how the link was made: type_section (the CFR section the restriction type is read under) |


Fields left out: `details`

## rule_versions

one row per earlier text of a CFR section (an annual edition or an eCFR version in force between two dates).

The federal release contains 4,560 rows for this table.

Record keys: rule_version_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `rule_version_id` | VARCHAR | &lt;section id&gt;@<valid_from_date>. |
| `valid_from_date` | DATE | first day in force. |
| `valid_to_date` | DATE | last day in force. |
| `is_valid_from_lower_bound` | BOOLEAN | true when the version may have started earlier. |
| `edition_year` | INTEGER | the edition year. |
| `fetched_for_date` | DATE | the fetched for date. |
| `cfr_section_id` | VARCHAR | the section. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `editions_merged` | INTEGER[] | Editions merged, as recorded for this relation. |
| `note` | VARCHAR | Note, as recorded for this relation. |
| `text_source` | VARCHAR | govinfo_cfr_annual_edition or ecfr_versioner. |

## section_agencies

Each row identifies the issuing agency for a CFR section or for a part that has its own agency assignment.

The federal release contains 228,128 rows for this table.

Record keys: cfr_node_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_node_id` | VARCHAR | the CFR section (or part) id. |
| `agency_id` | VARCHAR | federal_reference.agencies. |
| `co_issuer_agency_ids` | VARCHAR[] | the other agencies a shared chapter names. |
| `basis` | VARCHAR | chapter, subtitle_a, part, hand, shared_first_named, chapter+chapter from part. |

## stale_authority_cites

one row per cite in a CFR section's authority line that the Code no longer holds at that number.

The federal release contains 50,416 rows for this table.

Record keys: cfr_section_id, cite_printed. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_section_id` | VARCHAR | CFR section id, us:cfr:&lt;title&gt;:&lt;section&gt; (home: rules nodes). |
| `now_statute_ids` | VARCHAR[] | the sections the cite now is. |
| `cite_printed` | VARCHAR | Citation as printed. |
| `cite_status` | VARCHAR | transferred, repealed, omitted. |

## statute_crime_items

These are the items found in the original U.S. Code reading. The tally uses them where the penalty reading supplies no offense.

The federal release contains 3,497 rows for this table.

Record keys: statute_id, item_number. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `statute_id` | VARCHAR | United States Code section identifier, such as us:usc:18:1001. |
| `item_number` | INTEGER | the item's place in the read's list. |
| `paragraph_printed` | VARCHAR | the subsection label, as the read wrote it. |
| `n_acts` | BIGINT | distinct acts in the item. |
| `max_prison_months` | INTEGER | the same in months (life 9999, death 99999). |
| `offense_class` | VARCHAR | 18 U.S.C. 3559(a) by the item's term. |
| `mental_state` | VARCHAR | the words normalized to the penalty tiers' vocabulary (none stated, negligent, reckless, knowing, intentional, willful, malicious, corrupt): the most demanding word of the item. |
| `is_counted` | BOOLEAN | False when an item only makes it a crime to break regulations. Those crimes are counted under the CFR. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `provenance_kind` | VARCHAR | model read + script, or model read + script + hand fix. |
| `conduct_quote` | VARCHAR | Words describing the conduct. |
| `prison_quote` | VARCHAR | Words as printed in the source. |
| `fine_quote` | VARCHAR | Words as printed in the source. |
| `mental_state_quote` | VARCHAR | Words stating the required mental state. |
| `conduct` | VARCHAR | the forbidden act in plain words. |
| `max_prison_printed` | VARCHAR | the highest prison term as written. |
| `fine_printed` | VARCHAR | the fine as written. |
| `mental_state_words` | VARCHAR[] | the mental-state words as written (LIST). |
| `not_counted_reason` | VARCHAR | why an item isn't counted. |

## statute_crime_sections

one row per U.S. Code section the crime screen read (U.S. Code releases 119-120 and 119-142): does it define a crime itself, only set the penalty for conduct defined elsewhere, or neither.

The federal release contains 2,148 rows for this table.

Record keys: statute_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `statute_id` | VARCHAR | the section. |
| `n_crimes_baker` | BIGINT | crimes counted Baker's way (the Heritage Foundation and Count the Code rule: variants listed together count once); 0 unless yes. |
| `n_acts` | BIGINT | distinct forbidden acts under the finer rule (each verb once), as the read counted them; 0 unless yes. |
| `n_items` | BIGINT | Number of items read, when recorded. Items and grading samples may have different units. |
| `max_prison_months` | INTEGER | the highest prison term of the items in months (life 9999, death 99999). |
| `offense_class` | VARCHAR | 18 U.S.C. 3559(a) by the highest term (penalty_offense_classes vocabulary); infraction when a fine but no term is stated; null when the term is set elsewhere (a court-martial, "as provided in section X"). |
| `fine_stated_max_usd` | DOUBLE | the largest dollar amount the fine words state. |
| `fine_max_individual_usd` | DOUBLE | the greater of the stated fine and the 18 U.S.C. 3571(b) amount for the class (3571(e) not checked). |
| `penalized_statute_ids` | VARCHAR[] | the provisions whose violation the section punishes, resolved to statute nodes (LIST). |
| `is_regulation_penalty` | BOOLEAN | the section punishes violating regulations. |
| `activity_id` | VARCHAR | the everyday activity the conduct plainly is (reference activities), or null. |
| `confidence` | VARCHAR | high, medium or low, as the reader rated it. |
| `model` | VARCHAR | Recorded model name. Some findings carry a more specific model attribution. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `provenance_kind` | VARCHAR | model read + script. |
| `crime_quote` | VARCHAR | Words that establish the offense. |
| `regulation_quote` | VARCHAR | Words referring to regulations. |
| `creates_crime` | VARCHAR | yes (defines a crime itself), penalty_only (only sets the penalty for conduct defined elsewhere: not a U.S. Code crime in the counts) or no. |
| `penalized_printed` | VARCHAR[] | the same as printed (LIST). |
| `review_status` | VARCHAR | Probable means one reader marked the section probable. Settled means two readers agreed. When they disagreed, the review used the second answer and marked the result uncertain. Single read means one reader checked the section. |
| `screen_route` | VARCHAR | Penalty wording, a citation by a penalty section, or a new section in the cited U.S. Code edition. |
| `reader_notes` | VARCHAR | the reader's note on a hard call. |

## statute_offense_items

Each row is a penalty offense from a U.S. Code section the crime reading counted. An offense that only punishes breaking a regulation is kept for reference. The CFR tally covers violations of those regulations. The section retains the original act total.

The federal release contains 2,649 rows for this table.

Record key: `offense_id`. The source register shows how the penalty offenses and tiers link to the words of the statute.

| Column | Type | Meaning |
| --- | --- | --- |
| `statute_id` | VARCHAR | Section that defines the offense. |
| `offense_id` | VARCHAR | Identifier of the penalty offense. |
| `item_number` | INTEGER | The item's position in the section. |
| `paragraph_printed` | VARCHAR | Paragraph labels from the offense's penalty tiers. |
| `quote_paragraph_ids` | VARCHAR[] | Identifiers for the quoted paragraphs, including subordinate text and relevant lead-ins. |
| `conduct_quote` | VARCHAR | Words describing the offense. |
| `quote_basis` | VARCHAR | Whether the quote came from the listed paragraphs, the whole section or the words quoted in the penalty tiers. |
| `n_acts` | BIGINT | Acts carried over from the original screening of the section. |
| `acts_from` | INTEGER[] | Original screening items that supplied those acts. |
| `is_counted` | BOOLEAN | Whether the offense counts as a statutory item. |
| `not_counted_reason` | VARCHAR | Reason the item was excluded from the statutory tally, where recorded. |
| `provenance_kind` | VARCHAR | How the offense item was made. |

### Building offense items

We start with sections that the original crime reading found to define a crime and for which it counted at least one item. When the penalty reading identifies offenses in such a section, we make one item per offense, in the order the offenses appear in that reading. A section keeps its original items if the penalty reading found no offenses or if every derived offense would be excluded.

For each offense, we collect the references to paragraphs in its section across all its penalty tiers. If we can locate both ends of a range under the same parent, we include the intervening paragraphs. For other ranges, we use the ends we can locate. The quote uses the listed paragraphs, their subparagraphs and the surrounding lead-in and closing words in the order they appear in the Code. If this yields no quote and the section has just one offense, we use the full section text when available. Otherwise we use the distinct conduct quotes supplied by the tiers.

We assign each original item to the first offense in the section with a matching paragraph. A paragraph matches itself, a parent or a subparagraph. When matching a range from an original item, we use its first paragraph. When matching a range from an offense, we use the paragraphs at both ends. An original item without a match, including one with no paragraph listed, goes to the first offense. We make these assignments before deciding which offenses count. We carry counted acts to their matched offense. If an item had no match, its counted acts go to the first counted offense. This preserves the section's original act total and records which original items supplied it.

An offense with assigned original items counts if any of those items counted. For an offense with no assigned item, we check the conduct targets recorded for the offense and the section. We exclude it if the offense has at least one target, all the targets point to regulations and the offense's words punish breaking a regulation, rule or order. We kept four offenses after review because they also punish conduct the statute defines. Those offenses cover removing wild horses or burros under 16 U.S.C. 1338(a)(1), identity, record and label duties under 18 U.S.C. 2257A(b) and (e), trading on material nonpublic information under 7 U.S.C. 13(e)(2), and false or missing reports or records under 7 U.S.C. 1642(c).

The seven excluded offenses stay available in the offense records and are left out of the U.S. Code tally. They are 7 U.S.C. 15b(k) and 3806(a), 12 U.S.C. 1141j(c), 16 U.S.C. 670j(a)(2) and 707(a), and 18 U.S.C. 1865(a) and 1866(a).

We take the lowest and highest classes from the offense's penalty tiers and grades. When they agree, we show one class. Grades include steps that depend on facts such as injury or the amount involved. We leave out steps that require a prior conviction. The section's class range spans its tiers and grades. We record the longest fixed term in days and whether any tier or grade allows life or death. Life and death take precedence over fixed terms when we identify the highest penalty. When the tiers give no term for the tally, the section can use the term from the original crime reading or a reviewed penalty link. An offense whose tiers supply no class can use a section class established separately from the tiers.

For example, 42 U.S.C. 7413 gives five offense items under subsection (c). The second item quotes (c)(2)(A), (B) and (C) together.

## statute_definitions

one row per U.S. Code definition the definition-chain read judged (the primary candidates: a defined term that appears, inside the definition's scope, in the conduct a penalty tier punishes; generic terms and broad tiers left out).

The federal release contains 1,971 rows for this table.

Record keys: definition_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `definition_id` | VARCHAR | &lt;statute id&gt;!definition:&lt;n&gt;, n in the order the candidates were found and unique to this record. |
| `statute_id` | VARCHAR | the defining section. |
| `paragraph_id` | VARCHAR | the defining paragraph (the current tree's id). |
| `term` | VARCHAR | Defined term. |
| `kind` | VARCHAR | means (the term "x" means), deemed (shall be deemed to be adulterated), status (the chapter's status words leading a list). |
| `scope_kind` | VARCHAR | how far the definition reaches, from its scope words (section, subsection, chapter, title, sections listed ...; script). |
| `scope_node_ids` | VARCHAR[] | the unit the scope words name, or the sections a scope lists (script, LIST). |
| `using_statute_ids` | VARCHAR[] | sections whose punished conduct uses the term within the scope, broad tiers left out (script, LIST). |
| `tier_ids` | VARCHAR[] | the penalty tiers punishing that conduct (script, LIST). |
| `is_term_of_punished_conduct` | BOOLEAN | the read: the definition gives the punished conduct of the listed tiers its term (false: the term appears there in another sense, outside the scope, or not in the conduct the tier punishes). |
| `scope_quote` | VARCHAR | Words stating the scope of the definition. |
| `quote` | VARCHAR | Quotation from the source. |
| `why` | VARCHAR | the read's reason for the term call. |
| `agency_law_conditions` | STRUCT(paragraph_id VARCHAR, condition_printed VARCHAR, incorporation_kind VARCHAR, under_statute_ids VARCHAR[], under_printed VARCHAR[], "quote" VARCHAR)[] | the definition's conditions that turn on agency law, one struct each: paragraph_id (the condition's paragraph, resolved by script; null when the label names none), condition_printed (the label as read), incorporation_kind (regulation, exemption by regulation, standard, compendium, agency list or designation), under_statute_ids (the statutes the rule, standard or list is issued under, resolved by script from under_printed; "this section" is the defining section), under_printed (as the read wrote it; null when the text names none), quote; null when the definition has none. |
| `reader_notes` | VARCHAR | the read's notes; null when none. |

## statute_notes

one row per effective-date or short-title note of a U.S. Code section.

The federal release contains 23,992 rows for this table.

Record keys: statute_id, note_kind. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `statute_id` | VARCHAR | United States Code section identifier, such as us:usc:18:1001. |
| `note_text` | VARCHAR | Note as printed with the statute. |
| `note_kind` | VARCHAR | effective_date or short_title. |

## statute_stub_causes

one row per statute node that has no text, with the cause and where its references moved.

The federal release contains 79 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `statute_id` | VARCHAR | the statute node id. |
| `moved_to_statute_id` | VARCHAR | the node the references now point at (the node itself was removed); empty when the stub was kept. |
| `is_made_by_build` | BOOLEAN | true when the assembly command added the node because something referenced it. |
| `cause` | VARCHAR | misread cite, chapter cite, range of sections, &lt;status&gt; in the release (repealed, transferred, omitted, renumbered, vacant), text not loaded, not in the local Code. |

## table_sources

One row per released table or view.

The federal release contains 94 rows for this table.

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

## target_agency_limits

one row per penalty target whose words name the official or agency that issues its rules : regulation_reaches settles its routes only in those CFR chapters ("outside the named agency's chapters" otherwise, unsettled) and sets in_agency_chapters from them; a civil target never unsettles a section in the chapters of the agency imposing the penalty.

The federal release contains 211 rows for this table.

Record keys: target_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `target_id` | VARCHAR | the penalty target. |
| `agency_ids` | VARCHAR[] | the agencies named (reference agencies). |
| `cfr_node_ids` | VARCHAR[] | their CFR chapters and subtitles, and those of agencies under them. |
| `imposing_cfr_node_ids` | VARCHAR[] | civil targets: the chapters of the agency imposing the penalty. |
| `provenance_kind` | VARCHAR | official source, script, model read or hand fix, joined with + in the order the row passed through them. |
| `how` | VARCHAR | how the agency was found: a criminal officer rule, the target words, the civil conduct words, a short form resolved by an officer rule, the Act's definition or the imposing official. |

## usc_amendments

one row per amendment note of a U.S. Code section naming a law that changed it.

The federal release contains 221,494 rows for this table.

Record keys: statute_id, paragraph_id, law_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `statute_id` | VARCHAR | United States Code section identifier, such as us:usc:18:1001. |
| `paragraph_id` | VARCHAR | the unit of the section the note names, when it names one. |
| `law_id` | VARCHAR | law id: us:pl:&lt;congress&gt;-&lt;number&gt; for a Public Law, us:act:&lt;date&gt;:&lt;chapter or section&gt; for an older session law (home: rules acts). |
| `is_unit_unresolved` | BOOLEAN | flag: unit unresolved (true or false; NULL where unknown). |
| `is_range` | BOOLEAN | flag: range (true or false; NULL where unknown). |
| `law_section_printed` | VARCHAR | Section of the amending law as printed. |
| `designation` | VARCHAR | Designation affected by the amendment. |
| `substituted` | JSON | Words substituted by the amendment. |
| `inserted` | JSON | Words inserted by the amendment. |
| `struck_out` | JSON | Words struck out by the amendment. |
| `change` | VARCHAR | substituted, inserted, struck out. |
| `evidence` | VARCHAR | quote or note that supports the row. |

## usc_title_summaries

One row per United States Code title, with a model summary drawn from chapter headings and counts.

The federal release contains 53 rows for this table.

Record keys: usc_node_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `usc_node_id` | VARCHAR | the title node (us:usc:&lt;title&gt;). |
| `summary` | VARCHAR | what the title covers and whom it mainly affects, two or three sentences. |
| `organization` | VARCHAR | how its chapters are grouped. |
| `crime_relevance` | VARCHAR | where crimes or penalties tend to sit in the title, from the counts the model saw. |

## usc_unit_summaries

one row per U.S. Code chapter: what it does and for whom, the type of law, and who must comply, written by a model from its section headings (headings only).

The federal release contains 2,898 rows for this table.

Record keys: usc_node_id. Keys are descriptive; uniqueness is checked only where the validation record states it

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `usc_node_id` | VARCHAR | the chapter node (us:usc:&lt;title&gt;:ch:&lt;chapter&gt;). |
| `summary` | VARCHAR | one or two sentences: what the chapter does, for whom. |
| `shape` | VARCHAR | the kind of law: agency rules program, criminal code, tax, benefits, grants or spending, government organization or personnel, federal lands, waters or places, trade, customs or export control, financial regulation, national security or emergency powers, courts, procedure or remedies, ceremonial or charters, repealed or empty, or other: <the model's words>. |
| `also_shapes` | VARCHAR[] | other shapes it also takes (LIST, same vocabulary). |
| `status_terms` | VARCHAR[] | defined statuses that make conduct unlawful elsewhere in the chapter (adulterated, misbranded, unregistered); LIST, null when none. |
| `place_kind` | VARCHAR | the kind of place it governs when it's place-based (parks, forests, refuges, waters, reservations); null when not. |
| `who_must_comply` | VARCHAR | who must comply, in a few words. |
| `notes` | VARCHAR | the model's note, often what the headings leave unclear; null when none. |

## build_log

The release row gives the snapshot date and published table counts. Earlier rules builds 67 through 69 give the dates used by the published recall comparisons.

The federal release contains 4 rows for this table.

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

## civil_penalty_amount_bounds

Records for civil penalty amount bounds.

The federal release contains 1,569 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `civil_penalty_id` | VARCHAR | Civil penalty id, as recorded for this relation. |
| `rung` | INTEGER | Rung, as recorded for this relation. |
| `condition` | VARCHAR | Condition, as recorded for this relation. |
| `amount_basis` | VARCHAR | Amount basis, as recorded for this relation. |
| `max_usd` | DOUBLE | Max usd, as recorded for this relation. |
| `min_usd` | DOUBLE | Min usd, as recorded for this relation. |
| `max_amount_printed` | VARCHAR | Max amount printed, as recorded for this relation. |
| `bound_kind` | VARCHAR | Bound kind, as recorded for this relation. |
| `ceiling_usd` | DOUBLE | Ceiling usd, as recorded for this relation. |

## crime_rule_duty_kinds

Records for crime rule duty kinds.

The federal release contains 5 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `duty_kind` | VARCHAR | Duty kind, as recorded for this relation. |
| `n_sections` | BIGINT | N sections, as recorded for this relation. |
| `n_paragraph_items` | HUGEINT | N paragraph items, as recorded for this relation. |
| `n_acts` | HUGEINT | N acts, as recorded for this relation. |

## disputed_links

Records for disputed links.

The federal release contains 19,504 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_section_id` | VARCHAR | Cfr section id, as recorded for this relation. |
| `statute_id` | VARCHAR | U.S. Code section id in the rules database (us:usc:&lt;title&gt;:&lt;section&gt;). |
| `penalty_kind` | VARCHAR | Penalty kind, as recorded for this relation. |
| `n_reach_rows` | BIGINT | N reach rows, as recorded for this relation. |
| `reader_reason` | VARCHAR | Reader reason, as recorded for this relation. |
| `is_reader_reached` | BOOLEAN | Is reader reached, as recorded for this relation. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `sample_result` | VARCHAR | Sample result, as recorded for this relation. |

## grant_unit_checks

one row per (regulation target, CFR part) asked: is the part issued under the unit the target reaches? Evidence only, no link removed.

The federal release contains 431 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `target_id` | VARCHAR | Target id, as recorded for this relation. |
| `cfr_part_id` | VARCHAR | Cfr part id, as recorded for this relation. |
| `answer` | VARCHAR | yes, no, unclear. |
| `statute_ids` | VARCHAR[] | unit sections the model named for a yes. |
| `basis` | VARCHAR | the model's reason. |
| `quote` | VARCHAR | the words it quoted from the pack. |
| `answer_date` | DATE | result file date (UTC). |
| `provenance_kind` | VARCHAR | official source + script, script, model read + script, model read. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |

## incorporated_standards

one row per standard the CFR incorporates by reference.

The federal release contains 5,073 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `standard_id` | VARCHAR | us:ibr:<12 hex>. |
| `title` | VARCHAR | the standard's title. |
| `designation_printed` | VARCHAR | how the CFR prints it. |
| `publisher` | VARCHAR | Publisher, as recorded for this relation. |
| `publisher_printed` | VARCHAR | Publisher printed, as recorded for this relation. |
| `edition` | VARCHAR | Edition, as recorded for this relation. |
| `year` | INTEGER | calendar or fiscal year as the source states. |
| `free_access` | VARCHAR | Free access, as recorded for this relation. |
| `free_access_source` | VARCHAR | Free access source, as recorded for this relation. |
| `obtain_from` | VARCHAR | Obtain from, as recorded for this relation. |
| `found_in` | VARCHAR | Found in, as recorded for this relation. |
| `is_part_level_only` | BOOLEAN | Is part level only, as recorded for this relation. |
| `incorporating_sections_printed` | VARCHAR[] | Incorporating sections printed, as recorded for this relation. |
| `designation_evidence` | VARCHAR | where publisher, year and edition were read. |
| `free_access_evidence` | VARCHAR | Free access evidence, as recorded for this relation. |

## loads

One row per script load credited in the database.

The federal release contains 812 rows for this table.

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

## node_id_changes

Records for node id changes.

The federal release contains 586,536 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `old_id` | VARCHAR | the id before. |
| `new_id` | VARCHAR | the id now. |
| `kind` | VARCHAR | cfr_chapter, statute, paragraph, or the kind the hierarchy loader names. |
| `why` | VARCHAR | the rule that changed it. |

## paragraph_id_changes

Maps earlier CFR paragraph identifiers to their replacements and gives the mapping rule.

The federal release contains 2,675,564 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `old_id` | VARCHAR | Earlier paragraph identifier, such as `us:cfr:36:2.1#p3`. |
| `new_id` | VARCHAR | Replacement paragraph identifier, including the text digest where present. |
| `rule` | VARCHAR | address (from the paragraph's legal address), chain (section versions: from the marker chain), lead, continuation, flat (sections the eCFR leaves flat), no_marker, continuation_without_target; +repeat when the path was taken; +text_hash and +text_hash+same_text when the id took the hashed form (the second adds -2, -3 for identical text). |

## penalty_section_ranges

Records for penalty section ranges.

The federal release contains 1,626 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `statute_id` | VARCHAR | U.S. Code section id in the rules database (us:usc:&lt;title&gt;:&lt;section&gt;). |
| `max_term_days_low` | INTEGER | Max term days low, as recorded for this relation. |
| `max_term_days_high` | INTEGER | Max term days high, as recorded for this relation. |
| `grade_levels` | VARCHAR | Grade levels, as recorded for this relation. |
| `has_fact_keyed_tiers` | BOOLEAN | Has fact keyed tiers, as recorded for this relation. |
| `n_tiers` | BIGINT | N tiers, as recorded for this relation. |

## penalty_tier_fines

Records for penalty tier fines.

The federal release contains 3,210 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `tier_id` | VARCHAR | Tier id, as recorded for this relation. |
| `fine` | VARCHAR | Fine, as recorded for this relation. |
| `fine_basis` | VARCHAR | Fine basis, as recorded for this relation. |
| `offense_class` | VARCHAR | Offense class, as recorded for this relation. |
| `fine_per_unit` | VARCHAR | Fine per unit, as recorded for this relation. |
| `individual_max_usd` | BIGINT | Individual max usd, as recorded for this relation. |
| `organization_max_usd` | BIGINT | Organization max usd, as recorded for this relation. |
| `individual_max_if_death_usd` | BIGINT | Individual max if death usd, as recorded for this relation. |
| `organization_max_if_death_usd` | BIGINT | Organization max if death usd, as recorded for this relation. |
| `alternative` | VARCHAR | Alternative, as recorded for this relation. |
| `fine_stated_usd` | DOUBLE | Fine stated usd, as recorded for this relation. |
| `fine_3571_individual_usd` | DOUBLE | The higher of the stated fine and the class amount under 18 U.S.C. 3571. Keeps the stated fine where that statute doesn't apply. |
| `fine_3571_organization_usd` | DOUBLE | The higher of the stated fine and the organization class amount under 18 U.S.C. 3571. Blank where that statute doesn't apply. |
| `fine_3571_rule` | VARCHAR | Fine 3571 rule, as recorded for this relation. |

## penalty_tier_first_violations

Records for penalty tier first violations.

The federal release contains 3,210 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `tier_id` | VARCHAR | Tier id, as recorded for this relation. |
| `extra_element` | VARCHAR | Extra element, as recorded for this relation. |
| `further_intent_or_purpose` | VARCHAR | Further intent or purpose, as recorded for this relation. |

## penalty_tier_limits

Records for penalty tier limits.

The federal release contains 1,423 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `limit_id` | VARCHAR | Limit id, as recorded for this relation. |
| `tier_id` | VARCHAR | Tier id, as recorded for this relation. |
| `limit_kind` | VARCHAR | Limit kind, as recorded for this relation. |
| `limit_text` | VARCHAR | Limit text, as recorded for this relation. |
| `covers` | VARCHAR | Covers, as recorded for this relation. |
| `quote` | VARCHAR | Quote, as recorded for this relation. |
| `quote_from_printed` | VARCHAR | Quote from printed, as recorded for this relation. |
| `quote_from_statute_ids` | VARCHAR[] | Quote from statute ids, as recorded for this relation. |
| `defined_as` | VARCHAR | Defined as, as recorded for this relation. |
| `definition_cites_printed` | VARCHAR | Definition cites printed, as recorded for this relation. |
| `definition_statute_ids` | VARCHAR[] | Definition statute ids, as recorded for this relation. |
| `notes` | VARCHAR | Notes, as recorded for this relation. |
| `read_date` | DATE | Read date, as recorded for this relation. |
| `provenance_kind` | VARCHAR | Provenance kind, as recorded for this relation. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |

## prohibition_counts

Records for prohibition counts.

The federal release contains 13 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `reach_group` | VARCHAR | Reach group, as recorded for this relation. |
| `n_sections` | BIGINT | N sections, as recorded for this relation. |
| `n_paragraph_items` | HUGEINT | N paragraph items, as recorded for this relation. |
| `n_acts` | HUGEINT | N acts, as recorded for this relation. |

## prohibition_section_reaches

Records for prohibition section reaches.

The federal release contains 119,792 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_section_id` | VARCHAR | Cfr section id, as recorded for this relation. |
| `has_conduct` | BOOLEAN | Has conduct, as recorded for this relation. |
| `n_counted_items` | BIGINT | N counted items, as recorded for this relation. |
| `n_acts` | BIGINT | N acts, as recorded for this relation. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `is_duty_counted` | BOOLEAN | Is duty counted, as recorded for this relation. |
| `is_in_force` | BOOLEAN | Is in force, as recorded for this relation. |
| `criminal_reach` | VARCHAR | Criminal reach, as recorded for this relation. |
| `civil_reach` | VARCHAR | Civil reach, as recorded for this relation. |
| `duty_kind_provisional` | VARCHAR | Duty kind provisional, as recorded for this relation. |
| `duty_kind_basis` | VARCHAR | Duty kind basis, as recorded for this relation. |

## reviewed_statute_penalty_links

Records for reviewed statute penalty links.

The federal release contains 529 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `statute_id` | VARCHAR | U.S. Code section id in the rules database (us:usc:&lt;title&gt;:&lt;section&gt;). |
| `penalty_statute_id` | VARCHAR | Penalty statute id, as recorded for this relation. |
| `tier_id` | VARCHAR | Tier id, as recorded for this relation. |
| `step` | INTEGER | Step, as recorded for this relation. |
| `offense_class` | VARCHAR | Offense class, as recorded for this relation. |
| `max_term_days` | INTEGER | Max term days, as recorded for this relation. |
| `is_life_term` | BOOLEAN | Is life term, as recorded for this relation. |
| `penalty_quote` | VARCHAR | Penalty quote, as recorded for this relation. |
| `condition` | VARCHAR | Condition, as recorded for this relation. |
| `link_basis` | VARCHAR | Link basis, as recorded for this relation. |

## reviewed_statute_penalty_summaries

Records for reviewed statute penalty summaries.

The federal release contains 4 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `statute_id` | VARCHAR | U.S. Code section id in the rules database (us:usc:&lt;title&gt;:&lt;section&gt;). |
| `penalty_statute_ids` | VARCHAR[] | Penalty statute ids, as recorded for this relation. |
| `offense_class` | VARCHAR | Offense class, as recorded for this relation. |
| `max_term_days` | INTEGER | Max term days, as recorded for this relation. |
| `is_life_term` | BOOLEAN | Is life term, as recorded for this relation. |
| `top_tier_id` | VARCHAR | Top tier id, as recorded for this relation. |
| `top_step` | INTEGER | Top step, as recorded for this relation. |

## section_civil_penalties

Records for section civil penalties.

The federal release contains 109,407 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_section_id` | VARCHAR | Cfr section id, as recorded for this relation. |
| `civil_penalty_id` | VARCHAR | Civil penalty id, as recorded for this relation. |
| `statute_id` | VARCHAR | U.S. Code section id in the rules database (us:usc:&lt;title&gt;:&lt;section&gt;). |
| `cite` | VARCHAR | Cite, as recorded for this relation. |
| `imposed_by` | VARCHAR | Imposed by, as recorded for this relation. |
| `imposing_officials` | VARCHAR[] | Imposing officials, as recorded for this relation. |
| `reach_via` | VARCHAR | Reach via, as recorded for this relation. |
| `target_ids` | VARCHAR[] | Target ids, as recorded for this relation. |

## section_civil_summaries

Records for section civil summaries.

The federal release contains 43,501 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `cfr_section_id` | VARCHAR | Cfr section id, as recorded for this relation. |
| `civil_imposed_by` | VARCHAR | Civil imposed by, as recorded for this relation. |
| `n_civil_penalties` | BIGINT | N civil penalties, as recorded for this relation. |
| `civil_penalty_ids` | VARCHAR[] | Civil penalty ids, as recorded for this relation. |
| `civil_statute_ids` | VARCHAR[] | Civil statute ids, as recorded for this relation. |
| `max_usd_per_violation` | DOUBLE | Max usd per violation, as recorded for this relation. |
| `is_uncapped_per_violation` | BOOLEAN | Is uncapped per violation, as recorded for this relation. |
| `max_usd_per_day` | DOUBLE | Max usd per day, as recorded for this relation. |
| `is_uncapped_per_day` | BOOLEAN | Is uncapped per day, as recorded for this relation. |
| `max_usd_per_violation_per_day` | DOUBLE | Max usd per violation per day, as recorded for this relation. |
| `is_uncapped_per_violation_per_day` | BOOLEAN | Is uncapped per violation per day, as recorded for this relation. |
| `max_usd_total` | DOUBLE | Max usd total, as recorded for this relation. |
| `is_uncapped_total` | BOOLEAN | Is uncapped total, as recorded for this relation. |
| `max_usd_as_printed` | DOUBLE | Max usd as printed, as recorded for this relation. |
| `is_uncapped_as_printed` | BOOLEAN | Is uncapped as printed, as recorded for this relation. |

## section_reviews

one row per check of a section, statute, part or penalty. The view identifies the most detailed check for each subject.

The federal release contains 831 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `review_id` | BIGINT | sequence number. |
| `subject_id` | VARCHAR | the reviewed id (statute, CFR section or part, penalty part). |
| `subject_printed` | VARCHAR | the subject as printed. |
| `question` | VARCHAR | what was asked. |
| `method` | VARCHAR | how it was checked: statute read, hand check, registry decision, answer key, other. |
| `finding` | VARCHAR | what was found. |
| `decision` | VARCHAR | what was decided. |
| `applied_note` | VARCHAR | where or how it was applied, as recorded. |
| `review_date` | DATE | the day of the review. |
| `is_still_current` | BOOLEAN | whether the finding still holds (null: unknown). |
| `notes` | VARCHAR | notes. |
| `provenance_kind` | VARCHAR | official source, script, model read or hand fix, joined with + in the order the row passed through them. |

## single_rung_penalty_tiers

Records for single rung penalty tiers.

The federal release contains 3,210 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `tier_id` | VARCHAR | Tier id, as recorded for this relation. |
| `statute_id` | VARCHAR | U.S. Code section id in the rules database (us:usc:&lt;title&gt;:&lt;section&gt;). |
| `position` | INTEGER | Position, as recorded for this relation. |
| `cite` | VARCHAR | Cite, as recorded for this relation. |
| `paragraphs` | VARCHAR[] | Paragraphs, as recorded for this relation. |
| `act_quote` | VARCHAR | Act quote, as recorded for this relation. |
| `max_term` | VARCHAR | Max term, as recorded for this relation. |
| `max_term_days` | INTEGER | Max term days, as recorded for this relation. |
| `is_life_term` | BOOLEAN | Is life term, as recorded for this relation. |
| `min_term` | VARCHAR | Min term, as recorded for this relation. |
| `min_term_days` | INTEGER | Min term days, as recorded for this relation. |
| `fine` | VARCHAR | Fine, as recorded for this relation. |
| `fine_max_usd` | BIGINT | Fine max usd, as recorded for this relation. |
| `is_fined_under_title_18` | BOOLEAN | Is fined under title 18, as recorded for this relation. |
| `term_basis` | VARCHAR | Term basis, as recorded for this relation. |
| `term_quote` | VARCHAR | Term quote, as recorded for this relation. |
| `mental_state` | VARCHAR | Mental state, as recorded for this relation. |
| `alternatives` | VARCHAR[] | Alternatives, as recorded for this relation. |
| `further_intent` | VARCHAR | Further intent, as recorded for this relation. |
| `knowledge_of_law` | VARCHAR | Knowledge of law, as recorded for this relation. |
| `is_also_willful` | BOOLEAN | Is also willful, as recorded for this relation. |
| `purpose_required` | VARCHAR | Purpose required, as recorded for this relation. |
| `mental_state_quote` | VARCHAR | Mental state quote, as recorded for this relation. |
| `pending` | VARCHAR | Pending, as recorded for this relation. |
| `lower_rung_of` | VARCHAR | Lower rung of, as recorded for this relation. |
| `lower_rung_of_tier` | VARCHAR | Lower rung of tier, as recorded for this relation. |
| `n_steps` | INTEGER | N steps, as recorded for this relation. |
| `is_hand_corrected` | BOOLEAN | Is hand corrected, as recorded for this relation. |
| `provenance_kind` | VARCHAR | Provenance kind, as recorded for this relation. |
| `read_id` | VARCHAR | Identifier for the model read. When the prompt is available this is the read directory name. |
| `load_id` | VARCHAR | Identifier for a script load. Join to the load register. |
| `offense_class` | VARCHAR | Offense class, as recorded for this relation. |
| `offense_class_rule` | VARCHAR | Offense class rule, as recorded for this relation. |
| `fine_basis` | VARCHAR | Fine basis, as recorded for this relation. |
| `offense_id` | VARCHAR | Offense id, as recorded for this relation. |
| `base_grade_id` | VARCHAR | Base grade id, as recorded for this relation. |
| `ladder_id` | VARCHAR | Ladder id, as recorded for this relation. |

## source_editions

One row per official source edition recorded in the rules database.

The federal release contains 2,670 rows for this table.

See the table and field source registers for the recorded material and how it was used.

| Column | Type | Meaning |
| --- | --- | --- |
| `source_id` | VARCHAR | Source id, as recorded for this relation. |
| `source_edition_id` | VARCHAR | Source edition id, as recorded for this relation. |
| `kind` | VARCHAR | Kind, as recorded for this relation. |
| `label` | VARCHAR | Label, as recorded for this relation. |
| `as_of_date` | DATE | Date represented by these counts. |

### Older incorporation findings

When the original prompt is unavailable, we check whether the standard designation appears in the official regulation text. A link without that support carries an unverified flag.

## load_inputs

One row per public input used by a recorded load.

The federal release contains 21 rows for this table.

| Column | Type | Meaning |
| --- | --- | --- |
| `load_id` | VARCHAR | Load id. |
| `source_id` | VARCHAR | Source id. |
| `publisher` | VARCHAR | Publisher. |
| `dataset` | VARCHAR | Dataset. |
| `source_url` | VARCHAR | Source url. |
