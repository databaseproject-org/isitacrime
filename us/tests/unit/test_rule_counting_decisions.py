"""Check rule counting decisions using example records or a supplied database."""


import sys
from us.build.resources import connect
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))


class Skip(Exception):
    pass


def test_switches():
    from us.build.views import DUTY_FROM_READ, ENGINE_SETTLED_BASES, HELD_AGAINST_READ, PROHIBITION_VIEWS
    assert DUTY_FROM_READ is False
    assert 'exact cite (statute route)' in ENGINE_SETTLED_BASES and 'exact cite (two-step chain)' in ENGINE_SETTLED_BASES
    assert HELD_AGAINST_READ.endswith(': ')

    assert "Internal Revenue Code''s general penalties" not in PROHIBITION_VIEWS['prohibition_counts']


def test_wilson():
    from us.build.recall_gates import wilson
    lo, hi = wilson(6, 20)
    assert 0.14 < lo < 0.16 and 0.51 < hi < 0.53
    assert wilson(0, 0) == [None, None]


def _db():
    import duckdb
    from us.build.lib import RULES_DB
    con = connect(str(RULES_DB), read_only=True)
    cols = {r[0] for r in con.execute("select column_name from duckdb_columns() where table_name = 'regulation_reaches'").fetchall()}
    if 'is_pair_check_yes' not in cols:
        raise Skip('the supplied rules database lacks this feature')
    return con


def _n(con, sql, p=None):
    return con.execute(sql, p or []).fetchone()[0]


def test_chain_routes():
    con = _db()
    assert _n(con, """select count(distinct cfr_section_id) from regulation_reaches where statute_id = 'us:usc:15:2615' and penalty_kind = 'criminal'
                      and role = 'conduct' and reach_status = 'settled' and cfr_part_id = 'us:cfr:40:721'""") > 1000
    assert not _n(con, """select count(*) from regulation_reaches where grant_from = 'chain_rule' and reach_status = 'settled'
                          and reach_basis like '%outside the subject%'""")
    lim = con.execute("""select distinct target_id, grant_statute_id from reach_routes where route = 'chain_limit'""").fetchall()
    if lim:
        bad = _n(con, """with l as (select target_id, grant_statute_id, list(cfr_node_id) u from reach_routes where route = 'chain_limit' group by all)
            select count(*) from regulation_reaches r join l using (target_id, grant_statute_id)
            join nodes s on s.id = r.cfr_section_id
            where r.grant_from = 'chain_rule' and r.reach_status = 'settled'
              and not list_contains(l.u, r.cfr_section_id) and not list_contains(l.u, r.cfr_part_id)
              and not list_contains(l.u, s.parent) and not exists (select 1 from nodes p where p.id = s.parent and list_contains(l.u, p.parent))
              and r.cfr_section_id not in ('us:cfr:29:1620.32')""")
        assert bad == 0, bad


def test_park_service_penalty():
    con = _db()
    left = _n(con, """select count(distinct p.cfr_section_id) from prohibition_sections p
        where p.has_conduct and regexp_matches(p.cfr_section_id, '^us:cfr:36:[1-7]\\.')
          and exists (select 1 from regulation_reaches r where r.cfr_section_id = p.cfr_section_id and r.statute_id = 'us:usc:18:1865'
                      and r.grant_statute_id = 'us:usc:54:100751')
          and not exists (select 1 from regulation_reaches r where r.cfr_section_id = p.cfr_section_id and r.statute_id = 'us:usc:18:1865'
                          and r.penalty_kind = 'criminal' and r.reach_status = 'settled')""")

    assert left <= 1, left
    assert not _n(con, """select count(*) from regulation_reaches where statute_id = 'us:usc:18:1865' and reach_status = 'settled'
                          and not starts_with(cfr_section_id, 'us:cfr:36:')""")
    assert not _n(con, "select count(*) from regulation_reaches where statute_id = 'us:usc:18:1865' and reach_basis like 'subsection not shown%'")


def test_p04_p05_p06_p07():
    con = _db()
    assert not _n(con, """select count(*) from regulation_reaches where statute_id = 'us:usc:49:526' and penalty_kind = 'criminal'
                          and reach_status in ('settled', 'disputed') and try_cast(split_part(cfr_part_id, ':', 4) as int) between 350 and 399
                          and cfr_part_id like 'us:cfr:49:%'""")
    assert not _n(con, """select count(*) from regulation_reaches where statute_id = 'us:usc:46:4311' and penalty_kind = 'criminal'
                          and reach_status = 'disputed'""")
    assert not _n(con, """select count(*) from regulation_reaches where statute_id = 'us:usc:42:271' and cfr_section_id = 'us:cfr:42:71.43'
                          and reach_status = 'settled'""")

    assert not _n(con, """select count(*) from regulation_reaches where statute_id = 'us:usc:21:333' and reach_status = 'settled'
                          and list_contains(['us:cfr:21:820.65', 'us:cfr:21:820.130', 'us:cfr:21:820.140'], cfr_section_id)""")


