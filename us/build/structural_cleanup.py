"""Apply column names and types to supplied federal rules or reference databases."""


from collections import defaultdict
from us.build.resources import connect
from pathlib import Path
import json


def identifier(name):
    return '"' + name.replace('"', '""') + '"'


LOOKUPS = {
    'rules': {
        'act_heading_cites': [('provenance_values', (), ('load_id', 'provenance_kind'))],
        'acts': [('publication_notes', (), ('govinfo_link',))],
        'cfr_section_changes': [('route_details', ('link_route',),
                                 ('node_level', 'note_level', 'inherited_from_cfr_node_id'))],
        'cfr_section_successors': [('statuses', (), ('successor_status',))],
        'fr_documents': [('load_notes', ('load_id',), ('cfr_history_lookup_note',))],
        'penalty_scope_sections': [('load_details', ('load_id',), ('in_scope', 'provenance_kind', 'read_id'))],
        'reach_decisions': [('decision_details', ('decision_id',),
                             ('penalty_kind', 'action', 'priority', 'source_file', 'provenance_kind', 'load_id'))],
        'regulation_reaches': [('targets', ('target_id',), ('owner_id', 'statute_id', 'role', 'penalty_kind'))],
        'restriction_type_sections': [('routes', (), ('link_route',))],
        'statute_crime_sections': [('provenance_values', (), ('provenance_kind',))],
        'statute_notes': [('source_kinds', ('note_source',), ('note_kind',))],
    },
    'reference': {
        'activity_matches': [('load_details', ('provenance_kind',), ('load_id',))],
        'id_changes': [('builds', ('id_kind',), ('build_number',))],
        'place_rule_signer_gaps': [('provenance_values', (), ('load_id',))],
        'place_rule_signers': [('provenance_values', (), ('load_id',))],
    },
    'enforcement': {
        'fmcsa_cases': [('closing_dates', ('closed_date',), ('fiscal_year', 'source_file'))],
        'fra_case_links': [('targets', ('target_printed',), ('link_kind', 'cfr_part_id'))],
        'id_changes': [('kinds', ('id_kind',), ('why', 'build_number'))],
        'source_discrepancies': [('fields', ('kind',), ('field',)), ('sources', ('source_b',), ('source_a',))],
        'statute_punishing_sections': [('targets', ('target_id',), ('conduct_subsection', 'owner_id', 'quote'))],
        'uscg_deficiencies': [('sources', ('activity_start_date',), ('source_file', 'source_year'))],
    },
}

RELATION_NAMES = {
    'rules': {
        'cfr_section_duty': 'cfr_section_duties',
        'flat_penalty_tiers_one_rung': 'single_rung_penalty_tiers',
        'local_rule_slice': 'local_rule_slices',
        'node_id_map': 'node_id_changes',
        'penalty_tier_first_violation': 'penalty_tier_first_violations',
        'reviewed_statute_penalty_summary': 'reviewed_statute_penalty_summaries',
    },
    'reference': {'local_rule_slice': 'local_rule_slices'},
    'enforcement': {'opinion_links_dropped': 'dropped_opinion_links'},
}

COLUMN_NAMES = {
    'rules': {
        'acts': {'congress': 'congress_number'},
        'cfr_section_current_successors': {'current_cfr_node_id': 'current_cfr_section_id',
                                           'chain_cfr_node_ids': 'chain_cfr_section_ids'},
        'cfr_section_successors': {'new_cfr_node_id': 'new_cfr_section_id'},
        'penalty_tier_retirements': {'quote_from': 'quote_statute_id', 'target_quote_from': 'target_quote_statute_id'},
        'rule_versions': {'valid_from': 'valid_from_date', 'valid_to': 'valid_to_date'},
    },
    'reference': {},
    'enforcement': {
        'cfr_cite_successors': {'current_cfr_node_id': 'current_cfr_section_id', 'new_cfr_node_id': 'new_cfr_section_id'},
        'charge_cfr_successors': {'current_cfr_node_id': 'current_cfr_section_id', 'new_cfr_node_id': 'new_cfr_section_id'},
        'charge_wrapper_objects': {'object_is_felony': 'is_object_felony'},
        'rule_versions': {'valid_from': 'valid_from_date', 'valid_to': 'valid_to_date'},
    },
}

