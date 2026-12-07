"""Supply descriptions of table grains, keys and columns for the schema guides."""


import re


DICTIONARY = {
    'statute_id': 'U.S. Code section id, us:usc:<title>:<section> (home: rules nodes)',
    'cfr_section_id': 'CFR section id, us:cfr:<title>:<section> (home: rules nodes)',
    'cfr_node_id': 'CFR unit id whose level varies: a section, part, subpart or chapter (home: rules nodes)',
    'cfr_part_id': 'CFR part id, us:cfr:<title>:<part> (home: rules nodes)',
    'paragraph_id': 'CFR paragraph identifier. Some identifiers end in eight hexadecimal characters derived from the section identifier and normalized paragraph text',
    'tier_id': 'penalty tier id, <statute id>!tier:<n> (home: rules penalty_tiers)',
    'offense_id': 'penalty offense id, <statute id>!offense:<n> (home: rules penalty_offenses)',
    'grade_id': 'penalty grade id, <statute id>!grade:<n> (home: rules penalty_grades)',
    'ladder_id': 'step ladder id, <statute id>!ladder:<n> (home: rules penalty_ladders)',
    'enhancement_id': 'sentencing enhancement id, <statute id>!enhancement:<n> (home: rules penalty_enhancements)',
    'target_id': 'penalty target id, <statute id>!target:<n> (home: rules penalty_targets)',
    'scope_id': 'scope decision id, <statute id>!scope:<n> (home: rules penalty_scopes)',
    'limit_id': 'applies-to limit id, <statute id>!limit:<n> (home: rules penalty_limits)',
    'law_id': 'law id: us:pl:<congress>-<number> for a Public Law, us:act:<date>:<chapter or section> for an older session law (home: rules acts)',
    'fr_document_id': 'Federal Register document id as cited, us:fr:<volume>:<first page> (home: rules fr_documents)',
    'rule_version_id': 'CFR section version id, <section id>@<YYYY-MM-DD> (home: rules rule_versions)',
    'agency_id': 'agency id, the slug (home: federal_reference.agencies)',
    'agency_name': 'the agency name (federal_reference.agencies)',
    'place_id': 'place id, us:place:<id> (home: federal_reference.places)',
    'place_rule_id': 'place rule id, us:pentry:... in the shapes it was loaded with (home: federal_reference.place_rules)',
    'restriction_type_id': 'restriction type id, us:rtype:... (home: federal_reference.restriction_types)',
    'activity_id': 'activity id, a slug (home: federal_reference.activities)',
    'designation_id': 'sanctions or export list entry id (home: federal_reference.designations)',
    'action_id': 'enforcement action id, <agency>:<dataset>:<native id> (home: enforcement agency_actions)',
    'charge_id': 'charge id (home: enforcement charges)',
    'case_id': 'court case id, <court>:<office>:<year>:<type>:<number>; office - when the case number names none (home: enforcement cases)',
    'document_id': 'document id: doj:<uuid>, cl-opinion:<cluster id>, pacer-docket:<hash>, recap-doc:<docket>:<entry> (home: enforcement documents)',
    'entity_id': 'enforcement entity (respondent organization) id (home: enforcement entities)',
    'event_id': 'event group id: rows of several sources that describe one enforcement event share it (enforcement event_group_members)',
    'count_group_id': 'count group: the charge rows of several sources that describe one count (case, party, statute, CFR section) share it',
    'offense_group_id': 'offense group: the charge rows that describe one offense (case, statute, CFR section) across sources share it',
    'source_id': 'the outside dataset the row came from (enforcement sources.source_id: msha, epa_icis_fec, fjc_criminal ...)',
    'enforcement_tier': 'the enforcement classification: criminal, civil_judicial, administrative_penalty, administrative_order, warning, inspection_finding, no_violation_found, other (enforcement_tier_rules)',
    'read_id': 'the model read that made or touched the row (reads.read_id, <what>-<YYYY-MM-DD>)',
    'load_id': 'the script run or derivation that made the row (loads.load_id)',
    'provenance_kind': 'how the row was made: official source, script, model read or hand fix, or several joined with " + " in the order the row passed through them',
    'build_number': 'the build (build_log.build_number)',
    'source_url': 'address of the record at its source (SOURCES.md says, per source, whether it is the record\'s own page or one bulk file)',
    'source_file': 'the file the row was read from',
    'fetched_date': 'the day the source file was fetched',
    'old_id': 'the retired id (never a live id again)', 'new_id': 'the id that replaced it', 'id_kind': 'the kind of id',
    'table_name': 'the table', 'column_name': 'the column',
    'built_at': 'when the build finished', 'what_changed': 'what the build changed, in words', 'row_counts': 'rows per table after the build (JSON)',
    'job': 'recorded build source', 'seconds': 'how long the build ran, in seconds',
    'key': 'the note\'s name', 'value': 'the note',
    'script': 'the script that ran', 'inputs': 'the files it read, each with its SHA-256 (JSON)',
    'is_per_row': 'true where the rows carry provenance_kind with read_id or load_id; false where one table_sources row covers every row',
    'note': 'a note in words', 'why': 'why, in words', 'reason': 'the reason, in words', 'basis': 'what the row rests on',
    'quote': 'the words of the source text the row rests on', 'position': 'order within its parent, from 1', 'seq': 'order within its parent, from 1',
    'label': 'short display label', 'heading': 'the heading as printed', 'evidence': 'quote or note that supports the row',
    'fiscal_year': 'the federal fiscal year (October to September) the source files the row under',
    'calendar_year': 'the calendar year', 'docket_year': 'the year in the case number', 'report_year': 'the year of the report the row was read from',
    'report_page': 'the page of the report the row was read from',
    'model': 'the model that read (haiku, sonnet, opus, gpt, or manual review)', 'interface': 'how the model was run (CLI, API, cloud job)',
    'effort': 'the reasoning effort setting of the read', 'read_date': 'the day the read ran', 'what_it_read': 'what the read read, in words',
    'prompt_file': 'the instructions file of the read', 'prompt_sha256': 'SHA-256 of the instructions file',
    'pack_builder': 'the script that built the packs the model read', 'pack_builder_sha256': 'SHA-256 of that script',
    'answers_file': 'the file of the model\'s answers', 'answers_sha256': 'SHA-256 of the answers file', 'scope': 'what the read covered, in words',
    'n_items_read': 'items the read read', 'grading': 'how the read was graded or checked', 'status': 'the status, in words',
    'kind': 'the kind of row',
    'method': 'how the record was derived',
    'route': 'how the link was made', 'confidence': 'high, medium or low',
    'cite': 'the cite as written', 'title': 'the title as printed', 'description': 'the description the source gives',
    'details': 'JSON of the loader\'s fields that have no column of their own',
    'dataset': 'the agency\'s dataset the row came from', 'native_id': 'the id the agency gives the record',
    'state': 'U.S. state or territory as printed (two-letter code where the source uses one)', 'country': 'country as printed',
    'city': 'city as printed', 'region': 'the agency\'s region as printed',
    'case_number': 'the case number as the agency prints it', 'docket': 'the docket number as printed',
    'outcome': 'how the matter ended, as the source words it', 'disposition': 'the disposition as the source words it',
    'respondent_name': 'the respondent as the source prints it',
    'url': 'official address', 'sha256': 'SHA-256 of the file bytes',
}

_WORDS = {'usd': 'U.S. dollars', 'cfr': 'CFR', 'usc': 'U.S. Code', 'fr': 'Federal Register', 'fjc': 'FJC', 'id': 'id', 'ids': 'ids',
          'doj': 'Justice Department', 'nps': 'National Park Service', 'url': 'address', 'urls': 'addresses'}


def words(s):
    return ' '.join(_WORDS.get(w, w) for w in s.split('_'))


