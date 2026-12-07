"""Apply recorded spans to original wording and keep unresolved text out of the export."""

from collections import defaultdict
from csv import DictReader
from hashlib import sha256

from us.build.commission_findings import commission_charge_wording, commission_projection, unrelated_charge
from us.build.release_lineage import literal, quote

MASK = '[name withheld]'
CHARGE_KEY = 'coalesce(action_id, case_id, document_id, charge_id::VARCHAR)'
DOCUMENT_KEY = 'document_id'
ACTION_KEY = 'action_id'
CHARGE_FIELDS = {'charge_text', 'disposition'}
OPINION_FIELDS = {'holding', 'quote', 'evidence', 'question', 'outcome'}
REVIEW_FIELDS = {
    'charges': (CHARGE_KEY, CHARGE_FIELDS),
    'action_case_links': (ACTION_KEY, {'evidence'}),
    'cpsc_nov_details': (ACTION_KEY, {'product_name', 'violation_description', 'action_requested'}),
    'fdic_orders': (ACTION_KEY, {'order_title'}),
    'fec_mur_details': (ACTION_KEY, {'outcome'}),
    'fec_mur_respondents': (ACTION_KEY, {'disposition'}),
    'ferc_actions': (ACTION_KEY, {'findings_text', 'sanctions_text'}),
    'fsis_court_actions': (ACTION_KEY, {'summary'}),
    'nhtsa_orders': (ACTION_KEY, {'admission', 'penalty_note', 'performance_obligations_brief', 'order_date_note'}),
    'noaa_cases': (ACTION_KEY, {'conduct', 'outcome'}),
    'nrc_actions': (ACTION_KEY, {'letter_note', 'penalty_basis'}),
    'nrc_search_actions': (ACTION_KEY, {'penalty_basis'}),
    'opinion_links': (DOCUMENT_KEY, OPINION_FIELDS),
    'dropped_opinion_links': (DOCUMENT_KEY, OPINION_FIELDS),
    'phmsa_cases': (ACTION_KEY, {'basis_for_penalty_reduction'}),
    'fra_cases': (ACTION_KEY, {'comment'}),
}
ALWAYS_READ = {
    'aphis', 'caselaw', 'caselaw2', 'caselaw_key', 'cfpb', 'cftc', 'cpsc',
    'ferc', 'fincen', 'fsis', 'ftc', 'nhtsa', 'noaa',
}


def apply_spans(text, digest, spans, candidate=None):
    if sha256(text.encode()).hexdigest() != digest:
        raise ValueError('Review decision refers to different source wording.')
    start_at = 0
    parts = []
    for start, end in sorted(spans):
        if start < start_at or end <= start or end > len(text):
            raise ValueError('The name spans overlap or fall outside the source wording.')
        parts.extend((text[start_at:start], MASK))
        start_at = end
    parts.append(text[start_at:])
    result = ''.join(parts)
    if candidate is not None and result != candidate:
        raise ValueError('The proposed wording changes characters outside the approved spans.')
    return result


def review_rows(connection, directory):
    decisions = defaultdict(list)
    if not directory.is_dir():
        raise ValueError('Supply the enforcement text reading for the snapshot.')
    with (directory / 'decisions.tsv').open(newline='') as handle:
        for row in DictReader(handle, delimiter='\t'):
            key = row['field'], row['source_record_id'], row['value_sha256']
            disposition = row['disposition']
            if disposition not in {'verbatim', 'replace', 'withhold'}:
                raise ValueError('Unrecognized text decision.')
            if disposition == 'replace':
                span = (int(row['start']), int(row['end']))
            else:
                if row['start'] or row['end']:
                    raise ValueError('Only replacements may have a span.')
                span = None
            decisions[key].append((disposition, span))
    source_policy = {}
    with (directory / 'sources.tsv').open(newline='') as handle:
        for row in DictReader(handle, delimiter='\t'):
            source = row['source_id']
            choice = row['one_off_charge_text']
            sampled = int(row['n_sampled'])
            if choice not in {'verbatim', 'read'} or source in source_policy:
                raise ValueError('Invalid or repeated source decision.')
            if choice == 'verbatim' and (source in ALWAYS_READ or sampled < min(20, int(row['n_distinct']))):
                raise ValueError('The source needs a reading or a complete source sample.')
            source_policy[source] = choice
    connection.execute('''
        CREATE TEMP TABLE name_span_decisions(
            field VARCHAR, source_record_id VARCHAR, value_sha256 VARCHAR,
            disposition VARCHAR, start_at INTEGER, end_at INTEGER,
            UNIQUE (field, source_record_id, value_sha256, start_at, end_at)
        )
    ''')
    stored = [
        (*key, disposition, *(span or (None, None)))
        for key, results in decisions.items() for disposition, span in results
    ]
    if stored:
        connection.executemany('INSERT INTO name_span_decisions VALUES (?, ?, ?, ?, ?, ?)', stored)
    return decisions, source_policy


def source_policy_filter(field, source_policy):
    if field != 'charges.charge_text':
        return 'true'
    reviewed = [literal(source) for source, choice in source_policy.items() if choice == 'read']
    return 'source_id IN (' + ', '.join(reviewed) + ')' if reviewed else 'false'


