"""Check release attachments for identifier, party-name and source-context regressions."""

import argparse
import csv
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from us.build.export_database import q, sha
from us.build.release_identifiers import install_record_identifiers
from us.build.release_lineage import literal
from us.build.release_opinions import (
    install_opinion_functions, neutral_opinion_url, read_caption_spans, read_verbatim_captions,
)
from us.build.reviewed_enforcement_text import (
    REVIEW_FIELDS, apply_spans, compile_read_review, prepare_read_review, reviewed_projection,
)
from us.build.resources import connect
from us.build.validate_export import database_file, inventory

MASK = '[name withheld]'
CFPB_PASSAGE_DIGEST = '41b603ef5ecdad37a6759f65692a42e2290ace86c94b4ce1c207c752b24eecee'
CFPB_NAME_SPANS = ((75, 83), (176, 184), (424, 432), (582, 590), (643, 651))
PRESERVED = (
    ('charge_records', 'charge_text', 'Fair Labor Standards Act', 239124),
    ('charge_records', 'charge_text', 'McNamara-O\'Hara Service Contract Act', 10562),
    ('fec_mur_details', 'outcome', 'reason to believe', 828),
    ('fec_mur_respondents', 'disposition', 'reason to believe', 8124),
    ('fdic_orders', 'bank_city', 'San Francisco', 71),
    ('fda_warning_letters', 'issuing_office', 'Center for Tobacco Products', 1211),
    ('noaa_statute_maps', 'rules_text_start', 'import, export, transport, sell, receive, acquire', 1),
)
PARTY_FIELDS = {
    ('charge_records' if table == 'charges' else table):
        ('charge_id' if table == 'charges' else key, fields)
    for table, (key, fields) in REVIEW_FIELDS.items()
}
RECORD_VALUES = {
    'cpsc_nov_details': ('action_id', {'product_name'}),
    'fdic_orders': ('action_id', {'order_title'}),
    'opinions': ('document_id', {'caption', 'cite_printed', 'docket_printed', 'court_printed',
                                 'decision_year', 'source_url'}),
    'documents': ('document_id', {'reporter_cite', 'court', 'source_url'}),
}
PARAGRAPH_DIGEST = r'^us:cfr:[^#]+#[^~]+~t[0-9a-f]{8}(?:-[0-9]+)?$'
HEX = r'[0-9a-f]{12,}'
UUID = r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}'
GENERATED = r'(^record:|^(?:action|document):withheld:|^nrc:PRINT-|^phmsa:(?:pipeline:[A-Z0-9-]+|hazmat_penalty:[0-9]{4}:[A-Z0-9-]+):[0-9a-f]{6}$)'

IDENTIFIER_KEYS = {
    ('agency_action_records', 'action_id'): ('action_id',),
    ('charge_records', 'action_id'): ('charge_id',),
    ('fdic_orders', 'action_id'): ('action_id',),
    ('fdic_orders', 'fdic_document_id'): ('action_id',),
    ('fr_documents', 'docket_ids'): ('fr_document_id',),
    ('cfr_section_changes', 'cfr_node_id'): ('fr_document_id', 'position', 'note_seq', 'link_route'),
    ('reach_routes', 'cfr_node_id'): ('target_id', 'route', 'grant_statute_id'),
    ('node_id_changes', 'old_id'): ('old_id',),
    ('node_id_changes', 'new_id'): ('old_id',),
    ('paragraph_id_changes', 'old_id'): ('old_id',),
    ('paragraph_id_changes', 'new_id'): ('old_id',),
    ('nodes', 'id'): ('id',),
}


def identifier_key(columns):
    return 'to_json([' + ', '.join(f'{q(column)}::VARCHAR' for column in columns) + '])::VARCHAR'


SHARED_EXCEPTIONS = Path(__file__).with_name('shared_wording_fingerprints.tsv')
NATIVE_FINGERPRINTS = Path(__file__).with_name('native_identifier_fingerprints.tsv')
LEGAL_GRAPH_LOCATOR = r'^us:cfr:[0-9]+:(?:[A-Za-z0-9.-]+:subpart:)?ECFR[0-9a-f]{12,}$'


