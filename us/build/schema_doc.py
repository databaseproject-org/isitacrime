"""Read database catalogs and write schema guides using the shipped column descriptions."""


try:
    from us.build.atomic import atomic_write_text
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[2]))
    from us.build.atomic import atomic_write_text
import json
from us.build.resources import connect, configured_path
import os
import re
import time
from pathlib import Path

import duckdb

from us.build import reference
from us.build import schema_meanings as SM
from us.build.lib import ENFORCEMENT_DB, REFERENCE_DB, ROOT, RULES_DB, TMP, refuse_live

FEW = 12

GLOSSARY = {
    'jurisdiction': 'US federal jurisdiction',
    'id': 'the row\'s identifier (patterns under Identifiers)',
    'node': 'node id the row is about',
    'attrs': 'JSON object of extras that are not facts',
    'source': 'who or what produced the row (a pipeline step, a model, a ruling, a dataset)',
    'evidence': 'quote or note that supports the row',
    'date': 'YYYY-MM-DD',
    'sha256': 'SHA-256 of the file bytes',
    'action_id': 'enforcement action id, <agency>:<dataset>:<native id>',
    'charge_id': 'charge row id (charge.charge_id)',
    'case_uid': 'court case id, <court>:<office>:<case type>:<year>:<number>',
    'statute_id': 'U.S. Code section id in the rules database (us:usc:<title>:<section>)',
    'statute_raw': 'the statute cite as the source printed it',
    'statute_sub': 'subsection part of the cite, apart from the section',
    'statute_method': 'how statute_raw was resolved to statute_id (method_def lists the values)',
    'rule_node_id': 'CFR section id in the rules database (us:cfr:<title>:<section>)',
    'cfr_raw': 'the CFR cite as the source printed it',
    'cfr_part': 'CFR title and part, <title> CFR <part>',
    'cfr_paragraph': 'paragraph designation after the section, as printed',
    'cfr_method': 'how cfr_raw was resolved to rule_node_id (method_def lists the values)',
    'agency_id': 'agency id (federal_reference.agencies; the agency views of the rules and enforcement databases)',
    'source_label': 'the label the loader gave the source file (an agency abbreviation, sometimes with the data set: FDA citations, DOL WHD, cfpb); not an agency key: group by agency_id',
    'dataset': 'the agency\'s dataset the row came from',
    'native_id': 'the id the agency gives the record',
    'document_id': 'document id: doj:<uuid>, cl-opinion:<cluster id>, pacer-docket:<hash>, recap-doc:<docket>:<entry>',
    'method': 'how the row was made (method_def lists the values for each table)',
    'confidence': 'high, medium or low',
    'year': 'calendar or fiscal year as the source states',
    'court': 'federal district court code (FJC district code, two or three characters)',
    'office': 'court office (division) code',
    'case_type': 'cr (criminal), mj (magistrate), cv (civil) ...',
    'num': 'case number within court, type and year',
    'url': 'official URL',
    'as_of': 'date the source was read',
    'name': 'the name as the source prints it', 'description': 'description text from the source', 'stub': 'true for a row only referenced elsewhere, not loaded from a source',
    'details': 'the JSON extras the loader wrote', 'activity_id': 'activity id (us:activity:<slug>)', 'restriction_type_id': 'restriction type id (us:rtype:<slug>)',
    'entry_id': 'place entry id (us:pentry:<place>:<key>)', 'place_id': 'place id (us:place:<manager>-<unit>)', 'route': 'how the link was made', 'merged_from': 'ids merged into this row',
}


ENFORCEMENT_EXTRA_MEANINGS = {
    'source_register': {
        'actions_loaded': 'agency_action rows of the source (cases for court sources), counted by; sources that share a source label are told apart by action id prefix',
        'charges_loaded': 'charge rows whose source is the register row\'s charge source (the NRC row adds its ADAMS search source)',
        'period_first': 'earliest opened or closed date of the actions (charge date, or case year, where the source has no action dates)',
        'period_last': 'latest such date',
        'link_cfr_pct': 'percent of the source\'s charge rows THAT PRINT A CFR CITE whose cite resolves to a rule section with text (cfr_method exact, suffix_trimmed, letter_trimmed or exact_tail_dropped); rows with no CFR cite are not in the denominator.',
        'link_statute_pct': 'percent of the charge rows THAT PRINT A U.S. CODE CITE whose cite resolves to a statute section with text (statute_method exact, prefix_subsection or mine_act_section_to_usc:exact; the stub methods are not counted); rows with no statute cite are not in the denominator',
        'link_paragraph_pct': 'percent of the charge rows whose cite names a paragraph or subsection that have a charge_paragraph row; rows citing no paragraph are not in the denominator.',
        'counts_refreshed': 'when last refreshed the counts and link rates',
    },
}

