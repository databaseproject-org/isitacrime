"""Check route switches and legacy citations using example records or a supplied database."""


import sys
from us.build.resources import connect
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))


class Skip(Exception):
    pass


def test_rul185_switch():
    from us.build.views import REACH_SQL, STATUTE_GRANT_DUTY
    assert STATUTE_GRANT_DUTY is True
    assert 'procedure or organization in an agency-internal part' in REACH_SQL


def _db():
    import duckdb
    from us.build.lib import RULES_DB
    con = connect(str(RULES_DB), read_only=True)
    if not con.execute("select count(*) from reach_decisions where statute_id='us:usc:49:524' and cfr_node_id='us:cfr:49:173' and penalty_kind='criminal' and reach_status='unsettled'").fetchone()[0]:
        raise Skip('the supplied rules database lacks this feature (no settled-check decisions)')
    return con


def _settled(con, st, kind, where, params=()):
    return con.execute(f"""select count(*) from regulation_reaches r where r.statute_id = ? and r.penalty_kind = ? and r.reach_status = 'settled'
                           and ({where})""", [st, kind, *params]).fetchone()[0]


def _keeps(con, st, kind):
    return {r[0] for r in con.execute("""select cfr_node_id from reach_decisions where action = 'keep' and statute_id = ?
                                         and coalesce(penalty_kind, ?) = ?""", [st, kind, kind]).fetchall()}


def test_db_sc50_section_lines():
    con = _db()
    rows = con.execute("""select distinct d.statute_id, d.penalty_kind, d.cfr_node_id from reach_decisions d
                          where d.decision_id like 'SC50\\_%' escape '\\' and d.node_level = 'section'""").fetchall()
    assert len(rows) >= 575, len(rows)
    live = con.execute("""select count(*) from regulation_reaches r join (select distinct statute_id, penalty_kind, cfr_node_id from reach_decisions
                          where decision_id like 'SC50\\_%' escape '\\' and node_level = 'section') d
                          on d.statute_id = r.statute_id and d.penalty_kind = r.penalty_kind and d.cfr_node_id = r.cfr_section_id
                          where r.reach_status <> 'excluded'""").fetchone()[0]
    assert live == 0, live


def test_db_sc50p_part_lines():
    con = _db()
    bad = con.execute("""select r.statute_id, r.penalty_kind, r.cfr_section_id, r.reach_basis from regulation_reaches r
                         join (select distinct statute_id, penalty_kind, cfr_node_id from reach_decisions where decision_id like 'SC50P\\_%' escape '\\') d
                           on d.statute_id = r.statute_id and d.penalty_kind = r.penalty_kind and d.cfr_node_id = r.cfr_part_id
                         where r.reach_status = 'settled' and r.cfr_section_id not in
                               (select cfr_node_id from reach_decisions k where k.action = 'keep' and k.statute_id = r.statute_id)
                           and r.cfr_section_id not in (select cfr_node_id from reach_decisions h where h.statute_id = r.statute_id
                               and h.priority > 25 and h.node_level = 'section' and h.reach_status = 'settled')""").fetchall()
    assert not bad, bad[:5]


