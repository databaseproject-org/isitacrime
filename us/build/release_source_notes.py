"""Describe the published source coverage and the basis for enforcement categories."""

from us.build.release_lineage import literal
from us.build.loaders.enforcement.source_catalog import SEED


AGENCY_COVERAGE_NOTES = {
    row['source_id']: row['gaps'] for row in SEED
    if row['source_id'] in {'fmcsa_closed_cases', 'phmsa_hazmat_penalty', 'nrc', 'fsis'}
}

SUMMARY_FIELDS = {
    'status': """CASE status
        WHEN 'complete' THEN 'Records available'
        WHEN 'loaded' THEN 'Records available'
        WHEN 'partial' THEN 'Partial coverage'
        WHEN 'aggregates only' THEN 'Published totals only'
        ELSE 'Record coverage unavailable'
    END""",
    'access_route': """(SELECT p.publisher || ' (' || p.url || ')' FROM public_source_notes p
                        WHERE p.source_id = source_summaries.source_id)""",
    'gaps_left': 'CASE ' + ' '.join(
        f'WHEN source_id={literal(source)} THEN {literal(note)}'
        for source, note in AGENCY_COVERAGE_NOTES.items()
    ) + """ WHEN source_id='fra'
        THEN 'The fiscal 2010 annual report contributes ' ||
             (SELECT count(*) FROM federal_enforcement.fra_cases WHERE fiscal_year=2010)::VARCHAR ||
             ' case records. Other years use the records listed by edition.'
        WHEN status='aggregates only' THEN 'The source provides published totals.'
        WHEN status IN ('loaded','complete','partial')
             THEN 'Coverage reflects the records available for the dates shown.'
        ELSE 'Record-level coverage is unavailable for this source.'
    END""",
    'why': """CASE WHEN n_actions_loaded > 0 OR n_charges_loaded > 0
        THEN 'The records describe enforcement events and their reported outcomes.'
        WHEN status='aggregates only' THEN 'Published totals provide a measure of enforcement activity.'
        ELSE 'The source describes the scope of federal enforcement.'
    END""",
    'deeper_route': """(SELECT p.url FROM public_source_notes p
                         WHERE p.source_id = source_summaries.source_id)""",
    'deeper_how': """CASE WHEN pulled_date IS NOT NULL THEN
        'The source was consulted on ' || pulled_date::VARCHAR || '.'
        ELSE 'See the publisher for edition information.'
    END""",
}
CATEGORY_FIELDS = {
    'source_definition_note': """CASE
        WHEN source_url IS NOT NULL AND definition_fetched_date IS NOT NULL THEN
            'See the cited source, consulted on ' || definition_fetched_date::VARCHAR || '.'
        WHEN source_url IS NOT NULL THEN 'See the cited source.'
        WHEN source_definition IS NOT NULL THEN 'The source definition appears with this category.'
    END""",
    'tier_reason': """CASE
        WHEN NOT coalesce(is_tier_settled, false) THEN 'The available source leaves this classification open.'
        WHEN enforcement_tier IS NOT NULL THEN 'The source describes ' ||
            CASE enforcement_tier
                WHEN 'administrative_order' THEN 'an administrative order'
                WHEN 'administrative_penalty' THEN 'an administrative penalty'
                WHEN 'civil_judicial' THEN 'a civil court proceeding'
                WHEN 'criminal' THEN 'a criminal proceeding'
                WHEN 'exclusion_debarment' THEN 'an exclusion or debarment'
                WHEN 'inspection_finding' THEN 'an inspection finding'
                WHEN 'no_violation_found' THEN 'a finding of no violation'
                WHEN 'warning' THEN 'a warning'
                ELSE 'another enforcement category'
            END || '.'
    END""",
}


