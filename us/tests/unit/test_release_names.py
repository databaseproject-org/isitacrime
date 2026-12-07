"""Verify name spans, source identifiers, and terms the download must retain."""

import csv
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from us.build.audit_downloads import (
    SHARED_WORDING_FIELDS, check_identifier_values, check_party_sources, check_record_values,
    check_recorded_parties, check_shared_wording, recorded_party_hits, require_context_coverage,
)
from us.build.release_fields import FRA, FSIS, install_text_functions, transform
from us.build.release_identifiers import identifier_projection, install_record_identifiers
from us.build.release_opinions import opinion_docket, public_caption, public_citation, review_caption
from us.build.resources import connect
from us.build.reviewed_enforcement_text import apply_spans, reviewed_projection


def test_quarterly_benchmark_locators_and_notes_agree():
    with connect(':memory:') as connection:
        install_text_functions(connection)
        projections = ', '.join(
            transform('enforcement_benchmarks', field, 'VARCHAR', {}, 'federal_enforcement', 'text')
            for field in ('table_or_page', 'unit_notes')
        )
        for year, quarter, quarters, period in (
            (2026, 3, 'first three quarters', 'October 2025 through June 2026'),
            (2025, 4, 'four quarters', 'fourth-quarter report gives the cumulative fiscal-year figures'),
            (2013, 4, 'four quarters', 'Fiscal year. The report is available through the Internet Archive.'),
        ):
            for table in ('Table 1', 'Table 7'):
                locator, notes = connection.execute(f'''
                    SELECT {projections}
                    FROM (SELECT ? AS agency_id, ? AS fiscal_year, ? AS source_title, ? AS measure,
                                 ? AS table_or_page, ? AS unit_notes)
                ''', [FSIS, year, f'FSIS Quarterly Enforcement Report, Q{quarter} FY{year} tables',
                      'administrative enforcement actions initiated',
                      f'qer-q{quarter}-fy{year}-tables.txt, {table}, sum of the four quarters', '']).fetchone()
                assert locator == f'{table}, sum of the {quarters}'
                assert period in notes
                if quarter == 3:
                    assert quarters in notes.lower()
                else:
                    assert notes.startswith('Fiscal year.')


def test_benchmark_and_coverage_projections_preserve_report_links():
    comparison_file = Path(__file__).resolve().parents[2] / 'coverage' / 'annual_comparisons.csv'
    with comparison_file.open(newline='') as handle:
        reports = {(row['agency_id'], int(row['report_year'])): row['annual_report_url']
                   for row in csv.DictReader(handle) if row['report_year'].isdigit()}
    with connect(':memory:') as connection:
        install_text_functions(connection)
        for relation in ('enforcement_benchmarks', 'benchmark_coverages'):
            projection = transform(relation, 'source_url', 'VARCHAR', {}, 'federal_enforcement', 'official locator')
            query = f'SELECT {projection} FROM (SELECT ? AS agency_id, ? AS fiscal_year, ? AS source_url)'
            for year in (2013, 2014):
                archive = reports[FSIS, year]
                assert archive.startswith('https://web.archive.org/')
                assert connection.execute(query, [FSIS, year, archive]).fetchone() == (archive,)
                assert connection.execute(query, [FRA, year, archive]).fetchone() == (None,)
            for year in (2017, 2023, 2024):
                report = reports[FRA, year]
                assert report.endswith('.pdf') or '/elibrary/' in report
                assert connection.execute(query, [FRA, year, 'https://railroads.dot.gov/ (source note)']).fetchone() == (report,)


def test_approved_spans_preserve_every_other_character():
    original = 'Example Mill LLC paid $550,000 under the Clean Air Act in Sample County. Case closed.'
    edited = '[name withheld] paid $550,000 under the Clean Air Act in Sample County. Case closed.'
    assert apply_spans(original, sha256(original.encode()).hexdigest(), [(0, 16)], edited) == edited


def test_reject_a_candidate_that_changes_the_outcome():
    original = 'The case against Example Mill LLC was dismissed.'
    start = original.index('Example')
    end = start + len('Example Mill LLC')
    wrong = 'The case against [name withheld] was settled.'
    try:
        apply_spans(original, sha256(original.encode()).hexdigest(), [(start, end)], wrong)
    except ValueError:
        return
    raise AssertionError('The edit changed the disposition.')