def shared_wording_fingerprints(path):
    approved = defaultdict(dict)
    for row in input_rows(path):
        digest = row['sha256_of_published_value']
        count = int(row['n_actions'])
        field = row['table'], row['column']
        if (not re.fullmatch('[0-9a-f]{64}', digest) or count < 3
                or not row['reason'].strip() or digest in approved[field]):
            raise ValueError('Invalid or repeated shared wording fingerprint.')
        approved[field][digest] = count
    return approved


def recorded_party_hits(values, names):
    patterns = [re.compile(r'(?<!\w)' + re.escape(name) + r'(?!\w)', re.I)
                for name in names if name]
    return sum(any(pattern.search(value) for pattern in patterns) for value in values if value)


def check_recorded_parties(connection, checks):
    group_ids = defaultdict(set)
    for table, field, record, _ in checks:
        id_column, fields = PARTY_FIELDS[table]
        if field not in fields:
            raise ValueError('The party check refers to an unsupported field.')
        group_ids[table, field, id_column].add(record)
    values = defaultdict(list)
    for (table, field, id_column), records in group_ids.items():
        rows = connection.execute(
            f'SELECT {q(id_column)}::VARCHAR, {q(field)} FROM {q(table)} '
            f'WHERE {q(id_column)}::VARCHAR IN (SELECT unnest(?::VARCHAR[]))',
            [sorted(records)],
        ).fetchall()
        for record, value in rows:
            values[table, field, record].append(value)
    return [(table, field) for table, field, record, names in checks
            if (table, field, record) not in values or recorded_party_hits(values[table, field, record], names)]


def check_record_values(connection, checks):
    errors = []
    by_field = defaultdict(dict)
    for table, field, record, digest in checks:
        id_column, fields = RECORD_VALUES[table]
        if field not in fields:
            raise ValueError('Unsupported source-context check')
        expected = by_field[table, field, id_column]
        if record in expected and expected[record] != (digest or None):
            raise ValueError('Conflicting source-context evidence.')
        expected[record] = digest or None
    for (table, field, key), expected in by_field.items():
        actual = dict(connection.execute(
            f'SELECT {q(key)}, sha256({q(field)}::VARCHAR) FROM {q(table)} '
            f'WHERE {q(key)} IN (SELECT unnest(?::VARCHAR[]))', [list(expected)]
        ).fetchall())
        failures = sum(record not in actual or actual[record] != digest
                       for record, digest in expected.items())
        if failures:
            errors.append(f'{table}.{field} differs from the reviewed source context on {failures:,} records.')
    return errors


def require_context_coverage(connection, checks):
    present = defaultdict(set)
    for table, column, record, _ in checks:
        present[table, column].add(record)
    opinion_ids = {record for record, in connection.execute(
        'SELECT public_document_id(document_id) FROM source_snapshot.opinions').fetchall()}
    full_fields = {
        'opinions': {'caption', 'cite_printed', 'court_printed', 'decision_year'},
        'documents': RECORD_VALUES['documents'][1],
    }
    for table, columns in full_fields.items():
        for column in columns:
            if present[table, column] != opinion_ids:
                raise ValueError(f'The source-context evidence has incomplete {table}.{column} coverage.')
    if any(not present[table, field] for table, (_, fields) in RECORD_VALUES.items() for field in fields):
        raise ValueError('The source-context evidence omits expected fields.')