POLICY_COLUMNS = {
    'publisher': 'VARCHAR',
    'url': 'VARCHAR',
    'reuse_status': 'VARCHAR',
    'terms_url': 'VARCHAR',
    'terms_read_date': 'DATE',
    'terms_reviewed_date': 'DATE',
    'pointer_kind': 'VARCHAR',
    'use_restriction_kind': 'VARCHAR',
    'use_restriction_text': 'VARCHAR',
    'use_restriction_cite': 'VARCHAR',
    'use_restriction_barred_uses': 'VARCHAR[]',
}
REUSABLE = "('public_may_republish', 'public_attribution_required')"
DESCRIPTION = 'structural cleanup, no figure changes'


def column_list(db, catalog, name):
    return db.execute(
        'SELECT column_name, data_type FROM duckdb_columns() WHERE database_name = ? '
        'AND schema_name = \'main\' AND table_name = ? ORDER BY column_index',
        [catalog, name],
    ).fetchall()


def signature(db, relation, columns, where=''):

    expressions = ', '.join(columns)
    return db.execute(
        f'SELECT count(*), sum(hash(row({expressions}))::HUGEINT), '
        f'bit_xor(hash(row(\'structural comparison\', {expressions}))) FROM {relation} {where}'
    ).fetchone()


def table_exists(db, catalog, table):
    return bool(db.execute(
        'SELECT count(*) FROM duckdb_tables() WHERE database_name = ? AND table_name = ? AND schema_name = \'main\'',
        [catalog, table],
    ).fetchone()[0])


def register(db, catalog, name, parent, purpose, policy=False):
    table_sources = f'{identifier(catalog)}.table_sources'
    column_sources = f'{identifier(catalog)}.column_sources'
    if not table_exists(db, catalog, 'table_sources') or not table_exists(db, catalog, 'column_sources'):
        return


    db.execute(
        f"""INSERT INTO {table_sources} (table_name, provenance_kind, load_id, read_id, is_per_row, note)
            SELECT ?, coalesce(p.provenance_kind, 'script'), coalesce(p.load_id, 'structural-cleanup-2026-12-04'),
                   p.read_id, coalesce(p.is_per_row, false), ?
            FROM (VALUES (1)) x(n) LEFT JOIN {table_sources} p ON p.table_name = ?
            WHERE NOT EXISTS (SELECT 1 FROM {table_sources} WHERE table_name = ?)""",
        [name, purpose, parent, name],
    )
    for column, _type in column_list(db, catalog, name):
        if db.execute(
            f'SELECT 1 FROM {column_sources} WHERE table_name = ? AND column_name = ?', [name, column]
        ).fetchone():
            continue
        old = None if policy else db.execute(
            f'SELECT provenance_kind, read_id, load_id, note FROM {column_sources} '
            'WHERE table_name = ? AND column_name = ? LIMIT 1', [parent, column],
        ).fetchone()
        if old is None:
            if policy:
                old = ('hand fix + script', None, 'structural-cleanup-2026-12-04', purpose)
            else:
                old = db.execute(f'SELECT provenance_kind, read_id, load_id, note FROM {table_sources} WHERE table_name = ?',
                                 [name]).fetchone()
        db.execute(
            f'INSERT INTO {column_sources} (table_name, column_name, provenance_kind, read_id, load_id, note) '
            'VALUES (?, ?, ?, ?, ?, ?)', [name, column, *old],
        )