def test_reject_spans_for_changed_text():
    original = 'Sample Party'
    try:
        apply_spans(original, sha256(b'Other text').hexdigest(), [(0, 12)])
    except ValueError:
        return
    raise AssertionError('The source wording differs from the reviewed value.')


def test_review_join_leaves_untouched_wording_and_keeps_withheld_rows():
    with connect(':memory:') as c:
        c.execute('CREATE TABLE fdic_orders(action_id VARCHAR, order_title VARCHAR)')
        c.executemany('INSERT INTO fdic_orders VALUES (?, ?)', [
            ('first', 'Original'), ('second', 'Original'), ('third', 'Original'),
        ])
        c.execute('CREATE TABLE published_enforcement_text(field VARCHAR, source_record_id VARCHAR, '
                  'value_sha256 VARCHAR, value VARCHAR)')
        c.execute("""INSERT INTO published_enforcement_text VALUES
            ('fdic_orders.order_title', 'first', sha256('Original'), NULL),
            ('fdic_orders.order_title', 'second', sha256('Original'), '[name withheld]'),
            ('fdic_orders.order_title', 'third', sha256('Old text'), 'Stale decision')
        """)
        expression, join = reviewed_projection('fdic_orders', 'order_title', 'fdic_orders')
        assert c.execute(f'SELECT action_id, {expression} FROM fdic_orders {join} ORDER BY action_id').fetchall() == [
            ('first', None), ('second', '[name withheld]'), ('third', 'Original'),
        ]


def test_caption_preserves_government_side_and_reporter_locator():
    assert public_caption('United States v. Sample Party') == 'United States v. [name withheld]'
    assert public_citation('Sample Party v. United States, 870 F.3d 123 (9th Cir. 2017)') == (
        '[name withheld] v. United States, 870 F.3d 123 (9th Cir. 2017)'
    )
    assert public_caption('United States v. City of Providence') == 'United States v. City of Providence'


def test_projected_action_ids_keep_source_numbers_and_rekey_subject_slugs():
    with TemporaryDirectory() as work, connect(':memory:') as connection:
        mapping = Path(work) / 'record_identifiers.tsv'
        mapping.write_text('kind\toriginal\tpublic\naction\tcfpb:actions:fixture-party\tcfpb:actions:1\n')
        install_record_identifiers(connection, mapping)
        name, fda, ferc, official = (
            'cfpb:actions:fixture-party',
            'fda:ca:490089:3012138760#2',
            'ferc:civil_penalty:IN17-7-000',
            'msha:violation:8103264',
        )
        old = [name, fda, ferc, official]
        projection = identifier_projection('action_ids', 'VARCHAR[]')
        result = connection.execute(
            f'SELECT {projection} FROM (SELECT ?::VARCHAR[] AS action_ids)', [old]
        ).fetchone()[0]
        assert result[0] == 'cfpb:actions:1'
        assert 'fixture-party' not in result[0]
        assert result[1:] == old[1:]



def test_opinion_context_preserves_separate_cases_and_property():
    distinct = 'United States v. Example Respondent, United States of America v. Five Gambling Devices'
    assert public_caption(distinct) == (
        'United States v. [name withheld], United States of America v. Five Gambling Devices'
    )
    assert public_caption('United States v. Washington') == 'United States v. [name withheld]'
    assert public_caption('United States v. Jane Doe, A/K/A Sample Party') == (
        'United States v. Jane Doe, A/K/A [name withheld]'
    )
    assert opinion_docket('No. 01-10255; D.C. No. CR-00-00038-LKK') == 'No. 01-10255; D.C. No. CR-00-00038-LKK'
    assert opinion_docket('No. 01-10255; A.B. No. CR-00-00038-LKK') is None
    assert opinion_docket('Civ. A. No. 88-1608-Y') == 'Civ. A. No. 88-1608-Y'
    assert opinion_docket('S.76 Cr. 644 (CMM)') == 'S.76 Cr. 644 (CMM)'


def test_reviewed_caption_preserves_names_of_public_parties_and_separators():
    text = ('United States v. Sample Firm & Company and Example Person, '
            'United States of America, Example Person, Claimant-Appe')
    names = ('Sample Firm & Company', 'Example Person')
    spans = [(start, start + len(name)) for name in names
             for start in range(len(text)) if text.startswith(name, start)]
    document = 'opinion:1'
    reviewed = {(document, sha256(text.encode()).hexdigest()): spans}
    wanted = ('United States v. [name withheld] and [name withheld], '
              'United States of America, [name withheld], Claimant-Appe')
    assert review_caption(text, document, reviewed) == wanted
    citation = ', 123 F.3d 456 (9th Cir. 2000)'
    assert public_citation(text + citation, lambda caption: review_caption(caption, document, reviewed)) == wanted + citation