def verify_identifier_source(connection, table, column, dtype, keys):
    origin = {'agency_action_records': 'agency_actions', 'charge_records': 'charges'}.get(table, table)
    flatten = f', unnest(o.{q(column)}) AS entries(entry)' if dtype == 'VARCHAR[]' else ''
    value = 'entry' if flatten else f'o.{q(column)}'
    key = identifier_key(keys)
    restriction = ''
    if len(keys) == 1:
        field = f'o.{q(keys[0])}'
        lookup = "json_extract_string(try_cast(source_record AS JSON), '$[0]')"
        if keys[0] == 'charge_id':
            lookup = f'try_cast({lookup} AS BIGINT)'
        restriction = f"WHERE {field} IN (SELECT {lookup} FROM evidence)"
    join = ''
    native = value
    url = 'true'
    source_fields = 'NULL AS source_url'
    if table == 'agency_action_records':
        native = f'coalesce(o.native_id, {value})'
        source_fields = 'o.source_url, o.source_id'
        url = '''(e.source_url = v.source_url OR
            (v.source_id = 'epa_air' AND e.source_url = 'https://echo.epa.gov/files/echodownloads/ICIS-AIR_downloads.zip') OR
            (v.source_id = 'epa_sdwa' AND e.source_url = 'https://echo.epa.gov/files/echodownloads/SDWA_latest_downloads.zip'))'''
    elif table in ('charge_records', 'fdic_orders'):
        join = 'JOIN source_snapshot.agency_actions a USING (action_id)'
        source_fields = 'a.source_url, a.source_id'
        if column == 'action_id':
            native = f'coalesce(a.native_id, {value})'
        url = '''(e.source_url = v.source_url OR
            (v.source_id = 'epa_air' AND e.source_url = 'https://echo.epa.gov/files/echodownloads/ICIS-AIR_downloads.zip') OR
            (v.source_id = 'epa_sdwa' AND e.source_url = 'https://echo.epa.gov/files/echodownloads/SDWA_latest_downloads.zip'))'''
    elif table == 'fr_documents':
        url = "regexp_matches(e.source_url, '^https://(www[.])?federalregister[.]gov/')"
    else:
        url = "starts_with(e.source_url, 'https://www.ecfr.gov/')"
    return connection.execute(f'''
        WITH evidence AS (
            SELECT * FROM identifier_evidence WHERE "table" = ? AND "column" = ?
        ), snapshot AS (
            SELECT {key} AS source_key, {value} AS source_value, {native} AS native_value, {source_fields}
            FROM source_snapshot.{q(origin)} o {join}{flatten} {restriction}
        )
        SELECT count(*) FROM evidence e ANTI JOIN snapshot v
        ON e.source_record = v.source_key AND e.value = v.source_value
            AND e.source_value = v.native_value AND {url}
    ''', [table, column]).fetchone()[0]