MEANINGS = {
    'nodes': ('one row per thing the rules map knows: a statute, a CFR section, a paragraph, a case, a standard ... (agencies, places, place entries, restriction types and activities are rows of federal_reference.duckdb)', 'id', 'loaders in us/build/loaders/ and the steps in us/build/steps/; stub rows by us/build/build.py', {
        'id': 'node id (patterns under Identifiers)', 'kind': 'CFR levels cfr_title, cfr_subtitle, cfr_chapter, cfr_subchapter, cfr_part, cfr_subpart, cfr_section, paragraph; U.S. Code levels usc_title, usc_subtitle, usc_part, usc_subpart, usc_division, usc_subdivision, usc_chapter, usc_subchapter, statute, usc_paragraph; case, standard, public_law, rule_version, meta; (the penalty tiers and sentencing enhancements are rows of the penalty tables since 2026-11-07, not nodes); fr_document (a Federal Register cite printed in a CFR source note, id us:fr:<volume>:<page>, part cfr_history) (agency, place, place_entry, restriction_type and activity rows live in federal_reference.duckdb)',
        'label': 'short display label (cite, place name, type name, case caption as shown on the site)', 'text': 'full text where held (section text, entry text, definition); empty otherwise',
        'source_url': 'official URL of the text', 'fingerprint': 'first 16 hex characters of SHA-256 over the text after NFC and whitespace collapse; empty when there is no text',
        'parent': 'containing node: paragraph -> paragraph or section, section -> subpart or part, part -> subchapter, chapter, subtitle or title, statute -> subchapter, chapter, part or title, usc_paragraph -> unit or statute', 'attrs': 'JSON extras by kind; attrs.stub = true marks a node with no text that something references (attrs.stub_reason says why; statute_stub_causes lists the statutes)'}),
    'edges': ('one row per link between two nodes', 'src, dst, kind', 'loaders and steps (see kind)', {
        'src': 'node id the link starts from', 'dst': 'node id the link points to',
        'kind': 'makes_criminal (statute -> cfr_section), punished_by (conduct statute -> penalty statute), incorporates, implements, instance_of, changed_by, construes, matches_activity, refers_to (paragraph -> paragraph of the same section), element_of, authorizes (statute -> cfr_section from the authority line), enacted_by, amended_by (statute -> public_law from the source credit; cfr_section, or cfr_part, cfr_subpart, cfr_subchapter for a note printed on that level, -> fr_document from the eCFR source note, part cfr_history), version_of, parent, issued_by (cfr_chapter or section -> agency) (what a penalty tier reaches and what an enhancement raises are rows of penalty_targets and penalty_raises since 2026-11-07)',
        'route': 'how the link was made (penalty_provisions, part authority, parser, cloud_read, via_regulation, authority_line, source_credit ...; several joined by ;)'}),
    'facts': ('the value in force now: one row per (node, field, item)', 'node, field, item', 'us/build/loaders/*.py write the staging parts; us/build/tidy.py turns them into this table at the assembly command; status by us/build/build.py', {
        'field': 'what the value is: the main-table columns (criminal_exposure, conduct_rule, mens_rea_category, penalty_class_category ...), rule_category, address, agency_id, caseload.*, statute_crime.*, fig.*, and fields of record tables such as enf_lions_charge.charge or authority_cite.usc_cite. Names say what the field measures; us/build/tidy.py FIELD_NAMES lists the earlier names',
        'item': 'empty for a single value; for a field that holds a list of records, the record key (a row number such as 00012, a cite such as 10 U.S.C. 1094(c), a subsection such as 960(d)); for several values of one field, 1, 2 ...; a second record with the same key gets ~2',
        'value': 'the value as text, exactly as the source wrote it', 'source_kind': 'pipeline, rule, model, claude_ruling, person, layer',
        'build': 'the build_log build the value came from (1 = the first build in build_log, which also holds every older value; see Builds and layers)',
        'status': 'settled, probable or uncertain for the judged fields; empty for bookkeeping fields',
        'fingerprint': 'baseline values: the text fingerprint the value was read against', 'provenance': 'baseline values: JSON naming the pass that last set the value ({"pass": ..., "seq": ...}) or the layer it came from ({"pass": "pipeline", "layer": ...})'}),
    'facts_after_triage': ('one row per (node, field, item) in the baseline used for comparisons', 'node, field, item', 'us/build/tidy.py', {}),
    'facts_history': ('every value row that is not in force now, with the layer it belongs to and why it was kept', 'node, field, item, build, layer', 'us/build/tidy.py', {
        'layer': 'the earlier database or pass the row belongs to (Builds and layers)', 'chosen_in_layer': 'true when the row was the value in force in its layer',
        'reason': 'whether a later value or the baseline replaced the fact, or the table was retired'}),
    'readings': ('other readers\' answers to a judged field, kept for the confidence status: one row per (node, field, item, source)', 'node, field, item, source', 'us/build/tidy.py from the readings the loaders wrote', {
        'source': 'the model, source record or method that produced the value', 'layer': 'Builds and layers'}),
    'node_id_changes': ('Crosswalk from earlier node identifiers to their replacements, including CFR chapters, statute placeholders and CFR paragraphs.', 'old_id', 'us/build/tidy.py', {
        'old_id': 'the id before', 'new_id': 'the id now', 'kind': 'cfr_chapter, statute, paragraph, or the kind the hierarchy loader names', 'why': 'the rule that changed it',
        'provenance': 'the script that made the row'}),
    'paragraph_id_map': ('Maps earlier CFR paragraph identifiers to their replacements and gives the mapping rule', 'old_id', 'us/build/tidy.py paragraph_ids', {
        'old_id': 'Earlier paragraph identifier, such as us:cfr:36:2.1#p3', 'new_id': 'Replacement paragraph identifier, including the text digest where present',
        'provenance': 'the script that made the row',
        'rule': 'address (from the paragraph\'s legal address), chain (section versions: from the marker chain), lead, continuation, flat (sections the eCFR leaves flat), no_marker, continuation_without_target; +repeat when the path was taken; +text_hash and +text_hash+same_text when the id took the hashed form (the second adds -2, -3 for identical text)'}),
    'statute_stub_causes': ('one row per statute node that has no text, with the cause and where its references moved', 'statute', 'us/build/tidy.py statute_stubs', {
        'cause': 'misread cite, chapter cite, range of sections, <status> in the release (repealed, transferred, omitted, renumbered, vacant), text not loaded, not in the local Code',
        'moved_to': 'the node the references now point at (the node itself was removed); empty when the stub was kept', 'made_by_build': 'true when the assembly command added the node because something referenced it',
        'statute': 'the statute node id', 'provenance': 'the script that made the row'}),
    'events': ('one row per dated change to a node\'s text or status (history timelines)', 'node, date, kind', 'us/build/loaders/history.py', {
        'date_precision': 'day, month or year', 'kind': 'enacted, amended, added, removed, renumbered, first_seen, compendium_added ...', 'label': 'plain description', 'source_url': 'official URL'}),
    'prohibitions': ('one row per counted duty or ban under each named counting rule', 'id', 'us/build/loaders/prohibitions.py; category filled by us/build/build.py', {
        'id': '<node>!<rule>:<n>', 'section': 'cfr_section id', 'paragraph': 'paragraph id or empty',
        'rule': 'counting rule: d2 (operative paragraphs), r1, r1_r2, r1_r3, r1_r4b, r1_r5 (the lead count), r1_r5_without_r4b, distinct_by_lead_in_lists (the first counter), table_rows_requirement',
        'n': 'ordinal within (section, rule); attrs.counted_in marks whether the count includes the item in the current data, the baseline or both', 'text': 'the sentence or paragraph counted, where recorded', 'category': 'rule_category of the section (A or B)'}),
    'sources': ('one row per source document the nodes were read from (an eCFR title, a U.S. Code title, a dataset)', 'id', 'loaders', {'kind': 'kind of document', 'label': 'title', 'url': 'where it was downloaded', 'date': 'date of the copy read'}),
    'artifacts': ('pipeline output files kept verbatim (counts, headline, method notes, change logs) so a pipeline folder can be re-exported', 'layer, name', 'the 10/26 core loader (archived 2026-11-09) and other loaders', {
        'layer': 'the subject of the source record', 'name': 'path relative to the pipeline folder', 'kind': 'json, csv or md', 'content': 'the file\'s text', 'note': 'note'}),
    'corrections': ('corrections applied in sequence', 'seq', 'corrections supplied with the rules data', {
        'seq': 'application order', 'old_value': 'the value in force when the correction was made', 'new_value': 'the corrected value', 'correction_pass': 'the group of corrections that supplied the change',
        'fingerprint': 'section text fingerprint when the correction was made (it lapses if the text changes)', 'kind': 'value (one field of one node) or rule (a rule record, node empty)'}),
    'corrections_archive': ('source corrections in application order', 'seq', 'us/build/baseline/squash.py', {}),
    'fingerprints': ('one row per source text: the fingerprint make pipeline compares against to find what changed', 'node', 'make fingerprints (us/sources/incremental)', {}),
    'ai_cache': ('model and ruling answers keyed by the text they read, so an unchanged text is not read again', 'node, field, reader', 'make ai-cache (us/sources/incremental)', {}),
    'history_nodes': ('nodes that exist only in the history timelines (sections no longer in the CFR, earlier compendium entries)', 'id', 'us/build/loaders/history.py', {}),
    'column_lists': ('the columns of the main rules and statute tables, in order', 'list_name, list_key, position', 'us/build/build.py from the core loader\'s files', {
        'list_name': 'main_columns or statute_columns', 'list_key': 'current or after_triage; empty for statute_columns', 'position': '1-based column position', 'column_name': 'the column name in the views (plain name)', 'published_name': 'the column name in the published CSV, which keeps the names it was published with'}),
    'build_log': ('one row per build of this database: number, date, summary and row counts', 'build_number', 'us/build/build.py', {
        'build_number': 'snapshot number', 'build_label': 'snapshot label', 'built_at': 'date and time', 'what_changed': 'plain words',
        'row_counts': 'JSON {table: rows}', 'job': 'recorded build source', 'seconds': 'build time', 'details': 'JSON: live corrections applied, stub nodes, dangling ids, inputs pinned'}),
    'build_inputs': ('input files and their sizes and checksums', 'build_number, kind, name', 'us/build/build.py', {
        'kind': 'assembled_part (a Parquet part of the build-time assembly), external_file, database_file (the published main tables the proof compares with), ledger_file_from_staging', 'name': 'part or key', 'path': 'location of the input file when read', 'bytes': 'size',
        'build_number': 'the build that read the file', 'provenance': 'the script that produced the row'}),

    'penalty_sections': ('one row per U.S. Code section the statute read of 2026-11-06 read; with the values every tier of the section shares (level 1 of section -> offense -> grade)', 'statute_node', 'us/build/loaders/usc_penalties.py from inputs not included in this release', {'statute_node': 'the section (nodes.id)', 'cite': 'the cite as read', 'kind': 'penalty section (holds tiers), conduct punished elsewhere, not a crime, sentencing enhancement; civil only and not a crime for sections classified after checking remaining penalty provisions', 'kind_basis': "the reader's reason, or the basis for the classification", 'kind_source': 'statute read, excerpt reread or a correction based on the provision', 'reader_notes': 'what the reader flagged (excerpts, omitted text)', 'reread_reason': 'why the section was reread', 'tier_count': 'tiers', 'offense_count': 'offenses', 'grade_count': 'grades (base and step)', 'ladder_count': 'ladders', 'enhancement_count': 'sentencing enhancements read in the section', 'reader': 'astra (GPT-6-Astra) or opus (Claude Opus: the low-priority reread of 11/6 or the excerpt reread of 11/8; read_id says which)', 'shared_fields': 'the fields this row holds for every tier of the section ("targets" when every tier reaches the same things); lower levels hold null for them', 'mental_state': "act mental state: none stated, negligent, reckless, knowing, intentional, willful, malicious, corrupt, can't tell from the pack when every tier shares it", 'alternatives': 'other mental states joined by "or" when every tier shares it', 'further_intent': 'the further intent or purpose words when every tier shares it', 'knowledge_of_law': 'none; none (text says not an element); general; specific; standard unclear when every tier shares it', 'purpose_required': 'for "intentional": not settled, purpose (legislative history) when every tier shares it', 'also_willful': 'a further-intent offense that also says willfully when every tier shares it', 'max_term': 'maximum prison term as read ("5 years", "life", "no imprisonment stated", "as a court-martial may direct") when every tier shares it', 'max_term_days': 'max_term in days (a year 365, a month 30) where it is a number (script)', 'life_term': 'true when the maximum is life (script)', 'offense_class': "the federal class (penalty_offense_classes): the section's own letter grade, else 18 U.S.C. 3559(a) by the maximum term (script)", 'offense_class_rule': 'how offense_class was set, or why there is none ("no class: the maximum term is not a number")', 'min_term': 'mandatory minimum as read when every tier shares it', 'min_term_days': 'min_term in days (script)', 'fine': 'fine as read when every tier shares it', 'fine_max_dollars': 'the fine in dollars when the text states one maximum amount (script)', 'fine_basis': 'schedule ("under title 18": 18 U.S.C. 3571 by class, penalty_fine_schedules), amount, schedule or amount, none stated, as read (script)', 'term_basis': 'the referenced provision a term was read from, when every tier shares it', 'provenance_kind': 'model read, model read + script, model read + model decision, model read + hand fix, hand fix, script, official source', 'provenance': 'where the row came from in plain words: which read (model, date, file), which script and rule, or which official text; a script step added on top of a read is appended after a semicolon'}),
    'penalty_offenses': ('one row per offense: the tiers of a section with the same mental state and the same reach (level 2)', 'offense_id', 'us/build/loaders/usc_penalties.py', {'offense_id': '<statute id>!offense:<n>', 'tier_count': 'tiers of the offense', 'mental_state': "act mental state: none stated, negligent, reckless, knowing, intentional, willful, malicious, corrupt, can't tell from the pack (null = inherited from the level above)", 'alternatives': 'other mental states joined by "or" (null = inherited from the level above)', 'further_intent': 'the further intent or purpose words (null = inherited from the level above)', 'knowledge_of_law': 'none; none (text says not an element); general; specific; standard unclear (null = inherited from the level above)', 'purpose_required': 'for "intentional": not settled, purpose (legislative history) (null = inherited from the level above)', 'also_willful': 'a further-intent offense that also says willfully (null = inherited from the level above)', 'provenance_kind': 'model read, model read + script, model read + model decision, model read + hand fix, hand fix, script, official source', 'provenance': 'where the row came from in plain words: which read (model, date, file), which script and rule, or which official text; a script step added on top of a read is appended after a semicolon'}),
    'penalty_grades': ("one row per punishment rung (level 3): a base grade (a tier's base punishment, shared by the tiers of a section with the same one) or a step of a ladder", 'grade_id', 'us/build/loaders/usc_penalties.py', {'grade_id': '<statute id>!grade:<n>', 'grade_kind': 'base or step', 'ladder_id': 'for a step: its ladder', 'step': 'for a step: its order in the ladder', 'circumstance': 'for a step: prior conviction, injury, death, amount, weapon, victim, place, other ...', 'condition': 'for a step: the deciding facts', 'max_term': 'maximum prison term as read ("5 years", "life", "no imprisonment stated", "as a court-martial may direct") (null = inherited from the level above)', 'max_term_days': 'max_term in days (a year 365, a month 30) where it is a number (script)', 'life_term': 'true when the maximum is life (script)', 'offense_class': "the federal class (penalty_offense_classes): the section's own letter grade, else 18 U.S.C. 3559(a) by the maximum term (script)", 'offense_class_rule': 'how offense_class was set, or why there is none ("no class: the maximum term is not a number")', 'min_term': 'mandatory minimum as read (null = inherited from the level above)', 'min_term_days': 'min_term in days (script)', 'fine': 'fine as read (null = inherited from the level above)', 'fine_max_dollars': 'the fine in dollars when the text states one maximum amount (script)', 'fine_basis': 'schedule ("under title 18": 18 U.S.C. 3571 by class, penalty_fine_schedules), amount, schedule or amount, none stated, as read (script)', 'term_basis': 'the referenced provision a term was read from ("18 U.S.C. 3581(b)(4): class D felony") (null = inherited from the level above)', 'quote': 'for a step: the words stating its punishment', 'provenance_kind': 'model read, model read + script, model read + model decision, model read + hand fix, hand fix, script, official source', 'provenance': 'where the row came from in plain words: which read (model, date, file), which script and rule, or which official text; a script step added on top of a read is appended after a semicolon'}),
    'penalty_ladders': ('one row per distinct ladder of graded steps in a section, shared by every tier whose steps read the same', 'ladder_id', 'us/build/loaders/usc_penalties.py', {'ladder_id': '<statute id>!ladder:<n>', 'step_count': 'its steps (penalty_grades)', 'tier_count': 'tiers using it', 'provenance_kind': 'model read, model read + script, model read + model decision, model read + hand fix, hand fix, script, official source', 'provenance': 'where the row came from in plain words: which read (model, date, file), which script and rule, or which official text; a script step added on top of a read is appended after a semicolon'}),
    'penalty_tiers': ('one row per tier: one crime a section defines and punishes (one act or set of acts, one base punishment, one act mental state, one further intent); values live on its offense, base grade, ladder and section (penalty_tiers_flat resolves them)', 'tier_id', 'us/build/loaders/usc_penalties.py', {'tier_id': "<statute id>!tier:<n> uses the section's reading order. For the 454 sections reread from longer excerpts, the penalty crosswalk keeps the number when the crime is the same and assigns new numbers above the highest one used. Numbers are never reused. The crosswalk is outside this release.", 'position': 'n', 'cite': "the tier's cite as the reader gave it", 'offense_id': 'its offense', 'base_grade_id': 'its base punishment', 'ladder_id': 'its steps, if graded', 'paragraphs': 'the paragraphs the tier covers', 'act_quote': 'the words stating the prohibited act', 'term_quote': 'the words stating the punishment', 'mental_state_quote': 'the words the mental state was read from', 'pending': 'what the reader could not resolve', 'lower_rung_of': 'the cite of the tier this one is a lower rung of', 'lower_rung_of_tier': "that tier's id (script)", 'hand_fixed': 'true when a correction based on the statute changed the reading', 'reader': 'astra or opus', 'provenance_kind': 'model read, model read + script, model read + model decision, model read + hand fix, hand fix, script, official source', 'provenance': 'where the row came from in plain words: which read (model, date, file), which script and rule, or which official text; a script step added on top of a read is appended after a semicolon'}),
    'penalty_targets': ("one row per thing an offense's conduct points to, owned by the offense, or by the section when every tier of it shares the same targets", 'target_id', 'us/build/loaders/usc_penalties.py from reach.json, open_targets.json, target_details.json and basis_fixes.json', {'target_id': '<owner id>#<n>', 'owner_level': 'offense or section; also civil penalty or civil pointer (the civil read, folded in by us/build/civil_routing.py)', 'owner_id': 'the offense or section, or the civil penalty (<statute>!civil:<n>) or pointer (<statute>!civil_pointer:<n>)', 'target_kind': 'statute, unit (chapter, subchapter or part scope), whole title, regulation, instrument, body of law, treaty, old cite', 'route': 'for tree targets: section (named), unit, act (a section of the Act the words name), title, residue (a link found in the remaining penalty provisions)', 'target_node': 'the statute, unit or title node', 'subsection': 'the designator the quote names on the target section ("(c)(3)") (script)', 'target_paragraph': "that paragraph's node when the tree has it (script)", 'subject_words': "the reader's words for the target", 'target_text': "the reader's target for non-tree targets; the Act words for route act", 'role': 'conduct (the tier punishes violating it), predicate (dealing with proceeds of it), authorization (a crime only without a permit or order under it)', 'resolved_by': 'how the reach read was resolved to tree ids, carried unchanged ("this chapter: 11 sections")', 'issued_under': 'for regulations and instruments: the sections they are issued under', 'issued_under_subsection': 'when the words say "this subsection" or "this paragraph": the subsection or paragraph of the own section', 'issued_under_rule': 'the rule that set issued_under', 'quote': "the tier's words naming the target", 'scope_basis': 'how a scope phrase in the words was decided, from penalty_scopes (filled at build, us/build/build.py fill_scope_basis); null when the words carry none', 'instrument_class': 'for open targets: regulation or general rule, individual instrument, court or investigative process', 'cfr_map': 'in map; in map, no CFR section cites it; agency has no CFR chapter; no agency named; outside: individual instrument; outside: court or investigative process', 'issuing_officer': 'the officer or agency that issues the regulation or instrument', 'issuing_agencies': 'agency ids (federal_reference.agencies)', 'officer_rule': 'how the officer was found: named in full in the words; Act definition: <level>; sole officer of that title named in the section; model decision: <reason>; the President; a person or officer with no agency named; no issuer named', 'officer_definition_node': 'the section holding the definition used', 'officer_definition_quote': 'its words', 'cfr_chapters': 'CFR chapter or subtitle nodes of the agency and every agency under it', 'open_group': 'for the rows the read left open: the types officer_only, statute_named, court and other', 'other_kind': 'finer sort of the other group', 'confidence': 'exact, high, medium, low: the weaker of the officer step and the issued-under step', 'flags': 'known problems marked, not fixed', 'provenance_kind': 'model read, model read + script, model read + model decision, model read + hand fix, hand fix, script, official source', 'provenance': 'where the row came from in plain words: which read (model, date, file), which script and rule, or which official text; a script step added on top of a read is appended after a semicolon'}),
    'penalty_limits': ('one row per limit on a tier: the "applies to" reads (lands, waters, persons, when, excludes; none = read, no limit) and the sections a regulation basis excepts. One read per tier: the reread of 2026-11-08 for the 369 tiers it read, the first read of 2026-11-07 for the other 371', 'limit_id', 'us/build/loaders/usc_penalties.py from applies_to_reread.json, applies_to.json and reach.json (model reads: GPT-6-Astra through the Codex CLI)', {'limit_id': '<tier_id>#limit:<n>', 'limit_kind': 'lands, waters, persons, when, excludes (an exception the text states), none', 'limit_text': 'the limit in a few words', 'covers': 'reread only: all (the limit governs the whole tier) or the paragraphs it is scoped to', 'quote': 'the statute words stating it (first read: one quote for the tier)', 'quote_from': 'reread only: the provision the quote is from', 'defined_as': 'reread only: the definition of the limiting term, where the Code gives one', 'definition_cite': 'reread only: where that definition is', 'notes': "the reader's notes for the tier", 'restates_authorization': 'true for an excludes row whose quote matches a quote the reach read gives the role authorization on the same tier ("except as authorized by this subchapter"): it only restates the permit or order the reach already carries; kept here, left out of the view penalty_tier_limits (script)', 'read': 'reread, first read, or reach read (the excepted sections of a regulation basis)', 'reader': 'the model and tool that read it', 'read_date': 'date of the read', 'source_file': 'the file under inputs not included in this release the row was loaded from', 'provenance_kind': 'model read, model read + script, model read + model decision, model read + hand fix, hand fix, script, official source', 'provenance': 'where the row came from in plain words: which read (model, date, file), which script and rule, or which official text; a script step added on top of a read is appended after a semicolon'}),
    'penalty_enhancements': ('one row per sentencing enhancement: a provision that raises the punishment of crimes defined in other sections', 'enhancement_id', 'us/build/loaders/usc_penalties.py from tiers.json', {'enhancement_id': '<statute id>!enhancement:<n>', 'applies_to': 'the crimes it applies to, as read', 'condition': 'when it applies', 'effect': 'what it does to the punishment', 'provenance_kind': 'model read, model read + script, model read + model decision, model read + hand fix, hand fix, script, official source', 'provenance': 'where the row came from in plain words: which read (model, date, file), which script and rule, or which official text; a script step added on top of a read is appended after a semicolon'}),
    'penalty_raises': ('one row per enhancement and tier it raises, or per class of crimes it raises (scope)', 'enhancement_id, tier_id or scope', 'us/build/loaders/usc_penalties.py from enhancement_links.json', {'tier_id': 'the tier raised; null for a scope row', 'scope': 'a class of crimes not expanded ("all felony tiers")', 'route': 'named (the enhancement names the section), reach (through the tiers that reach a named section), scope', 'via': 'the linking rule or the applies-to words', 'provenance_kind': 'model read, model read + script, model read + model decision, model read + hand fix, hand fix, script, official source', 'provenance': 'where the row came from in plain words: which read (model, date, file), which script and rule, or which official text; a script step added on top of a read is appended after a semicolon'}),
    'penalty_tier_retirements': ('one row per tier id a reread retired and each place its crime has now: a successor tier, a step or an enhancement, a tier or a whole section elsewhere, or none (not a crime). Tier numbers are never reused, so a retired id names no row of penalty_tiers; this is where a reader or a charge link holding one finds its crime', 'tier_id, now_id', 'us/build/loaders/usc_penalties.py needs the penalty crosswalk and its supplemental mappings, which are outside this release', {'tier_id': 'the retired tier id (<statute id>!tier:<n>)', 'statute_node': 'its section', 'cite': 'the old tier label', 'fate': 'successor tier (the crosswalk rules or a hand mapping), conduct punished elsewhere, enhancement, step of another tier, part of another tier, not a crime (the old tier was a reading error)', 'now_kind': 'tier, step, enhancement, section or none', 'now_id': 'the tier, enhancement or section id (null for none)', 'now_step': 'for a step: its number in the tier', 'why': 'the reason, from the section text', 'quote': 'words of the retired tier\'s section that decide it (checked against quote_from\'s text)', 'quote_from': 'the section quoted', 'target_quote': 'words of the target that show the crime is there', 'target_quote_statute_id': 'the section quoted', 'provenance_kind': 'script (crosswalk rules) or hand fix', 'provenance': 'the source of the mapping'}),
    'penalty_fact_rungs': ('one row per rung of a fact-keyed ladder: a tier whose rungs the text gives as equal alternatives keyed to a fact (a value or amount, a prior record) rather than a general rule with exceptions; none is the base. The views give such a tier\'s term and class as a range over its rungs (flat_penalty_tiers, penalty_tier_rungs), and the enforcement links identify the rung when the charging record identifies the deciding fact', 'tier_id, rung_step', 'us/build/loaders/usc_penalties.py needs the fact-keyed penalty alternatives, which are outside this release', {'tier_id': 'the tier', 'rung_step': '0 for the rung stored as the base grade, else the step of the tier\'s ladder', 'fact_kind': 'value or amount, prior record, or the step circumstance', 'deciding_fact': 'the fact that selects the rung, as the read worded it (for step 0: none of the facts of the other rungs)', 'quote': 'the words of the rung\'s punishment', 'rule': 'the basis for the penalty alternatives tied to a specific fact', 'provenance_kind': 'script', 'provenance': 'the script and rule'}),
    'penalty_offense_classes': ('the nine federal offense classes of 18 U.S.C. 3559(a) with their term bounds', 'offense_class', 'scripts/schedule_tables.py (quotes checked against the Code text)', {'rank': '1 (Class A felony) to 9 (infraction)', 'term_more_than_days': 'the maximum term must be more than this many days', 'term_up_to_days': '... and at most this many', 'life_or_death': 'Class A felony: life or death', 'no_imprisonment': 'infraction: also when no imprisonment is authorized', 'quote': 'the words of 3559(a)', 'provenance_kind': 'model read, model read + script, model read + model decision, model read + hand fix, hand fix, script, official source', 'provenance': 'where the row came from in plain words: which read (model, date, file), which script and rule, or which official text; a script step added on top of a read is appended after a semicolon'}),
    'penalty_fine_schedules': ('the 18 U.S.C. 3571 fine for each offense class, for individuals and organizations', 'offense_class', 'scripts/schedule_tables.py (quotes checked against the Code text)', {'individual_max_dollars': '3571(b)', 'organization_max_dollars': '3571(c)', 'individual_max_if_death_dollars': 'misdemeanor resulting in death, 3571(b)(4)', 'organization_max_if_death_dollars': '3571(c)(4)', 'alternative': 'the gain-or-loss alternative of 3571(d)', 'quote': 'the words of 3571', 'provenance_kind': 'model read, model read + script, model read + model decision, model read + hand fix, hand fix, script, official source', 'provenance': 'where the row came from in plain words: which read (model, date, file), which script and rule, or which official text; a script step added on top of a read is appended after a semicolon'}),

    'law_units': ('one row per (law, unit of the law, U.S. Code section or unit): what each law is made of in the Code, from the source credits and References in Text notes of the OLRC USLM XML', 'law_id, unit, code_section or code_unit, relation', 'us/build/loaders/linking.py from the statutory and regulatory crosswalk (scripts/code_notes.py, law_units.py)', {'law_id': 'the public_law node (us:pl:<congress>-<number> or us:act:<date>:<chapter>)', 'division': 'division of the law as printed (null when none)', 'title': 'title of the law (II, IV ...)', 'subtitle': 'subtitle', 'part': 'part', 'law_section': 'section of the law (406)', 'law_subsection': 'the subsection printed after it ((b)(5))', 'unit_printed': 'the source credit entry without its date and Statutes at Large page', 'code_section': 'the statute the unit became or touched (null for a classified_to row naming a Code unit)', 'code_unit': 'the Code chapter, subchapter or part a References in Text note classifies the law to', 'relation': 'unit_of (first source credit entry: the section is this unit of the law), added_by (the law that added the section to the Act named before it, as added), amended_by (a later entry), classified_to (a note: the law is classified generally to this Code unit; the weaker evidence)', 'stat': 'first Statutes at Large page the entry prints', 'basis': 'source_credit, or references_in_text_note:<section the note sits under>', 'provenance_kind': 'official source + script, script, model read + script, model read', 'provenance': 'where the row came from in plain words: the script and rule, the note or source credit, or the model read (model, date, packs)'}),
    'penalty_scopes': ('one row per decision of what a scope phrase ("this chapter", "this subchapter", "this part", "this title", "this Act", "hereunder", "herein") means in the words of a penalty target, for every unit target, and (scope_word grant) of what a regulation target\'s grant is where the statute read had expanded it to a whole law or unit', 'scope_id', 'us/build/loaders/linking.py from the statutory and regulatory crosswalk (scripts/target_scopes.py) and expansion_scopes.parquet (scripts/expansion_scopes.py)', {'scope_id': '<owner id>#scope:<n>', 'owner_id': 'the offense or section owning the targets', 'statute_node': 'the section whose words carry the phrase', 'target_ids': 'the penalty_targets rows the decision covers (an Act the read expanded into one row per section is one decision)', 'target_kind': 'unit, statute (route act), regulation, instrument, whole title', 'phrase': 'the words as printed, or the unit named', 'scope_word': 'chapter, subchapter, part, subpart, title, subtitle, division, act; grant for a grant decision', 'rule': 'note, note_in_same_unit, internal_revenue_code, positive_law_code_unit, code_unit_as_printed, act_unit_of_section, act_of_section, named_unit, named_unit_corrected, unresolved; grant decisions: words_name_grant, words_name_grant_resolved, defined_term, grant_in_own_section, act_of_section_confirmed, no_grant_named, model_answer (the statutory and regulatory crosswalk)', 'scope_basis': 'the decision in plain words; copied to penalty_targets.scope_basis at build', 'scope_node': 'the Code unit when the scope is one', 'law_id': 'the law when the scope is an Act or a unit of one', 'law_unit': 'that unit (title II)', 'note_section': 'the section the References in Text note used sits under', 'note_text': 'the note; for a grant decision, the evidence the script checked (where: "quote")', 'member_count': 'sections in the decided scope', 'read_member_count': 'sections the statute read had for the same words', 'named_apart_count': 'sections the same words name apart from the phrase (kept as read)', 'agreement': 'same, decided_narrower, decided_wider, overlap, disjoint, read_empty', 'confidence': 'high (positive law, a note, the Internal Revenue Code, a named unit), medium (Code unit as printed, the Act rule)', 'provenance_kind': 'official source + script, script, model read + script, model read', 'provenance': 'where the row came from in plain words: the script and rule, the note or source credit, or the model read (model, date, packs)'}),
    'penalty_scope_sections': ('one row per decision and U.S. Code section in its scope or grant, or named apart from it', 'scope_id, statute_node', 'us/build/loaders/linking.py (scripts/target_scopes.py, expansion_scopes.py)', {'in_scope': 'true: in the decided scope; false: named in the same words apart from the phrase, kept as the statute read resolved it', 'provenance_kind': 'official source + script, script, model read + script, model read', 'provenance': 'where the row came from in plain words: the script and rule, the note or source credit, or the model read (model, date, packs)'}),
    'penalty_target_corrections': ('one row per scripted fix to a penalty target the linking layer found: a unit the words name that the statute read resolved to the wrong node (an en dash lost, a unit of the same number in the wrong title)', 'target_id, field', 'us/build/loaders/linking.py from the statutory and regulatory crosswalk (scripts/target_scopes.py); applied by us/build/build.py fill_scope_basis where old_value is still in force', {'field': 'the penalty_targets column corrected (target_node)', 'old_value': 'the value the read gave', 'new_value': 'the value applied', 'rule': 'the scope rule that found it (named_unit_corrected)', 'words': "the reader's words for the target", 'reason': 'why, in plain words', 'provenance_kind': 'script', 'provenance': 'the script and rule'}),
    'penalty_chains': ('one row per two-step chain: a U.S. Code section that defines or grounds a violation (statute_id), the prohibition that uses it in its own words (prohibition_statute_id: it cites the section with violation or requirement words, or uses the status the section defines), and the penalty the map gives that prohibition (penalty_statute_id, tier_ids); and one row per wrapper section whose tiers take the object offense\'s punishment (chain_kind object_offense). Script over the Code text, every quote checked', 'chain_id', 'us/build/loaders/linking.py from the statutory and regulatory crosswalk (scripts/penalty_chains.py)', {'chain_id': '<statute id>!chain:<n>', 'statute_node': 'the section that defines or grounds the violation (or the wrapper section)', 'chain_kind': 'cited_by_prohibition (the prohibition cites the section with violation or requirement words governing the cite), term_used_by_prohibition (the section defines a status, shall be deemed to be adulterated, that a prohibition of the same Code chapter uses), object_offense (a wrapper: attempt, conspiracy, aiding or causing, punished as the object offense)', 'prohibition_node': 'the prohibition: a section a tier names as conduct, or a penalty section whose tier covers the paragraph', 'prohibition_route': 'named_section (a tier names the prohibition), own_tiers (the prohibition is a penalty section; the words sit in a paragraph its tiers cover)', 'prohibition_paragraphs': 'the paragraphs of the prohibition holding the cite or the term', 'penalty_node': 'the penalty section', 'penalty_target_id': 'the penalty target that names the prohibition (null when the prohibition is the penalty section itself)', 'tier_ids': 'the tiers of the penalty owner (for object_offense: the wrapper tiers)', 'term': 'the status the section defines (term_used_by_prohibition)', 'link_words': 'the violation or requirement words that govern the cite, the term, or the same-penalties words', 'definition_quote': 'the words of the section defining the status', 'prohibition_quote': 'the words of the prohibition using the section', 'penalty_quote': 'the quote of the target naming the prohibition, the act quote of the tier, or the same-penalties words of the wrapper', 'object_scope_id': 'for object_offense: the scope decision of the wrapper target (where its object offense must come from)', 'object_domain': 'for object_offense: the Code unit of that scope, or any offense against the United States', 'confidence': 'high when the legal text makes the link explicit', 'provenance_kind': 'script', 'provenance': 'the script and rule'}),
    'reach_subject_terms': ('one row per regulation target or grant statute whose subject words limit the regulation reach: a target whose own words name a subject (notification or reporting requirements, anticollision lights, Form 8-K), a target whose scope is wide (a whole title or 300 sections or more: its words and the heading of the penalty section), or a grant statute of a wide scope (its heading). regulation_reaches settles such a row only where the words meet the CFR headings', 'owner_kind, owner_id', 'us/build/loaders/linking.py from the statutory and regulatory crosswalk (scripts/reach_tightening.py)', {'owner_kind': 'target or grant', 'owner_id': 'the penalty target id, or the grant statute id', 'why': 'subject_limited, wide_scope', 'terms': 'the subject words, lower case and stemmed as us/build/views.py STEM_SQL stems the CFR headings', 'required_terms': 'words with a digit (8-k): a match needs every one', 'match_level': 'the CFR headings compared: section, subpart or part heading (subject_limited); section heading (wide_scope)', 'words': 'the words the terms came from', 'provenance_kind': 'calculated from the cited law or corrected after reading the law', 'provenance': 'the script, or the hand decision and its reason'}),

    'act_heading_cites': ('one row per (grant statute, CFR section) where the part or subpart heading names an Act whose sections the section cites, and the grant is outside that Act and cited only in the part line: regulation_reaches leaves such a route unsettled, "other law named (...)", unless the penalty is in act_penalty_names for the Act or a grant check said yes', 'grant_statute_id, cfr_section_id', 'Statute and regulation text, resolved through the penalty crosswalk', {'grant_statute_id': 'the grant statute cited only in the part line', 'cfr_section_id': 'the CFR section', 'act_names': 'the Act names the heading gives, lower case, as the Act lexicon (U.S. Code short-title sections and notes) spells them', 'named_in': 'part heading or subpart heading'}),
    'act_penalty_names': ('one row per penalty statute exempt from the joint authority line rule for an Act: the penalty is a section of the Act, or its violation words name the Act ("in the same manner as a violation of" does not count)', 'statute_id', 'Statute and regulation text, resolved through the penalty crosswalk', {'statute_id': 'the penalty statute', 'act_names': 'the Acts it belongs to or names'}),
    'target_agency_limits': ('one row per penalty target whose words name the official or agency that issues its rules: regulation_reaches settles its routes only in those CFR chapters ("outside the named agency\'s chapters" otherwise, unsettled) and sets in_agency_chapters from them; a civil target never unsettles a section in the chapters of the agency imposing the penalty', 'target_id', 'Statute and regulation text, resolved through the penalty crosswalk', {'target_id': 'the penalty target', 'agency_ids': 'the agencies named (reference agencies)', 'cfr_node_ids': 'their CFR chapters and subtitles, and those of agencies under them', 'how': 'how the agency was found: a criminal officer rule, the target words, the civil conduct words, a short form resolved by an officer rule, the Act\'s definition or the imposing official', 'imposing_cfr_node_ids': 'civil targets: the chapters of the agency imposing the penalty'}),
    'reach_duty_checks': ('one row per (target, CFR section) a text test decides for a named target: the notify-or-report and monitoring tests of 42 U.S.C. 7413(c)(2)(B) and (C), which replace the heading test; the filing test of 18 U.S.C. 1546, which replaces the document test; records kept or information on request for 26 U.S.C. 7203, which adds to it (rows only where it passes)', 'target_id, cfr_section_id', 'Statute and regulation text, resolved through the penalty crosswalk', {'test_name': 'the test', 'is_duty_shown': 'whether the section text states the duty', 'is_subject_test_replaced': 'the test replaces the subject heading test', 'is_added_to_document_test': 'a pass adds to the document test instead of replacing it'}),
    'reach_decisions': ('one row per decision on the regulation reach and CFR unit it names: corrections based on statutory language and the rules for applying those corrections to CFR sections; regulation_reaches applies them after every engine test, the highest priority first', 'decision_id, statute_id, target_id, grant_statute_id, cfr_node_id', 'Statute and regulation text, resolved through the penalty crosswalk', {'decision_id': 'stable decision identifier within the penalty crosswalk', 'statute_id': 'the penalty statute', 'target_id': 'the target (null: every target of the statute)', 'grant_statute_id': 'the grant (null: any)', 'grant_from': 'only rows reached that way (null: any)', 'penalty_kind': 'criminal or civil (null: both)', 'cfr_node_id': 'the CFR unit (null: every row of the statute)', 'node_level': 'section, part, other (subpart or chapter) or all', 'cfr_part_id': 'ensure rows: the part of the section', 'when_status': 'only rows the engine gave this status (not settled: unsettled or excluded)', 'when_basis': 'only rows whose engine basis is LIKE this', 'action': 'set, drop or ensure (set, or add the row where the target has none)', 'reach_status': 'the status set', 'reach_rank': 'the rank set (null: the engine rank when the status is unchanged, else settled 3, unsettled 5, excluded 9)', 'reach_basis': 'the basis set', 'priority': 'higher wins when two decisions match one row', 'source_file': 'source for the correction'}),
    'regulation_stated_penalties': ('one row per CFR section that states the penalty for violating rules no penalty statute in the database reaches (36 CFR 1001.3, the Presidio Trust). Not routed: regulation_reaches holds statute penalties only', 'cfr_section_id', 'us/build/regulation_penalties.py from inputs not included in this release', {'cfr_section_id': 'the section that states the penalty', 'cfr_node_ids': 'the CFR parts whose rules it covers', 'max_term_days': 'the longest imprisonment, in days', 'fine_printed': 'the fine as the section prints it', 'quote': 'the words that state the penalty', 'law_id': 'the law the section rests on', 'authority_printed': 'that law as the authority line or decision cites it', 'is_authority_text_read': 'whether the law\'s own text was read for this row', 'decision_file': 'the decision that recorded it', 'mental_state': 'the mental state the penalty words state (none stated for 36 CFR 1001.3)', 'mental_state_quote': 'the words it rests on'}),
    'section_reviews': ('one row per check of a section, statute, part or penalty. The view identifies the most detailed check for each subject.', 'review_id', 'us/build/section_reviews.py from inputs not included in this release', {'review_id': 'sequence number', 'subject_id': 'the reviewed id (statute, CFR section or part, penalty part)', 'subject_printed': 'the subject as printed', 'question': 'what was asked', 'method': 'how it was checked: statute read, hand check, registry decision, answer key, other ...', 'finding': 'what was found', 'decision': 'what was decided', 'applied_build_number': 'the rules build that applied it (null: not applied in a build, or before builds were numbered)', 'applied_note': 'where or how it was applied, as recorded', 'gap_id': 'the GAPS item', 'review_date': 'the day of the review', 'is_still_current': 'whether the finding still holds (null: unknown)', 'source_file': 'the record the row was taken from', 'notes': 'notes'}),
    'reach_routes': ('one row per route to CFR sections that a statute text opens apart from the authority line: place_definition (the regulations a target names are defined by their CFR place: the Export Administration Regulations, 15 CFR chapter VII subchapter C, 50 U.S.C. 4801) and general_rulemaking (a Title 26 target whose grant is its own section also reaches the rules issued under 26 U.S.C. 7805 whose 26 CFR section number names that section); also additional routes and limits from the cited law: subsection limits and what shows them, note cites, false-representation targets, orders published in the CFR, statute routes and FDA statements; the two-step chains from the cited provisions and the subsections shown after all based on the subsection text', 'target_id, route', 'us/build/loaders/linking.py from the statutory and regulatory crosswalk (scripts/reach_tightening.py), reach_fix_routes.parquet (scripts/reach_fixes.py), reach_chain_routes.parquet (scripts/chain_routes.py) and reach_subsection_routes.parquet (scripts/subsection_routes.py)', {'target_id': 'the penalty target (a regulation target; for statute_grant and agency_statement the statute target or chained penalty target (or, for a section that names its grant, the regulation target); for order_place the order instrument target)', 'route': 'place_definition, general_rulemaking; subsection_limit (the words name subsections of the grant), subsection_shown, subsection_other, subsection_not_issued (what the authority line or the agency says of them), note_cite (the line cites only "<section> note"), not_violation (the penalty punishes a false representation about the rules), order_place (a 7 CFR unit headed Order Regulating Handling), statute_grant and statute_grant_terms (a statute the penalty reaches makes violating rules under a section the offense; the grant heading words), agency_statement (an FDA text says failing it adulterates or misbrands, or is a prohibited act; also a CFR section whose text says its rules apply pursuant to the grant), document_limit (the penalty reaches the rules only as the source of a document duty or a disclosure ban; settles only where the section text states one); chain_rule (the penalty punishes violating a prohibition whose words forbid failing to comply with rules issued under this grant; the id and words of the hand line in quote) and chain_limit (the CFR unit the words of the chain confine it to; rows outside are excluded)', 'grant_statute_id': 'the defining section, 26 U.S.C. 7805, the grant the limit or route is about, or the Code section an agency statement names', 'cfr_node_id': 'the CFR place (chapter, subchapter, part, subpart or section node), or the CFR title for general_rulemaking; null for subsection_limit, not_violation, statute_grant', 'section_number': 'general_rulemaking: the Code section number the 26 CFR section number must name; subsection_limit: one subsection the words name, as (b) or (b)(3); agency_statement: the paragraph of the Act section named; document_limit: duty or ban', 'quote': 'the statute words the route rests on (checked); document_limit: the duty nouns joined by | and the words, as "record|return :: <words>"', 'provenance_kind': 'script', 'provenance': 'the script and rule'}),
    'grant_unit_checks': ('one row per (regulation target, CFR part) asked: is the part issued under the unit the target reaches? Evidence only, no link removed', 'target_id, cfr_part', 'us/build/loaders/linking.py from the authority records (scripts/compile_unit_checks.py)', {'answer': 'yes, no, unclear', 'sections': 'unit sections the model named for a yes', 'sections_dropped': 'sections it named that are not in the unit', 'basis': "the model's reason", 'quote': 'the words it quoted from the pack', 'model': 'gpt-6-astra', 'effort': 'medium', 'date': 'result file date (UTC)', 'pack': 'the question pack', 'provenance_kind': 'official source + script, script, model read + script, model read', 'provenance': 'where the row came from in plain words: the script and rule, the note or source credit, or the model read (model, date, packs)'}),
}

