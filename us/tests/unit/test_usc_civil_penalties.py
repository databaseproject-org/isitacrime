"""Check usc civil penalties using example records or a supplied database."""


import re
from us.build.resources import connect
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

TABLES = ('civil_penalty_sections', 'civil_penalties', 'civil_penalty_amounts', 'civil_penalty_pointers', 'civil_penalty_targets')


class Skip(Exception):
    pass


FOLDED = """(select target_id, owner_id, target_statute_id, target_paragraph_id,
                   case target_kind when 'body of law' then 'other' else target_kind end as target_kind,
                   case when target_kind = 'instrument' then other_kind end as instrument_kind
            from penalty_targets where owner_level in ('civil penalty', 'civil pointer'))"""


def _folded(con):
    return not con.execute("select count(*) from duckdb_tables() where table_name = 'civil_penalty_targets'").fetchone()[0]


def _targets(con):
    return FOLDED if _folded(con) else 'civil_penalty_targets'


def _tables(con):
    return TABLES[:-1] if _folded(con) else TABLES


def _db():
    import duckdb
    from us.build.lib import RULES_DB
    con = connect(str(RULES_DB), read_only=True)
    if not con.execute("select count(*) from duckdb_tables() where table_name = 'civil_penalties'").fetchone()[0]:
        raise Skip('no civil tables')
    return con


def test_ids_unique_and_shaped():
    con = _db()
    for t, c, rx in (('civil_penalties', 'civil_penalty_id', r'us:usc:[^!\s]+!civil:\d+'),
                     ('civil_penalty_pointers', 'civil_pointer_id', r'us:usc:[^!\s]+!civil_pointer:\d+'),
                     (_targets(con), 'target_id', r'us:usc:[^!\s]+!civil(_pointer)?:\d+#\d+'),
                     ('civil_penalty_sections', 'statute_id', r'us:usc:\S+')):
        ids = [r[0] for r in con.execute(f'select {c} from {t}').fetchall()]
        assert len(ids) == len(set(ids)), (t, len(ids) - len(set(ids)))
        bad = [i for i in ids if not re.fullmatch(rx, i or '')]
        assert not bad, (t, bad[:3])
    n, d = con.execute("select count(*), count(distinct (civil_penalty_id, rung)) from civil_penalty_amounts").fetchone()
    assert n == d, (n, d)


def test_links_hold():


    con = _db()
    for t, c, kind in (('civil_penalty_sections', 'statute_id', 'statute'), ('civil_penalties', 'statute_id', 'statute'),
                       ('civil_penalties', 'paragraph_id', 'usc_paragraph'), ('civil_penalty_pointers', 'penalty_statute_id', 'statute'),
                       (_targets(con), 'target_statute_id', 'statute'), (_targets(con), 'target_paragraph_id', 'usc_paragraph')):
        bad = con.execute(f"select count(*) from {t} x left join nodes n on n.id = x.{c} where x.{c} is not null and (n.id is null or n.kind <> '{kind}')").fetchone()[0]
        assert bad == 0, (t, c, bad)
    assert con.execute("""select count(*) from civil_penalties p where not exists
                          (select 1 from civil_penalty_amounts a where a.civil_penalty_id = p.civil_penalty_id and a.rung = 0)""").fetchone()[0] == 0
    assert con.execute("""select count(*) from civil_penalty_amounts a where a.civil_penalty_id not in (select civil_penalty_id from civil_penalties)""").fetchone()[0] == 0
    assert con.execute(f"""select count(*) from {_targets(con)} t where t.owner_id not in
                          (select civil_penalty_id from civil_penalties union all select civil_pointer_id from civil_penalty_pointers)""").fetchone()[0] == 0
    assert con.execute("select count(*) from civil_penalties where split_part(civil_penalty_id, '!', 1) <> statute_id").fetchone()[0] == 0

    assert con.execute("""select count(*) from civil_penalty_sections s where (kind = 'civil penalty section') <>
                          exists (select 1 from civil_penalties p where p.statute_id = s.statute_id)""").fetchone()[0] == 0
    assert con.execute("select count(*) from civil_penalties where statute_id not in (select statute_id from civil_penalty_sections)").fetchone()[0] == 0


def test_vocabularies():
    con = _db()
    vocab = {('civil_penalty_sections', 'kind'): {'civil penalty section', 'points elsewhere', 'no civil penalty'},
             ('civil_penalties', 'imposed_by'): {'agency assessment', 'civil action', 'either'},
             ('civil_penalty_amounts', 'amount_basis'): {'per violation', 'per day', 'per violation per day', 'total', 'as printed'},
             (_targets(con), 'target_kind'): {'statute', 'unit', 'regulation', 'instrument', 'other'},
             (_targets(con), 'instrument_kind'): {'order', 'permit or license'}}
    for (t, c), allowed in vocab.items():
        got = {r[0] for r in con.execute(f'select distinct {c} from {t} where {c} is not null').fetchall()}
        assert got <= allowed, (t, c, got - allowed)

    for printed, usd in con.execute("select max_amount_printed, max_usd from civil_penalty_amounts where max_usd is not null").fetchall():
        assert float(re.sub(r'[^\d.]', '', printed)) == usd, (printed, usd)


def test_registered_to_the_read():
    con = _db()
    if _folded(con):
        bad =con.execute("""select count(*) from penalty_targets where owner_level in ('civil penalty', 'civil pointer')
                              and (provenance_kind <> 'model read + script' or read_id is distinct from
                                   (select read_id from table_sources where table_name = 'civil_penalties'))""").fetchone()[0]
        assert bad == 0, bad
    for t in _tables(con):
        r = con.execute('select provenance_kind, read_id from table_sources where table_name = ?', [t]).fetchone()
        assert r and r[0] == 'model read + script' and r[1], (t, r)
        assert con.execute('select count(*) from reads where read_id = ?', [r[1]]).fetchone()[0] == 1, r[1]
        cols = {x[0] for x in con.execute("select column_name from duckdb_columns() where database_name = current_database() and table_name = ?", [t]).fetchall()}
        have = {x[0] for x in con.execute('select column_name from column_sources where table_name = ?', [t]).fetchall()}
        assert cols <= have, (t, cols - have)


def test_no_empty_strings():
    con = _db()
    for t in _tables(con):
        for (c,) in con.execute("select column_name from duckdb_columns() where database_name = current_database() and table_name = ? and data_type = 'VARCHAR'", [t]).fetchall():
            assert con.execute(f"select count(*) from {t} where trim({c}) = ''").fetchone()[0] == 0, (t, c)