def check_identifier_values(connection, evidence=None, enforcement=True, database=None,
                            paragraph_findings=None, native_fingerprints=None):
    errors = []
    if evidence is not None:
        connection.execute("""
            CREATE OR REPLACE TEMP TABLE identifier_evidence AS
            SELECT * FROM read_csv(?, delim = '\t', header = true, all_varchar = true, quote = '"')
            WHERE database = ?
        """, [str(evidence), database])
        invalid = connection.execute("""
            SELECT count(*) FROM identifier_evidence
            WHERE record_key IS NULL OR value IS NULL OR source_record IS DISTINCT FROM record_key
               OR source_value IS NULL OR NOT coalesce(regexp_matches(source_url, '^https://[^/]+[.]gov/'), false)
               OR NOT coalesce(value = source_value OR ends_with(value, ':' || source_value), false)
        """).fetchone()[0]
        if invalid:
            errors.append(f'{database} has {invalid:,} incomplete identifier evidence rows.')
        conflicts = connection.execute('''
            SELECT count(*) FROM (
                SELECT "table", "column", record_key, value
                FROM identifier_evidence GROUP BY ALL
                HAVING count(DISTINCT (source_record, source_value, source_url)) > 1
            )
        ''').fetchone()[0]
        if conflicts:
            errors.append(f'{database} has {conflicts:,} conflicting identifier evidence entries.')
    fields = connection.execute("""
        SELECT c.table_name, c.column_name, c.data_type
        FROM information_schema.columns c
        JOIN information_schema.tables t USING (table_catalog, table_schema, table_name)
        WHERE t.table_type='BASE TABLE' AND c.table_catalog = current_database()
          AND c.table_schema = 'main' AND c.data_type IN ('VARCHAR', 'VARCHAR[]')
          AND (c.column_name IN ('id', 'node', 'src', 'dst', 'parent')
               OR ends_with(c.column_name, '_id') OR ends_with(c.column_name, '_ids'))
    """).fetchall()
    reviewed = set()
    for table, column, dtype in fields:
        field = q(column) if dtype == 'VARCHAR' else 'entry'
        where = f'regexp_matches({field}, ?)'
        params = [GENERATED]
        if enforcement:
            where += f' OR regexp_matches({field}, ?)'
            params.append(r':[a-z]+(?:-[a-z]+){1,3}$')
        if dtype == 'VARCHAR[]':
            where = f'len(list_filter({q(column)}, lambda entry: {where})) > 0'
        generated = connection.execute(f'SELECT count(*) FROM {q(table)} WHERE {where}', params).fetchone()[0]

        keys = IDENTIFIER_KEYS.get((table, column))
        long_id = f"regexp_matches(regexp_replace({field}, ?, '', 'g'), ?)"
        flatten = f', unnest({q(column)}) AS entries(entry)' if dtype == 'VARCHAR[]' else ''
        if paragraph_findings is not None:
            count = connection.execute(
                f'SELECT count(*) FROM {q(table)}{flatten} WHERE regexp_full_match({field}, ?)',
                [PARAGRAPH_DIGEST],
            ).fetchone()[0]
            if count:
                paragraph_findings.append((database, table, column, count))
        if column in {'node', 'src', 'dst', 'parent'}:
            missing = connection.execute(
                f'SELECT count(*) FROM {q(table)}{flatten} WHERE {long_id} '
                f'AND NOT regexp_full_match({field}, ?) AND NOT regexp_full_match({field}, ?)',
                [UUID, HEX, PARAGRAPH_DIGEST, LEGAL_GRAPH_LOCATOR],
            ).fetchone()[0]
        elif keys and evidence is not None:
            reviewed.add((table, column))
            missing, extra = connection.execute(f"""
                WITH actual AS (
                    SELECT DISTINCT {identifier_key(keys)} record_key, {field} AS value
                    FROM {q(table)}{flatten} WHERE {long_id}
                ), evidence AS (
                    SELECT record_key, value FROM identifier_evidence
                    WHERE "table" = ? AND "column" = ?
                )
                SELECT
                    (SELECT count(*) FROM actual ANTI JOIN evidence USING (record_key, value)),
                    (SELECT count(*) FROM evidence ANTI JOIN actual USING (record_key, value))
            """, [UUID, HEX, table, column]).fetchone()
            if extra:
                errors.append(f'{table}.{column} has {extra:,} identifier evidence rows with no matching record.')
            unverified = verify_identifier_source(connection, table, column, dtype, keys)
            if unverified:
                errors.append(f'{table}.{column} has {unverified:,} identifier claims absent from the source.')
        elif keys and native_fingerprints is not None:
            count, fingerprint = connection.execute(f'''
                SELECT count(*), sha256(string_agg(item, '' ORDER BY item)) FROM (
                    SELECT DISTINCT sha256(to_json([{identifier_key(keys)}, {field}])) AS item
                    FROM {q(table)}{flatten} WHERE {long_id}
                )
            ''', [UUID, HEX]).fetchone()
            expected = native_fingerprints.get((database, table, column), (0, None))
            missing = count if (count, fingerprint) != expected else 0
            if not count and expected[0]:
                errors.append(f'{table}.{column} is missing its recorded identifier values.')
        else:
            missing = connection.execute(
                f'SELECT count(*) FROM {q(table)}{flatten} WHERE {long_id}', [UUID, HEX]
            ).fetchone()[0]
        if generated or missing:
            errors.append(f'{table}.{column}: {generated:,} generated identifiers and '
                          f'{missing:,} digest-shaped values without source evidence.')
    if evidence is not None:
        supplied = set(connection.execute('SELECT DISTINCT "table", "column" FROM identifier_evidence').fetchall())
        if supplied - reviewed:
            errors.append(f'{database} has identifier evidence for an unsupported field.')
    return errors


SHARED_WORDING_FIELDS = (
    ('charge_records', 'charge_text', 'action_id', 3),
    ('cpsc_nov_details', 'product_name', 'action_id', 3),
    ('fdic_orders', 'order_title', 'action_id', 3),
    ('noaa_cases', 'conduct', 'action_id', 3),
    ('cpsc_nov_details', 'violation_description', 'action_id', 3),
    ('phmsa_cases', 'violation_category', 'action_id', 3),
    ('fec_mur_details', 'outcome', 'action_id', 3),
    ('fec_mur_respondents', 'disposition', 'action_id', 3),
    ('opinions', 'caption', 'document_id', 20),
    ('opinion_links', 'quote', 'document_id', 3),
    ('opinion_links', 'evidence', 'document_id', 3),
)