MEANINGS['reads'] = ('one row per model read recorded in the rules database', 'read_id',
                     'us/build/loaders/read_registry.py from the source and reading register (scripts/build_registry.py)', {
    'read_id': 'plain id with the read date ("excerpt-reread-2026-11-08"); rows of the typed tables join on it', 'what_it_read': 'what the read was given and asked',
    'model': 'the model, as recorded (or inferred, and said so)', 'interface': 'Tool or interface used for the read', 'effort': 'reasoning effort, or not recorded',
    'read_date': 'the date of the read', 'prompt_file': 'the instructions supplied to the model', 'prompt_sha256': 'SHA-256 of that file, or not recorded',
    'pack_builder': 'the script that made the packs', 'pack_builder_sha256': 'SHA-256 of that script as it is in the tree now', 'scope': 'what was read, in counts',
    'items_read': 'sections, tiers, packs or questions answered (computed from the answers file)', 'answers_file': 'the answers the database was loaded from',
    'answers_sha256': 'SHA-256 of the answers file', 'grade_files': 'the grade or review files', 'grade_results': 'the grades in plain words',
    'tokens': 'tokens summed from the usage the answers recorded; null when none was recorded', 'token_basis': 'what the token count is and is not',
    'feeds': 'the tables (or graph links) the read fed', 'status': 'in the database, partly replaced, or not loaded', 'notes': 'anything a rerun should know',
    'provenance_kind': 'hand fix (the registry is entered by hand from the named documents)', 'provenance': 'the documents the row was entered from'})
MEANINGS['column_sources'] = ('one row per column of the typed tables and source of its values; a column whose source differs by row has one row per source',
                              'table_name, column_name, source_class, read_id', 'us/build/loaders/read_registry.py from the source and reading register', {
    'table_name': 'a typed table (penalty, linking or registry)', 'column_name': 'its column',
    'source_class': 'official text, model read, script, hand fix, derived (computed from other columns or rows)',
    'read_id': 'the read, for a model-read column with one read; null with model read means the read named in the own read_id of the row',
    'script': 'the script or file that sets it', 'rule': 'one line: how the value is set'})
for _t, _v in MEANINGS.items():
    if _t.startswith('penalty_') or _t in ('law_units', 'grant_unit_checks'):
        _v[3].setdefault('read_id', 'the read in `reads` the row came from; null for official-text and script-only rows')


from us.build import typed_tables as _tt

for _t in ('facts', 'facts_after_triage', 'facts_history', 'readings', 'events', 'prohibitions', 'artifacts', 'corrections',
           'corrections_archive', 'ai_cache', 'history_nodes', 'column_lists'):
    MEANINGS.pop(_t, None)
for _old, _new in (('paragraph_id_map', 'paragraph_id_changes'),):
    if _old in MEANINGS:
        MEANINGS[_new] = MEANINGS.pop(_old)
for _t, _v in list(MEANINGS.items()):
    _ren = {**_tt.RENAMES['*'], **_tt.RENAMES.get(_t, {})}
    _m = {_ren.get(k, k): v for k, v in _v[3].items() if k not in ('provenance',)}
    for (_st, _c), (_a, _b) in _tt.SPLITS.items():
        if _st == _t and _c in _m:
            _d = _m.pop(_c)
            _m[_a], _m[_b] = _d + ' (when it is a section)', _d + ' (when it is a unit above the section)'
    _m.setdefault('load_id', 'the row of `loads` the row was made by: a loader run or the derivation it went through (the free-text provenance it carried before the move to typed tables)')
    _m.setdefault('provenance_kind', 'official source, script, model read or hand fix, joined with + in the order the row passed through them')
    MEANINGS[_t] = (_v[0], _v[1].replace('statute_node', 'statute_id'), _v[2], _m)

MEANINGS['nodes'] = ('one row per unit of the U.S. Code or the CFR: titles down to sections and paragraphs, the structure every other table hangs from',
                     'id', 'us/build/loaders/cfr_tree.py, usc_tree.py, hierarchy.py; stub and implied-level nodes by us/build/build.py and us/build/tidy.py', {
    'id': 'node id (patterns under Identifiers)',
    'kind': 'CFR levels cfr_title, cfr_subtitle, cfr_chapter, cfr_subchapter, cfr_part, cfr_subpart, cfr_section, paragraph; U.S. Code levels usc_title, usc_subtitle, usc_division, usc_subdivision, usc_part, usc_subpart, usc_chapter, usc_subchapter, statute, usc_paragraph',
    'label': 'short display label (the cite)', 'text': 'the text of the unit where it has its own; NULL otherwise',
    'source_url': 'official URL of the text', 'fingerprint': 'first 16 hex characters of SHA-256 over the text after NFC and whitespace collapse; NULL with no text',
    'parent': 'the containing unit (paragraph -> paragraph or section -> subpart or part -> ... -> title)',
    'address': 'the legal address of a paragraph or section as printed (49 CFR 571.108(a)(1)); was the address fact',
    'address_note': 'for an implied level the build adds (a combined marker), the note saying so',
    'attrs': 'JSON: the per-kind extras the loaders record (heading, chapter, order, depth, status ...); irregular per kind, so JSON',
    'load_id': 'the loads row of the loader that made the node (rules-build for stub nodes and implied levels)'})
MEANINGS['edges'] = ('one row per link between two units of the codes', 'src, dst, kind', 'the loaders of each part (see load_id)', {
    'src': 'node id the link starts from', 'dst': 'node id the link points to',
    'kind': 'authorizes (statute -> CFR section, from the authority lines; precision rank in attrs), refers_to (paragraph -> paragraph of the same section or title), incorporates (CFR section -> CFR section)',
    'route': 'how the link was made', 'evidence': 'the printed words the link was read from, where kept',
    'attrs': 'JSON extras (precision, rank, the pair grant check of a model read ...)',
    'load_id': 'the loads row of the loader', 'read_id': 'the model read whose answer the row carries (attrs.grant_check: grant-pair-checks-2026-11-07; Haiku incorporation reads)'})
MEANINGS['fingerprints'] = ('one row per source unit whose recorded fingerprint is not already the node\'s own (authority lines, units whose text the node does not hold) and per place rule',
                            'unit_kind and its id', 'the change_tracking staging part (make fingerprints)', {
    'unit_kind': 'cfr_section, cfr_authority (the authority line of a section), statute, place_entry', 'cfr_section_id': 'for cfr_section and cfr_authority rows',
    'statute_id': 'for statute rows', 'place_rule_id': 'for place_entry rows (a row of federal_reference.place_rules)',
    'fingerprint': 'first 16 hex characters of SHA-256 of the unit text', 'source_file': 'the file it was read from', 'source_date': 'the date of that file'})
MEANINGS['sources'] = ('one row per source file, page or dataset the loaders read', 'id', 'the loaders', {
    'kind': 'kind of source', 'label': 'title', 'url': 'where it was fetched', 'as_of_date': 'the date the source is as of (the eCFR date, the release date or the fetch date)',
    'sha256': 'SHA-256 of the file', 'attrs': 'JSON extras (file path, page count ...)'})
MEANINGS['build_log'] = ('one row per build of this database: number, date, summary and row counts', 'build_number', 'us/build/build.py', {
    'build_number': 'build number', 'build_label': 'optional snapshot label', 'built_at': 'date and time (TIMESTAMP)', 'what_changed': 'plain words',
    'row_counts': 'JSON {table: rows}', 'job': 'recorded build source', 'seconds': 'build time', 'details': 'JSON: the proofs of the build (typed_tables), dangling ids, stub nodes'})
MEANINGS['build_inputs'] = ('input files and their sizes and checksums', 'build_number, kind, name', 'us/build/build.py', {
    'kind': 'assembled_part, external_file, ledger_file_from_staging', 'name': 'part or key', 'path': 'absolute path; NULL for a ledger file', 'n_bytes': 'size', 'sha256': 'SHA-256'})
MEANINGS['database_notes'] = ('facts about the whole database, one row per key (what a column holding one value on every row would repeat)', 'key', 'us/build/typed_tables.py', {
    'key': 'jurisdiction (us: every row is federal), graph', 'value': 'the value'})
MEANINGS['loads'] = ('one row per load or source derivation, with the script, input checksums and source description',
                     'load_id', 'us/build/typed_tables.py provenance', {
    'load_id': '<what>-<YYYY-MM-DD> for a loader run; derivation-<12 hex> for a derivation; rules-build for rows the build adds',
    'source_texts': 'the source texts the rows carried for this load', 'script': 'the loader, or the tables the derivation fed',
    'inputs': 'JSON list of {file, sha256} of the staging parts this build read for the loader', 'build_number': 'the build that registered it', 'note': 'plain words'})
MEANINGS['table_sources'] = ('one row per table describing its provenance', 'table_name', 'us/build/typed_tables.py provenance', {
    'provenance_kind': 'official source, script, model read, hand fix, joined with + in order', 'load_id': 'the load, when one made every row', 'read_id': 'the read, when one fed every row',
    'is_per_row': 'true when the rows carry provenance_kind, load_id or read_id themselves', 'note': 'plain words, with the script'})
MEANINGS['section_agencies'] = ('issuing agency for each CFR section or separately assigned part',
                                'cfr_node_id', 'us/build/typed_tables.py from the agencies part (us/build/steps/agencies.py)', {
    'cfr_node_id': 'the CFR section (or part) id', 'agency_id': 'federal_reference.agencies', 'basis': 'chapter, subtitle_a, part, hand, shared_first_named, chapter+chapter from part ...',
    'co_issuer_agency_ids': 'the other agencies a shared chapter names (was packed into the basis text)', 'set_date': 'the date the agency map set it', 'load_id': 'loads row'})


