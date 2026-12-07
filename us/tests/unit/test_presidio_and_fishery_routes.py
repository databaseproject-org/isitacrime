"""Check presidio and fishery routes using example records or a supplied database."""


import sys
from us.build.resources import connect
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
LINE = 'rules whose penalty is stated only in the regulation (Presidio Trust)'


class Skip(Exception):
    pass


def _db():
    import duckdb
    from us.build.lib import RULES_DB
    con = connect(str(RULES_DB), read_only=True)
    if not con.execute("select max(build_number) >= 61 from build_log").fetchone()[0]:
        raise Skip('the supplied rules database lacks this feature')
    return con


def _n(con, sql, p=None):
    return con.execute(sql, p or []).fetchone()[0]


def test_presidio_line_apart_from_the_headline():
    con = _db()
    groups = dict(con.execute("select reach_group, n_sections from prohibition_counts").fetchall())
    assert LINE in groups
    n = _n(con, """select count(*) from prohibition_section_reaches where has_conduct and is_in_force
                   and regexp_matches(cfr_section_id, '^us:cfr:36:100[1245][.]')""")
    assert groups[LINE] == n and 50 <= n <= 80, (groups[LINE], n)
    assert not _n(con, """select count(*) from prohibition_section_reaches where regexp_matches(cfr_section_id, '^us:cfr:36:100[1245][.]')
                          and criminal_reach in ('settled route', 'read yes')""")
    assert not _n(con, """select count(*) from regulation_reaches where statute_id = 'us:usc:18:1865'
                          and regexp_matches(cfr_section_id, '^us:cfr:36:100[1245][.]') and reach_status <> 'excluded'""")


def test_fishery_civil_route():
    con = _db()

    assert _n(con, """select count(*) from regulation_reaches where cfr_section_id = 'us:cfr:50:648.14' and statute_id = 'us:usc:16:1858'
                      and penalty_kind = 'civil' and reach_status = 'settled'""")
    assert not _n(con, """select count(*) from regulation_reaches where cfr_section_id = 'us:cfr:50:648.14' and statute_id = 'us:usc:16:1859'
                          and reach_status = 'settled'""")
    assert not _n(con, """select count(*) from regulation_reaches where statute_id = 'us:usc:16:1858' and reach_status = 'settled'
                          and regexp_matches(cfr_section_id, '^us:cfr:50:(635|660|679|300|404)[.]')""")

    assert _n(con, """select count(*) from prohibition_section_reaches where cfr_section_id = 'us:cfr:50:648.14' and has_conduct
                      and civil_reach = 'settled route'""") == 1


def test_held_duty_calls_settled():
    con = _db()
    rid = 'prohibition-read-sol-2026-11-24'


    for s in ('us:cfr:31:1023.210', 'us:cfr:31:1026.210', 'us:cfr:10:72.192'):
        assert _n(con, "select count(*) from prohibition_sections where cfr_section_id = ? and read_id in (?, 'prohibition-read-sol-2026-11-25') "
                       "and has_conduct", [s, rid]), s

    for s in ('us:cfr:17:230.506', 'us:cfr:17:230.504', 'us:cfr:30:75.900-2'):
        assert _n(con, "select count(*) from prohibition_sections where cfr_section_id = ? and read_id <> ? and not has_conduct", [s, rid]), s