def normalize(db, catalog, logical_name, table, plans):
    physical = f'{identifier(catalog)}.main.'
    wide = physical + identifier(table)
    columns = [name for name, _type in column_list(db, catalog, table)]
    if not table_exists(db, catalog, table):
        return None
    if not columns or not set(c for _, key, values in plans for c in (*key, *values)) <= set(columns):
        return {'reason': 'wide table is missing columns required by its lookup plan'}
    moved = {column for _, _, values in plans for column in values}
    keep = [name for name in columns if name not in moved]
    keep_sql = ', '.join(map(identifier, keep))
    data_name = table + '_records'
    if table_exists(db, catalog, data_name):
        raise ValueError(f'{catalog}.{data_name} already exists')
    if db.execute('SELECT 1 FROM duckdb_indexes() WHERE database_name = ? AND table_name = ? LIMIT 1',
                  [catalog, table]).fetchone():
        return {'reason': 'the original table has an explicit index; verify its workload before replacement'}
    constraints = db.execute(
        'SELECT constraint_type, constraint_column_names FROM duckdb_constraints() '
        'WHERE database_name = ? AND table_name = ?', [catalog, table],
    ).fetchall()
    if any(kind != 'NOT NULL' for kind, _ in constraints):
        return {'reason': 'original table has a key or constraint that needs its own migration'}

    old_sig = signature(db, wide, list(map(identifier, columns)))
    if not old_sig[0]:
        return {'reason': 'there are no rows to establish the observed dependency'}
    specifications = []
    for suffix, key, dependent in plans:
        lookup_name = table + '_' + suffix
        lookup = physical + identifier(lookup_name)
        projection = ', '.join(map(identifier, (*key, *dependent)))
        select = f'SELECT DISTINCT {projection} FROM {wide}'
        if key:
            keys = ', '.join(map(identifier, key))
            ambiguous = db.execute(f'SELECT 1 FROM ({select}) GROUP BY {keys} HAVING count(*) > 1 LIMIT 1').fetchone()
        else:
            ambiguous = db.execute(f'SELECT 1 FROM ({select}) LIMIT 1 OFFSET 1').fetchone()
        if ambiguous:
            return {'reason': f'{suffix} does not determine exactly one value tuple, including nulls'}
        specifications.append((lookup_name, lookup, select, key, dependent))

    owners = {column: 'records' for column in keep}
    joins = []
    for i, (lookup_name, lookup, select, key, dependent) in enumerate(specifications):
        db.execute(f'CREATE TABLE {lookup} AS {select}')
        alias = f'lookup_{i}'
        owners.update({column: alias for column in dependent})
        if key:
            condition = ' AND '.join(
                f'records.{identifier(col)} IS NOT DISTINCT FROM {alias}.{identifier(col)}' for col in key
            )
            joins.append(f'JOIN main.{identifier(lookup_name)} {alias} ON {condition}')
        else:
            joins.append(f'CROSS JOIN main.{identifier(lookup_name)} {alias}')
    data = physical + identifier(data_name)
    order = ' ORDER BY cfr_section_id' if table == 'regulation_reaches' else ''
    db.execute(f'CREATE TABLE {data} AS SELECT {keep_sql} FROM {wide}{order}')
    for _, names in constraints:
        for name in names:
            owner = data if name in keep else next(lookup for _, lookup, _, _, dep in specifications if name in dep)
            db.execute(f'ALTER TABLE {owner} ALTER COLUMN {identifier(name)} SET NOT NULL')
    projection = ', '.join(f'{owners[c]}.{identifier(c)}' for c in columns)
    view_sql = f'SELECT {projection} FROM main.{identifier(data_name)} records ' + ' '.join(joins)
    trial = physical + identifier(table + '_comparison')
    db.execute(f'CREATE VIEW {trial} AS {view_sql}')
    new_sig = signature(db, trial, list(map(identifier, columns)))
    if new_sig != old_sig or column_list(db, catalog, table + '_comparison') != column_list(db, catalog, table):
        raise ValueError(f'{catalog}.{table}: wide and lookup-backed data differ')
    db.execute(f'DROP VIEW {trial}')
    db.execute(f'DROP TABLE {wide}')
    db.execute(f'CREATE VIEW {wide} AS {view_sql}')
    register(db, catalog, data_name, table, f'Record fields of {table}.')
    for lookup_name, _, _, key, _ in specifications:
        key_text = ', '.join(key) if key else 'one shared value for the relation'
        register(db, catalog, lookup_name, table, f'Shared fields of {table}, keyed by {key_text}.')
    db.execute(f"COMMENT ON VIEW {wide} IS 'Preserves the complete row shape of {logical_name}.'")
    return {'before': old_sig, 'after': new_sig, 'records': data_name,
            'lookups': [entry[0] for entry in specifications]}


def restore_writer_tables(db, kind, catalog=None):

    catalog = catalog or db.execute('SELECT current_database()').fetchone()[0]
    physical = f'{identifier(catalog)}.main.'
    for original, plans in LOOKUPS[kind].items():
        table = RELATION_NAMES.get(kind, {}).get(original, original)
        data = table + '_records'
        if not table_exists(db, catalog, data):
            continue
        db.execute(f'CREATE TABLE {physical}{identifier(table + "_writer")} AS SELECT * FROM {physical}{identifier(table)}')
        db.execute(f'DROP VIEW {physical}{identifier(table)}')
        db.execute(f'ALTER TABLE {physical}{identifier(table + "_writer")} RENAME TO {identifier(table)}')
        db.execute(f'DROP TABLE {physical}{identifier(data)}')
        for suffix, _, _ in plans:
            db.execute(f'DROP TABLE {physical}{identifier(table + "_" + suffix)}')