def pattern_meaning(col):


    c = col
    if c == "action_number":
        return "action number within this download. Use `action_id` to join across releases"
    m = re.fullmatch(r'(.+)_date_precision', c)
    if m:
        return f'how much of {m.group(1)}_date the source gives: day, month or year (a month or year is stored as its first day)'
    m = re.fullmatch(r'n_(.+)', c)
    if m:
        return f'number of {words(m.group(1))}'
    m = re.fullmatch(r'(.+)_usd', c)
    if m:
        return f'{words(m.group(1))}, in U.S. dollars'
    m = re.fullmatch(r'(.+)_date', c)
    if m:
        return f'the {words(m.group(1))} date'
    m = re.fullmatch(r'(.+)_at', c)
    if m:
        return f'when (date and time): {words(m.group(1))}'
    m = re.fullmatch(r'(is|has|in)_(.+)', c)
    if m:
        return f'flag: {"in " if m.group(1) == "in" else ""}{words(m.group(2))} (true or false; NULL where unknown)'
    m = re.fullmatch(r'(.+)_printed', c)
    if m:
        return f'{words(m.group(1))} as the source printed it (evidence, beside the id it resolves to where there is one)'
    m = re.fullmatch(r'(.+)_raw', c)
    if m:
        return f'{words(m.group(1))} as the source text has it, verbatim'
    m = re.fullmatch(r'(.+)_(statute|cfr_section|cfr_part|paragraph|tier|case|action|document|agency|place_rule)_ids?', c)
    if m:
        base = DICTIONARY.get(f'{m.group(2)}_id', '').split(' (home')[0]
        many = c.endswith('_ids')
        return f'{words(m.group(1))}: {"list of " if many else ""}{base}'
    m = re.fullmatch(r'(.+)_ids', c)
    if m:
        return f'list of {words(m.group(1))} ids'
    m = re.fullmatch(r'(.+)_sha256', c)
    if m:
        return f'SHA-256 of the {words(m.group(1))}'
    m = re.fullmatch(r'(.+)_urls?', c)
    if m:
        return f'address of the {words(m.group(1))}'
    m = re.fullmatch(r'(.+)_(file|path)', c)
    if m:
        return f'path of the {words(m.group(1))} file'
    m = re.fullmatch(r'(.+)_(note|notes)', c)
    if m:
        return f'note on the {words(m.group(1))}'
    m = re.fullmatch(r'(.+)_(year)', c)
    if m:
        return f'the {words(m.group(1))} year'
    return ''


TABLES = {'rules': {}, 'reference': {}, 'enforcement': {}}


BASES = {
    'rules': {
        'flat_penalty_tiers': [('rules', 'penalty_tiers'), ('rules', 'penalty_grades'), ('rules', 'penalty_offenses'), ('rules', 'penalty_sections')],
        'flat_penalty_steps': [('rules', 'penalty_steps'), ('rules', 'penalty_grades'), ('rules', 'penalty_ladders'), ('rules', 'penalty_tiers')],
        'penalty_tier_fines': [('rules', 'penalty_fine_schedules'), ('rules', 'penalty_grades'), ('rules', 'penalty_tiers')],
        'penalty_tier_limits': [('rules', 'penalty_limits')],
        'penalty_tier_targets': [('rules', 'penalty_targets'), ('rules', 'penalty_tiers')],
        'regulation_reaches': [('rules', 'penalty_targets'), ('rules', 'penalty_scope_sections'), ('rules', 'grant_unit_checks')],
    },
    'reference': {
        'agency_parent_links': [('reference', 'agency_parents')],
        'designations_with_lists': [('reference', 'designations'), ('reference', 'designation_lists')],
    },
    'enforcement': {
        'agencies': [('reference', 'agencies')], 'agency_aliases': [('reference', 'agency_aliases')],
        'agency_parent_links': [('reference', 'agency_parents')],
        'cfr_chapter_agencies': [('reference', 'cfr_chapter_agencies')], 'rule_versions': [('rules', 'rule_versions')],
        'tiered_agency_actions': [('enforcement', 'agency_actions'), ('enforcement', 'enforcement_tier_rules')],
        'event_primary_agency_actions': [('enforcement', 'tiered_agency_actions'), ('enforcement', 'agency_actions')],
        'named_agency_actions': [('enforcement', 'tiered_agency_actions'), ('enforcement', 'agency_actions'), ('reference', 'agencies')],
        'named_agency_coverages': [('enforcement', 'agency_coverages'), ('reference', 'agencies')],
        'tiered_cases': [('enforcement', 'cases'), ('enforcement', 'enforcement_tier_rules')],
        'tiered_documents': [('enforcement', 'documents'), ('enforcement', 'document_kinds'), ('enforcement', 'enforcement_tier_rules')],
        'charge_statutes': [('enforcement', 'statute_key_penalties'), ('enforcement', 'charges')],
        'charge_penalty_tiers': [('enforcement', 'statute_key_tiers'), ('enforcement', 'rule_penalty_tiers'), ('enforcement', 'charges')],
        'charge_cites_not_in_rules': [('enforcement', 'cited_ids_not_in_rules'), ('enforcement', 'charges')],
        'rule_penalty_sections': [('enforcement', 'rule_penalty_tiers')],
        'section_penalty_regimes': [('enforcement', 'rule_penalty_sections')],
        'rule_statute_chains': [('rules', 'regulation_reaches'), ('rules', 'penalty_targets')],
        'link_level_rule_enforcement_counts': [('enforcement', 'charges')],
        'section_rule_enforcement_counts': [('enforcement', 'charges'), ('enforcement', 'source_coverage_years')],
        'source_summaries': [('enforcement', 'sources')],
        'benchmark_coverages': [('enforcement', 'enforcement_benchmarks'), ('enforcement', 'enforcement_coverage_matches')],
        'tier_benchmark_coverages': [('enforcement', 'benchmark_coverages'), ('enforcement', 'enforcement_coverage_matches')],
        'count_groups': [('enforcement', 'charges')], 'offense_groups': [('enforcement', 'charges')],
    },
}


def _add(kind, table, desc=None, **cols):
    d, c = TABLES[kind].get(table, (None, {}))
    TABLES[kind][table] = (desc or d, {**c, **cols})


_add('rules', 'acts',
     law_kind_detail='for a session law, the loader\'s words for what kind of law it is', congress='the Congress that passed a Public Law (NULL for a session law)',
     law_number='the Public Law number within its Congress (NULL for a session law)', chapter='the session-law chapter or section designation (s2, ch152); NULL for a Public Law',
     statutes_at_large_cite='the first Statutes at Large page the Code cites for the law (83 Stat. 144)',
     statutes_at_large_cites='every Statutes at Large page the Code cites for the law (LIST)',
     govinfo_link='a GovInfo link to the law, or the recorded reason a link is absent')
_add('rules', 'cfr_incorporations', standard_id='the standard incorporated (incorporated_standards.standard_id, us:ibr:<12 hex characters>)')
_add('rules', 'cfr_section_changes',
     node_level='the level of the CFR unit when the note or LSA entry sits above the section (part, subpart, subchapter); NULL for a section',
     verb='what the document did to the unit: original (the text first published), added, amended, revised, redesignated, removed ...; amendment_published_link for an LSA row that names no verb',
     note_seq='order of the citation within a source note that names several documents for one unit',
     note_level='the level of the unit whose source note printed the cite (part, subpart, section, subject_group)',
     inherited_from_cfr_node_id='where the section takes the cite from a source note printed higher up: the level that printed it (part, subpart, subject_group)',
     section_state='no_text or reserved, when the CFR unit has no text of its own',
     parse='full when every cite of the source note was read; partial when some text of the note could not be parsed',
     correction_outcome='corrected when a printed cite was misprinted and the page or date was corrected',
     correction_basis='how the correction was found (same cite elsewhere, page range)',
     checks='the checks a printed cite failed (LIST), for example the volume and printed date disagree',
     lsa_document_confidence='LSA rows: high, medium or low, how surely the page the LSA cites was matched to its Federal Register document')
_add('rules', 'fr_documents',
     lookup_reason='why the lookup chose the document it did, or found none (the page falls between documents, the page holds parts of several documents ...)',
     document_number='the Federal Register document number (98-28956, E9-23022), from the federalregister.gov index (1994 on) or, for 1936-1993, from the FR Doc line of the scanned issue (OCR: the page range is the checked field)',
     doc_type='Rule, Proposed Rule, Notice, Presidential Document or Uncategorized Document (API); the scan index of 1936-1993 also gives Correction and Sunshine Act Meeting',
     start_page='the first page of the document', end_page='the last page of the document',
     citation='the Federal Register citation of the document (74 FR 19416)',
     proposed_rule_dates='the publication dates of the proposed rules the document answers (LIST)',
     match_basis='how the cited page was matched to the document (date and page range, the LSA page index with page range and CFR part ...; govinfo issue scan: page range + section mentioned ... for 1936-1993 source-note pages, lsa page index: govinfo issue scan: ... for 1986-1993 pages only the LSA compilation cites)',
     lookup_confidence='high, medium or low')
_add('rules', 'incorporated_standards',
     fingerprint='hash of the standard\'s normalized title, publisher and edition, used to fold the same standard cited in several sections into one row',
     publisher='who publishes the standard (ASTM, NFPA, AASHTO, a federal body ...)', edition='the edition, year or revision as the CFR text gives it',
     free_access='whether and how the standard can be read free: government_free, free_read_only_reading_room, free_read_only_registration, free_portal_unverified, none found ...',
     free_access_source='the page that shows the free access',
     obtain_from='where the CFR says the standard can be obtained (publisher name and address)',
     found_in='where the CFR names it: inline (in the section text), list (in the part\'s incorporation-by-reference list), list_nouses (in the list but no section cites it)',
     free_access_evidence='what was fetched to judge free access, with the HTTP status')