def check_shared_wording(connection, exceptions):
    errors = []
    fields = {(table, column) for table, column, _, _ in SHARED_WORDING_FIELDS}
    for table, column in sorted(exceptions.keys() - fields):
        errors.append(f'{table}.{column} has fingerprints for an unsupported field.')
    for table, column, key, limit in SHARED_WORDING_FIELDS:
        actual = dict(connection.execute(f'''
            SELECT sha256({q(column)}), count(DISTINCT {q(key)})
            FROM {q(table)}
            WHERE contains({q(column)}, ?)
            GROUP BY {q(column)} HAVING count(DISTINCT {q(key)}) >= ?
        ''', [MASK, limit]).fetchall())
        expected = exceptions.get((table, column), {})
        if actual != expected:
            errors.append(f'{table}.{column} has shared wording that differs from the approved fingerprints.')
    return errors


def check_attachment(connection, party_checks, exceptions):
    errors = check_shared_wording(connection, exceptions)
    for table, column, term, expected in PRESERVED:
        result = connection.execute(
            f'SELECT count(*) FROM {q(table)} WHERE contains(lower({q(column)}), lower(?))', [term]
        ).fetchone()[0]
        if result < expected:
            errors.append(f'{table}.{column} lost an expected law, place or outcome.')
    for table in ('opinion_links', 'dropped_opinion_links'):
        missing = connection.execute(f'''
            SELECT count(*) FROM {q(table)} l JOIN opinions o USING (document_id)
            WHERE l.printed_with_link IS NOT NULL AND (
                (l.printed_with_link.caption IS NULL AND o.caption IS NOT NULL) OR
                (l.printed_with_link.cite IS NULL AND o.cite_printed IS NOT NULL) OR
                (l.printed_with_link.court IS NULL AND o.court_printed IS NOT NULL) OR
                (l.printed_with_link."year" IS NULL AND o.decision_year IS NOT NULL)
            )
        ''').fetchone()[0]
        if missing:
            errors.append(f'{table} lost source context in {missing:,} linked opinions.')
    for table, field in check_recorded_parties(connection, party_checks):
        errors.append(f'{table}.{field} failed a recorded-party check.')
    return errors


def require_party_coverage(rows):
    required = {(row['table'], row['column']): (int(row['record_count']), row['record_keys_sha256'])
                for row in input_rows(Path(__file__).with_name('recorded_party_coverage.tsv'))}
    groups = defaultdict(set)
    for row in rows:
        if row['party_name']:
            groups[row['table'], row['column']].add(row['record_id'])
    actual = {key: (len(records), sha256('\n'.join(sorted(records)).encode()).hexdigest())
              for key, records in groups.items()}
    if required != actual:
        raise ValueError('The recorded-party review differs from the expected records and fields.')