def load_source_policies(db, kind, catalog):
    records = json.loads(Path(__file__).with_name('source_reuse_policies.json').read_text())
    records = [r for r in records if r['database'] == kind]
    physical = f'{identifier(catalog)}.main.'
    policy_name = 'sources' if kind == 'reference' else 'source_policies'
    policy = physical + policy_name
    if kind == 'enforcement':

        native = {r[0] for r in db.execute(f'SELECT source_id FROM {physical}sources').fetchall()}
        expected = {r['source_id'] for r in records}
        if native != expected:
            raise ValueError(f'Add a source entry for each enforcement dataset: {sorted(native ^ expected)}')
        for column, data_type in POLICY_COLUMNS.items():
            db.execute(f'ALTER TABLE {physical}sources ADD COLUMN IF NOT EXISTS {column} {data_type}')
        setters = ', '.join(f'{column} = ?' for column in POLICY_COLUMNS)
        db.executemany(f'UPDATE {physical}sources SET {setters} WHERE source_id = ?',
                       [tuple(r[column] for column in POLICY_COLUMNS) + (r['source_id'],) for r in records])
        policy_name = 'sources'
    else:
        definitions = ', '.join(f'{column} {typ}' for column, typ in POLICY_COLUMNS.items())
        db.execute(f'CREATE TABLE IF NOT EXISTS {policy} (source_id VARCHAR PRIMARY KEY, {definitions})')
        bind = ', '.join('?' for _ in range(len(POLICY_COLUMNS) + 1))
        db.executemany(f'INSERT OR REPLACE INTO {policy} VALUES ({bind})',
                       [(r['source_id'], *(r[column] for column in POLICY_COLUMNS)) for r in records])
        if kind == 'rules':
            native = physical + 'sources'
            if table_exists(db, catalog, 'sources'):
                db.execute(f'ALTER TABLE {native} RENAME TO source_records')
            records_table = 'main.source_records'
            type_map = ("CASE r.kind WHEN 'govinfo_lsa_granule' THEN 'govinfo' WHEN 'fr_api_documents' THEN 'fedreg' "
                        "WHEN 'ecfr_versioner_page' THEN 'ecfr' WHEN 'ecfr_title_xml' THEN 'ecfr' "
                        "WHEN 'uscode_title' THEN 'uscode' ELSE NULL END")
            db.execute(f"""CREATE OR REPLACE VIEW {native} AS
                        SELECT r.*, p.source_id, p.publisher,
                               coalesce(p.reuse_status, 'terms_not_checked') AS reuse_status,
                               {', '.join(f'p.{column}' for column in POLICY_COLUMNS if column not in ('url', 'publisher', 'reuse_status'))}
                        FROM {records_table} r LEFT JOIN main.source_policies p ON p.source_id = {type_map}""")
            register(db, catalog, 'source_records', 'sources', 'Original records from the rules source catalog.')
    register(db, catalog, policy_name, 'sources', 'Reviewed source reuse decisions, dated December 3, 2026.', policy=True)
    db.execute(f"""CREATE OR REPLACE VIEW {physical}publication_checks AS
                SELECT source_id, reuse_status, use_restriction_kind, use_restriction_text, terms_url, terms_read_date
                FROM main.sources WHERE reuse_status IS NULL OR reuse_status NOT IN {REUSABLE}""")
    if kind == 'rules':
        register(db, catalog, 'sources', 'source_records', 'Source records with the reviewed policy for the publisher.', policy=True)
    register(db, catalog, 'publication_checks', 'sources', 'Sources whose records require withholding or further review.', policy=True)
    return len(records)


def rename_relations(db, kind, catalog):
    import re

    names = RELATION_NAMES[kind]
    tokens = dict(names)
    unique_column_names = {'object_is_felony', 'current_cfr_node_id', 'new_cfr_node_id', 'chain_cfr_node_ids'}
    for mapping in COLUMN_NAMES[kind].values():
        tokens.update({old: new for old, new in mapping.items() if old in unique_column_names})
    pattern = re.compile(r'\b(?:' + '|'.join(map(re.escape, tokens)) + r')\b')
    physical = f'{identifier(catalog)}.main.'
    views = db.execute(
        "SELECT view_name, sql FROM duckdb_views() WHERE database_name = ? AND schema_name = 'main' AND NOT internal",
        [catalog],
    ).fetchall()
    changed_views = [(name, ddl) for name, ddl in views if pattern.search(ddl)]
    pending = {}
    for name, ddl in changed_views:
        target = names.get(name, name)
        if target != name and not any(other == target for other, _ in views):
            db.execute(f'DROP VIEW {physical}{identifier(name)}')
        pending[target] = pattern.sub(lambda match: tokens[match[0]], ddl).partition(' AS ')[2]
    for old, new in names.items():
        if table_exists(db, catalog, old):
            db.execute(f'ALTER TABLE {physical}{identifier(old)} RENAME TO {identifier(new)}')
    for original, mapping in COLUMN_NAMES[kind].items():
        table = names.get(original, original)
        available = {col for col, _ in column_list(db, catalog, table)}
        if not table_exists(db, catalog, table):
            continue
        for old, new in mapping.items():
            if old in available:
                db.execute(f'ALTER TABLE {physical}{identifier(table)} RENAME COLUMN {identifier(old)} TO {identifier(new)}')
                if table_exists(db, catalog, 'column_sources'):
                    db.execute(f'UPDATE {physical}column_sources SET column_name = ? '
                               'WHERE table_name IN (?, ?) AND column_name = ?', [new, original, table, old])

    while pending:
        deferred = {}
        for name, sql in pending.items():
            try:
                db.execute(f'CREATE OR REPLACE VIEW {physical}{identifier(name)} AS {sql}')
            except Exception as exc:
                deferred[name] = sql
                error = exc
        if len(deferred) == len(pending):
            raise error
        pending = deferred
    for old, new in names.items():
        for registry in ('table_sources', 'column_sources'):
            if table_exists(db, catalog, registry):
                db.execute(f'UPDATE {physical}{registry} SET table_name = ? WHERE table_name = ?', [new, old])
        if column_list(db, catalog, new):
            register(db, catalog, new, new, f'Existing relation with its current name, {new}.')