_add('rules', 'penalty_enhancements', reader='the model whose read gave the row (opus, astra; reads says which read)')
_add('rules', 'penalty_fine_schedules', offense_class='the offense class of 18 U.S.C. 3559(a) the fine applies to (Class A felony ... infraction)')
_add('rules', 'penalty_offense_classes', offense_class='the offense class (Class A felony to infraction)')
_add('rules', 'reads', provenance='source documentation for the read')
_add('rules', 'regulation_reaches',
     precision_rank='1 (most exact) to 7: how exactly the CFR part\'s authority line cites the grant statute (an own note, a cite of the section, a parallel table, down to a chapter or "et seq." cite)',
     precision='the words of precision_rank (own_note_section, section_confirmed_by_parallel_table, general_part_line_section_has_own_note, chapter ...)',
     is_pair_check_yes='the grant check on this (target, grant) pair: true yes, false no, NULL unclear or not checked',
     unit_check='yes, no or unclear: the chapter-wide grant answer (grant_unit_checks); NULL where not checked',
     is_subject_matched='for a target in reach_subject_terms: whether its subject words (or, for a wide scope, the grant heading words) meet the CFR section, subpart or part heading words; NULL for a target with no subject limit',
     reach_rank='1 exact cite, 2 place definition, general rulemaking, order in the CFR or agency statement, 3 grant check yes, 4 broad cite within the grants (settled); 5 exact cite whose subject did not match or whose named subsection is not shown, 6 broad cite (range, et seq., chapter), 7 part line or note cite (unsettled); 8 disputed (the prohibition read answered no or unclear on this script-made link on a section with a duty); 9 excluded',
     penalty_kind='criminal or civil: whether the target belongs to a criminal penalty (an offense or section of the penalty map) or to a civil penalty or pointer of the civil read',
     reach_basis='the reason for reach_status and reach_rank in words (exact cite, exact cite (statute route), place definition, general rulemaking, order in the CFR, agency statement, grant check yes, broad cite within the grants, subject not matched, subsection not shown, other subsection cited, document duty not shown, broad cite, part line, note cite, grant check no, agency says not issued under the subsection, false representation about the rules; the section imposes no duty (model read), disputed)')
_add('rules', 'restriction_type_sections', link_route='how the link was made: type_section (the CFR section the restriction type is read under)')
_add('rules', 'rule_versions', editions_merged='the annual editions whose text was the same and is held once in this row (LIST of years)')
_add('rules', 'usc_amendments', inserted='the words the note says the law inserted (JSON list)', struck_out='the words the note says the law struck out (JSON list)')
_add('rules', 'flat_penalty_tiers', is_fact_keyed='true when the tier\'s rungs are equal alternatives keyed to a fact (penalty_fact_rungs): max_term and offense_class are then the range over its rungs and max_term_days is NULL',
     max_term_days_low='the lowest maximum (days) over the tier\'s rungs (a fact-keyed tier) or its maximum', max_term_days_high='the highest maximum (days) likewise',
     grade_levels='felony, misdemeanor, infraction, or several joined by "or" for a fact-keyed tier whose rungs differ')
_add('rules', 'flat_penalty_steps', step='the step number within the ladder',
     circumstance='what kind of circumstance raises the step (death, weapon, place, amount, other ...)', condition='the circumstance as the text states it',
     max_term='the most prison time at this step, in words', max_term_days='the most prison time at this step, in days (NULL where not a number)',
     min_term='the least prison time at this step, in words', min_term_days='the least prison time at this step, in days', fine='the fine at this step, in words',
     offense_class='the offense class of 18 U.S.C. 3559(a) the step\'s maximum term falls in',
     fine_basis='where the fine comes from: amount (the section states one), schedule (18 U.S.C. 3571 by class), as read, none stated')
_add('rules', 'flat_penalty_tiers', paragraphs='the paragraphs of the section the tier covers, as the read wrote them (LIST)',
     act_quote='the words that state the forbidden act',
     max_term='the most prison time, in words (the grade\'s, else the offense\'s, else the section\'s)', max_term_days='the most prison time in days (NULL where not a number)',
     min_term='the least prison time, in words', min_term_days='the least prison time in days', fine='the fine, in words',
     term_basis='where the term comes from when the section does not state it', term_quote='the words that state the punishment',
     mental_state='the mental state the tier requires (willful, knowing, negligent, none stated ...)',
     alternatives='other mental states the text allows, each with its words (LIST)', further_intent='an intent beyond the act the text requires, in its words',
     knowledge_of_law='whether the government must prove the person knew the law (none, specific (Cheek), not settled ...)',
     purpose_required='whether a purpose is required, where settled', mental_state_quote='the words that state the mental state',
     pending='what the read could not settle and why (another section not in the database ...)',
     lower_rung_of='for a lesser-included tier: the section of the higher tier, as printed', lower_rung_of_tier='for a lesser-included tier: the higher tier (tier_id)',
     reader='the model whose read gave the tier (opus, astra)', offense_class='the offense class of 18 U.S.C. 3559(a) the maximum term falls in',
     offense_class_rule='how the class was set (the section\'s own letter grade, the maximum term, or why there is none)',
     fine_basis='where the fine comes from: amount, schedule, as read, none stated', base_grade_id='the grade the tier\'s values come from (penalty_grades)')
_add('rules', 'penalty_tier_fines', fine='the fine, in words', fine_basis='where the fine comes from: amount, schedule, schedule or amount, as read, none stated',
     offense_class='the offense class of 18 U.S.C. 3559(a)',
     alternative='the alternative fine of 18 U.S.C. 3571(d) (twice the gross gain or loss), where the schedule applies')
_add('rules', 'penalty_tier_fines', fine_stated_usd='the printed fine for a person in dollars (fine_max_usd, or the largest figure an "as read" fine prints for a person)',
     fine_3571_individual_usd='the most a person can be fined: the greater of the printed amount and the 18 U.S.C. 3571 amount for the class; the printed amount where fine_3571_rule says 3571 does not apply',
     fine_3571_organization_usd='the same for an organization (3571(c)); null where 3571 does not apply', fine_3571_rule='how the 3571 maximum was set, or why the printed amount stands')
_add('rules', 'prohibition_sections', duty_kind_provisional='on a crime rule with no counted item, the provisional script call: no duty, pointer (a duty stated by pointing elsewhere) or missed duty (a duty the read did not list); used by no count',
     duty_kind_basis='the rule and the words that decided duty_kind_provisional')
_add('rules', 'regulation_stated_penalties', mental_state='the mental state the penalty words state', mental_state_quote='the words it rests on')
_add('rules', 'federal_crime_sections', top_tier_id='the reaching tier with the heaviest base term: life first, then the longest term, then the largest fine. Null on U.S. Code rows',
     top_step_max_term_days='the longest term after a prior conviction among the reaching tiers, in days')
_add('rules', 'federal_crime_sections', offense_class='worst case: the class the rule\'s laws allow at most, over every reaching tier, including tiers that add an intent, knowing endangerment or a death or injury (21 U.S.C. 333(a)(2) reaches what 333(a)(1) reaches); USC rows: the crime read\'s class, else the class printed in the law, else the penalty pointer followed (offense_class_basis)',
     offense_class_basis='where offense_class comes from: reaching tiers (CFR); the crime read, class printed in the law, or penalty pointer followed (USC)',
     class_first_violation='first violation: the class of a plain first violation, from the reaching tiers that add no element beyond the violation (penalty_tier_first_violations); null when every reaching tier adds one (first_violation_note) and on USC rows',
     max_term_days_first_violation='the longest term among those plain first-violation tiers, in days', first_violation_note='why a rule has no first-violation class (the element every reaching tier needs), or why a USC row is not graded')
_add('rules', 'penalty_tier_first_violations', tier_id='the tier', extra_element='the element the tier adds beyond a plain first violation: knowing endangerment, a result (death or injury), a prior conviction, a further intent or purpose; the wording comes from the tier\'s act and mental-state quotes. Null for a plain tier',
     further_intent_or_purpose='the further intent or purpose words, where the tier has them')
_add('rules', 'penalty_tier_fines', fine_per_unit='the unit a fine is stated per (day, violation), so a page can say "$50,000 a day"; null for a fine stated once')
_add('enforcement', 'opinion_links', match_basis='how the opinion identifies the cited law', mention_location='where the opinion names it',
     link_strength='whether the cited law is central to the link or a passing mention', holding_or_dicta_as_read='the distinction between holdings and other mentions in the original reading')
