"""Check typed tables using example records or a supplied database."""


import sys
from us.build.resources import connect
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))


class Skip(Exception):
    pass


def _db():
    import duckdb
    from us.build.lib import RULES_DB, REFERENCE_DB
    con = connect(str(RULES_DB), read_only=True)
    if con.execute("select count(*) from duckdb_tables() where table_name = 'facts'").fetchone()[0]:
        raise Skip('supply a rules database with the typed tables')
    have = {r[0] for r in con.execute('select database_name from duckdb_databases()').fetchall()}
    if Path(REFERENCE_DB).exists() and 'federal_reference' not in have:
        from us.build.reference import attach
        attach(con, REFERENCE_DB)
    return con


def test_load_id_names_the_loader_and_date():
    from us.build.typed_tables import load_id
    assert load_id('ecfr 2026-11-03 (us.build.loaders.cfr_tree)') == 'cfr-tree-2026-11-03'
    assert load_id('uslm 119-136 (us.build.loaders.usc_tree)') == 'usc-tree'
    assert load_id('pipeline:agencies') == 'agencies'
    assert load_id('') is None and load_id(None) is None


def test_rest_json_keeps_only_the_other_keys():
    import duckdb
    from us.build.typed_tables import rest_json
    con = connect()
    got = con.execute(f"select {rest_json('a', ['b', 'source'])}::varchar from (select '{{\"b\":1,\"c\":[1,2],\"source\":\"x\"}}' as a)").fetchone()[0]
    assert got == '{"c":[1,2]}', got
    assert con.execute(f"select {rest_json('a', ['b'])} from (select '{{\"b\":1}}' as a)").fetchone()[0] is None


def test_move_proves_and_stops_on_a_lost_value():

    import duckdb
    from us.build import typed_tables as T
    con = connect()
    con.execute("create table nodes (id varchar, kind varchar, label varchar, text varchar, source_url varchar, fingerprint varchar, parent varchar, attrs varchar)")
    con.execute("create table facts (node varchar, field varchar, item varchar, value varchar, source varchar, date varchar, evidence varchar)")
    con.execute("create table edges (src varchar, dst varchar, kind varchar, route varchar, evidence varchar, source varchar, attrs varchar)")
    con.execute("""insert into nodes values ('us:pl:1-1', 'public_law', 'Pub. L. 1-1', null, null, null, null, '{"date":"1900-01-01","congress":"1","source":"t"}'),
                                            ('us:pl:1-2', 'public_law', 'Pub. L. 1-2', null, null, null, null, '{"date":"not a date","source":"t"}')""")
    T.build_load_map(con)
    m = T.Mover(con)
    try:
        m.move_nodes('public_law', 'acts', 'law_id', T.ACT_ATTRS)
        raise AssertionError('the move should have stopped on the lost date')
    except SystemExit as e:
        assert 'enacted_date' in str(e), e
    m = T.Mover(con, strict=False)
    m.move_nodes('public_law', 'acts', 'law_id', T.ACT_ATTRS)
    assert m.report['acts']['values_lost'] == {'enacted_date': 1}, m.report


def test_graph_holds_code_units_only():
    con = _db()
    kinds = {r[0] for r in con.execute("select distinct kind from nodes").fetchall()}
    allowed = {'cfr_title', 'cfr_subtitle', 'cfr_chapter', 'cfr_subchapter', 'cfr_part', 'cfr_subpart', 'cfr_section', 'paragraph',
               'usc_title', 'usc_subtitle', 'usc_division', 'usc_subdivision', 'usc_part', 'usc_subpart', 'usc_chapter', 'usc_subchapter',
               'statute', 'usc_paragraph', 'rule_version'}
    assert kinds <= allowed, kinds - allowed
    ek = {r[0] for r in con.execute("select distinct kind from edges").fetchall()}
    assert ek <= {'authorizes', 'refers_to', 'incorporates'}, ek
    assert not con.execute("select count(*) from edges where not (starts_with(src, 'us:cfr:') or starts_with(src, 'us:usc:')) "
                           "or not (starts_with(dst, 'us:cfr:') or starts_with(dst, 'us:usc:'))").fetchone()[0]


def test_no_retired_tables_or_columns():
    con = _db()
    tabs = {r[0] for r in con.execute("select table_name from duckdb_tables() where database_name = current_database()").fetchall()}
    assert not tabs & {'facts', 'facts_history', 'paragraph_id_map'}, tabs
    cols = con.execute("""select table_name, column_name from duckdb_columns() join duckdb_tables() using (database_name, schema_name, table_name) where database_name = current_database()
                          and column_name in ('statute_node', 'jurisdiction', 'provenance', 'source_class') and table_name <> 'reads'""").fetchall()
    assert not cols, cols


def test_every_table_has_a_table_sources_row():
    con = _db()
    missing = con.execute("""select table_name from duckdb_tables() where database_name = current_database()
                             and table_name not in (select table_name from table_sources)""").fetchall()
    assert not missing, missing
    bad = con.execute("""select table_name, provenance_kind from table_sources where not list_bool_and(list_transform(string_split(provenance_kind, ' + '),
                         x -> x in ('official source', 'script', 'model read', 'hand fix')))""").fetchall()
    assert not bad, bad


def test_read_ids_and_load_ids_resolve():
    con = _db()
    bad = {}
    for t, c in con.execute("""select table_name, column_name from duckdb_columns() where database_name = current_database()
                               and column_name in ('read_id', 'load_id', 'lookup_load_id', 'ibr_load_id') and table_name not in ('reads', 'loads')""").fetchall():
        home = 'reads' if c == 'read_id' else 'loads'
        key = 'read_id' if c == 'read_id' else 'load_id'
        n = con.execute(f"select count(*) from {t} where {c} is not null and {c} not in (select {key} from {home})").fetchone()[0]
        if n:
            bad[f'{t}.{c}'] = n
    assert not bad, bad


def test_regulation_reaches_records_are_stored_and_sorted():
    con = _db()
    tables = {name for (name,) in con.execute("select table_name from duckdb_tables() where database_name = current_database()").fetchall()}
    table = 'regulation_reaches_records' if 'regulation_reaches_records' in tables else 'regulation_reaches'
    assert table in tables
    rows = [r[0] for r in con.execute(f"select cfr_section_id from {table} limit 5000").fetchall()]
    assert rows == sorted(rows)


def test_us_readme_worked_query_returns_rows():

    import re
    from us.build.lib import ENFORCEMENT_DB, ROOT
    con = _db()
    if not Path(ENFORCEMENT_DB).exists():
        raise Skip('no enforcement database')
    readme = Path(__import__('os').environ.get('RC_US_README') or ROOT / 'US/README.md')
    sql = re.search(r'```sql\n(.*?)```', readme.read_text(), re.S).group(1)
    sql = '\n'.join(l for l in sql.splitlines() if not l.strip().startswith('--'))
    sql = sql.replace("'US/federal_enforcement.duckdb'", f"'{ENFORCEMENT_DB}'")
    stmts = [s for s in sql.split(';') if s.strip() and 'federal_reference.duckdb' not in s]
    for s in stmts[:-1]:
        con.execute(s)
    rows = con.execute(stmts[-1]).fetchall()
    assert rows, 'The sample query returned no records'