def test_reviewed_caption_keeps_the_printed_alias_label():
    text = 'United States v. Sample Person, A/K/A Example Person'
    ids = ('Sample Person', 'Example Person')
    spans = [(text.index(name), text.index(name) + len(name)) for name in ids]
    key = 'opinion:1', sha256(text.encode()).hexdigest()
    assert review_caption(text, key[0], {key: spans}) == (
        'United States v. [name withheld], A/K/A [name withheld]'
    )

def test_recorded_party_check_finds_the_name_in_a_released_record():
    assert recorded_party_hits(['The action applies to SAMPLE PARTY.'], ['Sample Party']) == 1
    assert recorded_party_hits(['The action applies to Sample Partysville.'], ['Sample Party']) == 0
    with connect(':memory:') as connection:
        connection.execute('CREATE TABLE ferc_actions(action_id VARCHAR, findings_text VARCHAR)')
        connection.execute("INSERT INTO ferc_actions VALUES ('example', 'Sample Party paid a fine')")
        checks = [('ferc_actions', 'findings_text', 'example', ['Sample Party'])]
        assert check_recorded_parties(connection, checks) == [('ferc_actions', 'findings_text')]
        connection.execute("UPDATE ferc_actions SET findings_text='Sample paid a fine'")
        assert check_recorded_parties(connection, checks) == []
        checks[0][3].append('Sample')
        assert check_recorded_parties(connection, checks) == [('ferc_actions', 'findings_text')]
        connection.execute("UPDATE ferc_actions SET findings_text='[name withheld] paid a fine'")
        assert check_recorded_parties(connection, checks) == []


def test_download_audit_rejects_hash_fallbacks_in_id_lists_and_scalar_ids():
    with connect(':memory:') as c:
        c.execute("CREATE TABLE records AS SELECT 'agency:cases:1' AS case_id, ['ev:fda:0123456789ab'] AS event_ids")
        c.execute("INSERT INTO records VALUES ('nrc:PRINT-abcdef', [])")
        assert len(check_identifier_values(c)) == 2
        c.execute("UPDATE records SET case_id='agency:cases:2', event_ids=['fda:events:1']")
        assert not check_identifier_values(c)



def test_same_native_identifier_on_two_records_needs_two_source_matches():
    with connect(':memory:') as c, TemporaryDirectory() as work:
        c.execute("CREATE TABLE charge_records AS SELECT id AS charge_id, 'epa:123456789012' AS action_id "
                  "FROM (VALUES (1), (2)) AS rows(id)")
        c.execute("ATTACH ':memory:' AS source_snapshot")
        c.execute("CREATE TABLE source_snapshot.charges AS SELECT * FROM charge_records")
        c.execute("CREATE TABLE source_snapshot.agency_actions AS SELECT DISTINCT action_id, "
                  "'123456789012' AS native_id, 'epa_air' AS source_id, "
                  "'https://example.gov/records' AS source_url FROM charge_records")
        evidence = Path(work) / 'evidence.tsv'
        header = 'database\ttable\tcolumn\trecord_key\tvalue\tsource_record\tsource_value\tsource_url\n'
        rows = [
            f'federal_enforcement\tcharge_records\taction_id\t{key}\tepa:123456789012\t{row}\t'
            '123456789012\thttps://example.gov/records\n'
            for key, row in [('["1"]', '["1"]'), ('["2"]', '["2"]')]
        ]
        evidence.write_text(header + rows[0])
        assert check_identifier_values(c, evidence, database='federal_enforcement')
        evidence.write_text(header + ''.join(rows))
        assert not check_identifier_values(c, evidence, database='federal_enforcement')
        evidence.write_text(header + ''.join(rows) + rows[1].replace('example.gov', 'example.invalid'))
        assert check_identifier_values(c, evidence, database='federal_enforcement')
        evidence.write_text(header + ''.join(rows))
        c.execute("DELETE FROM source_snapshot.charges WHERE charge_id=2")
        assert check_identifier_values(c, evidence, database='federal_enforcement')


def test_audit_reports_short_paragraph_digests():
    with connect(':memory:') as c:
        c.execute("CREATE TABLE paragraphs AS SELECT 'us:cfr:36:2.1#a~t0123ab45-2' AS paragraph_id")
        reported = []
        assert not check_identifier_values(c, enforcement=False, database='rules',
                                           paragraph_findings=reported)
        assert reported == [('rules', 'paragraphs', 'paragraph_id', 1)]