METHOD_MEANINGS = {
    ('source_coverage_years', 'definition'):
        'Each record describes one source and year. Counts show the months with records and the months the source period covers. The status distinguishes a year with records, a covered year with no records, and a year outside the source period.',
    ('case_sources', 'definition'):
        'Join the case identifier to the court case for the district, filing year, case type and docket number. For Federal Judicial Center records, use the source office code with those details to look up the case in the Integrated Database. Some courts number cases across all offices.',
    ('fec_mur_respondents.is_penalty_counted', 'definition'):
        'The Federal Election Commission repeats an agreement amount on each respondent who conciliated. Count one respondent per distinct amount in the matter. A missing amount has no count flag.',
    ('charges.link_level', 'definition'):
        'The most specific citation in the charge. A regulation citation takes precedence over a statute citation. Levels include paragraph, section, part and Act, with a separate value when there is no link.',
    ('charges.link_basis', 'definition'):
        'The basis can be a printed citation, a mapped source code, a subject line, a reliability standard, a tariff, a permit, a convention or another rule.',
    ('link_map:cfr_method', 'inferred_conduct_rule'):
        'A wording match suggested a regulation section when the record did not cite one.',
    ('link_map:cfr_method', 'removed_inferred_conduct_rule'):
        'A regulation link inferred from a press release’s description was withdrawn.',
    ('statute_cite_crosswalks', 'constructed_not_in_store'):
        'The printed citation supplies a statute identifier even when the corresponding section is unavailable in the rules. The citation crosswalk describes what the records show.',
    ('statute_cite_crosswalks', 'parenthesized_letter_is_section'):
        'Use the letter as part of the section number when the printed section has no subsections and the letter makes a section in the same title. Keep the remaining subsection text.',
    ('cfr_cite_crosswalks', 'lookalike_character'):
        'Read a letter as the digit it resembles when the correction identifies one regulation section. For example, the letter O may be a zero.',
    ('cfr_cite_crosswalks', 'constructed_not_in_store'):
        'The printed citation supplies an identifier even when there is no matching regulation section. The section may have moved or the citation may be wrong.',
    ('cfr_cite_crosswalks', 'presidio_code_recoded_to_park_service'):
        'A Presidio Trust citation outside the federal district containing the Presidio may refer to the equivalent National Park Service rule. The match uses the section number less 100 and at least half the same five-word phrases. A charging document would confirm the inference. The original citation remains available.',
    ('cfr_cite_crosswalks', 'presidio_code_outside_district'):
        'A Presidio Trust citation outside the federal district containing the Presidio has no regulation link if there is no equivalent National Park Service rule. The original citation remains available.',
    ('cfr_cite_crosswalks', 'msha_part_recoded_to_twin'):
        'If the cited mine type differs from the type recorded for that mine, check for the same section number in the other part. The link requires text sharing at least half its five-word phrases and most citations that year using the other part. The original citation remains available.',
    ('document_cases', 'docket_number_office_from_text'):
        'If the court numbers cases by office and the printed docket omits the office, the same docket printed elsewhere in the release supplies the office. The link has high confidence.',
    ('charge_statutes.method', 'penalty_map:two_step_chain'):
        'The charged section supplies a definition or a basis for a violation. Another prohibition uses it in its own terms and supplies the link to a penalty section.',
    ('charge_statutes.method', 'penalty_map:wrapper_object_offense'):
        'An attempt, conspiracy, or charge of aiding or causing an offense can link to the penalty for the underlying offense when the same defendant record identifies it.',
    ('rule_statute_chains.reach_status', 'disputed'):
        'The prohibition review called the link unsupported or unclear for a section that requires or forbids conduct. The link remains disputed pending further review.',
    ('event_group_members', 'shared_court_case'):
        'Actions and documents linked to the same federal case are listed together as separate records.',
    ('document_cases', 'docket_number_court_from_text'):
        'When the printed docket alone does not identify a court, the release names one district and that district has the docket. The link has medium confidence.',
    ('document_cases', 'docket_number_court_from_office'):
        'When the printed docket alone does not identify a court and the release names no single district, the docket in the issuing U.S. Attorney’s district supplies a link with medium confidence.',
    ('document_cases', 'no_court_identified'):
        'The release prints a docket number. Neither the number, the district named in the release, nor the issuing office identifies a matching court.',
    ('charge_statutes.method', 'penalty_map:(none for civil records)'):
        'A civil agency action or a Department of Justice release about a civil case has no link to a criminal penalty or tier through the charged statute. The classification comes from the enforcement categories and the stage from the release.',
    ('charge_statutes.method', 'penalty_map:(none for MSHA citations)'):
        'A civil Mine Safety and Health Administration citation retains its regulation link. The Mine Act citation supplies no criminal penalty link because the record does not establish the willfulness required by 30 U.S.C. 820.',
    ('charge_statutes.method', 'penalty_map:(none for Wage and Hour act-column findings)'):
        'The Wage and Hour Division records the Act for the civil finding. A criminal penalty link requires the willfulness or knowledge specified in the Act, which the finding does not record.',
    ('charge_penalty_rungs.rung_basis', 'settled by the grade of the count (FJC)'):
        'Use the single penalty level in the federal rules whose grade matches the count grade in the Federal Judicial Center criminal case data.',
    ('document_cases', 'docket_number_office_from_division_code'):
        'If the court numbers cases by office and the printed docket omits the office number, link it with medium confidence when the printed division code maps to one office in the supplied court division mapping.',
    ('cfr_cite_crosswalks', 'letter_trimmed'):
        'Use the base section when it is the only matching section in the federal rules. Keep letters in Securities and Exchange Commission rule numbers.',
    ('cfr_cite_crosswalks', 'removed_inferred_conduct_rule'):
        'A regulation link inferred from release wording was withdrawn. The underlying release record is retained.',
    ('cfr_cite_crosswalks', 'part_subpart_code'):
        'The supplied drinking water, hazardous waste and air program crosswalks map the reported Environmental Protection Agency code to a part or subpart of Title 40.',
    ('cfr_cite_crosswalks', 'program_code_part'):
        'The supplied air program crosswalk maps the reported Environmental Protection Agency program to the relevant part of Title 40.',
    ('charge_doubts', 'presidio_place_unverified'):
        'The U.S. Attorney record names a Presidio Trust rule. The record has no linked court case or charging document to confirm the location.',
    ('charge_doubts', 'presidio_code_recoded'):
        'The link to an equivalent National Park Service section is an inference when a U.S. Attorney record comes from outside the federal district that contains the Presidio. A charging document would confirm which rule was cited. The original citation remains available.',
    ('charge_doubts', 'msha_part_vs_mine_type:year_mostly_this_part'):
        'The current agency record gives the mine type. Most of the mine’s citations that year use the cited part, so the current mine type may differ from its type at the time.',
    ('charge_doubts', 'presidio_code_outside_district'):
        'A Presidio Trust citation outside the federal district that contains the Presidio has no regulation link when there is no matching National Park Service section.',
    ('charge_doubts', 'msha_part_vs_mine_type:year_mixed_or_few'):
        'The current agency record gives the mine type. The citations from the year at issue do not establish which of the two provisions with matching wording applies.',
    ('charge_doubts', 'occ_cites_frb_rule_of_practice'):
        'When a Comptroller of the Currency record cites the Federal Reserve rule of practice, check the Comptroller’s corresponding rule against the source document.',
}