def check_party_sources(connection, rows, crosswalk, reviewed):
    originals = defaultdict(set)
    for row in input_rows(crosswalk):
        originals[row['public']].add(row['original'])
    groups = defaultdict(dict)
    for row in rows:
        table, field, record = (row[key] for key in ('table', 'column', 'record_id'))
        source, digest = row['source_record'], row['source_sha256']
        if source != record and source not in originals.get(record, ()):
            raise ValueError('Recorded-party evidence points to a different source record.')
        key = record, row['party_name'], row.get('short_form')
        claims = groups[table, field]
        if key in claims and claims[key] != (source, digest):
            raise ValueError('Conflicting recorded-party evidence.')
        claims[key] = source, digest
    errors = []
    for (table, field), claims in groups.items():
        origin = 'charges' if table == 'charge_records' else table
        key = PARTY_FIELDS[table][0]
        records = sorted({source for source, _ in claims.values()})
        review_key = ('coalesce(o.action_id, o.case_id, o.document_id, o.charge_id::VARCHAR)'
                      if origin == 'charges' else f'o.{q(key)}::VARCHAR')
        join = ''
        party = 'NULL'
        if key in {'charge_id', 'action_id'}:
            join = 'LEFT JOIN source_snapshot.agency_actions a USING (action_id)'
            party = 'a.respondent_org'
        source_values = defaultdict(list)
        for record, text, span_key, recorded_party in connection.execute(f'''
            SELECT o.{q(key)}::VARCHAR, o.{q(field)}, {review_key}, {party}
            FROM source_snapshot.{q(origin)} o {join}
            WHERE o.{q(key)}::VARCHAR IN (SELECT unnest(?::VARCHAR[]))
        ''', [records]).fetchall():
            if text:
                digest = sha256(text.encode()).hexdigest()
                spans = reviewed.get((f'{origin}.{field}', span_key, digest), ())
                offsets = [span for decision, span in spans if decision == 'replace']
                apply_spans(text, digest, offsets)
                names = [text[start:end] for start, end in offsets]
                source_values[record, digest].append((text, names, recorded_party))
        misses = 0
        for (_, name, alias), values in claims.items():
            terms = [term for term in (name, alias) if term]
            if not terms or not any(
                recorded_party_hits([text], terms)
                and all(recorded_party_hits(names, [term])
                        or bool(recorded_party and term.casefold() == recorded_party.casefold())
                        for term in terms)
                for text, names, recorded_party in source_values[values]
            ):
                misses += 1
        if misses:
            errors.append(f'{table}.{field} has {misses:,} unverified source-party claims.')
    return errors


def check_cfpb_passage(connection):
    anchor = 8412039
    source = connection.execute('''
        SELECT charge_text FROM source_snapshot.charges
        WHERE charge_id = ? AND source_id = 'cfpb'
    ''', [anchor]).fetchone()
    if source is None:
        return ['The CFPB passage fixture has no source record.']
    text = source[0]
    digest = sha256(text.encode()).hexdigest()
    if digest != CFPB_PASSAGE_DIGEST:
        return ['The CFPB passage fixture differs from its reviewed source.']
    expected = apply_spans(text, digest, CFPB_NAME_SPANS)
    rows = connection.execute('''
        SELECT r.charge_id, r.action_id, p.charge_text
        FROM source_snapshot.charges r LEFT JOIN charge_records p USING (charge_id)
        WHERE r.source_id = 'cfpb' AND r.charge_text = ?
    ''', [text]).fetchall()
    if len(rows) != 64 or len({action for _, action, _ in rows}) != 3:
        return ['The CFPB passage fixture does not cover 64 charges on three actions.']
    if sum(actual == expected for _, _, actual in rows) != 64:
        return ['The 64 copies of the CFPB passage differ from their reviewed source wording.']
    return []


