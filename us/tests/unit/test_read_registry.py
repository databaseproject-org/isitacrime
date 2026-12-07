"""Check read registry using example records or a supplied database."""


import sys
from us.build.resources import connect
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))


class Skip(Exception):
    pass


def _db():
    import duckdb
    from us.build.lib import RULES_DB
    con = connect(str(RULES_DB), read_only=True)
    if not con.execute("select count(*) from duckdb_tables() where table_name = 'reads'").fetchone()[0]:
        raise Skip('no reads table')
    return con


def test_read_ids_unique():
    con = _db()
    n, d = con.execute('select count(*), count(distinct read_id) from reads').fetchone()
    assert n == d and n > 0, (n, d)


def test_every_row_read_id_is_a_read():
    from us.build.lib import LINK_TABLES, PENALTY_TABLES
    con = _db()
    bad = {}
    for t in list(PENALTY_TABLES) + list(LINK_TABLES):
        if not con.execute(f"select count(*) from duckdb_columns() where database_name = current_database() and table_name = '{t}' and column_name = 'read_id'").fetchone()[0]:
            continue
        x = con.execute(f'select count(*) from {t} where read_id is not null and read_id not in (select read_id from reads)').fetchone()[0]
        if x:
            bad[t] = x
    assert not bad, bad


def test_penalty_rows_from_a_read_name_it():


    con = _db()
    for t in ('penalty_sections', 'penalty_tiers', 'penalty_offenses', 'penalty_grades', 'penalty_targets', 'penalty_limits',
              'penalty_enhancements', 'penalty_raises'):

        extra = " and provenance_kind is distinct from 'official source + script'" if t == 'penalty_targets' else ''
        x = con.execute(f"select count(*) from {t} where read_id is null and provenance_kind is distinct from 'hand fix'{extra}").fetchone()[0]
        assert x == 0, (t, x)
    if con.execute("select count(*) from duckdb_columns() where table_name = 'penalty_offense_classes' and column_name = 'read_id'").fetchone()[0]:
        assert con.execute('select count(*) from penalty_offense_classes where read_id is not null').fetchone()[0] == 0


def test_every_column_has_a_source():
    con = _db()
    have = set(con.execute('select table_name, column_name from column_sources').fetchall())

    cols = con.execute("select table_name, column_name from duckdb_columns() d join duckdb_tables() t using (database_name, schema_name, table_name) "
                       "where d.database_name = current_database()").fetchall()
    missing = [f'{t}.{c}' for t, c in cols if (t, c) not in have]
    assert not missing, missing[:10]


def test_excerpt_reread_rows_join_their_read():
    con = _db()
    n = con.execute("""select count(*) from penalty_sections s join reads r using (read_id)
                       where r.read_id = 'excerpt-reread-2026-11-08'""").fetchone()[0]
    assert n == 453, n