def test_p08():
    con = _db()
    for st in ('us:usc:42:300gg-15', 'us:usc:30:195'):
        assert not _n(con, """select count(*) from regulation_reaches where statute_id = ? and penalty_kind = 'criminal'
                              and reach_status in ('settled', 'disputed', 'unsettled')""", [st]), st
    assert not _n(con, """select count(*) from regulation_reaches where target_id = 'us:usc:21:841!offense:9#2' and reach_status in ('settled', 'disputed')""")
    assert not _n(con, """select count(*) from regulation_reaches where statute_id = 'us:usc:15:50' and penalty_kind = 'criminal'
                          and reach_status in ('settled', 'disputed', 'unsettled') and cfr_part_id <> 'us:cfr:16:2'""")


def test_pair_check_boolean_and_answers():
    con = _db()
    types = dict(con.execute("select column_name, data_type from duckdb_columns() where table_name = 'regulation_reaches'").fetchall())
    assert types['is_pair_check_yes'] == 'BOOLEAN' and 'pair_check' not in types
    types = dict(con.execute("select column_name, data_type from duckdb_columns() where table_name = 'prohibition_route_answers'").fetchall())
    assert types['is_reached'] == 'BOOLEAN' and 'reaches' not in types
    assert not _n(con, """select count(*) from (select cfr_section_id, statute_id, penalty_kind, asked_as from prohibition_route_answers
                          group by all having count(*) > 1)""")


def test_one_duty_answer():
    from us.build.views import DUTY_FROM_READ
    con = _db()
    if not DUTY_FROM_READ:
        assert not _n(con, "select count(*) from regulation_reaches where reach_basis like 'no duty: the section imposes no duty (model read; a broad grant%'")
        return
    assert not _n(con, "select count(*) from cfr_section_duties where cfr_section_id in (select cfr_section_id from prohibition_sections)")
    assert not _n(con, """select count(*) from regulation_reaches r join prohibition_sections p using (cfr_section_id)
                          where r.reach_basis like '%(duty map; a broad grant gives it no route)'""")


def test_counts():
    con = _db()
    rows = {r[0]: r[1] for r in con.execute("select reach_group, n_sections from prohibition_counts").fetchall()}

    assert not any('Internal Revenue Code' in g for g in rows)

    every = _n(con, """select count(*) from prohibition_section_reaches where has_conduct and is_in_force and criminal_reach in ('settled route', 'read yes')""")
    assert rows['criminal'] == every

    assert not _n(con, """with dead as (select cfr_section_id, statute_id, penalty_kind from regulation_reaches where role = 'conduct'
                                        group by all having bool_and(reach_status = 'excluded')),
                               y as (select distinct a.cfr_section_id, a.penalty_kind from prohibition_route_answers a
                                     where a.asked_as = 'open' and a.is_reached and (a.cfr_section_id, a.statute_id, a.penalty_kind) not in
                                     (select (cfr_section_id, statute_id, penalty_kind) from dead))
                          select count(*) from prohibition_section_reaches p where p.criminal_reach = 'read yes'
                          and p.cfr_section_id not in (select cfr_section_id from y where penalty_kind = 'criminal')""")


def test_route_families_and_dives():
    con = _db()
    left = _n(con, """select count(*) from regulation_reaches r join reach_decisions d on d.decision_id like 'PC53_F%' and d.action = 'set'
                      and d.statute_id = r.statute_id and (d.penalty_kind is null or d.penalty_kind = r.penalty_kind)
                      and d.node_level = 'part' and d.cfr_node_id = r.cfr_part_id
                      where r.reach_status = 'unsettled'

                        and r.reach_basis not in (select reach_basis from reach_decisions where priority > 8 and reach_basis is not null)
                        and not exists (select 1 from reach_decisions k join nodes sn on sn.id = r.cfr_section_id
                                        where k.decision_id like 'PC53_%keep' and k.statute_id = r.statute_id
                                        and (k.cfr_node_id = r.cfr_part_id or k.cfr_node_id = sn.parent or k.cfr_node_id = r.cfr_section_id))""")
    assert left == 0, left
    left = _n(con, """select count(*) from regulation_reaches r join reach_decisions d on d.decision_id like 'DV56_%' and d.reach_status = 'excluded'
                      and d.node_level = 'section' and d.cfr_node_id = r.cfr_section_id and d.statute_id = r.statute_id
                      and (d.penalty_kind is null or d.penalty_kind = r.penalty_kind) and (d.target_id is null or d.target_id = r.target_id)
                      where r.reach_status = 'settled'""")
    assert left == 0, left