def test_download_audit_detects_masking_a_different_firms_product():
    with connect(':memory:') as c:
        c.execute("CREATE TABLE cpsc_nov_details(action_id VARCHAR, product_name VARCHAR)")
        c.execute("INSERT INTO cpsc_nov_details VALUES ('a', '[name withheld] carrier'), ('b', '[name withheld] carrier')")
        values = [('cpsc_nov_details', 'product_name', 'a', sha256(b'[name withheld] carrier').hexdigest()),
                  ('cpsc_nov_details', 'product_name', 'b', sha256(b'Example brand carrier').hexdigest())]
        assert len(check_record_values(c, values)) == 1
        c.execute("UPDATE cpsc_nov_details SET product_name='Example brand carrier' WHERE action_id='b'")
        assert not check_record_values(c, values)


def test_download_audit_detects_lost_unpublished_opinion_context():
    with connect(':memory:') as c:
        c.execute("CREATE TABLE opinions AS SELECT 'opinion:1' AS document_id, NULL::VARCHAR AS cite_printed")
        citation = 'No. 24-1010 (9th Cir. 2025)'
        fixture = [('opinions', 'cite_printed', 'opinion:1', sha256(citation.encode()).hexdigest())]
        assert len(check_record_values(c, fixture)) == 1
        c.execute("UPDATE opinions SET cite_printed=?", [citation])
        assert not check_record_values(c, fixture)


def test_context_evidence_rejects_an_omitted_caption():
    with connect(':memory:') as c:
        c.execute("ATTACH ':memory:' AS source_snapshot")
        c.execute("CREATE TABLE source_snapshot.opinions AS SELECT 'opinion:1' AS document_id")
        c.execute("CREATE TEMP MACRO public_document_id(id) AS id")
        try:
            require_context_coverage(c, [('opinions', 'cite_printed', 'opinion:1', 'test')])
        except ValueError as error:
            assert 'incomplete opinions.' in str(error)
        else:
            raise AssertionError('Missing caption evidence passed the coverage check.')


def test_source_party_evidence_rejects_an_ordinary_phrase_as_an_alias():
    text = 'Sample Respondent agreed to the order.'
    digest = sha256(text.encode()).hexdigest()
    record = 'example:1'
    with connect(':memory:') as c, TemporaryDirectory() as work:
        c.execute("ATTACH ':memory:' AS source_snapshot")
        c.execute('CREATE TABLE source_snapshot.ferc_actions(action_id VARCHAR, findings_text VARCHAR)')
        c.execute('INSERT INTO source_snapshot.ferc_actions VALUES (?, ?)', [record, text])
        c.execute('CREATE TABLE source_snapshot.agency_actions(action_id VARCHAR, respondent_org VARCHAR)')
        c.execute("INSERT INTO source_snapshot.agency_actions VALUES (?, 'Sample Respondent')", [record])
        crosswalk = Path(work) / 'crosswalk.tsv'
        crosswalk.write_text('kind\toriginal\tpublic\n')
        c.execute('CREATE TABLE ferc_actions(action_id VARCHAR, findings_text VARCHAR)')
        c.execute("INSERT INTO ferc_actions VALUES (?, 'Sample Respondent [name withheld].')", [record])
        claim = dict(table='ferc_actions', column='findings_text', record_id=record, source_record=record,
                     source_sha256=digest, party_name='agreed to the order', short_form='Sample')
        reviewed = {('ferc_actions.findings_text', record, digest): [('replace', (0, len('Sample Respondent')))]}
        assert check_party_sources(c, [claim], crosswalk, reviewed)
        claim.update(party_name='Sample Respondent', short_form='agreed to the order')
        assert check_party_sources(c, [claim], crosswalk, reviewed)
        claim['short_form'] = 'Sample'
        assert not check_party_sources(c, [claim], crosswalk, reviewed)
        assert check_recorded_parties(c, [('ferc_actions', 'findings_text', record, ['Sample Respondent'])])


def test_compound_caption_requires_nonempty_reviewed_spans():
    text = 'United States v. Sample Person and Example Corporation'
    key = 'opinion:1', sha256(text.encode()).hexdigest()
    for reviewed in ({}, {key: []}):
        try:
            review_caption(text, key[0], reviewed)
        except ValueError as error:
            assert 'requires reviewed party spans' in str(error)
        else:
            raise AssertionError('An unreviewed compound caption passed.')