_add('enforcement', 'dropped_opinion_links', drop_reason='why a link was excluded (the opinion lacks the law title or the opinion text is unavailable)')
_add('rules', 'section_civil_summaries', civil_imposed_by='who imposes the fine: either, agency assessment, civil action or not stated, from the civil penalties that reach the rule',
     n_civil_penalties='how many civil penalties reach the rule', civil_penalty_ids='those penalties', civil_statute_ids='their statutes',
     max_usd_per_violation='the highest stated maximum (or lesser-of ceiling) per violation among them', is_uncapped_per_violation='whether one of them has no fixed cap per violation',
     max_usd_per_day='the same per day', is_uncapped_per_day='the same per day', max_usd_per_violation_per_day='the same per violation per day',
     is_uncapped_per_violation_per_day='the same per violation per day', max_usd_total='the same for a total', is_uncapped_total='the same for a total',
     max_usd_as_printed='the same where the basis is as printed', is_uncapped_as_printed='the same where the basis is as printed')
_add('rules', 'section_civil_penalties', reach_via='how the penalty reaches the rule: its own target, or through a civil pointer', target_ids='the reaching targets')
_add('rules', 'civil_penalty_amount_bounds', bound_kind='what the stored amount is: stated maximum; no fixed cap; at most the lesser of a figure and a measure; minimum only; formula or not stated',
     ceiling_usd='the stated maximum, or the figure a lesser-of cap cannot pass')
_add('rules', 'crime_rule_duty_kinds', duty_kind='holds a counted duty item, or the provisional script call', n_sections='sections', n_paragraph_items='paragraph-level items', n_acts='acts')
_add('rules', 'penalty_tier_limits', limit_kind='what the limit narrows: when, where (lands, waters), who, excludes ...', limit_text='the limit in words',
     covers='the paragraphs of the tier the limit covers', defined_as='the definition the text gives for the limit\'s words', notes='the reader\'s note',
     read='which read gave the row: first read, reach read or reread', reader='the model and interface of the read')
_add('rules', 'penalty_tier_targets',
     owner_level='offense or section: whether the target belongs to one offense of the tier or to the whole section',
     owner_id='the offense (offense_id) or section (statute_id) that owns the target',
     target_kind='what the target is: statute, regulation, whole title, body of law, order, other',
     subsection='the subsection of the target the words name', subject_words='the words that name what is violated', target_text='the target as the text states it',
     role='conduct (violating it is the crime), predicate (it must be violated first) or authorization (it grants the power to issue rules)',
     resolved_by='how the words were turned into sections (the reader\'s words, "issued under" this chapter, a manual fix ...)',
     issued_under_rule='for a regulation target, the rule that settled which grant it is issued under',
     scope_basis='why the scope decision reads the words as it does (a References in Text note, the Code unit as printed ...)',
     instrument_class='for an open target: regulation or general rule, individual instrument, court or investigative process',
     cfr_map='whether and how the target maps into the CFR', issuing_officer='the officer the words say issues the rule or order',
     issuing_agencies='the agencies that officer belongs to (LIST of agency_id)',
     officer_rule='how the officer was found (an Act definition, the President, a model decision with its basis)',
     officer_definition_quote='the definition of the officer, quoted', open_group='for an open target: officer_only, statute_named, court, other',
     other_kind='for an open target of group other: what kind of instrument it is', flags='checks the target failed or notes on it (LIST)',
     target_usc_node_id='a Code unit above the section (chapter, subchapter) when the target is a whole unit')


_add('reference', 'agency_parent_links', 'one row per agency with an established parent in the enforcement database')
_add('reference', 'designations_with_lists', 'one row per designation, with the facts of its list (designation_lists) joined on list_code')
_add('reference', 'build_inputs', path='recorded location of the source input')
_add('reference', 'cfr_chapter_agencies', chapter='the CFR chapter (roman numeral, or a number in a few titles)', subtitle='the CFR subtitle, for a title with no chapters',
     part='the CFR part, where a chapter is split between agencies by part',
     issuer_source='the text the agency assignment rests on (the chapter heading, the Federal Register agency list ...)')
_add('reference', 'designations', list_code='the list (designation_lists): ofac_sdn, bis_entity, bis_denied_persons, bis_unverified, bis_meu, ddtc_debarred',
     list_entry_id='the entry\'s id on its list', entity_type='entity, individual, vessel or aircraft, as the list gives it',
     first_name='an individual\'s given names', last_name='an individual\'s family name', alt_names='other names the list gives (LIST)',
     alt_name_detail='each other name with its type and strength (a.k.a., f.k.a.; strong or weak; JSON)', programs='the sanctions programs the entry is listed under (LIST)',
     country_codes='the countries of the entry\'s addresses, as ISO codes (LIST)', country_names='the same countries, as names (LIST)', addresses='the addresses the list gives (JSON)',
     nationalities='nationalities the list gives (LIST)', citizenships='citizenships the list gives (LIST)',
     dates_of_birth='dates of birth as the list prints them (LIST of text: the list mixes full dates, years and ranges)',
     places_of_birth='places of birth (LIST)', identifiers='identity documents and registration numbers: type, value, country, issue and expiry dates as printed (LIST of records)',
     attributes='other facts the list gives (organization type, gender, website ...; JSON)', vessel_info='call sign, type, flag, tonnage and owner of a listed vessel (JSON)',
     remarks='the list\'s remarks (Linked To ...)', license_requirement='export lists: the license requirement the entry carries', license_policy='export lists: the license review policy',
     federal_register_notice='the Federal Register notices that listed or changed the entry, as printed')
_add('reference', 'place_rules', fingerprint='hash of the rule\'s place, heading and text, used to find the same rule in a later pull')
_add('reference', 'reads', grade_files='the files that hold the read\'s grading (LIST)', grade_results='the grading result in words, or not graded / not recorded', notes='notes on the read')


_E = 'enforcement'
_add(_E, 'action_case_links', 'one row per (agency action, court case) link: an agency action that names the docket of a federal court case',
     link_method='how the docket printed in the action was matched to the case: exact_docket_court_year_type_number, exact_docket_unique_office, docket_number_state_unique ...')
_add(_E, 'action_datasets', action_source_label='the label the loader wrote on the dataset\'s actions (an agency abbreviation, sometimes with the dataset: FDA citations, DOL WHD)')
_add(_E, 'agency_actions',
     case_link_method='how the action was linked to a court case (case_id): the docket matched exactly, an order naming the docket of a litigation release, a DOJ matter number that is not a court docket ...',
     penalty_kind='which money fields the source gives, and so which penalty columns can be filled (proposed_assessed_paid, proposed_and_current, no_money_fields ...; penalty_definitions)',
     penalty_best_basis='which column penalty_best_usd was taken from: assessed, else paid, else proposed',
     case_link_confidence='high or medium, for the links made by name and date rather than docket number')
_add(_E, 'agency_coverage_rollups', dimension='how the rows are grouped: department, kind (the agency\'s mission category) or all',
     share_agencies_agency_data='share of the group\'s agencies with enforcement data of their own (0 to 1)')
_add(_E, 'agency_coverages', coverage='agency data (own enforcement records loaded), court only (only court records reach its rules), none',
     coverage_basis='why the coverage is what it is (own source; court rows cite its rules or name it as the investigating agency; another agency\'s actions cite its rules)')
_add(_E, 'agency_enforcement_paths', path_id='row number of the path (key)')
_add(_E, 'archive_files', 'one row per Internet Archive capture of an agency file this database holds (the files no longer on the agency site): the address, capture time and whether it was loaded',
     series='the source series the capture belongs to (fsis, phmsa, fmcsa ...)')
_add(_E, 'bis_details', 'one row per Bureau of Industry and Security export enforcement order: the order PDF and how many cites were read from it')
_add(_E, 'case_number_schemes', mode='court (one number series for the whole court) or office (each office numbers its own cases)')
_add(_E, 'case_relevance_reasons', 'one row per class of case_relevances: what the class means',
     reason='the class in words', **{'class': 'the class code (A0 charged clause does not reach regulations, A1 regulation clause, A2 ambiguous clause ...)'})
_add(_E, 'case_source_methods', 'one row per way a court case was found in a source (the national case index, the FJC file, PACER): the source and the day it was fetched')
_add(_E, 'case_sources', 'One row for each source record that identifies a court case. Join to cases for the district, filing year, case type and docket number. Use those details and the source office code to find the record in the Federal Judicial Center Integrated Database',
     case_id='Court case identifier. Joins to the case and its docket details',
     source_office='Office code from the Federal Judicial Center record. Some courts number cases across all offices')