def test_db_scr_rules():
    con = _db()

    assert _settled(con, 'us:usc:42:262', 'criminal', "r.target_id = 'us:usc:42:262#2'") == 0

    assert _settled(con, 'us:usc:21:333', 'civil', "r.reach_basis like 'agency statement%'") == 0
    assert _settled(con, 'us:usc:21:333', 'criminal', "r.reach_basis like 'agency statement%'") > 0

    assert _settled(con, 'us:usc:49:522', 'criminal', "r.target_id = 'us:usc:49:522#2' and regexp_matches(r.cfr_part_id, '^us:cfr:49:3[5-9][0-9]$')") == 0

    assert _settled(con, 'us:usc:47:511', 'civil', "true") <= len(_keeps(con, 'us:usc:47:511', 'civil'))

    k = _keeps(con, 'us:usc:15:78u-1', 'civil')
    assert {'us:cfr:17:240.10b-5', 'us:cfr:17:240.14e-3'} <= k
    assert _settled(con, 'us:usc:15:78u-1', 'civil', "r.cfr_part_id in ('us:cfr:17:210', 'us:cfr:17:240') and not list_contains(?, r.cfr_section_id)"
                    " and r.target_id in ('us:usc:15:78u-1!civil:1#2', 'us:usc:15:78u-1!civil:2#2')", [sorted(k)]) == 0

    k = _keeps(con, 'us:usc:49:30165', 'civil')
    assert 'us:cfr:49:395.8' in k
    assert _settled(con, 'us:usc:49:30165', 'civil', "r.target_id = 'us:usc:49:30165!civil:1#38' and r.grant_statute_id = 'us:usc:49:31137'"
                    " and regexp_matches(r.cfr_part_id, '^us:cfr:49:39[0-9]$') and not list_contains(?, r.cfr_section_id)", [sorted(k)]) == 0

    for kind in ('criminal', 'civil'):
        assert _settled(con, 'us:usc:42:263a', kind, "r.cfr_part_id = 'us:cfr:21:211'") == 0

    assert _settled(con, 'us:usc:30:195', 'criminal', "r.grant_statute_id = 'us:usc:30:185' and regexp_matches(r.cfr_part_id, '^us:cfr:49:19[0-9]$')") == 0

    assert _settled(con, 'us:usc:36:509', 'criminal', "r.cfr_section_id like 'us:cfr:11:%' and r.cfr_section_id <> 'us:cfr:11:110.20'") == 0


    b55 = con.execute("select count(*) from duckdb_tables() where table_name = 'prohibition_sections'").fetchone()[0]
    settled = con.execute("""select count(*) from regulation_reaches where statute_id = 'us:usc:49:524' and penalty_kind = 'criminal'
                          and cfr_section_id = 'us:cfr:49:172.406' and reach_status = 'settled'""").fetchone()[0]
    assert (settled == 0) if b55 else (settled > 0)


def test_db_rul178_version_links():
    con = _db()
    if not con.execute("select count(*) from edges where route = 'version_authority_line'").fetchone()[0]:
        raise Skip('the version authority links are absent')
    n, secs = con.execute("""select count(*), count(distinct dst) from edges where kind = 'authorizes'
                             and route in ('version_authority_line', 'version_transferred_cite')""").fetchone()
    assert n >= 4900 and secs >= 290, (n, secs)
    no_version = con.execute("""select count(distinct dst) from edges e where kind = 'authorizes' and route = 'version_authority_line'
                                and not exists (select 1 from nodes v where v.parent = e.dst and v.kind = 'rule_version')""").fetchone()[0]
    assert no_version == 0, no_version


def test_db_rul185_no_statute_route_on_internal_procedure():
    con = _db()
    n = con.execute("""with aip as (select regexp_extract(cfr_section_id, '^(us:cfr:[^:]+:[^.:]+)', 1) part_id from cfr_section_duties group by 1
                                    having avg(case when duty_label = 'duties on the public' then 1 else 0 end) <= 0.10)
                       select count(*) from regulation_reaches r join cfr_section_duties d on d.cfr_section_id = r.cfr_section_id
                       where d.duty_label = 'procedure or organization' and r.grant_from = 'statute_grant' and r.reach_status <> 'excluded'
                         and regexp_extract(r.cfr_section_id, '^(us:cfr:[^:]+:[^.:]+)', 1) in (select part_id from aip)
                         and r.reach_basis not like '%decision%' and r.reach_basis not like 'no duty%'""").fetchone()[0]
    m = con.execute("select count(*) from regulation_reaches where reach_basis like '%agency-internal part%'").fetchone()[0]
    assert m > 0, m
    assert n == 0, n


def test_db_target_corrections_kept():


    con = _db()
    got = dict(con.execute("""select target_id, target_usc_node_id from penalty_targets
                              where target_id in ('us:usc:18:2252A!offense:8#6', 'us:usc:21:861!offense:1#1', 'us:usc:21:861!offense:2#1')""").fetchall())
    new = con.execute("select count(*) from reach_decisions where priority = 71").fetchone()[0]
    assert got.get('us:usc:18:2252A!offense:8#6') == ('us:usc:18:ch:117' if new else 'us:usc:18:ch:110'), got
    for t in ('us:usc:21:861!offense:1#1', 'us:usc:21:861!offense:2#1'):
        assert got.get(t) == ('us:usc:21:ch:13:subch:I' if new else 'us:usc:21:ch:13:subch:II'), got