_MAP = 'us/build/loaders/code_cfr_map.py from the U.S. Code to CFR crosswalk (scripts/compile_map.py)'
_SHAPES = ('agency rules program, criminal code, tax, benefits, grants or spending, government organization or personnel, federal lands, '
           'waters or places, trade, customs or export control, financial regulation, national security or emergency powers, courts, '
           'procedure or remedies, ceremonial or charters, repealed or empty, or other: <the model\'s words>')
MEANINGS['usc_title_summaries'] = ('one row per U.S. Code title: a plain summary written by a model from the title\'s chapter headings and counts (headings only, never section text)',
                                   'usc_node_id', _MAP, {
    'usc_node_id': 'the title node (us:usc:<title>)', 'summary': 'what the title covers and whom it mainly affects, two or three sentences',
    'organization': 'how its chapters are grouped', 'crime_relevance': 'where crimes or penalties tend to sit in the title, from the counts the model saw'})
MEANINGS['usc_unit_summaries'] = ('one row per U.S. Code chapter: what it does and for whom, the kind of law it is, and who must comply, written by a model from its section headings (headings only)',
                                  'usc_node_id', _MAP, {
    'usc_node_id': 'the chapter node (us:usc:<title>:ch:<chapter>)', 'summary': 'one or two sentences: what the chapter does, for whom',
    'shape': 'the kind of law: ' + _SHAPES, 'also_shapes': 'other shapes it also takes (LIST, same vocabulary)',
    'status_terms': 'defined statuses that make conduct unlawful elsewhere in the chapter (adulterated, misbranded, unregistered); LIST, null when none',
    'place_kind': 'the kind of place it governs when it is place-based (parks, forests, refuges, waters, reservations); null when not',
    'who_must_comply': 'who must comply, in a few words', 'notes': 'the model\'s note, often what the headings leave unclear; null when none'})
MEANINGS['cfr_unit_summaries'] = ('one row per CFR chapter, or per title for the parts under no chapter: what its rules cover and who must follow them, written by a model from its part headings (headings only)',
                                  'cfr_node_id', _MAP, {
    'cfr_node_id': 'the chapter node (us:cfr:<title>:ch:<chapter>), or the title node (us:cfr:<title>) for the parts under no chapter',
    'summary': 'one or two sentences: what the rules cover and who must follow them', 'shape': 'the kind of law: ' + _SHAPES,
    'also_shapes': 'other shapes it also takes (LIST)', 'who_must_comply': 'who must comply, in a few words',
    'notes': 'the model\'s note, often what the headings leave unclear; null when none'})
MEANINGS['cfr_part_duty_labels'] = ('one row per CFR part the map labelled: whom its rules bind and what kind of rule it is, from the part heading. Orders reading; never decides it',
                                    'cfr_part_id', _MAP, {
    'cfr_part_id': 'the part node; the model\'s label resolved to the part of its unit with that number',
    'duties': 'private (binds people or businesses outside the government), internal (organizes the agency, its procedures, or its staff and grantees\' paperwork), mixed (both), unclear',
    'rule_kind': 'safety or technical standard, licensing or approval, reporting or records, conduct on federal property, program or grant rules, procedure or hearings, agency organization or internal, fees, other'})


_CIVIL = 'us/build/loaders/usc_civil_penalties.py from the civil read\'s answers (the civil penalty classification)'
MEANINGS['civil_penalty_sections'] = ('one row per U.S. Code section the civil read read: whether it states a civil money penalty, only points to one stated elsewhere, or states none',
                                      'statute_id', _CIVIL, {
    'statute_id': 'the section', 'kind': 'civil penalty section, points elsewhere, no civil penalty (its penalties and pointers are rows of civil_penalties and civil_penalty_pointers)',
    'reader_notes': 'the read\'s notes; null when none'})
MEANINGS['civil_penalties'] = ('one row per civil penalty a section states: one conduct, one liable class, one way of imposing it; its amounts are rows of civil_penalty_amounts and what it punishes rows of civil_penalty_targets',
                               'civil_penalty_id', _CIVIL, {
    'civil_penalty_id': '<statute id>!civil:<n>, n in reading order, never reused', 'statute_id': 'the section stating it',
    'position': 'n', 'cite': 'the penalty\'s cite as read, with " sentence 2" where a paragraph holds two',
    'paragraph_id': 'the paragraph node the cite names, the finest the tree holds (script); null when the cite names none',
    'conduct_quote': 'the words stating the violation', 'liable': 'who is liable, as read', 'mental_state': 'the mental-state words, or none stated',
    'imposed_by': 'agency assessment, civil action, either; null when the section does not say',
    'imposing_officials': 'the officials or agencies named, as printed (LIST)', 'amount_quote': 'the words stating the amount'})
MEANINGS['civil_penalty_amounts'] = ('one row per amount rung of a civil penalty: rung 0 the base, then the higher or lower amounts for a circumstance in reading order',
                                     'civil_penalty_id, rung', _CIVIL, {
    'civil_penalty_id': 'the civil penalty', 'rung': '0 the base amount; 1, 2 ... the graded rungs', 'condition': 'the circumstance of a graded rung; null for the base',
    'max_amount_printed': 'the maximum as printed, or the formula', 'max_usd': 'the maximum in dollars when the printed form is one dollar figure (script)',
    'min_amount_printed': 'a stated minimum as printed', 'min_usd': 'the minimum in dollars (script)',
    'amount_basis': 'per violation, per day, per violation per day, total, as printed', 'amount_basis_printed': 'the unit words when amount_basis is as printed',
    'quote': 'the words of the rung'})
MEANINGS['civil_penalty_pointers'] = ('one row per sentence that makes conduct liable to a civil penalty stated in another section; its targets are rows of civil_penalty_targets',
                                      'civil_pointer_id', _CIVIL, {
    'civil_pointer_id': '<statute id>!civil_pointer:<n>', 'statute_id': 'the section holding the sentence', 'position': 'n',
    'quote': 'the sentence\'s words', 'penalty_cite_printed': 'the penalty or prohibition it points to, as read',
    'penalty_statute_id': 'that section (script); null when the words name no Code section', 'penalty_subsection': 'the subsection named (script)'})
MEANINGS['civil_penalty_targets'] = ('one row per thing a civil penalty or pointer punishes violating; held here until the routing step folds them into penalty_targets',
                                     'target_id', _CIVIL, {
    'target_id': '<owner id>#<n>', 'owner_id': 'the civil penalty or pointer', 'statute_id': 'the section of the owner', 'position': 'n',
    'target_kind': 'statute, unit, regulation, instrument, other (script, from the read\'s target kind)',
    'instrument_kind': 'order, permit or license, for instrument targets (script)', 'target_statute_id': 'the section the cite names (script)',
    'subsection': 'the designator the cite names on it', 'target_paragraph_id': 'that paragraph\'s node, the finest the tree holds (script)',
    'unit_words': 'the unit as printed (this chapter, this Act) when the target is a unit or issued under one', 'unit_named': 'the unit named, as read',
    'quote': 'the words naming the target'})


_DEF = 'us/build/loaders/usc_definitions.py from the definition-chain read\'s answers and candidates (the statutory definitions classification)'
MEANINGS['statute_definitions'] = ('one row per U.S. Code definition the definition-chain read judged (the primary candidates: a defined term that '
                                   'appears, inside the definition\'s scope, in the conduct a penalty tier punishes; generic terms and broad tiers left out)',
                                   'definition_id', _DEF, {
    'definition_id': '<statute id>!definition:<n>, n in the order the candidates were found, never reused',
    'statute_id': 'the defining section', 'paragraph_id': 'the defining paragraph (the current tree\'s id)', 'term': 'the term defined, as printed',
    'kind': 'means (the term "x" means), deemed (shall be deemed to be adulterated), status (the chapter\'s status words leading a list)',
    'scope_kind': 'how far the definition reaches, from its scope words (section, subsection, chapter, title, sections listed ...; script)',
    'scope_node_ids': 'the unit the scope words name, or the sections a scope lists (script, LIST)', 'scope_quote': 'the scope words as the read quoted them',
    'quote': 'the opening words of the definition (official text)',
    'using_statute_ids': 'sections whose punished conduct uses the term within the scope, broad tiers left out (script, LIST)',
    'tier_ids': 'the penalty tiers punishing that conduct (script, LIST)',
    'is_term_of_punished_conduct': 'the read: the definition gives the punished conduct of the listed tiers its term (false: the term '
                                   'appears there in another sense, outside the scope, or not in the conduct the tier punishes)',
    'why': 'the read\'s reason for the term call',
    'agency_law_conditions': 'the definition\'s conditions that turn on agency law, one struct each: paragraph_id (the condition\'s '
                             'paragraph, resolved by script; null when the label names none), condition_printed (the label as read), '
                             'incorporation_kind (regulation, exemption by regulation, standard, compendium, agency list or designation), '
                             'under_statute_ids (the statutes the rule, standard or list is issued under, resolved by script from '
                             'under_printed; "this section" is the defining section), under_printed (as the read wrote it; null when the '
                             'text names none), quote; null when the definition has none',
    'reader_notes': 'the read\'s notes; null when none'})


MEANINGS['cfr_section_duties'] = ('one row per CFR section of the tree: the kind of rule it is, from its own heading and its subpart and part headings',
                                'cfr_section_id', 'us/build/loaders/cfr_duty_map.py from the duty map read (inputs not included in this release)', {
    'cfr_section_id': 'the CFR section',
    'duty_label': 'duties on the public (the section can tell a regulated party what it must or must not do), procedure or organization '
                  '(how the agency is organized and works, procedure for proceedings before it), grant or program criteria (how the agency '
                  'runs a benefit, grant, loan or payment program), definitions, purpose or scope (no duty of its own), empty ("[Reserved]", '
                  'or no text)',
    'provenance_kind': 'model read (the duty map read labelled it) or script (the section prints no text: empty without a read)',
    'read_id': 'the duty map read, on a model read row', 'load_id': 'the script run, on a script row'})


MEANINGS['cfr_section_successors'] = ('one row per (old CFR section, change, new section or none): what the List of CFR Sections Affected, '
                                      'the Federal Register document that made the change (its amendatory text, distribution and derivation '
                                      'tables, preamble) or the eCFR versioner says the section became',
                                      'cfr_successor_id', 'us/build/loaders/cfr_successors.py from the published amendment sources', {
    'cfr_successor_id': 'row number (stable only within a build)',
    'old_cfr_section_id': 'the section as it was numbered before the change (most are no node of the current tree)',
    'old_paragraph': 'the paragraph of the old section the source maps, when it maps paragraphs ("75.383(a) ... 75.1505"); null for the whole section',
    'change_kind': 'redesignated, transferred, moved (a table or sentence moves its requirements), removed, removed_and_reserved; null when no record of a change was found',
    'successor_status': 'named (a source names what it became), no successor found (removed, and the script found no destination in the official text: no source of the same change names a successor, nor does any sentence of the document pair the section with words that move its content; it does not mean none exists), successor described, not mapped (the document says in words where the content went, quoted, but names no section the script can map), not stated (the sources do not say)',
    'new_cfr_section_id': 'the section (or part) the source names as its successor, as numbered right after the change; null when none is named',
    'new_paragraph': 'the paragraph of the new section the source names, if any',
    'change_date': 'when the change took effect: the Federal Register document\'s effective date, else its publication date, else the LSA issue month or compilation year, else the eCFR versioner\'s removal date',
    'change_date_precision': 'day, month or year', 'change_date_basis': 'which of the dates change_date is',
    'change_document_number': 'the Federal Register document number of the document that made the change (null when no document is known)',
    'change_fr_document_id': 'that document in fr_documents (us:fr:<volume>:<page>)', 'change_fr_citation': 'its citation (71 FR 71430)',
    'quote': 'the words the row rests on, as printed: the amendatory instruction, the table row (with its caption and column heads), the preamble sentence, the LSA line or the versioner record',
    'quote_kind': 'amendatory text, distribution table, derivation table, distribution table (other document), preamble, document sentence (the sentence that describes where the content went), model read (the words a model read of the notice quoted, checked by script to be in the notice), LSA entry, eCFR versioner',
    'quote_document_number': 'the Federal Register document the quote is from (differs from change_document_number only for a table printed in another document)',
    'source_url': 'where the quote can be read: the document\'s text at federalregister.gov, the LSA granule at GovInfo, or the eCFR versioner listing',
    'source_sha256': 'SHA-256 of the Federal Register text as fetched (null for LSA and versioner quotes: their files are hashed in the amendments part)',
    'lsa_line': 'the LSA entry for the change, as printed, when there is one',
    'evidence_kinds': 'every kind of source that agrees with the row (LIST)',
    'is_document_text_checked': 'true when the Federal Register document\'s text was read for the change and any successor',
    'mapping_note': 'how a range, part or table was read onto this section (range offset, section of the part ...), or why no record exists',
    'conflict_note': 'where two sources disagree, what the other says; null when none',
    'provenance_kind': 'official source + script, or model read (a read of the removal notice changed the row: its successor, or the quote that confirms no destination)',
    'read_id': 'the read in reads that changed the row (cited-removals-read-2026-11-20); null for official source + script rows'})


_PR = 'us/build/loaders/prohibition_read.py from the saved CFR reading inputs (in the order of the saved readings)'
MEANINGS['prohibition_sections'] = ('one row per CFR section the prohibition read answered: whether it states a duty or ban binding a person '
                                    'outside government, who it binds, and its counted items and acts', 'cfr_section_id', _PR, {
    'has_conduct': 'the read says the section states at least one duty or ban binding a person outside government (public duty, regulated duty, or a pointer that makes one comply); null where the read could not tell (no recoverable text)',
    'has_government_conduct': 'the read says the section states a duty binding only government', 'binds': 'who the duties bind, as the read wrote it',
    'reader_notes': 'the read\'s notes, as written', 'n_counted_items': 'paragraph-level count: the public duty and regulated duty items the read named (0 where the section states no duty)',
    'n_acts': 'act-level count: the act counter\'s acts for those items (the saved CFR reading inputs; 0 where no duty)',
    'read_id': 'the read whose answer the section carries', 'provenance_kind': 'model read, or model read + script (three sections read in parts and merged by script)'})
MEANINGS['prohibition_items'] = ('one row per item the prohibition read named in a section: a duty, pointer, condition or government duty and its paragraph',
                                 'cfr_section_id, paragraph_printed, item_kind, subject', _PR, {
    'paragraph_printed': 'the paragraph reference as the read wrote it', 'paragraph_id': 'that paragraph as its node id; null where no paragraph node holds it',
    'item_kind': 'public duty, regulated duty (both counted), pointer, condition, government duty (not counted)', 'subject': 'what the item requires or bans, as the read wrote it',
    'quote': 'the words the item rests on, as the read quoted them', 'is_counted': 'a public duty or regulated duty item on a section the read says states a duty',
    'n_acts': 'the item\'s share of its paragraph\'s acts (the counter counts acts per paragraph; a paragraph\'s acts are split over its counted items so the section total holds); null for items not counted',
    'read_id': 'the read that named the item', 'provenance_kind': 'as on prohibition_sections'})
MEANINGS['prohibition_route_answers'] = ('one row per route question the prohibition read answered: does this penalty (criminal or civil) reach at least one duty of the section',
                                         'cfr_section_id, statute_id, penalty_kind, asked_as', _PR, {
    'penalty_kind': 'criminal or civil',
    'asked_as': 'open (an unsettled route question) or script-made link (a settled link the read was asked blind)', 'is_reached': 'the read\'s answer: true (yes), false (no), null (unclear); one answer per (section, statute, kind, asked as), a later answer set replacing an earlier one',
    'reason': 'the read\'s reason, as written', 'has_conduct_in_pack': 'for a link asked in a settled-only pack (sections charged 1 to 49 times), that pack\'s conduct call',
    'link_check': 'on a script-made link, what the build does with it (us/build/views.py): kept (stays settled), no duty (excluded: the section imposes no duty), disputed (reach_status disputed)',
    'read_id': 'the model reading that supplied the answer', 'provenance_kind': 'as on prohibition_sections'})
MEANINGS['prohibition_link_sample_checks'] = ('one row per disputed link in the seeded random sample of 400 that two ChatGPT checkers read alone, blind to the reader and each other',
                                              'cfr_section_id, statute_id, penalty_kind', 'us/build/loaders/prohibition_read.py from the saved CFR reading inputs', {
    'sample_result': 'both say no (the read\'s no upheld), both say yes, or split or unclear', 'is_reached_astra': 'GPT-6-Astra (high effort): true (yes), false (no), null (unclear)',
    'is_reached_sol': 'GPT-6.1-Sol (low effort): true (yes), false (no), null (unclear)', 'astra_reason': 'its reason as written', 'sol_reason': 'its reason as written'})
MEANINGS['cfr_section_current_successors'] = ('one row per (row of cfr_section_successors, end of chain): the row\'s successor followed through '
                                              'every later redesignation or removal to a section in force today; a removal or a "not stated" row is its own end',
                                              'cfr_successor_id, current_cfr_section_id', 'us/build/loaders/cfr_successors.py from the published amendment sources', {
    'cfr_successor_id': 'the row of cfr_section_successors the chain starts from (its old section, paragraph and change)',
    'current_cfr_section_id': 'the section in force today the chain ends at; null when it ends in a removal or the sources stop',
    'chain_outcome': 'current successor, no successor found (the chain ends at a removal where the script found no destination), not stated',
    'chain_cfr_section_ids': 'the old section and every successor on the way (LIST)', 'n_changes': 'changes followed',
    'last_change_date': 'date of the last change followed'})
MEANINGS['fr_documents'] = ('one row per Federal Register document cited in a CFR source note or in the List of CFR Sections Affected, with its lookup: the Federal Register API for 1994 on, the index of GovInfo\'s scanned issues for 1936-1993 (every issue)', 'fr_document_id',
                            'us/build/typed_tables.py from parts cfr_history, fr_lookup, cfr_amendments', {
    'fr_document_id': 'us:fr:<volume>:<page>', 'volume': 'Federal Register volume', 'page': 'page as printed', 'cite_date': 'the date printed with the cite',
    'cites_printed': 'every printing of the cite', 'n_notes': 'source notes printing it', 'n_sections_linked': 'CFR units linked to it',
    'cfr_history_lookup_note': 'what the cfr_history part said of the lookup when it ran', 'lookup_status': 'found, not_found, ambiguous, not_done ...',
    'agency_ids': 'agencies the API lists (federal_reference slugs)', 'rins': 'Regulation Identifier Numbers', 'proposed_rule_document_numbers': 'document numbers of the proposed rules',
    'cfr_references': 'JSON as the API gives it', 'split_documents': 'JSON: the documents a page held, by section', 'details': 'JSON: the rare extras (corrections of a misprinted cite, dates printed)',
    'lookup_load_id': 'loads row of the lookup (fr-lookup-<date>: the API; fr-index-1936-1993-full-<date>: the scan index; cfr-amendments-<date> or govinfo-lsa-compilation-1986-2000-<date>: the LSA page index for pages only the LSA cites)', 'lookup_fetched_date': 'when the lookup ran', 'lookup_evidence': 'the API address the values were read from, or for 1936-1993 the citation and the scanned issue PDF with its PDF pages',
    'lookup_reason_evidence': 'the candidates behind lookup_reason', 'split_documents_evidence': 'the candidates behind split_documents', 'load_id': 'loads row of the part that made the row (cfr_history for source-note pages; cfr-amendments-<date> for pages only the annual LSA cites, govinfo-lsa-compilation-1986-2000-<date> for pages only the 1986-1996 compilation cites)'})
MEANINGS['cfr_section_changes'] = ('one row per link from a CFR unit to a Federal Register document that enacted or amended it (the eCFR source notes and the List of CFR Sections Affected); was the enacted_by and amended_by edges to us:fr ids',
                                   'cfr_node_id, fr_document_id, change_role', 'us/build/typed_tables.py from parts cfr_history and cfr_amendments', {
    'cfr_node_id': 'the section, or the part, subpart or subchapter that prints its own note', 'change_role': 'enacted_by or amended_by', 'link_route': 'how the link was made',
    'record': 'lsa (List of CFR Sections Affected: the annual issues 1997-2026, and the 1986-2000 compilation for 1986-1996, load_id govinfo-lsa-compilation-1986-2000-<date>) or the source note', 'lsa_entries': 'JSON: the LSA entries behind the link (issue, granule, line_no, action, cite, raw_line; a compilation entry has the volume package LSA-COMP-1986-2000-vol<n> as issue and the calendar year as year)', 'corrected': 'JSON: the corrected cite where the printed one was wrong',
    'details': 'JSON: rare extras', 'load_id': 'loads row'})