_add(_E, 'cite_readings', 'one row per (source, action, cite as printed) whose reading a held source page settles: the statute it names, the supporting quotation and its source')
_add(_E, 'date_corrections', 'one row per (action, date column) whose loaded date no record can hold, set to NULL in agency_actions or charges: the loaded date and the rule (date_before_program, date_after_2030)')
_add(_E, 'caseload_measures', measure='the measure (charged, convicted, sole_fine_only, all_fine_only, conv_unknown ...)')
_add(_E, 'cases', docket_number='the number part of the case number', docket_display='the case number as courts print it (2:15-cv-05890)',
     numbering='court or office: whether the case number is unique within the court or within one office (case_number_schemes)')
_add(_E, 'charge_paragraphs', paragraph_address='the legal address of the paragraph (30 CFR 75.214(a))')
_add(_E, 'charges', source_record_id='the record\'s key in its source (an FJC record key, an EPA violation key ...)',
     disposition_code='the FJC disposition code of the count (court charges)', prison_months='the prison term the FJC record gives for the count, in months',
     probation_months='the probation term the FJC record gives, in months',
     charge_date_kind='which date of the source charge_date is (inspection_date, mur_open_date, findings_end_date, decided (year) ...)',
     case_link_method='how the charge was tied to its court case (source: the source names the case)',
     link_level='how deep the charge reaches into the rules: act, part, section or paragraph (the calculation)',
     link_basis='what link_level rests on: the cite, a part or subpart code, an act column, a family code, other')
_add(_E, 'cpi_annual_averages', 'one row per calendar year: the Consumer Price Index average used to state penalties in one year\'s dollars',
     cpi_u='the CPI-U annual average (Bureau of Labor Statistics, 1982-84 = 100)')
_add(_E, 'cpsc_nov_details', 'one row per Consumer Product Safety Commission letter of advice or notice of violation, as its spreadsheet row gives it',
     sheet_row='the row of the CPSC spreadsheet', product_name='the product as printed', model_number='the product model number as printed',
     action_requested='what the commission asked the firm to do (stop sale and correct, recall, seize, a CFR cite ...)', firm_country='the firm\'s country as printed')
_add(_E, 'document_agencies', code='the code of the agency named in the document (document_agency_codes)')
_add(_E, 'document_agency_codes', 'one row per code of an investigating or prosecuting agency named in Justice Department press releases, with its level and agency',
     code='the code (ATF, DCIS, EPA-OIG ...)', level='department or agency')
_add(_E, 'document_kinds', 'one row per kind of document (press_release, court_filing, opinion, docket) and the outside dataset it comes from', document_kind='the kind of document')
_add(_E, 'documents', court_level='supreme, appellate or district, for court documents')
_add(_E, 'document_cases', n_candidates='how many candidate cases an untied LIONS matter has (NULL when the matter is tied, and for other sources)')
_add(_E, 'unresolved_case_candidates', 'one row per candidate case of a LIONS matter not tied to a case, kept only where five or fewer candidates remain',
     document_id='the LIONS matter (a usao_matter document)', case_id='a candidate case',
     basis='why the case is a candidate: printed_court_number, fjc_same_court_day or courtlistener_same_court_day')
_add(_E, 'source_discrepancies', 'one row per case, field and pair of sources that disagree on it',
     case_id='the case', field='what the sources disagree on: statute_id (a statute charged in one source only) or n_defendants',
     source_a='the first source (fjc_criminal, eousa_lions ...)', source_b='the second source (eousa_lions, doj_press_releases, courtlistener_recap ...)',
     statute_id='the statute charged in one source only (field statute_id)', n_defendants_a='the defendant count in source_a (field n_defendants)',
     n_defendants_b='the defendant count in source_b (field n_defendants)')
TABLES[_E]['source_discrepancies'][1]['kind'] = 'charged_in_a_only, charged_in_b_only or differs'
_add(_E, 'provision_case_counts', 'one row per statute or CFR section cited in a charge, with its case counts',
     provision_kind='statute or cfr_section', provision_id='the rules-database id of the statute or CFR section',
     n_cases='cases with a charge citing it', n_offenses='charge rows citing it',
     n_lions_matters_not_tied='LIONS matters citing it that are not tied to a case', n_releases_not_tied='press releases citing it that are not tied to a case',
     n_other_documents_not_tied='other documents citing it that are not tied to a case')
_add(_E, 'document_kinds', document_kind='the kind of document (usao_matter: a LIONS criminal matter of the EOUSA caseload data)')
_add(_E, 'ed_clery_documents', 'one row per Department of Education Clery Act fine document (letter, decision, settlement) on the list of 10/26/26',
     document_title='the title as the list prints it')
_add(_E, 'enforcement_tier_rules',
     record_type='the action type, case type or document kind the rule is for, as the source names it',
     record_stage='the stage of the record the rule is for, where the source gives one (complaint, dismissed, civil ...)',
     penalty_test='which money columns must be above zero for enforcement_tier_with_penalty to apply',
     tier_basis='agency definition (the agency\'s own definition of the instrument was found and quoted), house rule, or house rule with no agency definition found',
     tier_reason='why the instrument gets its tier, in words', instrument_key='the instrument, <source>:<instrument> (cftc:criminal_information, epa:sdwa_violation)',
     is_tier_settled='true where the tier follows from the definition without judgment', source_term='the agency\'s own name for the instrument',
     source_document='the document the definition is quoted from (a CFR section, a manual, a page)', source_definition_note='a note on the definition')
_add(_E, 'entities', entity_name='the organization\'s name as most of its records print it', entity_type='firm_or_facility or vessel',
     agency_names='the agencies whose records name the entity (LIST)')
_add(_E, 'entity_identifiers', id_system='the identifier system (fmcsa_dot_number, epa_rcra_handler_id, imo_number, fdic_cert ...)', id_value='the identifier',
     source_agency='the agency whose records carry it')
_add(_E, 'epa_case_details', 'one row per EPA enforcement case (ICIS federal enforcement and compliance data): the case fields the shared tables do not hold',
     activity_type_code='the ICIS activity type: AFR (administrative formal) or JDC (judicial)',
     doj_docket_kind='what the DOJ docket field holds: a court docket, a DOJ matter number, other or none', regional_docket='the EPA regional docket number')
_add(_E, 'epa_law_section_crosswalks', statute_code='the EPA law code (FIFRA, CAA, RCRA ...)', law_section_code='the EPA section code as ICIS prints it',
     law_section_description='the description ICIS gives', usc_title='the U.S. Code title the section maps to', usc_section='the U.S. Code section',
     usc_sub='the subsection', crosswalk_rule='the rule that made the mapping (cercla_9500+n, fifra_136+letter, rcra_ust_table, rcra_section_not_mapped ...)')
_add(_E, 'event_group_members', member_kind='what kind of row the member is (agency action, document, case_index, an FDA letter list row ...)',
     member_id='the member row\'s id', member_source='the source file or report the member row came from', rule='the rule that grouped the rows (noaa_same_case_number, fda_letter_list_to_api ...)')
_add(_E, 'fda_warning_letter_subjects', 'one row per (FDA warning letter, subject term): the subjects the letter list prints, with the statute each points to',
     letter_id='the letter (fda_warning_letters.letter_id)', subject_term='one subject term of the letter', product_class='tobacco, food or drug_or_device')
_add(_E, 'fda_warning_letters', 'one row per FDA warning letter on the FDA list, with its match to the FDA compliance actions',
     letter_id='surrogate id of the letter, in the order of its list key', company='the company as the list prints it', issuing_office='the FDA office that issued the letter',
     subject='the subject line', match_level='how the letter was matched to compliance actions (name and issue date, fuzzy name within 3 days, unmatched ...)',
     product_class='tobacco, food, drug_or_device or unresolved')
_add(_E, 'fdic_orders', 'one row per FDIC enforcement decision or order on orders.fdic.gov',
     order_title='the order\'s title', category='the FDIC category', action_type='the FDIC action type', role='not an enforcement act (a termination, withdrawal, dismissal or modification); NULL otherwise',
     dockets='the FDIC docket numbers (LIST)', docket_suffixes='the docket suffixes, which name the statute section (b, e, k ...)', bank_name='the bank as printed',
     bank_city='the bank\'s city', bank_state='the bank\'s state as printed', fdic_cert_numbers='FDIC certificate numbers of the banks (LIST)',
     pdf_http_status='the HTTP status of the order file when fetched (0: no answer)', pdf_kind='pdf or html/text')