def original_value(table, column, field):
    if table == 'ferc_actions':
        return commission_projection(column, 'ferc_actions')
    if table == 'charges' and column == 'charge_text':
        return commission_charge_wording('charges', field)
    return field


def review_query(table, column, source_policy, snapshot='federal_enforcement'):
    key, _ = REVIEW_FIELDS[table]
    policy = source_policy_filter(f'{table}.{column}', source_policy)
    field = quote(column)
    source = 'source_id' if table == 'charges' else "'source'"
    if table == 'action_case_links':
        source = (f'(SELECT a.source_id FROM {snapshot}.agency_actions a '
                  'WHERE a.action_id=action_case_links.action_id)')
    elif table in ('opinion_links', 'dropped_opinion_links'):
        source = "coalesce(read_id, link_route, 'court opinions')"
    raw = original_value(table, column, field)
    if table == 'charges':
        policy = f'({policy}) AND NOT {unrelated_charge()}'
    return f"""
        WITH records AS (
            SELECT ({key}) AS source_record_id, ({raw}) AS value, {source} AS source_id
            FROM {snapshot}.{table} WHERE {field} IS NOT NULL AND ({policy})
        ), distinct_records AS (
            SELECT DISTINCT source_record_id, value, source_id FROM records
        ), frequencies AS (
            SELECT source_id, value, count(*) AS n_actions
            FROM distinct_records GROUP BY source_id, value
        )
        SELECT source_record_id, d.value, d.source_id, n_actions
        FROM distinct_records d JOIN frequencies f USING (value, source_id)
    """


def prepare_read_review(connection, directory, snapshot='federal_enforcement'):
    decisions, source_policy = review_rows(connection, directory)
    sources = connection.execute(
        f'SELECT source_id, count(DISTINCT charge_text) FROM {snapshot}.charges '
        'WHERE charge_text IS NOT NULL GROUP BY source_id'
    ).fetchall()
    missing = {source for source, _ in sources} - source_policy.keys()
    if missing:
        raise ValueError('The enforcement charge text source review is incomplete for ' + ', '.join(sorted(missing)))
    return decisions, source_policy


def compile_read_review(connection, table, decisions, source_policy, snapshot='federal_enforcement'):
    if table not in REVIEW_FIELDS:
        return {}
    _, fields = REVIEW_FIELDS[table]
    connection.execute('''
        CREATE OR REPLACE TEMP TABLE published_enforcement_text(
            field VARCHAR, source_record_id VARCHAR, value_sha256 VARCHAR, value VARCHAR,
            PRIMARY KEY (field, source_record_id, value_sha256)
        )
    ''')
    stats = {}
    for column in sorted(fields):
        field = f'{table}.{column}'
        results = connection.execute(review_query(table, column, source_policy, snapshot)).fetchall()
        approved, tally = {}, defaultdict(int)
        for record, text, source, frequency in results:
            digest = sha256(text.encode()).hexdigest()
            recorded = decisions.get((field, record, digest))
            if recorded is None and frequency >= 3:
                tally[source, 'verbatim'] += 1
                continue
            tally[source, 'read' if recorded else 'unread'] += 1
            mode, value = next(iter(recorded or [('withhold', None)]))[0], None
            if recorded:
                try:
                    dispositions = {disposition for disposition, _ in recorded}
                    if len(dispositions) != 1:
                        raise ValueError('The record has conflicting decisions.')
                    if mode != 'withhold':
                        value = apply_spans(text, digest, [span for _, span in recorded if span is not None])
                except ValueError:
                    mode = 'withhold'
                    tally[source, 'rejected'] += 1
            tally[source, mode] += 1
            approved[field, record, digest] = value
        if approved:
            connection.executemany(
                'INSERT INTO published_enforcement_text VALUES (?, ?, ?, ?)',
                [(*key, value) for key, value in approved.items()],
            )
        stats.update({(field, *key): count for key, count in tally.items()})
    if any(key[-1] == 'unread' for key in stats):
        raise ValueError(f'The text review for {table} has unresolved source values.')
    return stats


def reviewed_projection(table, column, relation, raw=None):
    definition = REVIEW_FIELDS.get(table)
    if definition is None or column not in definition[1]:
        return None
    key = definition[0]
    if table == 'charges':
        fields = ('action_id', 'case_id', 'document_id', 'charge_id::VARCHAR')
        key = 'coalesce(' + ', '.join(f'{relation}.{field}' for field in fields) + ')'
    else:
        key = f'{relation}.{key}'
    raw = raw or f'{relation}.{quote(column)}'
    location = literal(f'{table}.{column}')
    alias = quote(f'reviewed_{column}')
    record_key = quote(f'reviewed_{column}_record')
    value_hash = quote(f'reviewed_{column}_digest')
    value = quote(f'reviewed_{column}_wording')
    join = f"""LEFT JOIN (
        SELECT source_record_id AS {record_key}, value_sha256 AS {value_hash}, value AS {value}
        FROM published_enforcement_text WHERE field={location}
    ) AS {alias} ON {alias}.{record_key}=({key}) AND {alias}.{value_hash}=sha256({raw})"""
    expression = f'CASE WHEN {alias}.{record_key} IS NOT NULL THEN {alias}.{value} ELSE {raw} END'
    return expression, join