def check_source_context(connection, sources, decisions, policy):
    install_opinion_functions(connection, read_caption_spans(sources / 'opinion_caption_name_spans.tsv'),
                              read_verbatim_captions(sources / 'caption-no-private-party.tsv'))
    connection.execute('''
        CREATE TEMP TABLE source_opinion_dockets AS
        SELECT d.document_id, string_agg(DISTINCT docket, '; ' ORDER BY docket) AS docket
        FROM (
            SELECT d.document_id, coalesce(public_opinion_docket(d.docket_printed), ca.docket_display) AS docket
            FROM source_snapshot.document_cases d LEFT JOIN source_snapshot.cases ca USING (case_id)
            JOIN source_snapshot.opinions o USING (document_id)
        ) d WHERE docket IS NOT NULL GROUP BY d.document_id
    ''')
    def public_url(field):
        origin = f"nullif(regexp_extract({field}, '^https?://[A-Za-z0-9.-]+([/?#]|$)', 0), '')"
        return f"coalesce({neutral_opinion_url(field)}, regexp_replace({origin}, '[/?#]$', '') || '/')"

    source_url = public_url('s.source_url')
    doc_url = public_url('d.source_url')
    errors = check_cfpb_passage(connection)
    history = (r'(?i)\b(?:step[ ]+[1-9][0-9]*[a-z]?|first pass|second pass|a prior snapshot|'
               r'enforcement audit [a-z]-[0-9]+|change[ ]report|build [0-9]+)\b|\[reference withheld\]')
    if connection.execute('SELECT count(*) FROM method_definitions WHERE regexp_matches(meaning, ?)',
                          [history]).fetchone()[0]:
        errors.append('Enforcement method definitions still refer to internal work.')
    for table, sql in {
        'opinions': f"""
            SELECT public_document_id(s.document_id) AS document_id,
                public_opinion_caption(s.caption, s.document_id) caption,
                public_opinion_citation(s.cite_printed, s.document_id) cite_printed,
                public_opinion_court(s.court_printed, s.cite_printed, s.source_url) court_printed,
                s.decision_year,
                {source_url} source_url,
                coalesce(d.docket,
                    nullif(regexp_extract(s.source_url,
                        '/docket/docketfiles/html/public/([0-9]+-[0-9]+)[.]html', 1), ''),
                    public_opinion_citation_docket(s.cite_printed)) docket_printed
            FROM source_snapshot.opinions s LEFT JOIN source_opinion_dockets d USING (document_id)
        """,
        'documents': f"""
            SELECT public_document_id(s.document_id) AS document_id,
                coalesce(public_opinion_citation(d.reporter_cite, s.document_id),
                    public_opinion_citation(s.cite_printed, s.document_id)) reporter_cite,
                coalesce(d.court, public_opinion_court(s.court_printed, s.cite_printed, s.source_url)) court,
                {doc_url} source_url
            FROM source_snapshot.opinions s JOIN source_snapshot.documents d USING (document_id)
        """,
    }.items():
        key, fields = RECORD_VALUES[table]
        projected = ', '.join(q(col) for col in (key, *sorted(fields)))
        selection = f'SELECT {projected} FROM {q(table)}'
        if table == 'documents':
            selection += ' WHERE document_id IN (SELECT document_id FROM expected)'
        count = connection.execute(f'''
            WITH expected AS ({sql}), actual AS ({selection}),
                missing AS (SELECT {projected} FROM expected EXCEPT ALL SELECT * FROM actual),
                extra AS (SELECT * FROM actual EXCEPT ALL SELECT {projected} FROM expected)
            SELECT count(DISTINCT {q(key)}) FROM (
                SELECT {q(key)} FROM missing UNION ALL SELECT {q(key)} FROM extra
            )
        ''').fetchone()[0]
        if count:
            errors.append(f'{table} differs from its source context on {count:,} records.')
    for table in ('opinion_links', 'dropped_opinion_links'):
        count = connection.execute(f'''
            WITH expected AS (
                SELECT public_document_id(l.document_id) AS document_id,
                    coalesce(public_opinion_caption(l.printed_with_link.caption, l.document_id),
                        public_opinion_caption(s.caption, s.document_id)) AS caption,
                    coalesce(public_opinion_citation(l.printed_with_link.cite, l.document_id),
                        public_opinion_citation(s.cite_printed, s.document_id)) AS cite
                FROM source_snapshot.{q(table)} l LEFT JOIN source_snapshot.opinions s USING (document_id)
                WHERE l.printed_with_link IS NOT NULL
            ), actual AS (
                SELECT document_id, printed_with_link.caption AS caption, printed_with_link.cite AS cite
                FROM {q(table)} WHERE printed_with_link IS NOT NULL
            ), missing AS (SELECT * FROM expected EXCEPT ALL SELECT * FROM actual),
               extra AS (SELECT * FROM actual EXCEPT ALL SELECT * FROM expected)
            SELECT (SELECT count(*) FROM missing) + (SELECT count(*) FROM extra)
        ''').fetchone()[0]
        if count:
            errors.append(f'{table} has {count:,} missing or extra caption and citation copies.')
    for table, field in (('cpsc_nov_details', 'product_name'), ('fdic_orders', 'order_title')):
        compile_read_review(connection, table, decisions, policy, 'source_snapshot')
        source = f'source_snapshot.{q(table)}'
        expr, join = reviewed_projection(table, field, source)
        mismatches = connection.execute(f'''
            WITH expected AS (
                SELECT public_action_id({source}.action_id) AS action_id, {expr} AS value FROM {source} {join}
            )
            SELECT count(*) FROM expected s LEFT JOIN {q(table)} p USING (action_id)
            WHERE p.action_id IS NULL OR s.value IS DISTINCT FROM p.{q(field)}
        ''').fetchone()[0]
        if mismatches:
            errors.append(f'{table}.{field} differs from its source on {mismatches:,} records.')
    return errors