_add(_E, 'fec_mur_details', 'one row per Federal Election Commission Matter Under Review: the fields the shared tables do not hold', mur_type='archived or current')
_add(_E, 'fec_mur_respondents', 'one row per (Matter Under Review, respondent) from the openFEC legal search')
_add(_E, 'ferc_actions', 'one row per Federal Energy Regulatory Commission civil penalty action on its enforcement list',
     action_key='the docket or order cite that keys the action', subject='who the action is against', order_cites='the FERC orders cited (LIST)',
     sanctions_text='the sanctions as the list words them', penalty_parse='how the dollar figures were read from the sanctions text', findings_text='the findings as the list words them')
_add(_E, 'ferc_cite_bases', 'one row per (FERC action, cited rule or tariff): what the violation rests on', cite_text='the rule, tariff or statute cited, as printed')
_add(_E, 'ferc_procedure_cites', 'one row per (FERC action, procedural cite): cites of procedure rather than of the rule violated', cite_text='the cite as printed')
_add(_E, 'fmcsa_cases', 'one row per Federal Motor Carrier Safety Administration closed enforcement case (the yearly closed-case workbooks)',
     dot_number='the carrier\'s USDOT number', carrier='the carrier as printed', subject_type='who the case is against (Carrier, Shipper, Passenger Carrier, Drug Consortium ...)',
     sheet_row='the row of the workbook')
_add(_E, 'fmcsa_closed_case_summaries', 'one row per (fiscal year, subject type) of FMCSA\'s closed-case summary: cases and amounts as published',
     subject_type='who the cases were against, or Total')
_add(_E, 'fra_case_links', 'one row per (FRA case, CFR part or statute) its violation family points to',
     family_code='the FRA violation family code (HMT, FCS ...)', link_kind='cfr_part or statute')
_add(_E, 'fra_cases', 'one row per Federal Railroad Administration enforcement case in its annual enforcement reports',
     respondent_code='the railroad or respondent code the report prints', respondent_name_source='which legend gave the name (the same year\'s, or another year\'s)',
     family_code='the violation family code', family_name='the violation family name', case_no='the case number as printed (BNSF 2018-312(ROP))',
     comment='the report\'s comment on the case', termination_status='partially terminated, violations terminated or case terminated',
     respondent_code_source='lead (the case\'s own row) or carry (carried from the row above)')
_add(_E, 'fra_family_legends', code='the violation family code', family_name='the family name the legend gives')
_add(_E, 'fra_family_maps', 'one row per FRA violation family: the CFR part and statute it points to', family_code='the violation family code')
_add(_E, 'fra_report_facts', 'one row per figure printed in the FRA annual enforcement reports',
     section='the report section', subsection='the report subsection', subject='the subject of the figure', entity='the railroad or entity the figure is about',
     metric='what is counted', value_kind='count or usd')
_add(_E, 'fra_respondent_legends', code='the respondent code')
_add(_E, 'fsis_admin_actions', 'one row per Food Safety and Inspection Service administrative action against an establishment in the quarterly enforcement reports',
     establishment_number='the establishment number', location='the city and state as printed', establishment_size='large, small or very small',
     basis_marks='the bases the report marks for the action (haccp, sps, ssop, int, inh, other; fsis_basis_codes)',
     first_report_quarter='the first quarterly report that lists the action', last_report_quarter='the last one', report_table='the report table the row is from')
_add(_E, 'fsis_basis_codes', 'one row per basis code of the FSIS reports, with the CFR level it points to',
     basis_code='the code (HACCP, SPS, SSOP, INT, INH ...)', meaning='what it stands for', level='section, part or text: how far the code reaches into the CFR',
     evidence_in_rules_of_practice='where 9 CFR part 500 (the rules of practice) ties the code to sections')
_add(_E, 'fsis_court_actions', 'one row per FSIS civil or criminal court action in the quarterly enforcement reports',
     report_table='the report table', firm='the firm as printed', location='the city and state', summary='the report\'s summary',
     dates_by_event='each event (complaint, order, plea ...) with its dates (JSON)', first_report_quarter='the first report that lists it', last_report_quarter='the last one')
_add(_E, 'fsis_notices', 'one row per FSIS notice of warning or similar notice in the quarterly enforcement reports',
     report_table='the report table', firm='the firm as printed', first_report_quarter='the first report that lists it', last_report_quarter='the last one')
_add(_E, 'fsis_report_facts', 'one row per figure printed in the FSIS quarterly enforcement reports',
     quarter='the fiscal quarter', page='the page', report_table='the table', table_title='the table title', row_label='the row label', column_label='the column label')
_add(_E, 'method_definitions', meaning='what the value means')
_add(_E, 'msha_details', 'one row per Mine Safety and Health Administration citation or order: the MSHA fields the shared tables do not hold',
     mine_state='the mine\'s state', mine_type='Underground, Surface or Facility: the type MSHA\'s file gives the mine today, the same on every citation of every year, so not always its type on the citation date (17 of 28 decided MSHA twin citations checked were at a mine whose type had changed)', coal_metal='C (coal) or M (metal and nonmetal)',
     violator_type='Operator or Contractor', negligence='the negligence MSHA found (NoNegligence to Reckless)', likelihood='the likelihood of injury MSHA found',
     injury_illness='the expected injury (NoLostDays, LostDays, Permanent, Fatal)', assessment_case_number='the assessment case number',
     assessment_type='Regular, Special or Single', assessment_status='the assessment status (Printed, Received, Closed ...)')
_add(_E, 'nhtsa_cite_roles', 'one row per (NHTSA consent order, cite): what role the cite plays in the order',
     paragraphs='the order paragraphs the cite appears in (LIST)', role='duty_described, violation_alleged, authority or performance_context')
_add(_E, 'nhtsa_orders', 'one row per NHTSA consent order held (13 hand-picked)',
     query_number='the NHTSA audit or timeliness query number', recall_numbers='the recalls the order concerns (LIST)', order_date_kind='order_date or press_release_date',
     term='how long the order runs', admission='whether and where the respondent admits the violations', document_kind='order, press release, or both',
     source_files='the files read (LIST)', performance_obligations_brief='the obligations, in brief')
_add(_E, 'noaa_cases', 'one row per NOAA enforcement case (charged or resolved) in its monthly or periodic civil administrative reports',
     stage='charged or resolved', report_period='the report period', vessel='the vessel as printed', respondent_text='the respondent as printed', conduct='the conduct as printed',
     case_group='other case numbers the report merges with this one', also_in_files='other report files that list the case (LIST)')
_add(_E, 'noaa_statute_maps', 'one row per statute name NOAA reports print: the U.S. Code section it maps to',
     statute_named='the act as the reports name it', statute_kind='how the act maps: a prohibited acts section, no single section, no node ...',
     rules_text_start='the start of the section text in the rules database, to check the mapping')
_add(_E, 'nrc_actions', 'one row per Nuclear Regulatory Commission significant enforcement action on its list',
     ea_numbers='the enforcement action numbers (LIST)', category='reactor, materials, individual or non-licensee', facility='the facility', forms='the instruments the action used (LIST)',
     severity='the severity level printed (I to IV)', color='the significance color (white, yellow ...)', letter_http_status='the HTTP status of the letter when fetched',
     letter_accession='the ADAMS accession number of the letter', letter_read_from='the accession the letter text was read from',
     letter_document_types='the ADAMS document types (LIST)', letter_aea_sections='the Atomic Energy Act sections the letter cites (LIST)',
     letter_severity='the severity levels the letter states', letter_color='the colors the letter states', penalty_basis='where the penalty amount was read')
_add(_E, 'nrc_search_actions', 'one row per NRC enforcement action found by the ADAMS search, not on the significant actions list',
     ea_numbers='the enforcement action numbers (LIST)', category='reactor, materials or other, individual', facility='the facility', forms='the instruments (LIST)',
     severity='the severity level', color='the significance color', letter_http_status='the HTTP status of the letter', letter_accession='the ADAMS accession number',
     letter_read_from='the accession read', letter_document_types='the ADAMS document types (LIST)', letter_aea_sections='the Atomic Energy Act sections cited (LIST)',
     letter_severity='the severity the letter states', letter_color='the color the letter states', penalty_basis='where the penalty amount was read',
     document_kind='nov, nov_pcp (with proposed civil penalty), order_cp, confirmatory ...', other_letters_same_ea='other letters of the same action', read_scope='how much of the letter was read')