MEANINGS['cfr_amendment_dates'] = ('one row per CFR unit and date the eCFR versioner says it changed (since its record began), the last change before the record, and removals',
                                   'cfr_node_id, date_kind, change_date, seq', 'us/build/typed_tables.py from part cfr_amendments', {
    'date_kind': 'amended, last change before the record, removed', 'seq': 'order of the change among the unit\'s amendments', 'issue_dates': 'the eCFR issue dates of the change',
    'fr_match': 'whether the Federal Register record matches (lsa only, both, neither ...)', 'ecfr_identifier': 'the versioner\'s identifier for the unit at that date',
    'ecfr_name': 'the versioner\'s printed name at that date', 'details': 'JSON: rare extras', 'fetched_date': 'when the versioner was read', 'load_id': 'loads row'})
MEANINGS['acts'] = ('one row per Public Law or older session law the U.S. Code credits or amendment notes name', 'law_id', 'us/build/typed_tables.py from part usc_tree (public_law nodes in the older graph format)', {
    'law_kind': 'public law or session law', 'enacted_date': 'date of the law', 'n_sections_enacted': 'Code sections whose source credit names it first',
    'n_sections_amended': 'Code sections it amended', 'n_amendment_links': 'amendment notes naming it', 'load_id': 'loads row'})
MEANINGS['usc_amendments'] = ('one row per amendment note of a U.S. Code section naming a law that changed it', 'statute_id, paragraph_id, law_id', 'us/build/typed_tables.py from part usc_tree (amended_by edges with route amendment_note in the older graph format)', {
    'paragraph_id': 'the unit of the section the note names, when it names one', 'change': 'substituted, inserted, struck out ...', 'designation': 'the unit as printed',
    'substituted': 'JSON [{old, new}]', 'details': 'JSON: rare extras', 'load_id': 'loads row'})
MEANINGS['rule_versions'] = ('one row per earlier text of a CFR section (an annual edition or an eCFR version in force between two dates)', 'rule_version_id', 'us/build/typed_tables.py from part rule_versions_and_coverage', {
    'rule_version_id': '<section id>@<valid_from>', 'cfr_section_id': 'the section', 'valid_from_date': 'first day in force', 'valid_to_date': 'last day in force',
    'is_valid_from_lower_bound': 'true when the version may have started earlier', 'text_source': 'govinfo_cfr_annual_edition or ecfr_versioner', 'version_text': 'the text',
    'text_fingerprint': 'the fingerprint of version_text', 'load_id': 'loads row'})
MEANINGS['incorporated_standards'] = ('one row per standard the CFR incorporates by reference', 'standard_id', 'us/build/typed_tables.py from part incorporated_standards', {
    'standard_id': 'us:ibr:<12 hex>', 'title': 'the standard\'s title', 'designation_printed': 'how the CFR prints it', 'designation_evidence': 'where publisher, year and edition were read',
    'free_copy': 'whether a free copy exists (free, free_read_only_registration, unknown ...)', 'free_copy_evidence': 'where that was found', 'ibr_load_id': 'loads row of the index facts', 'load_id': 'loads row'})
MEANINGS['cfr_incorporations'] = ('one row per CFR section and standard it incorporates by reference', 'cfr_section_id, standard_id', 'us/build/typed_tables.py from part incorporated_standards', {
    'link_route': 'ibr_list, ibr_list_entry, inline_parser, inline_read (a model read: read_id)', 'read_id': 'the read, for rows a model resolved'})
MEANINGS['place_rule_sections'] = ('one row per place rule and the CFR section it rests on (was an implements edge)', 'place_rule_id, cfr_section_id', 'us/build/typed_tables.py from part places', {
    'place_rule_id': 'federal_reference.place_rules', 'link_route': 'cfr_cite, type_section', 'cite_printed': 'the cite as the rule prints it', 'source_column': 'the column of the source list it came from'})
MEANINGS['restriction_type_sections'] = ('one row per restriction type and the CFR section it is defined under (was an implements edge)', 'restriction_type_id, cfr_section_id', 'us/build/typed_tables.py from part places', {
    'restriction_type_id': 'federal_reference.restriction_types'})
MEANINGS['statute_notes'] = ('one row per effective-date or short-title note of a U.S. Code section', 'statute_id, note_kind', 'us/build/typed_tables.py from part usc_tree', {
    'note_kind': 'effective_date or short_title', 'note_text': 'the note', 'note_source': 'the USLM note element it came from'})
MEANINGS['stale_authority_cites'] = ('one row per cite in a CFR section\'s authority line that the Code no longer holds at that number', 'cfr_section_id, cite_printed', 'us/build/typed_tables.py from part cfr_authority', {
    'cite_status': 'transferred, repealed, omitted ...', 'now_statute_ids': 'the sections the cite now is'})
MEANINGS['regulation_reaches'] = ('one row per (CFR section, regulation target, grant statute) reached through an authorizes link; stored and sorted by cfr_section_id (was the regulation_reach view)',
                                  'cfr_section_id, target_id, grant_statute_id', 'us/build/views.py create_linking_views', {
    'grant_from': 'scope, named apart from the scope, issued_under, place_definition, general_rulemaking, statute_grant, chain_rule (a two-step chain), decision', 'reach_status': 'settled, unsettled, disputed (the prohibition read answered no or unclear on a script-made link on a section with a duty; neither settled nor excluded), excluded', 'is_cite_within_grants': 'see us/build/views.py', 'is_pair_check_yes': 'the grant check on this (target, grant) pair: true yes, false no, NULL unclear or not checked'})


REFERENCE_MEANINGS = {
    'agencies': ('one row per federal agency: the 298 of the agency table build of 10/27/26 (the CFR issuers and the enforcers; in_agency_table_build) and the agencies '
                 'the Federal Register agency list and the USA.gov A to Z index add', 'agency_id', 'us/build/reference.py from the federal agency sources, agency_additions.csv and agency_heads.csv (head and deputy columns), agency_successors.csv (successor columns) agency_corrections.csv, agency_parents.csv (parent changes) and agency_structure.csv (branch and oversight)', {
        'agency_id': 'agency id (the Federal Register slug where the agency has one); the key every database joins on', 'node_id': 'the id rules-database edges and facts use (us:agency:<agency_id>)',
        'name': 'the agency name', 'short_name': 'abbreviation', 'parent_agency_id': 'the agency it reports to (agency_hierarchy says which list gave it)',
        'kind': 'what the agency does (regulator, enforcement, benefits or grant program ...), for the 298', 'org_type': 'department, component, independent agency, executive office, president ...',
        'level': 'depth in the reporting chain (1 = the President or an agency with no parent; a department and the Executive Office of the President are 2)', 'department_id': 'the department or the Executive Office of the President at the top of the chain below the President (empty for independent agencies)',
        'independent': 'true when no department or Executive Office of the President is above it (false for the President)', 'rollup_group': 'the group the site rolls the agency into', 'description': 'the description the source list gives',
        'description_source': 'where the description comes from', 'federal_register_slug': 'slug in the Federal Register agency list', 'ecfr_slug': 'slug in the eCFR agency list',
        'valid_from': 'date the agency started, where a list gives it', 'valid_to': 'date it ended', 'valid_source': 'source of the dates',
        'identity_source': 'which list fixed the identity (ecfr, fr, minted from CFR headings, or the list an added agency came from)',
        'parent_source': 'which list gave the parent (FR, eCFR, both, a CFR heading)', 'chain': 'the reporting chain, the agency first; for the departments, the Executive Office of the President and everything under them it ends at the President',
        'sources': 'the public lists that name the agency', 'in_agency_table_build': 'true for the 298 agencies of the 10/27/26 agency table',
        'cfr_issuer': 'true when the agency issues a CFR chapter or part',
        'statutory_head_office': 'the office the U.S. Code names as the head, as the Code writes it ("Administrator of the Environmental Protection Agency"); the Chair for a multi-member body; empty when the Code text gave none (agency_heads.csv, 11/7/26)',
        'statutory_head_short': 'the word a statute uses alone for that office ("Secretary", "Administrator", "Chairman")',
        'statutory_head_basis': 'Executive Schedule (5 U.S.C. 5312 to 5316); organic statute (a head clause, or the Chair named where the body is established); statute usage (the Code writes the office with the agency name in two or more sections, no head clause found; weaker); agency name (named for its head, when the Code writes that office); not found',
        'statutory_head_source': 'the U.S. Code section or sections (release 119-136), "agency name", or "not found"',
        'statutory_head_cite_text': 'the schedule line or Code text that names the office',
        'executive_schedule_level': 'Level I to V of the Executive Schedule when the statutory head comes from it',
        'administrative_head_office': 'the leadership the agency lists: the first head title in its Government Manual 2025 leadership table (the board Chair where it lists its board first), else an official .gov page, else its own name',
        'administrative_head_short': 'the head word of administrative_head_office ("Chair", "Director")',
        'administrative_head_basis': 'Government Manual 2025 (GovInfo bulk data, positions only); agency page (an official page; head_note says when the model, not the script, read it); agency name; not found',
        'administrative_head_source': 'the Manual bulk file and entity, or the page URL',
        'administrative_head_cite_text': 'the Manual organization and titles, or the phrase on the page',
        'head_relation': 'how the two offices relate where both are known: same office; renamed office; board chair over chief executive; chief executive under the chair; different office title; or statutory only / administrative only',
        'head_kind': 'department head, single head, or multi-member body',
        'head_note': 'how each answer was matched and why one is missing',
        'deputy_office': 'the deputy position the Government Manual lists after the head (Deputy Administrator, Vice Chair); empty when it lists none',
        'deputy_source': 'where deputy_office comes from (the Government Manual 2025 leadership table)',
        'successor_agency_id': 'for an ended agency (valid_to): the agency or agencies (separated by ";") that hold its functions now, or "none" where they ended (agency_successors.csv, 11/7/26)',
        'successor_basis': 'Government Manual 2025 (its list of terminated and transferred agencies) or Federal Register agency directory',
        'successor_source': 'the Manual line or directory page',
        'successor_note': 'the act or order and what moved',
        'branch': 'executive, legislative, judicial, or other (quasi-official bodies), from the Government Manual 2025 grouping; inherited from the parent; set by the branch rule where the statute names no branch (branch_rule); mixed where no test of that rule settles it (agency_structure.csv, 11/7/26; branch rule 11/8/26)',
        'branch_basis': 'Government Manual 2025, parent, U.S. Constitution (the President), U.S. Code, CFR, checked source, branch rule, or judgment',
        'branch_source': 'the Manual grouping and its text line, the ancestor it is inherited from, or the reason for the judgment',
        'oversight_relation': 'for executive agencies outside the departments and the Executive Office: independent regulatory commission (44 U.S.C. 3502(5) list), government corporation (31 U.S.C. 9101 list), independent establishment (5 U.S.C. 104: an establishment in the executive branch outside the departments and Government corporations; the Manual grouping, the establishing statute, or a judgment), interagency council (a council or board made up of officials of several agencies, e.g. 31 U.S.C. 901 note, 41 U.S.C. 1311, 44 U.S.C. 3603; also the interagency boards and commissions, such as the Air Transportation Stabilization Board), interagency committee (the same for a body the establishing text calls a committee, e.g. 43 U.S.C. 2802), advisory committee (a committee under chapter 10 of title 5, the Federal Advisory Committee Act); also executive department, executive office of the president, constitutional office (the Vice President), head of the executive branch (the President); empty where none applies (a component under a parent, a body outside the executive branch, or the Federal Acquisition Regulation System, an issuer label for 48 CFR, not an agency). Not a ruling on removal power',
        'oversight_by': 'president-of-the-united-states where a source places the agency under the President or its establishing words put it in the executive branch; else empty',
        'oversight_source': 'the statute or Manual line behind oversight_relation and oversight_by',
        'check_status': 'for the 192 rows of agency_structure.csv that were judgment calls: corrected (a field changed), confirmed (the governing text bears out every field) or unsettled (the text found does not settle at least one field; the old values stay); empty for the other rows',
        'check_note': 'each field and its verdict, with old and new values where corrected (detail in agency_structure_checks)',
        'branch_rule': 'for agencies whose statute names no branch, the test of the branch rule that set it, applied in order: appointing authority (who appoints a majority of the voting members), appropriations placement (the latest appropriations act that names the body), Government Manual grouping, or mixed (no test settles); empty where the branch rests on a named source (agencies/README.md, 11/8/26)'}),
    'agency_structure_checks': ('one row per agency and field checked against the establishing statute, Government Manual, CFR or executive order', 'agency_id, field', 'us/build/reference.py from federal agency sources', {
        'field': 'branch, oversight_relation, oversight_by or parent_agency_id', 'old_value': 'the value before the check', 'new_value': 'the value after it (the old value unless corrected)',
        'verdict': 'confirmed, corrected or unsettled', 'basis_cite': 'the governing text (e.g. 22 U.S.C. 4106(a), 16 U.S.C. 460bb note, Government Manual 2025 text line)', 'basis_quote': 'a short quote from it; for unsettled rows, what was searched',
        'url': 'official source page', 'lane': 'recorded type of source check',
        'rule_test': 'appointing authority, appropriations, Government Manual grouping, or the statutory test used to classify the body'}),
    'agency_aliases': ('one row per (agency, alias): every name a list or a CFR heading uses for the agency', 'agency_id, alias', 'us/build/reference.py', {'alias': 'the other name', 'source': 'the list or heading it comes from'}),
    'agency_hierarchy': ('one row per agency: the parent each public list gives and the one chosen', 'agency_id', 'us/build/reference.py', {
        'parent_agency_id': 'the parent chosen', 'federal_register_parent': 'parent in the Federal Register list', 'ecfr_parent': 'parent in the eCFR list',
        'cfr_heading_parent': 'parent named by the CFR chapter heading', 'source': 'which of them the choice follows', 'link_kind': 'how the link was made (added_from_public_list for the agencies added on 10/27/26)', 'note': 'why'}),
    'cfr_chapter_agencies': ('one row per (CFR chapter or part, issuing agency): 487 rows for chapters the rules database holds (in_rules_database) and 12 the eCFR lists that it does not', 'title, chapter, part, agency_id, role', 'us/build/reference.py', {
        'chapter_node_id': 'the chapter (or subtitle) node of the rules database', 'role': 'primary or co_issuer', 'basis': 'chapter, part (a chapter split by part), subtitle_a, ecfr_reference_not_in_store',
        'chapter_heading': 'the chapter heading as the rules database prints it', 'agency_heading': 'the agency part of the eCFR heading, as the agency table build recorded it',
        'sections': 'sections of the chapter in the rules database now', 'nonreserved_sections_at_agency_build': 'non-reserved sections the agency table build counted (10/27/26; what the enforcement view shows)'}),
    'agency_merges': ('one row per agency id merged into another id that names the same body (the USA.gov A to Z index ids of four bodies the eCFR and Federal Register lists already held). The id kept is the eCFR id; the merged id\'s names are aliases of it. A table that still holds a merged id (the enforcement database\'s agency_coverage) reads it through this table', 'agency_id', 'us/build/reference.py from the federal agency sources (the second agency structure check, 11/8/26)', {
        'agency_id': 'the merged id (no longer in agencies)', 'merged_into': 'the id kept (agencies)', 'merged_name': 'the name the merged id had', 'source': 'the text that shows both ids name one body', 'note': 'what moved with the merge'}),
    'places': ('one row per place: National Park Service unit, unit of the National Wildlife Refuge System, national forest, Forest Service region, state; also Coast Guard districts and captain-of-the-port zones, Outer Continental Shelf facilities, Corps of Engineers waterways and locks, BLM offices and conservation and recreation units, national marine sanctuaries, Wake Island, Kwajalein Atoll and the United States as a whole', 'place_id', 'us/build/reference.py from the places part (us/build/loaders/places.py), with the corrections of the official place lists and aliases and the units of place_units.csv (us/build/place_matching.py; scripts/build_place_units.py)', {
        'name': 'the official name: nps.gov for park units, the unit home page title for Forest Service units; other names are in place_aliases',
        'kind': 'park, refuge (a unit of the National Wildlife Refuge System), forest, forest service region, state, hatchery or fish technology center; '
                'nation, coast guard district, coast guard sector (a sector or marine safety unit and its captain-of-the-port zone), '
                'offshore facility, waterway (a Corps of Engineers regulated waterway, one per 33 CFR part 207 section), lock, blm office, recreation area, '
                'conservation area, marine sanctuary, island area, foreign site', 'place_type': 'the type: the NPS designation, the refuge system designation in the name (National Wildlife Refuge, Wetland Management District, Wildlife Management Area ...), National Forest, Forest Service region, State', 'state': 'two-letter state; several, separated by semicolons (a comma in some park rows), for a place in more than one; empty for an offshore facility, the nation and places outside the states', 'managing_agency_id': 'the agency that manages the place (agencies)',
        'source': 'the list the place comes from', 'member_places': 'for a state, the places it contains',
        'nps_unit': 'for a park, the compendium date, address and counts', 'stub': 'true for a place recorded by reference alone', 'details': 'additional recorded details'}),
    'place_rules': ('one row per place entry: a rule a place sets (a park compendium provision, a forest closure order, a refuge or local rule)', 'entry_id', 'us/build/reference.py', {
        'place_id': 'the place (places); empty for local rules not tied to one place', 'title': 'the entry\'s heading', 'text': 'the rule text', 'source': 'the part that loaded it (compendium, local_rules ...)',
        'source_lane': 'the sub-source of a local rule (fs_orders, feeds, fedreg, cfr_place, nps_compendia)', 'place_name': 'the place as the source names it', 'issuing_agency': 'the agency as the source names it',
        'cfr_anchor': 'the CFR section the rule rests on', 'restriction_type': 'the restriction type assigned (facts)', 'effective_start': 'first day in force (facts)', 'effective_end': 'last day in force (facts)',
        'stub': 'true for an entry only referenced (history), not loaded', 'details': 'the JSON the loader wrote',
        'place_basis': 'how the place or places were set (us/build/place_matching.py): places loader (the places part); NPS unit code (the unit code the compendium row carries, through place_aliases); parent entry (the entry a sub-entry was split from); listed place named (the name or title names exactly one listed place, through place_aliases); one state named (the name or title names exactly one state); one state named (the feed\'s state field); park named in the entry id (stubs); nationwide (a flight restriction over the whole country: the United States place); read from the source document (place_rule_links.csv: the Federal Register notice or CFR section was read by hand). place_id empty, all the places in place_rule_places: several listed places named, several states named, several states named (the feed\'s state field), several places read from the source document, parent entry (several places), place and Corps office named, state and listed place named (a rule the places loader or a named state tied to one state, whose name or title names a listed place in that state: both are kept, 11/10/26). No place at all: no listed place named',
        'pulls': 'the source records that include this rule',
        'merged_entry_ids': 'entry ids of the newer NPS pull folded into this row (same park, same text); their rows, facts and edges are archived',
        'current_entry_id': 'for a stub: the current compendium entry holding the same rule (same park and text, or same section and wording key)'}),
    'place_rule_places': ('one row per (place rule, place): every place a place rule is tied to, with how the link was made. A rule with one place has one row, the same place as place_rules.place_id; a rule with several has one row each and place_id empty. So "which rules apply at X" is one query on this table', 'entry_id, place_id', 'us/build/place_matching.py (write_place_rule_places)', {
        'link_basis': 'how this link was made: places loader, NPS unit code, park named in the entry id (one row for each rule the loader or its own record placed); listed place named, state named, nationwide, parent entry (us/build/place_matching.py); or, for the reviewed links, the basis place_rule_links.csv gives (BLM office the Federal Register notice names, state the CFR section names ...)',
        'matched_text': 'the words that tied the rule to the place: the alias found in the rule name or title, or for a reviewed link the evidence in the source document; empty for loader links',
        'link_source': 'where the link comes from: the places part, the place_aliases crosswalk, the flight restriction field, the entry the rule was split from, or "reviewed links (place_rule_links.csv)" with the document read'}),
    'place_aliases': ('one row per (place, alias, kind): every name, code and abbreviation a place goes by. Place rules are matched to places through it', 'place_id, alias, alias_kind', 'us/build/place_matching.py from the official place lists and aliases (scripts/build_place_aliases.py: nps.gov state pages of 10/27/26, Forest Service unit pages and 36 CFR 200.2 of 11/8/26, the GPO Style Manual 2016, CFR section headings)', {
        'alias': 'the name, code or abbreviation', 'alias_kind': 'unit name (searched for as written in rule names and titles), lock name (not searched: a lock usually starts a longer regulated reach), CFR lock name (a lock\'s whole name as 33 CFR part 207 prints it: searched, except where it starts or ends a reach), name (the table name), official name, short name, NPS unit code, designation-stripped, abbreviated name (NWR), unit within (a grassland or monument an administrative unit holds), former table name, other spelling, region number, state name, postal abbreviation, older abbreviation (Mass., Oreg., as CFR headings print them), other name, other abbreviation',
        'source': 'where the alias comes from, with the date it was read'}),
    'standard_access_checks': ('one row per standard incorporated by reference in the CFR (the rules database\'s incorporated_standards): can the public get it free, must it be bought, or is that unknown', 'standard_id', 'us/build/reference_standards.py from the incorporated standards sources', {
        'standard_id': 'the standard (rules incorporated_standards.standard_id, us:ibr:<12 hex>)', 'access_status': 'confirmed_paid (its price was read on the publisher\'s page), confirmed_free (the publisher\'s own page offers it free) or not_confirmed (unknown: not checked, or no call could be made)',
        'status_basis': 'why: the page read, or why no call was made (not checked, a shop behind a login, no price shown, the site refused automated reads, the edition not sold)',
        'source_url': 'the publisher page read', 'checked_date': 'the day it was read', 'provenance_kind': 'model read (a page read) or script (not checked)', 'read_id': 'standard-prices-2026-11-25 where a page was read', 'load_id': 'the load of the rows not checked (null on rows a page read made)'}),
    'standard_prices': ('one row per standard whose publisher page was read for its price: the 50 standards incorporated by the most crime rules', 'standard_id', 'us/build/reference_standards.py from the incorporated standards sources', {
        'read_status': 'price_read, free_from_publisher, no_price_shown, login_required, not_sold, site_refused, page_not_found', 'price_usd': 'the list (non-member) price in U.S. dollars as read; null where none was read',
        'price_kind': 'list, non_member or member_only_shown', 'edition_priced': 'the edition the price is for', 'is_incorporated_edition': 'the edition priced is the one the CFR incorporates',
        'format': 'PDF, print or as the page says', 'source_url': 'the publisher page read', 'read_date': 'the day it was read', 'price_quote': 'the price words as printed (under 15 words)', 'note': 'the reader\'s note'}),
    'standard_incorporation_checks': ('one row per incorporation link of the blind check of 30 links on crime rules drawn at random (seed 20261125)', 'cfr_section_id, standard_id', 'us/build/reference_standards.py from the incorporated standards sources', {
        'link_routes': 'how the rules database made the link (cfr_incorporations.link_route values, LIST)', 'is_incorporated': 'the regulation requires, adopts or applies the standard (true, false, or null where the text could not settle it)',
        'binding': 'mandatory, optional (one permitted method among others) or informational', 'quote': 'the regulation\'s words', 'key_basis': 'keys agree, or settled by Opus'}),
    'designations': ('one row per entry of a sanctions or export list: the Treasury Specially Designated Nationals and Blocked Persons List and five export lists (Entity List, Denied Persons List, Unverified List, Military End User List, ITAR debarred parties). Moved out of place_rules they name a party, not a place', 'designation_id', 'us/build/place_matching.py from inputs not included in this release (the list files of 10/13 and 10/14/26; inputs not included in this release)', {}),
    'designation_entity': ('one row per (designation, enforcement entity) match of high or medium confidence to federal_enforcement.duckdb entity; the low name-only matches with no country are not loaded (about one in four looked wrong in a sample)', 'designation_id, entity_id', 'us/build/place_matching.py from inputs not included in this release', {
        'entity_id': 'federal_enforcement.duckdb entity.entity_id', 'match_basis': 'how the pair was found (identifier, name with country and type ...)', 'confidence': 'high or medium', 'matched_on': 'the value both sides share', 'n_candidates': 'entities the rule found for the designation'}),
    'place_rule_types': ('one row per (place entry, restriction type) assignment', 'entry_id, restriction_type_id', 'us/build/reference.py (was the instance_of edges)', {}),
    'restriction_types': ('one row per restriction type: an act (hours, camping ...) or the act under one CFR section', 'restriction_type_id', 'us/build/reference.py', {
        'parent_restriction_type_id': 'the act a section-level type belongs to', 'level': 'act or section_type', 'act_id': 'the act', 'cfr_id': 'the CFR section', 'details': 'definitions by catalogue'}),
    'activities': ('one row per activity a reader can ask about (hike off trail, camp overnight ...)', 'activity_id', 'us/build/reference.py', {
        'activity_group': 'outdoors, vehicles ...', 'question': 'the question the site answers', 'synonyms': 'words that point to it'}),
    'activity_matches': ('one row per (restriction type or place entry, activity)', 'from_id, activity_id', 'us/build/reference.py (was the matches_activity edges)', {}),
    'build_log': ('one row per build of the reference database', 'build_number', 'us/build/reference.py', {}),
    'build_inputs': ('one row per input file of a build, with its SHA-256', 'build_number, name', 'us/build/reference.py', {}),
}