def apply(db, kind):

    catalog = db.execute('SELECT current_database()').fetchone()[0]
    rename_relations(db, kind, catalog)
    results = {}
    for old, plans in LOOKUPS[kind].items():
        table = RELATION_NAMES[kind].get(old, old)
        result = normalize(db, catalog, old, table, plans)
        if result is not None:
            results[table] = result
    policy_count = load_source_policies(db, kind, catalog)
    if table_exists(db, catalog, 'loads'):
        policy_input = Path(__file__).with_name('source_reuse_policies.json')
        from hashlib import sha256
        columns = json.dumps([{'name': policy_input.name, 'sha256': sha256(policy_input.read_bytes()).hexdigest()}])
        db.execute("""INSERT OR IGNORE INTO loads (load_id, script, inputs, build_number)
                      SELECT 'structural-cleanup-2026-12-04', 'us/build/structural_cleanup.py', ?,
                             coalesce(max(build_number), 0) + 1 FROM build_log""", [columns])
    return {'lookups': results, 'reviewed_sources': policy_count}


def append_build_log(db, job, input_name, input_sha, elapsed):
    catalog = db.execute('SELECT current_database()').fetchone()[0]
    tables = [row[0] for row in db.execute(
        "SELECT table_name FROM duckdb_tables() WHERE database_name = ? AND schema_name = 'main' "
        "AND table_name NOT IN ('build_log', 'build_inputs') ORDER BY 1", [catalog]
    ).fetchall()]
    counts = {table: db.execute(f'SELECT count(*) FROM main.{identifier(table)}').fetchone()[0] for table in tables}
    build = db.execute('SELECT max(build_number) + 1 FROM build_log').fetchone()[0]
    db.execute("""INSERT INTO build_log (build_number, built_at, what_changed, row_counts, job, seconds, details)
                  VALUES (?, current_localtimestamp(), ?, ?, ?, ?, ?)""",
               [build, DESCRIPTION, json.dumps(counts), job, elapsed,
                json.dumps({'input_file': input_name, 'input_sha256': input_sha})])


def enforcement_write_phase(path, prepare=False):

    import duckdb

    from us.build.lib import TMP, refuse_live

    path = Path(refuse_live(path, 'the enforcement build database')).resolve(strict=True)
    TMP.mkdir(parents=True, exist_ok=True)
    config = {'temp_directory': str(TMP), 'memory_limit': '6GB', 'max_temp_directory_size': '4GB', 'threads': '2'}
    with connect(str(path), config=config) as db:
        db.execute('BEGIN')
        try:
            if prepare:
                restore_writer_tables(db, 'enforcement')
            else:
                from us.build.plain_values import finish_federal

                print(json.dumps(finish_federal(db, 'enforcement'), indent=2))
                build = db.execute('SELECT max(build_number) FROM build_log').fetchone()[0]
                db.execute("UPDATE loads SET build_number = ? WHERE load_id = 'structural-cleanup-2026-12-04'", [build])
                from us.build.build import refresh_build_counts

                refresh_build_counts(db)
            db.execute('COMMIT')
        except Exception:
            db.execute('ROLLBACK')
            raise


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase', choices=('prepare-enforcement', 'finish-enforcement'))
    parser.add_argument('--database', required=True, type=Path)
    args = parser.parse_args()
    enforcement_write_phase(args.database, prepare=args.phase == 'prepare-enforcement')


if __name__ == '__main__':
    main()