_add(_E, 'ofac_details', 'one row per Office of Foreign Assets Control enforcement action: the action document and how many cites were read from it')
_add(_E, 'opinion_links', link_route='which read made the link: caselaw_holding, caselaw_candidate, cited_in_criminal_opinion, site_panel',
     link_kind='what the opinion does with the provision: crime, mental state, challenge, cited', target_kind='statute or rule',
     holding='the holding as the read summed it up', relevance='core, incidental or none', challenge_type='the kind of challenge, where the opinion rules on one',
     holding_or_dicta='holding, dicta or description of the charge', question='the read question the row answers (a_crime, b_mens_rea, d_cfr_litigated, e_challenge)',
     read_stage='which state of the read the row is from (after_triage, after_fixups)', printed_with_link='the neutral publisher address, caption and citation with private names withheld, publication status, year and court',
     evidence_kind='whether a reading identified a holding, a citation near charging language or another opinion link')
_add(_E, 'opinion_panels', panel_key='the printed statute or CFR citation that identifies the group of opinions', coverage='strong, thin or none: how well the opinions cover it')
_add(_E, 'opinions', caption='the published case caption with private parties’ names withheld',
     cite_printed='the opinion citation with private names withheld and the reporter locator retained where available',
     docket_printed='the court docket where the source records one', court_level='supreme, appellate or district')
_add(_E, 'penalty_definitions', action_source_label='the loader label of the source', dataset_prefix='the dataset the definition is for',
     meaning='what the penalty column means for that source', penalty_kind='the penalty kind (agency_actions.penalty_kind)')
_add(_E, 'penalty_owners', owner_id='the offense (offense_id) or section (statute_id) that owns a penalty target', owner_level='offense or section')
_add(_E, 'phmsa_cases', 'one row per Pipeline and Hazardous Materials Safety Administration pipeline enforcement case',
     cpf_number='the CPF case number', phmsa_operator_id='the operator id', operator_name='the operator as printed', operator_searchable_name='the operator name PHMSA indexes',
     pipeline_type='the pipeline type', how_discovered='how the violation was found (inspection program, incident ...)', notice_actions='the notices issued (LIST: CO, CP, WI, LOC ...)',
     violation_category='the violation categories', case_status='OPEN or CLOSED', latest_order_type='the latest order', basis_for_penalty_reduction='why a penalty was reduced',
     report_type='the incident report type, where the case follows one', report_number='the incident report number', wms_activity_seq='the case\'s activity number in PHMSA\'s case system',
     data_source='the PHMSA system the row came from')
_add(_E, 'phmsa_hazmat_cases', 'one row per PHMSA hazardous materials civil penalty case or ticket in its annual reports',
     case_kind='case or ticket', company='the company as printed', location='the city and state', type_code='the PHMSA case type code', region_code='the PHMSA region code',
     duplicate_of_case_number='where the report prints the case twice: the action id of the first copy')
_add(_E, 'phmsa_hazmat_orders', 'one row per PHMSA hazardous materials order file (final, compromise and appeal decisions) held', order_type='Final Orders, Compromise Orders or Decisions on Appeal')
_add(_E, 'phmsa_hazmat_other_cites', 'one row per (PHMSA hazmat case, cite that is not a CFR section): special permits, approvals, other text', cite_text='the cite as printed')
_add(_E, 'sec_admin_documents', 'one row per document of a Securities and Exchange Commission administrative proceeding (order, opinion, notice)')
_add(_E, 'sec_admin_litigation_links', 'one row per (SEC administrative proceeding, litigation release) that names the same matter')
_add(_E, 'sec_admin_proceedings', first_document_title='the title of the proceeding\'s first document')
_add(_E, 'source_coverage_years', dataset_label='the dataset as the register labels it (agency / dataset)')
_add(_E, 'sources', what_it_is='what the source is, in words', access_route='how it was fetched (bulk file, API or individual source pages)',
     link_cfr_pct='percent of the source\'s charge rows that print a CFR cite whose cite resolves to a rule section with text',
     link_statute_pct='percent of the charge rows that print a U.S. Code cite whose cite resolves to a section with text',
     link_paragraph_pct='percent of the charge rows citing a paragraph or subsection that have a charge_paragraphs row',
     enforcement_kind='what kind of enforcement the source records (civil, administrative, criminal ...)', gaps_left='what the source still lacks, in words',
     deeper_route='a fuller route to the data, where one exists', deeper_how='how that route would be taken',
     action_source_label='the loader label of the source\'s actions', agency_id_role='the role of agency_id: enforcing, prosecuting or data_publisher')
_add(_E, 'statute_caseload_statuses', caseload_status='cases_found, none_found_in_scope or none_found_outside_scope')
_add(_E, 'statute_caseloads', measure='the measure (caseload_measures)')
_add(_E, 'statute_id_respellings', how='same (already spelled as the Code spells it), kept (no Code spelling found), unparsed')
_add(_E, 'tsa_summary_rows', 'one row per case row of the TSA enforcement summary PDFs', violation='the violation as printed')
_add(_E, 'us_party_civil_cases', fjc_district='the FJC district code', docket_number='the number part of the case number', nature_of_suit='the nature-of-suit code',
     disposition_code='the FJC disposition code', amount_received_code='the FJC amount-received code (thousands of dollars; negative codes mean missing)')
_add(_E, 'uscg_deficiencies', 'one row per Coast Guard port state control or inspection deficiency (MISLE)',
     deficiency_id='the deficiency id', misle_activity_id='the MISLE activity (inspection) id', vessel_misle_id='the vessel\'s MISLE id', vessel_name='the vessel name',
     vin='the vessel identification number', vin_type='what kind of number vin is (IMO Number, MMSI Number, Official Number (U.S.), HIN)', vessel_class='the vessel class',
     vessel_type='the vessel type', flag='the flag state', issuing_unit='the Coast Guard unit that issued it', system='the ship system', subsystem='the subsystem',
     component='the component', action_code='the action code', action_text='the action required (rectify before movement, by next port ...)',
     class_document='the classification society of the vessel\'s class document', smc='the issuer of the Safety Management Certificate', issc='the issuer of the International Ship Security Certificate')
for _t in ('build_log', 'database_notes'):
    _add(_E, _t, {'build_log': 'one row per build of the enforcement database (from 2026-10-27; earlier loads are in sources and database_notes)',
                  'database_notes': 'one row per fact about the whole database: when it was built, which rules database it read, the names rule'}[_t])
_add(_E, 'loads', 'one row per script run that fed this build (load_id <what>-<date>)', load_id='the script run')
_add(_E, 'reads', 'one row per model read whose rows the database holds (the read behind enforcement_tier_rules and the two case-law reads behind opinion_links)',
     grade_files='the files that hold the grading (LIST)', grade_results='the grading result in words', notes='notes on the read')
_add(_E, 'table_sources', 'one row per table: how its rows were made (provenance_kind), and the load or read that made them')
_add(_E, 'column_sources', 'one row per (table, column): where the column comes from (official source, script, model read, hand fix) and its load or read')


_add(_E, 'agencies', 'pass-through view of federal_reference.agencies (one row per agency); attach US/federal_reference.duckdb as federal_reference')
_add(_E, 'agency_aliases', 'pass-through view of federal_reference.agency_aliases')
_add(_E, 'agency_parent_links', 'pass-through view of federal_reference.agency_parent_links')
_add(_E, 'cfr_chapter_agencies', 'pass-through view of federal_reference.cfr_chapter_agencies')
_add(_E, 'rule_versions', 'pass-through view of the rules database\'s rule_versions (attach US/federal_rules.duckdb as federal_rules)')
_add(_E, 'benchmark_coverages', 'one row per (benchmark figure, way of counting it): the published count, the count our tables hold, coverage percent and match quality',
     loaded_count='what our tables count for the measure and year', coverage_pct='loaded_count as a percent of n_benchmark',
     benchmark_match_quality='the benchmark row\'s own match quality', benchmark_year_basis='fiscal or calendar: the year the benchmark counts by')
_add(_E, 'benchmark_loaded_counts', 'one row per (coverage match, year): the count our tables hold, made from the SQL in enforcement_coverage_matches',
     match_id='the match (enforcement_coverage_matches)', loaded_count='what our tables count')
_add(_E, 'charge_branches', 'one row per branch of a charge: the path from what was charged to the section that sets the penalty (conduct, regulation, wrapper, forfeiture); over charge_statutes and charges',
     local_order='order of the branch within its charge', branch_kind='conduct, regulation, wrapper or forfeiture')
_add(_E, 'charge_cites_not_in_rules', 'one row per charge citing an id of cited_ids_not_in_rules, with the charge date and whether it predates the removal')
_add(_E, 'charge_penalty_tiers', 'one row per (charge, penalty tier, route) where the charge\'s cite settles the tier; charges joined to statute_key_tiers and rule_penalty_tiers')
_add(_E, 'charge_statutes', 'one row per (charge, U.S. Code section, role): the section as charged (conduct, wrapper, forfeiture) and the penalty sections that punish it (penalty) or whose regulation targets reach its CFR section (regulation)')
_add(_E, 'count_groups', 'one row per count (case, party, statute, CFR section) counted once across sources; over charges',
     source_groups='the kinds of source that hold the count, in order (fjc, release, court_filing, opinion; LIST)')