_REF_TABLE_RENAMES = {'agency_hierarchy': 'agency_parents', 'designation_entity': 'designation_entities'}
_REF_COLUMN_RENAMES = {
    'agencies': {'name': 'agency_name', 'kind': 'mission_category', 'independent': 'is_independent', 'valid_to': 'end_date', 'valid_source': 'end_date_source',
                 'sources': 'public_lists', 'cfr_issuer': 'is_cfr_issuer'},
    'agency_aliases': {'source': 'alias_source'}, 'agency_parents': {'source': 'parent_source'},
    'agency_structure_checks': {'basis_cite': 'basis_cite_printed'},
    'cfr_chapter_agencies': {'chapter_node_id': 'cfr_node_id', 'source': 'issuer_source', 'sections': 'n_sections'},
    'places': {'kind': 'place_category', 'source': 'list_source', 'site_listed': 'is_site_listed', 'site_rules': 'n_site_rules', 'member_places': 'member_place_ids'},
    'place_aliases': {'source': 'alias_source'},
    'place_rules': {'entry_id': 'place_rule_id', 'place_name': 'place_name_printed', 'state': 'state_printed', 'issuing_agency': 'issuing_agency_printed',
                    'cfr_anchor': 'cfr_cite_printed', 'effective_start': 'effective_start_date', 'effective_end': 'effective_end_date'},
    'place_rule_places': {'entry_id': 'place_rule_id'}, 'place_rule_types': {'entry_id': 'place_rule_id', 'source': 'method'},
    'activity_matches': {'source': 'method'},
    'designations': {'date_listed': 'listed_date', 'date_end': 'end_date', 'standard_order': 'is_standard_order'},
}
_REF_NEW = {
    'agencies': {'end_date': 'the day the agency ended (the first day of the month or year where the source gives only that)',
                 'end_date_precision': 'day, month or year: how much of end_date the source gives', 'end_date_source': 'source of the end date',
                 'public_lists': 'the public lists that name the agency (LIST)',
                 'mission_category': 'what the agency does (regulator, enforcement, benefits or grant program ...), for the 298',
                 'successor_status': 'for an ended agency: found (agency_successors holds who took its functions), none (no successor), not checked',
                 'successor_basis': 'Government Manual 2025 (its list of terminated and transferred agencies) or Federal Register agency directory; NULL where not checked',
                 'statutory_head_source': 'the U.S. Code section or sections (release 119-136) or "agency name"; NULL where none was found (statutory_head_basis says not found)',
                 'administrative_head_source': 'the Manual bulk file and entity, or the page URL; NULL where none was found (administrative_head_basis says not found)',
                 'parent_source': 'which list gave the parent (FR, eCFR, both, a CFR heading); NULL where none names one (agency_parents.link_kind no_parent_found)'},
    'agency_successors': {'successor_agency_id': 'an agency that holds the functions of the ended agency now', 'position': 'order as the source lists them'},
    'agency_structure_checks': {'statute_id': 'the U.S. Code section of the cite where the rules database holds it',
                                'cfr_section_id': 'the CFR section of the cite where the rules database holds it',
                                'check_source_kind': 'second-check rows: the kind of text the row rests on (us_code, public_law, statutes_at_large, executive_order ...)',
                                'basis_cite_printed': 'the governing text as the check cites it; NULL where none was found',
                                'read_id': 'the read that wrote the row (reads)',
                                'provenance_kind': 'model read, with hand fixes where recorded'},
    'id_changes': {'old_id': 'the retired id (never a live id again)', 'new_id': 'the id that replaced it', 'id_kind': 'agency, place_rule, or place_rule to designation',
                   'old_name': 'the name the retired agency id carried', 'evidence_text': 'the source that shows both ids name one thing',
                   'note': 'detail', 'build_number': 'the reference build that made the change'},
    'places': {'place_category': 'park, refuge, forest, forest service region, state, hatchery, nation, coast guard district or sector, offshore facility, waterway, lock, blm office ...',
               'list_source': 'the list the place comes from',
               'member_place_ids': 'for a state: the places in it (LIST of place_id); NULL where none',
               'details': 'the JSON keys the loader wrote that have no column (added_from_official_list, added_as_unit ...)'},
    'place_rules': {'place_rule_id': 'place rule id (us:pentry:...; the values kept, only the column renamed)',
                    'source_id': 'the outside dataset the rule was pulled from (nps_compendia, cfr_place, feeds, fedreg, fs_orders); NULL for a sub-entry the place rule type read split out',
                    'fetched_date': 'the day the pull was fetched, where recorded', 'place_name_printed': 'the place as the source prints it',
                    'state_printed': 'the state as the source prints it (the place itself is in place_rule_places)',
                    'issuing_agency_printed': 'the issuer as the source prints it',
                    'issuing_agency_id': 'the agency of issuing_agency_printed, through agencies and agency_aliases', 'cfr_cite_printed': 'the CFR cite as the source prints it',
                    'cfr_section_id': 'the CFR section of cfr_cite_printed where the rules database holds it (parts, subparts and temporary sections stay NULL)',
                    'effective_start_date': 'the first day the rule applies (1 January where the source gives a year only)', 'effective_start_date_precision': 'day or year',
                    'effective_end_date': 'the last day it applies', 'details': 'the JSON the loader wrote, less the keys that became columns',
                    'provenance_kind': 'official source + script, or official source + model read for a sub-entry',
                    'read_id': 'the read of a model-read row (reads)', 'load_id': 'the load of a script row (loads)'},
    'place_rule_places': {'place_rule_id': 'the place rule (place_rules); every place a rule is tied to is here, one row each'},
    'place_rule_types': {'method': 'how the type was assigned (place_rule_type_methods)',
                         'model': 'the reader whose answer was taken (haiku, sonnet with the earlier or revised instructions, a sonnet tie-break, manual review)',
                         'reader_agreement': 'how the readers agreed (both agree, two of three, adjudicated)', 'confidence': 'h, m or l as the reader gave it',
                         'details': 'the remaining JSON (instance_id, rule_key, read_item: the item id in the read answers ...)'},
    'place_rule_type_methods': {'method': 'the method', 'route': 'ai_read or keyword_rule', 'description': 'what the method is', 'read_id': 'the read behind the read route'},
    'activity_match_methods': {'method': 'the method', 'route': 'keyword_rule or act_map', 'description': 'what the method is'},
    'restriction_types': {'general_restriction_type_id': 'the act-level type this section type specialises (NULL for an act-level type; a reader proposal keeps its act in details.proposed_act)',
                          'cfr_node_id': 'the CFR section or part the type is under (us:cfr form)',
                          'paragraph_id': 'the paragraph where the type names one the rules database holds'},
    'activity_matches': {'place_rule_id': 'the place rule matched (NULL for a restriction type match)',
                         'restriction_type_id': 'the restriction type matched (NULL for a place rule match)',
                         'method': 'how the match was made (activity_match_methods)'},
    'designation_lists': {'list_code': 'the list', 'list_name': 'its name', 'list_publisher': 'who publishes it', 'source_file': 'the file read',
                          'source_url': 'where the file comes from', 'list_page_url': 'the list page', 'published_date': 'the date the list file gives',
                          'fetched_date': 'the day it was fetched'},
    'designations': {'is_standard_order': 'true where the Denied Persons List entry is a standard order', 'listed_date': 'the day the entry was listed',
                     'end_date': 'the day it ends'},
    'reads': {'read_id': 'the read (<what>-<date>); unique across the databases'},
    'loads': {'load_id': 'the script run (<what>-<build date>)', 'inputs': 'the files read, with SHA-256'},
    'table_sources': {'is_per_row': 'true where the rows carry provenance_kind with read_id or load_id'},
    'id_kinds': {'id_kind': 'the kind of id change', 'why': 'why ids of this kind changed'},
}
_REF_TABLES_NEW = {
    'agency_parents': ('one row per agency: the parent each public list gives and the one chosen', 'agency_id', 'us/build/reference.py, us/build/reference_columns.py'),
    'agency_successors': ("one row per (ended agency, successor): who holds an ended agency's functions now", 'agency_id, successor_agency_id', 'us/build/reference_columns.py'),
    'id_changes': ('one row per retired id: merged agency ids, place rules of the newer NPS pull folded into the older row, place rules moved to designations',
                   'old_id', 'us/build/reference_columns.py'),
    'place_rule_type_methods': ('one row per way a place rule got a restriction type', 'method', 'us/build/reference_columns.py'),
    'activity_match_methods': ('one row per way an activity match was made', 'method', 'us/build/reference_columns.py'),
    'designation_lists': ('one row per sanctions or export list: the facts every entry of the list shares', 'list_code', 'us/build/reference_columns.py'),
    'designation_entities': ('one row per (designation, enforcement entity) match of high or medium confidence to federal_enforcement.duckdb entity',
                             'designation_id, entity_id', 'us/build/place_matching.py'),
    'reads': ('one row per model read whose rows the database holds', 'read_id', 'us/build/reference_columns.py'),
    'loads': ('one row per script run that fed this build', 'load_id', 'us/build/reference_columns.py'),
    'table_sources': ('one row per table: how its rows were made', 'table_name', 'us/build/reference_columns.py'),
    'column_sources': ('one row per (table, column, read): where each column comes from', 'table_name, column_name', 'us/build/reference_columns.py'),
    'database_notes': ('one row per fact about the whole database', 'key', 'us/build/reference_columns.py'),
    'id_kinds': ('one row per kind of id change, with why ids of that kind changed', 'id_kind', 'us/build/reference_columns.py'),
}
for _old, _new in _REF_TABLE_RENAMES.items():
    if _old in REFERENCE_MEANINGS:
        REFERENCE_MEANINGS[_new] = REFERENCE_MEANINGS.pop(_old)
for _t, _m in _REF_COLUMN_RENAMES.items():
    if _t in REFERENCE_MEANINGS:
        _d, _k, _b, _cols = REFERENCE_MEANINGS[_t]
        REFERENCE_MEANINGS[_t] = (_d, _k.replace('entry_id', 'place_rule_id').replace('from_id', 'place_rule_id or restriction_type_id'), _b,
                                  {_m.get(c, c): v for c, v in _cols.items()})

_REF_TABLES_NEW.update({
    'place_rule_readings': ('one row per local place rule read fresh (park compendia, Forest Service orders, refuge CFR rules, BLM notices, Army Corps CFR '
                            'rules, refuge pages and brochures, Reclamation notices): the read\'s answers under the narrow new-conduct rule',
                            'place_rule_id', 'us/build/local_rules.py'),
    'place_rule_items': ('one row per item (a line that states a restriction) the read found in a local place rule', 'place_rule_id, item_ref',
                         'us/build/local_rules.py'),
    'place_rule_signers': ('one row per official printed as issuing a local rule document (park compendium, forest order, BLM notice, refuge page): name, '
                           'title and signed date as printed', 'document_id, signer_number', 'us/build/local_rules.py'),
    'place_rule_signer_gaps': ('one row per local rule document read for a signer that prints none, with the source locations checked', 'document_id',
                               'us/build/local_rules.py'),
})
for _t, (_d, _k, _b) in _REF_TABLES_NEW.items():
    REFERENCE_MEANINGS.setdefault(_t, (_d, _k, _b, {}))
for _t, _m in _REF_NEW.items():
    if _t in REFERENCE_MEANINGS:
        REFERENCE_MEANINGS[_t][3].update(_m)

VIEWS = {
    'section_values': 'one row per (CFR section, main-table field): the value in force now (facts)',
    'section_values_after_triage': 'the same fields for the comparison baseline',
    'sections_main_table_wide': 'the main section table pivoted from section_values, one row per CFR section (72 columns, cfr_cite rebuilt from the node)',
    'sections_main_table_wide_after_triage': 'the same fields for the comparison baseline',
    'sections_main_table': 'the main section table with its columns in published order; make proof compares it with the published CSV',
    'sections_main_table_after_triage': 'the same fields for the comparison baseline with assessment decisions applied',
    'sections': 'sections_main_table plus agency_id as the last column (one row per CFR section)',
    'section_confidence': 'one row per (CFR section, judged field): settled, probable or uncertain',
    'section_verdicts': 'one row per CFR section: exposure, conduct rule, rule category, class, mental state, maxima and a confidence per field',
    'prohibition_counts': 'per CFR section and counting rule: n (items counted now), n_after_triage (items counted in the baseline), n_with_text',
    'statute_crimes': 'one row per U.S. Code section read by the statute-crime part; kept apart from every regulatory count',
    'agency': 'one row per agency of federal_reference.agencies, with its reporting chain; attach US/federal_reference.duckdb as federal_reference',
    'agency_alias': 'one row per (agency, alias) with the alias source; reads federal_reference.agency_aliases',
    'agency_parent_link': 'one row per agency: the parent each public list gives and the one chosen; reads federal_reference.agency_hierarchy',
    'agency_action_with_agency_name': 'agency_action plus agency_name and agency_short_name from federal_reference.agencies by agency_id',
    'enforcement_coverage_loaded': 'the count our tables hold for each match and year; generated from the SQL in enforcement_coverage_match',
    'enforcement_coverage': 'per benchmark and match: published count, loaded count, coverage percent and match quality (same definition, close, loose, or tie-out where our rows are the report itself)',
    'enforcement_coverage_by_tier': 'coverage rolled up by tier, layer kind (the action exists, a charge is loaded) and year; one block for same-definition matches only and one that adds close matches; loose matches and tie-outs are left out',
    'agency_action_one_per_event': 'agency_action rows that are the primary row of their event (event_primary = 1)',
    'rule_enforcement_by_link_level': 'per CFR section, link level, link basis and charge source: charges and actions',
    'rule_enforcement_by_section': 'per CFR section and charge source, charges linked at section or paragraph level, with the years the source covers',
    'source_register_summary': 'the source register columns a reader needs, in reading order',
    'cfr_chapter_agency': 'one row per (CFR chapter or part, issuing agency) with the role and basis',
    'penalty_tiers_flat': 'one row per tier with every value resolved (grade, else offense, else section): the flat tier table',
    'penalty_steps_flat': 'one row per tier and step (the steps of its ladder)',
    'penalty_targets_by_tier': 'one row per tier and target (the targets its offense or its section owns)',
    'penalty_tier_fines': 'one row per tier: its fine, fine basis, class and, where fined under title 18, the 18 U.S.C. 3571 amounts; the printed amount (fine_stated_usd) and the 3571 maximum beside it (fine_3571_individual_usd, fine_3571_organization_usd: the greater of the printed amount and the class amount, 3571(b) and (c)), with the rule applied (fine_3571_rule; a law that sets its own amount notwithstanding 3571, a per-day or per-violation fine, a court-martial fine and a tier with no class keep the printed amount)',
    'regulation_reach': "one row per (regulation target, grant statute, CFR section) through an authorizes link: grants from the target's scope decision (penalty_scope_sections) or its issued_under; precision rank, pair grant check, chapter-wide grant answer (grant_unit_checks), in_agency_chapters, cite_within_grants (a range, et seq. or chapter cite every section of which is one of the target's decided grants) and reach_status (excluded: a check said no; settled: rank 1 to 3, a check said yes, or cite_within_grants; unsettled: the rest)",
    'section_agency': 'one row per CFR section: its agency_id and how it was assigned',
    'acts': 'one row per Public Law or older session law (public_law nodes, made by the U.S. Code tree loader from the source credits and amendment notes of the OLRC release), its attrs as typed columns and how many Code sections it enacted or amended (provenance: script derivation from the OLRC USLM release, us/build/loaders/usc_tree.py; view in us/build/views.py)',
    'cfr_versioner_dates': 'one row per (CFR section, or part for an appendix, and date) the eCFR versioner gives: each change since the title record began (late 2016 to early 2017), the last change before it, and the removal date (part cfr_amendments; provenance: the eCFR versioner API at www.ecfr.gov, fetched 2026-11-08, us/build/loaders/cfr_amendments.py)',
    'penalty_tier_limits': 'one row per applies-to limit of a tier, without the excludes rows that only restate the authorization (penalty_limits.restates_authorization)',
    'fr_documents': 'one row per fr_document node: a Federal Register cite printed in a CFR source note or in the List of CFR Sections Affected, keyed by its first page (part cfr_history; provenance: script derivation from the eCFR XML source notes, us/build/loaders/cfr_history.py).',
    'cfr_section_history': 'one row per enacted_by / amended_by edge from a CFR section (or from a part, subpart or subchapter that prints its own note, or a part, subpart, chapter or title the List of CFR Sections Affected names) to an fr_document (source_layer: source_note from part cfr_history, lsa from part cfr_amendments; part cfr_history derives the links from the eCFR XML source notes, us/build/loaders/cfr_history.py)',
}