def install_source_notes(connection, sources):
    connection.execute('CREATE TEMP TABLE public_source_notes(source_id VARCHAR PRIMARY KEY, publisher VARCHAR, url VARCHAR)')
    connection.executemany(
        'INSERT INTO public_source_notes VALUES (?, ?, ?)',
        [(row['source_id'], row.get('publisher'), row.get('url')) for row in sources],
    )


def method_definition_source(relation):
    return f"""(
        SELECT table_name, method, meaning FROM {relation}
        WHERE NOT (
            starts_with(table_name, 'case_sources.')
            AND split_part(table_name, '.', 2) NOT IN ('case_id', 'method', 'source_office')
        ) AND NOT (table_name = 'case_sources' AND method = 'definition')
        UNION ALL SELECT 'case_sources', 'definition', NULL
    ) AS published_methods"""


def source_note_projection(table, column):
    if table == 'source_summaries':
        return SUMMARY_FIELDS.get(column)
    if table == 'enforcement_tier_rules':
        return CATEGORY_FIELDS.get(column)
    if table == 'method_definitions' and column == 'meaning':
        cases = ' '.join(
            f'WHEN table_name={literal(relation)} AND method={literal(method)} THEN {literal(text)}'
            for (relation, method), text in METHOD_MEANINGS.items()
        )
        return f'CASE {cases} ELSE public_review_description(meaning) END'
    if table == 'agency_enforcement_paths' and column == 'source_note':
        return """CASE WHEN regime_statute_id IS NOT NULL
            THEN 'The pathway has a statutory reference.'
            ELSE 'The scope of the pathway is shown in the source and coverage fields.'
        END"""
    return None