_add(_E, 'offense_groups', 'one row per offense (case, statute, CFR section) counted once across sources; over charges',
     source_groups='the kinds of source that hold the offense (LIST)')
_add(_E, 'event_primary_agency_actions', 'tiered_agency_actions limited to the primary row of each event (is_event_primary): one row per enforcement event')
_add(_E, 'named_agency_actions', 'tiered_agency_actions with the agency\'s name and short name from federal_reference.agencies', agency_short_name='the agency\'s abbreviation')
_add(_E, 'named_agency_coverages', 'agency_coverages with the agency\'s name, mission category, rollup group and type from federal_reference.agencies')
_add(_E, 'tiered_agency_actions', 'one row per agency action with its enforcement tier from enforcement_tier_rules (the tier with a penalty where a penalty is on file)',
     enforcement_tier_rule='the tier rule that applied (R1 to R8; enforcement_tier_rules.tier_rule)', instrument_key='the instrument (enforcement_tier_rules)',
     respondent_type='individual, organization or unknown (from is_respondent_individual)')
_add(_E, 'tiered_cases', 'one row per court case with its enforcement tier (by case type)', enforcement_tier_rule='the tier rule that applied')
_add(_E, 'tiered_documents', 'one row per document with its enforcement tier (by document kind and stage)', enforcement_tier_rule='the tier rule that applied')
_add(_E, 'link_level_rule_enforcement_counts', 'one row per (CFR section, link level, link basis, source): charges and actions', link_level='section or paragraph', link_basis='what the link level rests on')
_add(_E, 'section_rule_enforcement_counts', 'one row per (CFR section, source): charges and actions linked at section or paragraph level, with the years the source covers')
_add(_E, 'rule_penalty_sections', 'one row per (CFR section, penalty section) a regulation target reaches, with the best reach status; over rule_penalty_tiers')
_add(_E, 'rule_statute_chains', 'one row per (CFR section, penalty target, grant statute): the regulation route with the authority link\'s precision, the grant checks and the reach status; over the rules database\'s regulation_reaches')
_add(_E, 'section_penalty_regimes', 'one row per (CFR section, agency, penalty section whose regulation target reaches it); over rule_penalty_sections and the rules database')
_add(_E, 'source_summaries', 'the columns of sources a reader needs, loaded sources first', enforcement_kind='what kind of enforcement the source records',
     access_route='how it was fetched', link_cfr_pct='CFR link rate (sources)', link_statute_pct='statute link rate (sources)', link_paragraph_pct='paragraph link rate (sources)',
     gaps_left='what the source still lacks', deeper_route='a fuller route to the data', deeper_how='how that route would be taken')
_add(_E, 'tier_benchmark_coverages', 'coverage rolled up by tier, loaded measure kind and year: one block for same-definition matches and one that adds close matches (loose matches and tie-outs left out)',
     loaded_count='what our tables count', coverage_pct='loaded_count as a percent of n_benchmark')
_add(_E, 'charge_doubts', 'one row per charge and kind of doubt about its citation. The definitions describe the checks. Counts can use these rows to report an upper bound',
     charge_id='the charge (charges.charge_id)', doubt_kind='presidio_place_unverified, presidio_code_recoded, presidio_code_outside_district, msha_part_vs_mine_type:<the mine\'s citation mix that year>, occ_cites_frb_rule_of_practice')
_add(_E, 'tier_rungs', None, rung_paragraph='the paragraph the rung\'s own words name ((b)(2) for a step whose condition opens "(b)(2):"; for rung 0 the paragraph of the tier\'s cite), kept only where every rung of the tier names a different paragraph; the view charge_penalty_rungs settles a rung by the subsection a record names through it (8 U.S.C. 1326)')
_add(_E, 'cfr_part_cite_resolutions', 'one row per CFR part some charge cites as a part only and the rules database holds as a part node: whether the citation resolves to one duty section and the reason for the result',
     resolution='one duty section (resolved), several duty sections, no duty section, sections not read, part removed or with no section in force')
_add(_E, 'sec_admin_proceedings', 'one row per Securities and Exchange Commission administrative proceeding (file number): its documents, cites and link to a litigation release')


_OLD_TABLES = ['agency_action', 'case_index', 'case_number_scheme', 'case_relevance', 'case_source', 'magistrate_case_link', 'civil_cases_us_party',
               'action_case_link', 'document_agency', 'document_case', 'entity_identifier', 'statute_id_respelling', 'statute_key_penalty',
               'statute_key_tier', 'rule_penalty_tier', 'rule_penalty_section', 'section_penalty_regime', 'cfr_cite_crosswalk', 'statute_cite_crosswalk',
               'charge_paragraph', 'charge_count', 'cited_id_not_in_rules', 'agency_coverage', 'agency_coverage_rollup', 'agency_enforcement_path',
               'source_register', 'enforcement_coverage_match', 'method_def', 'penalty_def', 'cpi_annual', 'archive_file', 'fda_warning_letter',
               'fdic_order', 'fec_mur_respondent', 'fra_case', 'fra_family_map', 'fsis_basis_code_map', 'nrc_action', 'nrc_search_action',
               'phmsa_hazmat_case', 'sec_admin_document', 'sec_admin_proceeding', 'sec_admin_litigation_link', 'tsa_summary_row', 'uscg_deficiency',
               'charge_statute', 'charge_penalty_tier', 'charge_branch', 'rule_statute_chain', 'rule_version', 'statute_punished_by']
_PUBLISHED = {'case_index': 'cases', 'civil_cases_us_party': 'us_party_civil_cases', 'statute_key_penalty': 'statute_key_penalties',
              'source_register': 'sources', 'method_def': 'method_definitions', 'penalty_def': 'penalty_definitions', 'cpi_annual': 'cpi_annual_averages',
              'fsis_basis_code_map': 'fsis_basis_codes', 'statute_punished_by': 'statute_punishing_sections', 'charge_branch': 'charge_branches',
              'uscg_deficiency': 'uscg_deficiencies', 'entity_identifier': 'entity_identifiers', 'cited_id_not_in_rules': 'cited_ids_not_in_rules',
              'document_agency': 'document_agencies', 'agency_coverage': 'agency_coverages', 'agency_coverage_rollup': 'agency_coverage_rollups'}
OLD_NAMES = [(r'(?<![\w.])' + o + r'(?![\w])', _PUBLISHED.get(o, o + 's')) for o in sorted(_OLD_TABLES, key=len, reverse=True)]
OLD_NAMES += [(r'\b(charge|document|entity)\.(?=[a-z_])', lambda mo: {'charge': 'charges.', 'document': 'documents.', 'entity': 'entities.'}[mo.group(1)]),
              (r'\brule_node_id\b', 'cfr_section_id'), (r'\bcase_uid\b', 'case_id'), (r'\bcfr_raw\b', 'cfr_printed'),
              (r'\bstatute_raw\b', 'statute_printed'), (r'\bletter_key\b', 'letter_id')]
OLD_NAMES += [(r'when in_agency_action\b', 'when the proceeding is an action')]
VALUE_NAMES = {'subject_kind', 'member_kind'}

_add('rules', 'reviewed_statute_penalty_links', 'the penalty tiers and ladder steps behind the four U.S. Code sections the crime read gave no class (26 U.S.C. 5861; 18 U.S.C. 1349; 21 U.S.C. 846 and 963), every underlying condition kept',
     statute_id='the section given a class', penalty_statute_id='the section whose punishment it takes', tier_id='the penalty tier', step='the ladder step; 0 is the base punishment',
     offense_class='the 18 U.S.C. 3559 class of that punishment', max_term_days='its longest term in days', is_life_term='whether it allows life',
     penalty_quote='the words setting the punishment', condition='the act or condition the punishment requires', link_basis='why the penalty applies to the section')
_add('rules', 'reviewed_statute_penalty_summaries', 'one row per section of reviewed_statute_penalty_links: the highest possible punishment (not the sentence for every violation)',
     statute_id='the section', penalty_statute_ids='the sections whose punishments apply', offense_class='the highest possible class', max_term_days='the longest term in days',
     is_life_term='whether any underlying punishment allows life', top_tier_id='the tier of the highest punishment', top_step='its ladder step')

_add(_E, "dropped_opinion_links", document_id="Opinion document identifier. CourtListener opinions use cl-opinion:<opinion id>. FindLaw opinions use opinion:findlaw-<page id>.")
