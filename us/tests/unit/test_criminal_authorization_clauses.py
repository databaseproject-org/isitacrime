"""Check criminal authorization clauses using example records or a supplied database."""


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
    if not con.execute("select max(build_number) >= 58 from build_log").fetchone()[0]:
        raise Skip('the supplied rules database lacks this feature')
    return con


def _n(con, sql, p=None):
    return con.execute(sql, p or []).fetchone()[0]


def test_7206_reaches_no_regulation():
    con = _db()
    assert not _n(con, """select count(*) from regulation_reaches where statute_id = 'us:usc:26:7206' and penalty_kind = 'criminal'
                          and reach_status in ('settled', 'disputed')""")
    assert _n(con, "select count(*) from penalty_tiers where statute_id = 'us:usc:26:7206'")


def test_7209_only_on_stamp_rules():
    con = _db()
    keep = {r[0] for r in con.execute("""select cfr_node_id from reach_decisions where statute_id = 'us:usc:26:7209' and action = 'keep' and node_level = 'section' and penalty_kind = 'criminal'""").fetchall()}
    assert keep and all(k.startswith(('us:cfr:26:', 'us:cfr:27:')) for k in keep)
    assert not _n(con, """select count(*) from regulation_reaches where statute_id = 'us:usc:26:7209' and penalty_kind = 'criminal'
                          and reach_status = 'settled' and cfr_section_id not in (select cfr_node_id from reach_decisions
                          where statute_id = 'us:usc:26:7209' and action = 'keep' and node_level = 'section' and penalty_kind = 'criminal')""")


def test_7203_7204_excluded_where_their_words_do_not_reach():
    con = _db()
    for statute in ('us:usc:26:7203', 'us:usc:26:7204'):
        assert _n(con, """select count(*) from reach_decisions where statute_id = ?
                           and penalty_kind = 'criminal' and node_level = 'section'
                           and action = 'set' and reach_status = 'excluded'""", [statute]), statute
        assert not _n(con, """select count(*) from regulation_reaches r join reach_decisions d
             on d.statute_id = r.statute_id and d.penalty_kind = r.penalty_kind and d.cfr_node_id = r.cfr_section_id
             where r.statute_id = ? and r.penalty_kind = 'criminal' and r.reach_status <> 'excluded'
               and d.node_level = 'section' and d.action = 'set' and d.reach_status = 'excluded'""", [statute]), statute

    assert _n(con, """select count(*) from regulation_reaches where statute_id = 'us:usc:26:7204' and cfr_section_id = 'us:cfr:26:31.6051-1'
                      and reach_status = 'settled'""")


def test_auth_gate_holds():
    con = _db()
    from us.build.recall_gates import AUTH_SQL
    assert not [r for r in con.execute(AUTH_SQL).fetchall() if r[2] is None]


def test_auth_gate_sql_on_a_small_table():
    import duckdb
    from us.build.recall_gates import AUTH_SQL
    c = connect()
    c.execute("""create table regulation_reaches as select * from (values
        ('us:cfr:1:1.1', 'us:usc:9:1', 'authorization', 'settled', 'criminal', 'us:cfr:1:1'),
        ('us:cfr:1:1.2', 'us:usc:9:1', 'authorization', 'settled', 'criminal', 'us:cfr:1:1'),
        ('us:cfr:1:1.2', 'us:usc:9:1', 'conduct', 'unsettled', 'criminal', 'us:cfr:1:1'),
        ('us:cfr:1:1.3', 'us:usc:9:1', 'authorization', 'settled', 'criminal', 'us:cfr:1:1'),
        ('us:cfr:1:1.3', 'us:usc:9:1', 'conduct', 'settled', 'criminal', 'us:cfr:1:1'),
        ('us:cfr:2:5.1', 'us:usc:9:2', 'authorization', 'settled', 'criminal', 'us:cfr:2:5'),
        ('us:cfr:2:5.2', 'us:usc:9:2', 'authorization', 'excluded', 'criminal', 'us:cfr:2:5'))
        t(cfr_section_id, statute_id, role, reach_status, penalty_kind, cfr_part_id)""")
    c.execute("create table nodes as select * from (values ('us:cfr:1:1.1', 'us:cfr:1:1'), ('us:cfr:1:1.2', 'us:cfr:1:1'), ('us:cfr:2:5.1', 'us:cfr:2:5')) t(id, parent)")
    c.execute("""create table reach_decisions as select * from (values
        ('K1', 'us:usc:9:2', 'us:cfr:2:5', 'part', 'keep', null)) t(decision_id, statute_id, cfr_node_id, node_level, action, reach_status)""")
    got = {(r[0], r[1]): r[2] for r in c.execute(AUTH_SQL).fetchall()}

    assert got == {('us:usc:9:1', 'us:cfr:1:1.1'): None, ('us:usc:9:1', 'us:cfr:1:1.2'): None, ('us:usc:9:2', 'us:cfr:2:5.1'): 'K1'}


def test_recall_checker_brief_carries_build58_readings():
    from us.build import recall_gates
    brief = (Path(recall_gates.__file__).resolve().parent / recall_gates.BRIEF).read_text()
    for words in ('except as authorized', '7206 punishes the false return', '7209', '7203 reaches a rule only when', '6051'):
        assert words in brief, words