def input_rows(path):
    with path.open(newline='') as handle:
        return list(csv.DictReader(handle, delimiter='\t'))


def run(downloads, work, checks=None, record_evidence=None, sources=None, native_ids=None,
        exceptions=SHARED_EXCEPTIONS, paragraph_findings=None):
    private = [checks, record_evidence, sources, native_ids]
    if any(private) and not all(private):
        raise ValueError('Supply all four source evidence inputs for a source audit.')
    approved = shared_wording_fingerprints(exceptions)
    native_fingerprints = {
        (row['database'], row['table'], row['column']): (int(row['record_count']), row['records_sha256'])
        for row in input_rows(NATIVE_FINGERPRINTS)
    }
    parties = []
    if sources is not None:
        party_rows = input_rows(checks)
        parties = [(row['table'], row['column'], row['record_id'],
                    [row['party_name'], row.get('short_form')]) for row in party_rows]
        evidence = [(row['table'], row['column'], row['record_id'], row['value_sha256'])
                    for row in input_rows(record_evidence)]
        require_party_coverage(party_rows)
        checksums = dict(line.split(maxsplit=1)[::-1]
                         for line in (sources / 'SHA256SUMS').read_text().splitlines())
    files = inventory(downloads)
    work.mkdir(parents=True, exist_ok=True)
    errors = []
    with TemporaryDirectory(dir=work) as unpacked:
        for db in ('federal_reference', 'federal_rules', 'federal_enforcement'):
            with database_file(downloads, db, files, Path(unpacked)) as (file, _):
                with connect(str(file), read_only=True, config={'threads': 2}) as connection:
                    if sources is not None:
                        source = sources / f'{db}.duckdb'
                        if sha(source) != checksums.get(source.name):
                            raise ValueError(f'The {db} source snapshot does not match its checksum.')
                        connection.execute(f'ATTACH {literal(str(source.resolve()))} AS source_snapshot (READ_ONLY)')
                    errors.extend(check_identifier_values(
                        connection, native_ids, db == 'federal_enforcement', db,
                        paragraph_findings, native_fingerprints))
                    if db != 'federal_enforcement':
                        continue
                    errors.extend(check_attachment(connection, parties, approved))
                    if sources is not None:
                        install_record_identifiers(connection, sources / 'record_identifiers.tsv')
                        require_context_coverage(connection, evidence)
                        decisions, policy = prepare_read_review(
                            connection, sources / 'enforcement_text_review', 'source_snapshot')
                        errors.extend(check_record_values(connection, evidence))
                        errors.extend(check_source_context(connection, sources, decisions, policy))
                        errors.extend(check_party_sources(
                            connection, party_rows, sources / 'record_identifiers.tsv', decisions))
    return errors


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--downloads', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--party-checks', type=Path)
    parser.add_argument('--record-evidence', type=Path)
    parser.add_argument('--source-snapshots', type=Path)
    parser.add_argument('--native-ids', type=Path)
    parser.add_argument('--shared-exceptions', type=Path, default=SHARED_EXCEPTIONS)
    args = parser.parse_args()
    required = (args.party_checks, args.record_evidence, args.source_snapshots, args.native_ids)
    if any(required) and not all(required):
        parser.error('Supply all four source evidence inputs for a source audit.')
    paragraph_findings = []
    errors = run(args.downloads, args.work, args.party_checks, args.record_evidence,
                 args.source_snapshots, args.native_ids, args.shared_exceptions, paragraph_findings)
    for database, table, column, count in paragraph_findings:
        print(f'{database}.{table}.{column}: {count:,} paragraph references with eight-character text digests.')
    if errors:
        for error in errors:
            print(error)
        raise SystemExit(1)
    print('Download audit passed.')


if __name__ == '__main__':
    main()
