"""Check fcc ferc targets and classes using example records or a supplied database."""


import sys
from us.build.resources import connect
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from us.build.loaders.target_overrides import apply_target_overrides


class Skip(Exception):
    pass


def _db():
    import duckdb
    from us.build.lib import RULES_DB, REFERENCE_DB
    con = connect(str(RULES_DB), read_only=True)
    if not con.execute("select count(*) from reach_decisions where priority = 71").fetchone()[0]:
        raise Skip('the supplied rules database lacks this feature')
    from us.build.reference import attach
    attach(con, REFERENCE_DB)
    return con


def test_override_fails_closed():
    try:
        apply_target_overrides([{'target_id': 'a', 'role': 'x'}], [{'target_id': 'a', 'operation': 'set', 'before': {'role': 'y'}, 'after': {}}])
    except ValueError:
        return
    raise AssertionError('a changed source row was accepted')


def test_missing_classes():
    con = _db()
    ids = "('us:usc:26:5861', 'us:usc:18:1349', 'us:usc:21:846', 'us:usc:21:963')"
    got = dict(con.execute(f"select statute_id, offense_class from federal_crime_sections where statute_id in {ids}").fetchall())
    assert got == {'us:usc:26:5861': 'Class C felony', 'us:usc:18:1349': 'Class A felony', 'us:usc:21:846': 'Class A felony',
                   'us:usc:21:963': 'Class A felony'}, got
    assert con.execute(f"select count(*) from federal_crime_items where statute_id in {ids} and offense_class is null").fetchone()[0] == 0


def test_route_decisions():
    con = _db()
    assert con.execute("select count(*) from reach_decisions where priority = 71").fetchone()[0] == 721
    bad = con.execute("""select count(*) from reach_decisions where priority = 71
        and target_id not in ('us:usc:16:825o!offense:1#1') and statute_id = 'us:usc:16:825o'""").fetchone()[0]
    assert bad == 0
    lost = con.execute("""select count(*) from reach_decisions d where d.priority = 71 and d.action = 'ensure'
        and not exists (select 1 from regulation_reaches r where r.cfr_section_id = d.cfr_node_id and r.target_id = d.target_id
          and r.grant_statute_id = d.grant_statute_id and r.reach_status = 'settled')""").fetchone()[0]
    assert lost == 0, lost


def test_target_fixes():
    con = _db()
    assert con.execute("""select count(*) from penalty_target_corrections where target_id in
        ('us:usc:18:2252A!offense:8#6', 'us:usc:21:861!offense:1#1', 'us:usc:21:861!offense:2#1')""").fetchone()[0] == 0
    assert con.execute("""select count(*) from penalty_targets where statute_id = 'us:usc:21:333'
        and list_contains(flags, 'statutory elements only; no automatic regulation route')""").fetchone()[0] == 4