_UC = 'us/build/loaders/usc_crimes.py from the crime screen\'s reads (the statutory crime classification)'
MEANINGS['statute_crime_sections'] = ('one row per U.S. Code section the crime screen read (release point 119-142): '
                                      'does it define a crime itself, only set the penalty for conduct defined elsewhere, or neither', 'statute_id', _UC, {
    'statute_id': 'the section', 'creates_crime': 'yes (defines a crime itself), penalty_only (only sets the penalty for conduct defined elsewhere: not a U.S. Code crime in the counts) or no',
    'crime_quote': 'the words that show the answer, as the reader quoted them', 'n_crimes_baker': "crimes counted Baker's way (the Heritage Foundation and Count the Code rule: variants listed together count once); 0 unless yes",
    'n_acts': 'distinct forbidden acts under the finer rule (each verb once), as the read counted them; 0 unless yes', 'n_items': 'the crime items the read listed (statute_crime_items)',
    'max_prison_months': 'the highest prison term of the items in months (life 9999, death 99999)', 'offense_class': '18 U.S.C. 3559(a) by the highest term (penalty_offense_classes vocabulary); infraction when a fine but no term is stated; null when the term is set elsewhere (a court-martial, "as provided in section X")',
    'fine_stated_max_usd': 'the largest dollar amount the fine words state', 'fine_max_individual_usd': 'the greater of the stated fine and the 18 U.S.C. 3571(b) amount for the class (3571(e) not checked)',
    'penalized_statute_ids': 'the provisions whose violation the section punishes, resolved to statute nodes (LIST)', 'penalized_printed': 'the same as printed (LIST)',
    'is_regulation_penalty': 'the section punishes violating regulations', 'regulation_quote': 'the words that say so',
    'activity_id': 'the everyday activity the conduct plainly is (reference activities), or null', 'confidence': 'high, medium or low, as the reader rated it',
    'review_status': "Probable means one reader marked the section probable. Settled means two readers agreed. When they disagreed, the review used the second answer and marked the result uncertain. Single read means one reader checked the section.",
    'model': 'the reader whose answer is used', 'screen_route': 'Penalty wording, a citation by a penalty section, or a new section in the cited U.S. Code edition',
    'reader_notes': 'the reader\'s note on a hard call', 'read_id': 'the read the row came from', 'provenance_kind': 'model read + script'})
MEANINGS['statute_crime_items'] = ('one row per crime item the read found in a section that defines a crime (the read\'s offenses: one per crime, with its paragraph)',
                                   'statute_id, item_number', _UC, {
    'item_number': 'the item\'s place in the read\'s list', 'paragraph_printed': 'the subsection label, as the read wrote it', 'conduct': 'the forbidden act in plain words',
    'conduct_quote': 'the words that define the act', 'n_acts': 'distinct acts in the item', 'max_prison_printed': 'the highest prison term as written',
    'max_prison_months': 'the same in months (life 9999, death 99999)', 'prison_quote': 'the prison words', 'offense_class': '18 U.S.C. 3559(a) by the item\'s term',
    'fine_printed': 'the fine as written', 'fine_quote': 'the fine words', 'mental_state_words': 'the mental-state words as written (LIST)',
    'mental_state': 'the words normalized to the penalty tiers\' vocabulary (none stated, negligent, reckless, knowing, intentional, willful, malicious, corrupt): the most demanding word of the item',
    'mental_state_quote': 'the mental-state words in context',
    'is_counted': 'false for an item whose conduct is only breaking regulations (hand list the statutory crime classification): those regulations count as CFR crimes, so the item is not counted twice',
    'not_counted_reason': 'why an item is not counted', 'read_id': 'the read the row came from', 'provenance_kind': 'model read + script, or model read + script + hand fix'})
VIEWS.update({
    'place_rule_counts': 'the local place rules by source and class (restates, applies, new conduct, not a restriction): entries, counted items, acts, new-conduct acts by the read\'s own count, and the acts of CFR-text entries the headline already counts',
    'local_rule_slices': 'the local place rules\' slice beside federal_crime_counts, never added to it: entries read as new conduct and their new-conduct acts, in all and by source (park compendia, Forest Service orders, BLM notices, refuge pages and brochures); refuge and Corps CFR paragraphs left out, the regulations line already counts them',
})
VIEWS.update({
    'prohibition_section_reaches': 'one row per section the prohibition read answered: its counts and how each kind of penalty reaches it: settled route, read yes (an open question answered yes, counted while the link keeps a row that is not excluded), disputed only (its only route of that kind is disputed), or null; is_duty_counted (a duty and at least one counted item)',
    'prohibition_counts': 'the prohibition read\'s counts in both units (sections, paragraph-level items, acts) for sections with a duty: criminal (the headline), civil, both, criminal or civil, neither, and the disputed-only lines, the former rules (not in force) lines and "rules whose penalty is stated only in the regulation (Presidio Trust)" (sections with a duty in the parts a regulation_stated_penalties row names, which no statute text punishes; shown apart from the headline). Tax rules count in the headline when a statutory penalty reaches them. Two combined lines follow: the U.S. Code sections that define a crime, and all federal crimes (the criminal line plus the U.S. Code); federal_crime_counts gives the same with Baker\'s count',
    'disputed_links': 'one row per disputed script-made link (section, statute, kind): the read\'s answer and reason and the ChatGPT sample\'s verdict where it has one',
    'penalty_tier_first_violations': 'one row per penalty tier: the element it adds beyond a plain first violation (knowing endangerment, a result such as death or injury, a prior conviction, a further intent or purpose), from its act and mental-state quotes; null for a plain tier. federal_crime_sections.class_first_violation grades from the plain tiers',
    'federal_crime_sections': 'one row per federal crime section, both sources: source CFR (a crime rule: the criminal line of prohibition_counts) or USC (a U.S. Code section that defines a crime itself); title_number, cfr_part_id and agency_id (CFR rows) to slice ; n_items (paragraph-level items) and n_acts in matching units; n_crimes_baker (USC rows only, shown apart); offense_class, max_term_days and is_life_term of the reaching tier with the longest term (CFR) or the section\'s highest term (USC); mental_state the least demanding mental state of any criminal path (CFR: over the reaching tiers, a tier with a further intent or purpose element counted as at least intentional; USC: over its counted items) and mental_states all of them; penalty_statute_ids the statutes whose tiers reach a CFR rule; top_tier_id the reaching tier with the heaviest base term (life first, then the longest term, then the largest fine) and top_step_max_term_days the longest term after a prior conviction among the reaching tiers; offense_class is the worst case (every reaching tier, with 21 U.S.C. 333(a)(2) carried where 333(a)(1) reaches) and class_first_violation the plain first violation (tiers adding no intent, endangerment, result or prior-conviction element; penalty_tier_first_violations), cfr_part_id the section\'s part in the tree (43 CFR group parts), and a USC row the crime read gave no class takes the class printed in the law or the penalty pointer followed (offense_class_basis)',
    'crime_rule_duty_kinds': 'the crime rules (the criminal line of prohibition_counts, unchanged) by duty kind: rules that hold a counted duty item, and the provisional script call on the rest (pointer, no duty, missed duty; prohibition_sections.duty_kind_provisional), with sections, paragraph-level items and acts',
    'civil_penalty_amount_bounds': 'one row per stored civil amount: what the amount is (bound_kind: a stated maximum; no fixed cap, the greater of a figure and a measure or a multiple; at most the lesser of a figure and a measure; a minimum only; a formula or not stated) and ceiling_usd, the stated maximum or the figure a lesser-of cap cannot pass',
    'section_civil_penalties': 'one row per (crime or civil rule, civil penalty): the civil penalties whose own targets reach a section on the civil line of prohibition_counts (a settled conduct row, or a link the read answered yes on an open question), directly or through a civil pointer; who imposes each (imposed_by)',
    'section_civil_summaries': 'one row per section on the civil line: who imposes its civil fine (civil_imposed_by: either when the reaching penalties give both an agency and a court route or one penalty allows both; else agency assessment, civil action, or not stated), the reaching penalties, and the highest amount per amount basis (per violation, per day, per violation per day, total, as printed; never a maximum across bases), each with is_uncapped_* where a reaching amount on that basis has no fixed cap',
    'federal_crime_items': 'one row per counted crime item, both sources: CFR items are a crime rule\'s counted paragraph-level items (their penalty class and mental state are the section\'s: reaches are made per section); USC items are the read\'s crime items with their own class and mental state. Acts are not split per item here: totals come from federal_crime_sections',
    'federal_crime_counts': 'the combined count: federal crimes from the U.S. Code and the regulations in sections, paragraph-level items and acts, with the USC and CFR slices (the total always equals their sum; the CFR slice equals the criminal line of prohibition_counts) and Baker\'s count of the U.S. Code crimes on its own line',
    'flat_penalty_tiers': 'one row per tier with every value resolved (grade, else offense, else section): the flat tier table ',
    'flat_penalty_steps': 'one row per tier and step (the steps of its ladder; was penalty_steps_flat)',
    'penalty_tier_targets': 'one row per tier and target (the targets its offense or its section owns; was penalty_targets_by_tier)',
    'section_agency': 'compatibility view for one build: section_agencies under its old column names',
    'penalty_tiers_flat': 'compatibility view for one build: flat_penalty_tiers with statute_node',
    'regulation_reach': 'compatibility view for one build: regulation_reaches under its old column names',
})


VIEW_COLUMNS = {
    'fr_documents': {
        'fr_document_id': 'node id us:fr:<volume>:<page> (corrected volume where rule 8a corrected the cite)',
        'volume': 'Federal Register volume (volume = year - 1935)',
        'page': 'first page as printed (text: a few 1946 cites print appendix pages such as 177A-922)',
        'page_number': 'the leading digits of page, for sorting',
        'date': 'publication date as printed, or as corrected (rule 8a); NULL when no note prints a date',
        'cites_printed': 'up to 5 raw forms of the cite as the notes print them',
        'sections_linked': 'distinct CFR sections and structure nodes with an edge to it',
        'correction_outcome': 'corrected (some cite was corrected into this document), unresolved, confirmed (a cite printed without "FR" checked), or as_printed',
        'correction_basis': 'same cite elsewhere, volume-year, page range, or one of those + note order; empty when nothing was corrected',
        'confidence': 'high, medium or low (the lowest over the cites corrected into it) when correction_outcome is corrected or confirmed; NULL otherwise',
        'lookup_status': 'what the Federal Register lookup found for the page: found (one document holds it), split_by_section (the page holds parts of several documents, each cited by sections of a different CFR part; resolved per section in inputs not included in this release), ambiguous (several documents remain after the tiebreaks), not_found (no document holds the page), before_api_coverage (volume before 59, published before 1994: the Federal Register API does not cover it); not_done when the lookup part is not loaded',
        'document_number': 'the Federal Register document number of the document holding the page (found rows only; 1990s numbers repeat, so the document is identified by number and publication_date together)',
        'title': 'the document title as the Federal Register API gives it',
        'doc_type': 'the API document type: Rule, Proposed Rule, Notice, Presidential Document, Correction, or Uncategorized Document (mostly 1994 items the API lists without page data)',
        'agency_id': 'the agencies of the document, mapped to federal_reference.agencies ids (by federal_register_slug, then the slug as id, then a unique name or alias match); an agency that maps to nothing is left out',
        'publication_date': 'the date the Federal Register published the document (DATE)',
        'effective_date': 'the effective date the API gives (DATE; NULL when it gives none)',
        'start_page': 'first page of the document in its volume',
        'end_page': 'last page of the document in its volume',
        'citation': 'the citation the API gives for the document ("81 FR 55133")',
        'rin': 'Regulation Identifier Numbers on the document',
        'docket_ids': 'docket ids on the document',
        'proposed_rule_id': 'document numbers of the proposed rules that carry one of this final rule\'s RINs and were published on or before it; a RIN on more than 10 final rules (a standing RIN) links only when a docket id is shared too',
        'proposed_rule_dates': 'publication dates of those proposed rules, in the same order',
        'match_basis': 'how the page was matched to the document: date-and-page-range (the document holds the page and was published on the printed date), page-range-date-differs, page-range-no-printed-date, date-and-cfr-part-no-page-data (a 1994 item without page data, one document of the printed date naming the CFR part), typo-reading-volume-from-printed-year+cfr; suffixes +cfr, +cfr_title, +type, +ends_on_page name the tiebreak used',
        'lookup_confidence': 'high (published on the printed date, CFR references agree or are absent, no type or position tiebreak), medium (other same-date matches, a match within 7 days with CFR agreement, the no-page-data fallback, a typo reading), low (the ends-on-page tiebreak, or a date more than 7 days off)',
        'lookup_reason': 'for not_found, ambiguous and split_by_section rows: why (for not_found, the documents on either side of the page)',
        'html_url': 'the document\'s page on federalregister.gov',
        'json_url': 'the document\'s record in the Federal Register API',
        'source': 'ecfr <date> source note (us.build.loaders.cfr_history); the lookup columns come from facts with source "federalregister.gov API documents.json (us.build.loaders.fr_lookup)"',
    },
    'cfr_section_history': {
        'node_id': 'the CFR section (us:cfr:<title>:<section>) or, for a note printed on a level, the part, subpart or subchapter node',
        'node_level': 'section, part, subpart, subchapter, or group (a subject-group note linked from its part)',
        'fr_document_id': 'the fr_documents row',
        'role': 'enacted_by (first cite of a note when it adopts) or amended_by (every other cite)',
        'verb': 'plain form of the words printed before the cite: original, amended, redesignated, redesignated_and_amended, corrected, added, ...',
        'date': 'publication date: as printed with this cite, as corrected (rule 8a), or, when this cite prints no date, the date the fr_documents row carries; NULL only when no note prints a date for the document',
        'date_basis': 'as_printed, corrected, or document (taken from the fr_documents row because this cite prints no date)',
        'position': '1-based place of the cite in its note',
        'note_seq': 'which note, when the section or level prints more than one',
        'note_level': 'where the note is printed: section, subject_group, subpart, part, subchapter, group',
        'inherited_from': 'subject_group, subpart, part or subchapter when the section prints no note of its own; NULL for its own note',
        'section_state': 'reserved or no_text for a section without rule text; NULL otherwise',
        'parse': 'full or partial (something in the note was not read as a cite, date, verb or document number)',
        'printed_cite': 'the cite exactly as printed (never changed)',
        'corrected_volume': 'volume after rule 8a, when the cite was corrected or confirmed',
        'corrected_page': 'page after rule 8a',
        'corrected_date': 'date after rule 8a',
        'correction_basis': 'same cite elsewhere, volume-year, page range, or one of those + note order',
        'confidence': 'high, medium or low',
        'correction_outcome': 'corrected, confirmed or unresolved; NULL when the cite carried no check',
        'checks': 'what the parse flagged on the cite as printed (date before 1936-03-14, volume and date disagree ...)',
        'source': 'ecfr <date> source note (us.build.loaders.cfr_history), or govinfo LSA <issue> (us.build.loaders.cfr_amendments)',
        'source_layer': 'source_note (the eCFR source note, part cfr_history) or lsa (the List of CFR Sections Affected, part cfr_amendments)',
        'lsa_issue': 'LSA rows: the first LSA issue (year-month) that lists the change',
        'lsa_action': 'LSA rows: the action as the LSA prints it (Amended, Revised, Added, Removed, Redesignated ...)',
        'lsa_entries': 'LSA rows: how many LSA lines give this link',
        'lsa_from_range': 'LSA rows: true when the LSA named a range of sections and the link comes from expanding it to the current sections inside it',
        'also_in_source_notes': 'LSA rows: true when a source note already links the same CFR node and document',
        'lsa_document_confidence': 'LSA rows: high, medium or low, how surely the cited page was matched to its Federal Register document',
    },
    'cfr_versioner_dates': {
        'node_id': 'the CFR section (or the part, for an appendix)', 'date_kind': 'amended, last change before the record, removed',
        'date': 'the amendment date the versioner gives', 'substantive': 'false when the versioner marks the change not substantive',
        'issue_dates': 'the eCFR issue dates that carry this version',
        'fr_match': 'which linked Federal Register document has this date as its publication or effective date (source notes, LSA, both, none)',
        'ecfr_identifier': 'the versioner identifier of the section', 'source': 'ecfr versioner <fetch date> (us.build.loaders.cfr_amendments)',
    },
    'acts': {
        'act_id': 'node id: us:pl:<congress>-<number> for a Public Law, us:act:<date>:<chapter> for an older session law', 'label': 'as the Code prints it',
        'law_kind': 'public law or session law', 'law_kind_detail': 'the loader words for a session law', 'congress_number': 'Congress number (Public Laws)',
        'law_number': 'law number within the Congress', 'chapter': 'session law chapter', 'date': 'enactment date',
        'statutes_at_large_cite': 'first Statutes at Large cite', 'statutes_at_large_cites': 'every Statutes at Large page cited',
        'govinfo_link': 'GovInfo link, when available',
        'sections_with_credit': 'Code sections whose source credit names the law', 'amendment_notes': 'amendment notes that name it',
        'sections_enacted': 'distinct Code sections with an enacted_by edge to it', 'sections_amended': 'distinct Code sections with an amended_by edge to it',
        'amendment_links': 'amended_by edges to it', 'source': 'the OLRC release the node was made from',
    },
}
ENF_TABLES = {
    'agency_actions': 'one row per enforcement action an agency published (a citation, order, penalty, case)',
    'charges': 'one row per charged provision: a statute or rule an action, a court case or a document charges. For court cases from the FJC criminal file (source fjc_criminal) the rows are the FJC\'s coded offenses, at most five per defendant, from the defendant\'s latest FJC record, which can reflect a superseding indictment; they are not the indictment\'s counts',
    'charge_statutes': 'view: one row per (charge, U.S. Code section, role): the section as charged (conduct, wrapper, forfeiture) and the penalty sections of the penalty map that punish it (penalty) or whose regulation targets reach the CFR section it cites (regulation); charge joined to statute_id_respelling, statute_key_penalty and rule_penalty_section',
    'charge_penalty_tiers': "view: one row per (charge, penalty tier, route) where the charge's cite settles the tier; charge joined to statute_key_tier and rule_penalty_tier",
    'charge_branches': 'view: one row per branch of a charge, the paths from what was charged to the section that sets the penalty; over charge_statute and charge',
    'charge_paragraphs': 'one row per (charge, CFR or U.S. Code paragraph) the charge cites, with its legal address',
    'charge_counts': 'counts of violations by source, CFR cite and year where the source publishes counts and not actions',
    'cases': 'one row per federal court case found in any source',
    'case_sources': 'one row per (case, source record) that names it',
    'documents': 'one row per document read (DOJ press release, court opinion, docket, RECAP document)',
    'document_cases': 'many to many: documents and the court cases they name',
    'document_agencies': 'documents and the agencies named in them',
    'entities': 'one row per organization that appears in the enforcement data (no individuals are named)',
    'entity_identifiers': 'identifiers of each entity (DOT number, CIK, FEI ...)',
    'event_group_members': 'groups of rows that describe the same enforcement event across sources',
    'offense_group': 'view: one row per offense (case, statute, CFR section) counted once across sources; over charge',
    'count_group': 'view: one row per count (case, party, statute, CFR section) across sources; over charge',
    'sources': 'one row per enforcement source ever scoped or loaded: what it is, access route, period, rows loaded, link rates, gaps',
    'source_coverage_years': 'months covered per source and year',
    'method_definitions': 'what each value of a method column means, per table',
    'penalty_definitions': 'what each penalty column of each source means',
    'database_notes': 'key and value notes of the database: when the enforcement build ran, which rules database it read, the names rule ',
    'case_number_schemes': 'how each court numbers its cases, per case type and year ',
    'section_penalty_regimes': 'one row per (CFR section, agency, penalty section whose regulation target reaches it)',
    'epa_law_section_crosswalks': 'crosswalk: EPA law and section codes to statute ids ',
    'us_party_civil_cases': 'one row per federal civil case with the United States as a party (FJC civil file; was civil_us)',
    'magistrate_case_links': 'magistrate cases linked to the criminal case they became ',
    'build_log': 'one row per change to the database (dates and counts for snapshots described in the release)',
    'rule_version': "view: one row per version of a CFR section the rules database holds, with its validity window; over the rules database's rule_version nodes (attach it as federal_rules)",
    'rule_statute_chain': "view: one row per (CFR section, penalty target, grant statute): the regulation route with the authority link's precision, the grant checks and the reach status; over the rules database's view regulation_reach (attach it as federal_rules)",
    'cited_ids_not_in_rules': 'one row per CFR section or U.S. Code section id that a charge cites and the rules database has no node for: what the records show it was (removed, moved, renumbered, repealed, with date, successor and evidence) or not_found with the reason; the lookup charge rows join on (rules in cite_resolution.py), every build',
    'charge_cite_not_in_rules': 'view: one row per charge citing an id of cited_id_not_in_rules, with the charge date and whether it predates the removal',
    'statute_key_penalties': 'one row per (charged statute id, charged subsection, penalty section): which penalty section punishes a cite and how (match_basis); the lookup charge_statute joins',
    'statute_key_tiers': 'one row per (charged statute id, charged subsection, penalty tier) where the cite settles the tier (route as_charged or reach); the lookup charge_penalty_tier joins',
    'rule_penalty_sections': 'one row per (CFR section, penalty section) a regulation target reaches, with the best reach status (excluded links and links outside the agency chapters left out); used by the charge penalty and coverage tables',
    'rule_penalty_tiers': 'one row per (CFR section, penalty tier) a regulation target reaches, with the best reach status and the number of tiers that reach the section; the lookup charge_penalty_tier joins',
    'statute_punishing_sections': 'one row per (U.S. Code section, penalty target of another section that reaches it as conduct), from the penalty map',
    'statute_id_respellings': 'one row per statute id a charge cites: the id spelled as the Code spells it (us.build.lib.usc_section_id)',
    'agency_coverages': 'per agency of the reference table: CFR sections, sections a penalty section reaches, and the enforcement data held for them',
    'agency_coverage_rollups': 'agency coverage rolled up by department and kind, weighted by sections a penalty section reaches',
    'case_relevances': 'one row per federal court case with an FJC filing charge whose penalty tiers reach regulations: whether the charged clause is the regulation one',
    'agency_enforcement_paths': 'per agency and penalty section (regime): sections reached on paper and actions in practice; who decides, appeal route and criminal referral stay empty for the read plan',
    'cfr_cite_crosswalks': 'crosswalk: every raw CFR cite seen, per source, to the CFR section id',
    'statute_cite_crosswalks': 'crosswalk: every raw statute cite seen, per source, to the statute id',
    'magistrate_case_links': 'magistrate cases linked to the criminal case they became',
    'enforcement_benchmarks': 'one row per figure an agency or the federal courts published about their own enforcement (cases, orders, citations, defendants, investigations), with the source, exact address, table and how it lines up with our tables (built by enforcement_coverage.py)',
    'enforcement_coverage_matches': 'one row per way a benchmark measure is counted in our tables: the layer, the tier it rolls up to, whether it is independent of the source, and the SQL that counts it (built by enforcement_coverage.py)',
    'enforcement_tier_rules': 'the one enforcement classification: one row per (table, source, dataset, action type or case type or document kind and stage) with the tier, the tier when a penalty is on file, the classification rule and the agency\'s definition of the instrument. The classification uses the supplied action type mapping',
    'action_datasets': 'one row per dataset an agency loader wrote: its register id, the loader label and the day the file was fetched',
    'opinions': 'one row per court opinion the rules database held as a case node: caption, cite, decision year, published; each is also a row of documents',
    'opinion_links': 'one row per link from an opinion to a statute or regulation it cites. The opinion must identify the law by its title. The link records where it appears and whether the discussion is substantial or passing.',
    'dropped_opinion_links': 'links excluded where the opinion does not identify the law by title or the text is unavailable, with the reason recorded',
    'opinion_panels': 'the lists of opinions per statute and CFR section (heading, cite, counts of appellate and criminal opinions)',
    'statute_caseloads': 'FJC and Sentencing Commission counts per U.S. Code section, measure and fiscal year (NULL year: the whole period)',
    'statute_caseload_statuses': 'why a U.S. Code section has no caseload count (cases found, none found in scope, outside scope)',
    'caseload_measures': 'what each (source, measure) of statute_caseloads counts, and the day the file was read',
    'id_changes': 'every id this database changed: old id, new id, kind, why, build (the action ids that lost an empty segment; the rules case node ids that became document ids)',
    'penalty_owners': 'one row per owner of a penalty target (a tier offense or a section): its level and penalty section',
}


