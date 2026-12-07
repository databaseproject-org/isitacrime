"""Check code cfr map using example records or a supplied database."""


import sys
from us.build.resources import connect
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

READ = 'code-cfr-map-2026-11-12'
KEYS = {'usc_title_summaries': ('usc_node_id', ('usc_title',)), 'usc_unit_summaries': ('usc_node_id', ('usc_chapter',)),
        'cfr_unit_summaries': ('cfr_node_id', ('cfr_chapter', 'cfr_title')), 'cfr_part_duty_labels': ('cfr_part_id', ('cfr_part',))}


class Skip(Exception):
    pass


def _db():
    import duckdb
    from us.build.lib import RULES_DB
    con = connect(str(RULES_DB), read_only=True)
    if not con.execute("select count(*) from duckdb_tables() where table_name = 'cfr_part_duty_labels'").fetchone()[0]:
        raise Skip('no map tables')
    return con


def test_every_id_is_a_node_of_its_kind_and_unique():
    con = _db()
    for t, (c, kinds) in KEYS.items():
        n, d = con.execute(f'select count(*), count(distinct {c}) from {t}').fetchone()
        assert n == d and n > 0, (t, n, d)
        bad = con.execute(f"""select count(*) from {t} x left join nodes n on n.id = x.{c}
                              where n.id is null or n.kind not in ({', '.join(repr(k) for k in kinds)})""").fetchone()[0]
        assert bad == 0, (t, bad)


def test_labels_in_the_prompt_vocabulary():
    con = _db()
    duties = {r[0] for r in con.execute('select distinct duties from cfr_part_duty_labels').fetchall()}
    assert duties <= {'private', 'internal', 'mixed', 'unclear'}, duties


def test_registered_to_the_read():

    con = _db()
    assert con.execute('select count(*) from reads where read_id = ?', [READ]).fetchone()[0] == 1
    for t in KEYS:
        r = con.execute('select provenance_kind, read_id from table_sources where table_name = ?', [t]).fetchone()
        assert r == ('model read', READ), (t, r)
        cols = {x[0] for x in con.execute("select column_name from duckdb_columns() where database_name = current_database() and table_name = ?", [t]).fetchall()}
        have = {x[0] for x in con.execute('select column_name from column_sources where table_name = ?', [t]).fetchall()}
        assert cols <= have, (t, cols - have)


def test_no_empty_strings():
    con = _db()
    for t in KEYS:
        for (c,) in con.execute("select column_name from duckdb_columns() where database_name = current_database() and table_name = ? and data_type = 'VARCHAR'", [t]).fetchall():
            assert con.execute(f"select count(*) from {t} where trim({c}) = ''").fetchone()[0] == 0, (t, c)