def assert_adjacent_names_need_review(text, document, reviewed):
    caption = lambda value: review_caption(value, document, reviewed)
    citation = text + ', 123 F.3d 456 (9th Cir. 2000)'
    for project in (lambda: caption(text), lambda: public_citation(citation, caption)):
        try:
            project()
        except ValueError as error:
            assert 'requires reviewed party spans' in str(error)
        else:
            raise AssertionError('Adjacent party names passed without reviewed spans.')


def test_adjacent_names_reject_empty_review():
    text = 'United States v. Sample A. Person Example B. Person'
    document = 'opinion:1'
    assert_adjacent_names_need_review(text, document, {(document, sha256(text.encode()).hexdigest()): []})


def test_adjacent_names_reject_absent_review():
    assert_adjacent_names_need_review('United States v. Sample Person Example Person', 'opinion:1', {})


def test_lowercase_adjacent_names_need_two_reviewed_spans():
    prefix = 'United States v. '
    first, second = 'sample person', 'example person'
    text = f'{prefix}{first} {second}'
    document = 'opinion:1'
    key = document, sha256(text.encode()).hexdigest()
    assert_adjacent_names_need_review(text, document, {})
    assert_adjacent_names_need_review(text, document, {key: []})

    second_start = len(prefix) + len(first) + 1
    reviewed = {key: [(len(prefix), second_start - 1), (second_start, len(text))]}
    expected = f'{prefix}[name withheld] [name withheld]'
    reporter = ', 123 F.3d 456 (9th Cir. 2000)'
    assert review_caption(text, document, reviewed) == expected
    assert public_citation(text + reporter, lambda value: review_caption(value, document, reviewed)) == expected + reporter


def test_empty_review_requires_exact_verbatim_approval():
    text = 'United States v. City of Green Forest'
    key = 'opinion:1', sha256(text.encode()).hexdigest()
    reviewed = {key: []}
    try:
        review_caption(text, key[0], reviewed, {(key[0], sha256(b'Different caption').hexdigest())})
    except ValueError as error:
        assert 'requires reviewed party spans' in str(error)
    else:
        raise AssertionError('Approval for different wording accepted.')
    assert review_caption(text, key[0], reviewed, {key}) == text


def test_shared_wording_audit_rejects_a_lost_copy():
    wording = '[name withheld] paid a fine'
    digest = sha256(wording.encode()).hexdigest()
    field = ('charge_records', 'charge_text')
    approved = {field: {digest: 3}}
    with connect(':memory:') as c:
        fields_by_table = {}
        for table, column, key, _ in SHARED_WORDING_FIELDS:
            fields_by_table.setdefault(table, {key}).add(column)
        for table, fields in fields_by_table.items():
            columns = ', '.join(f'"{field}" VARCHAR' for field in sorted(fields))
            c.execute(f'CREATE TABLE "{table}" ({columns})')
        c.executemany('INSERT INTO charge_records (action_id, charge_text) VALUES (?, ?)',
                      [(action, wording) for action in ['first', 'second', 'third']])
        assert not check_shared_wording(c, approved)
        assert check_shared_wording(c, {}) == [
            'charge_records.charge_text has shared wording that differs from the approved fingerprints.'
        ]
        c.execute("UPDATE charge_records SET charge_text='Different wording' WHERE action_id='third'")
        assert check_shared_wording(c, approved) == [
            'charge_records.charge_text has shared wording that differs from the approved fingerprints.'
        ]


def test_download_audit_rejects_generated_ids_in_graph_links():
    with connect(':memory:') as c:
        c.execute('CREATE TABLE links(node VARCHAR, dst VARCHAR)')
        c.executemany('INSERT INTO links VALUES (?, ?)', [
            ('us:cfr:36:2.13#b~t0123ab45-2', 'us:usc:18:1865'),
            ('us:cfr:7:1007:subpart:ECFRb2f9d99c7edc24d', 'us:cfr:36:2.13'),
        ])
        assert not check_identifier_values(c, enforcement=False)
        c.execute("INSERT INTO links VALUES ('record:0123456789ab', 'document:withheld:1')")
        errors = check_identifier_values(c, enforcement=False)
        assert len(errors) == 2
        assert any(error.startswith('links.node: 1 generated identifiers') for error in errors)
        assert any(error.startswith('links.dst: 1 generated identifiers') for error in errors)