VIEW_NOTE_NAMES = {'charge_statutes': 'charge_statute', 'charge_penalty_tiers': 'charge_penalty_tier', 'charge_branches': 'charge_branch',
                   'rule_statute_chains': 'rule_statute_chain', 'charge_cites_not_in_rules': 'charge_cite_not_in_rules'}
STALE_GLOSSARY = {'node', 'source', 'date', 'case_uid', 'rule_node_id', 'entry_id', 'source_label', 'cfr_part', 'cfr_raw', 'statute_raw', 'num'}


def table_meaning(kind, t, comments, is_view=False):

    hand_desc, hand_cols = SM.TABLES.get(kind, {}).get(t, (None, {}))
    if is_view:
        desc = VIEWS.get(t, '')
        mean = {**comments.get(VIEW_NOTE_NAMES.get(t, t), {}), **comments.get(t, {}), **VIEW_COLUMNS.get(t, {})} if kind == 'enforcement' else dict(VIEW_COLUMNS.get(t, {}))
    elif kind == 'rules':
        desc, _, _, mean = MEANINGS.get(t, ('', '', '', {}))
    elif kind == 'reference':
        desc, _, _, mean = REFERENCE_MEANINGS.get(t, ('', '', '', {}))
    else:
        desc = ENF_TABLES.get(t, '')
        mean = {**comments.get(t, {}), **{k: v for k, v in ENFORCEMENT_EXTRA_MEANINGS.get(t, {}).items() if k not in comments.get(t, {})}}
    if hand_desc:
        desc = hand_desc
    elif not desc and kind == 'enforcement' and not is_view:
        desc = enf_table_doc(t)
    desc = published_names(desc)
    mean = {**mean, **{k: v for k, v in hand_cols.items() if k not in mean or not mean[k]}}
    for bk, bt in SM.BASES.get(kind, {}).get(t, []):
        if (bk, bt) != (kind, t):
            _, bm = table_meaning(bk, bt, comments, bt in SM.BASES.get(bk, {}) and bt not in ('regulation_reaches',))
            for k, v in bm.items():
                mean.setdefault(k, v) if mean.get(k) else mean.__setitem__(k, v)
    return desc, mean


def column_meaning(kind, t, c, mean):

    m = mean.get(c) or SM.DICTIONARY.get(c) or (GLOSSARY.get(c) if c not in STALE_GLOSSARY else '') or SM.pattern_meaning(c) or ''
    return m if c in SM.VALUE_NAMES else published_names(m)


def published_names(text):

    for old, new in SM.OLD_NAMES:
        text = re.sub(old, new, text)
    return text


def enf_table_doc(t):
    if t in ENF_TABLES:
        return ENF_TABLES[t]
    a = t.split('_')[0].upper()
    if t.endswith('_detail') or t.endswith('_case') or t.endswith('_action') or t.endswith('_order'):
        return f'one row per {a} enforcement record as the agency published it, with the fields the charge table does not hold'
    if t.startswith('report_check_'):
        a = t.split('_')[2].upper()
        return f'check table of one {a} report: rows loaded against the totals the source printed (or two copies of the source compared)'
    if t.endswith('_tie') or '_tie_' in t:
        return f'tie-out of the {a} rows loaded against the totals printed in the agency\'s own reports'
    if t.endswith('_report_fact'):
        return f'figures printed in the {a} annual or quarterly reports, one row per printed number'
    if 'legend' in t or t.endswith('_map') or t.startswith('xw_'):
        return f'code list or crosswalk used to read the {a} data'
    return f'{t.replace("_", " ")} (see the script that builds it)'


def builders(table, folders):
    pat = re.compile(r'(create\s+(?:or\s+replace\s+)?(?:temp\w*\s+)?table\s+(?:if\s+not\s+exists\s+)?"?' + re.escape(table) + r'\b|insert\s+(?:or\s+\w+\s+)?into\s+"?' + re.escape(table) + r'\b)', re.I)
    hits = []
    for d in folders:
        for p in sorted(Path(d).glob('*')):
            if p.suffix in ('.py', '.sql', '.sh') and p.is_file():
                try:
                    if pat.search(p.read_text(errors='ignore')):
                        hits.append(p.name)
                except OSError:
                    pass
    return ', '.join(hits[:4]) + (' ...' if len(hits) > 4 else '') if hits else 'source snapshot'


META_TABLES = ('table_sources', 'column_sources', 'reads', 'loads', 'build_log', 'build_inputs', 'database_notes', 'id_kinds')
ENF_META_BUILT = {name: 'us/build/export_database.py' for name in META_TABLES}

def describe_db(path, kind, comments, folders):
    con = connect(str(refuse_live(path, kind + ' database')), read_only=True)
    con.execute(f"SET temp_directory='{TMP}'")
    con.execute('SET enable_progress_bar=false')
    if Path(path) != REFERENCE_DB:
        reference.attach(con)
    if kind == 'enforcement':
        try:
            con.execute(f"ATTACH '{refuse_live(RULES_DB, 'the rules database')}' AS federal_rules (READ_ONLY)")
        except duckdb.Error:
            pass
    L = []
    tabs = [r[0] for r in con.execute("select table_name from duckdb_tables() where database_name = current_database() order by 1").fetchall()]
    pks = {}
    for t, cols in con.execute("select table_name, constraint_column_names from duckdb_constraints() where constraint_type = 'PRIMARY KEY' and database_name = current_database()").fetchall():
        pks[t] = cols
    scripts = {}
    if 'table_sources' in tabs and 'loads' in tabs:
        scripts = dict(con.execute('select t.table_name, l.script from table_sources t join loads l using (load_id) where l.script is not null').fetchall())
    for t in tabs:
        n = con.execute(f'select count(*) from "{t}"').fetchone()[0]
        desc, mean = table_meaning(kind, t, comments)
        if kind == 'rules':
            _, grain_key, built, _ = MEANINGS.get(t, ('', '', scripts.get(t, 'us/build/build.py'), {}))
        elif kind == 'reference':
            _, grain_key, built, _ = REFERENCE_MEANINGS.get(t, ('', '', scripts.get(t, 'us/build/reference.py'), {}))
        else:
            grain_key = ', '.join(pks.get(t, [])) or 'none declared (the grain is the description)'
            built = scripts.get(t) or ENF_META_BUILT.get(t) or builders(t, folders)
        desc = desc or t.replace('_', ' ')
        prov = ''
        if t in META_TABLES:
            prov = ' Provenance: build metadata.'
        elif 'table_sources' in tabs:
            r = con.execute('select provenance_kind, load_id, read_id, is_per_row from table_sources where table_name = ?', [t]).fetchone()
            if r:
                prov = f' Provenance: {r[0]}' + (' (per row: provenance_kind with read_id or load_id)' if r[3] else (f', load {r[1]}' if r[1] else '') + (f', read {r[2]}' if r[2] else '')) + '.'
            else:
                prov = ' Provenance: not registered in table_sources.'
        L += [f'### {t}', '', f'{desc[0].upper() + desc[1:]}. Rows now: {n:,}.{prov} Key: {grain_key or ", ".join(pks.get(t, [])) or "none declared"}. Built by: {built}.', '',
              '| column | type | meaning | values |', '|---|---|---|---|']
        for c, ty in con.execute(f"select column_name, data_type from duckdb_columns() where table_name = ? and database_name = current_database() order by column_index", [t]).fetchall():
            vals = ''
            if ty == 'VARCHAR' and n:
                k = con.execute(f'select approx_count_distinct("{c}") from "{t}"').fetchone()[0]
                if k <= FEW + 2:
                    vs = [r[0] for r in con.execute(f'select distinct "{c}" from "{t}" where "{c}" is not null order by 1 limit {FEW + 1}').fetchall()]
                    if len(vs) <= FEW and all(len(str(v)) <= 40 for v in vs):
                        vals = ', '.join(str(v) for v in vs)
            m = column_meaning(kind, t, c, mean)
            L.append(f'| {c} | {ty} | {m.replace("|", "/")} | {vals.replace("|", "/")} |')
        L.append('')
    views = [r[0] for r in con.execute("select view_name from duckdb_views() where not internal and database_name = current_database() order by 1").fetchall()]
    if views:
        L += ['### Views', '', 'A view stores no rows of its own: it is a saved query over the tables above (and, where it says so, the other databases).', '']
        for v in views:
            cols = con.execute(f"select column_name, data_type from duckdb_columns() where table_name = ? and database_name = current_database() order by column_index", [v]).fetchall()
            try:
                n = f"{con.execute(f'select count(*) from {chr(34) + v + chr(34)}').fetchone()[0]:,}"
            except duckdb.Error:
                n = 'needs an ATTACH to count'
            desc, mean = table_meaning(kind, v, comments, is_view=True)
            L += [f'**{v}** ({n} rows): {desc or "see the view definition (select sql from duckdb_views())"}.', '',
                  '| column | type | meaning |', '|---|---|---|']
            L += [f'| {c} | {t.lower()} | {column_meaning(kind, v, c, mean).replace("|", "/")} |' for c, t in cols] + ['']
    con.close()
    return L


SOURCE_PREFIX = {'bis': 'Bureau of Industry and Security', 'cpsc': 'Consumer Product Safety Commission', 'ed': 'Department of Education (Clery Act)',
                 'epa': 'Environmental Protection Agency', 'fda': 'Food and Drug Administration', 'fdic': 'Federal Deposit Insurance Corporation',
                 'fec': 'Federal Election Commission', 'ferc': 'Federal Energy Regulatory Commission', 'fmcsa': 'Federal Motor Carrier Safety Administration',
                 'fra': 'Federal Railroad Administration', 'fsis': 'Food Safety and Inspection Service', 'msha': 'Mine Safety and Health Administration',
                 'nhtsa': 'National Highway Traffic Safety Administration', 'noaa': 'National Oceanic and Atmospheric Administration', 'nrc': 'Nuclear Regulatory Commission',
                 'ofac': 'Office of Foreign Assets Control', 'phmsa': 'Pipeline and Hazardous Materials Safety Administration', 'tsa': 'Transportation Security Administration',
                 'uscg': 'Coast Guard'}


def enforcement_by_source(path):


    con = connect(str(refuse_live(path, 'the enforcement database')), read_only=True)
    tabs = [r[0] for r in con.execute("select table_name from duckdb_tables() where database_name = current_database() order by 1").fetchall()]
    cols = {}
    for t, c in con.execute("select table_name, column_name from duckdb_columns() where database_name = current_database()").fetchall():
        cols.setdefault(t, set()).add(c)
    L = ['### Tables by source', '', 'The shared tables (agency_actions, charges, documents, cases ...) hold every source. Each source with fields those tables do not hold has detail tables named for the agency abbreviation (`msha_`, `fra_` ...). Check tables that only support one report (a tie-out of loaded rows against the totals the source printed) are named `report_check_<agency>_<what>`.', '',
         '| source | table | rows | joins to agency_actions by |', '|---|---|--:|---|']
    for t in tabs:
        a = t[len('report_check_'):].split('_')[0] if t.startswith('report_check_') else t.split('_')[0]
        if a not in SOURCE_PREFIX:
            continue
        n = con.execute(f'select count(*) from "{t}"').fetchone()[0]
        how = 'action_id' if 'action_id' in cols[t] else ('case_id' if 'case_id' in cols[t] else ('letter_id (fda_warning_letters)' if 'letter_id' in cols[t] else ('action_ids (LIST)' if 'action_ids' in cols[t] else 'none (a code list or a report total)')))
        L.append(f'| {SOURCE_PREFIX[a]} | `{t}` | {n:,} | {how} |')
    con.close()
    return L + ['']


def main():
    with Path(__file__).with_name('enforcement_column_notes.json').open() as notes:
        comments = json.load(notes)
    lines = [
        '# Schema of the federal databases', '',
        'The table entries give column types, row counts and meanings.', '',
        '| Database | Contents |', '| --- | --- |',
        '| Rules | Federal statutes, regulations, prohibitions and penalties |',
        '| Reference | Federal agencies, places, land rules and designations |',
        '| Enforcement | Federal cases, charges, published and unpublished opinions, and agency actions |',
        '', 'Use the recorded identifiers to link cases, rules, agencies and places.', '',
        'CFR paragraph identifiers start with the section or section version identifier, followed by `#` and the paragraph path. Flat, unaddressed or repeated paths can end in `~t` and eight hexadecimal characters from a BLAKE2b digest of the section identifier and normalized paragraph text. Identical text on the same path can add a suffix such as `-2`.', '',
        '## federal_rules.duckdb', '',
    ]
    lines += describe_db(RULES_DB, 'rules', {}, [])
    if REFERENCE_DB.exists():
        lines += ['## federal_reference.duckdb', '']
        lines += describe_db(REFERENCE_DB, 'reference', {}, [])
    if ENFORCEMENT_DB.exists():
        lines += ['## federal_enforcement.duckdb', '']
        lines += enforcement_by_source(ENFORCEMENT_DB)
        lines += describe_db(ENFORCEMENT_DB, 'enforcement', comments, [])
    OUT = Path(os.environ.get('RC_SCHEMA_OUT') or ROOT)
    (OUT / 'US').mkdir(parents=True, exist_ok=True)
    atomic_write_text(OUT / 'US/SCHEMA.md', '\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
