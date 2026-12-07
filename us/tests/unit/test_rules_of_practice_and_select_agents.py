"""Check rules of practice and select agents using example records or a supplied database."""


import sys
from us.build.resources import connect
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from us.build.views import FIRST_VIOLATION_SQL, NEGLIGENCE_GRADED


class Skip(Exception):
    pass


def _db():
    import duckdb
    from us.build.lib import RULES_DB
    con = connect(str(RULES_DB), read_only=True)
    if not con.execute("select count(*) from reach_decisions where decision_id like 'B67%'").fetchone()[0]:
        raise Skip('the supplied rules database lacks this feature')
    return con


def _q(con, sql, p=None):
    return con.execute(sql, p or []).fetchall()


def test_rules_of_practice():
    con = _db()
    assert _q(con, """select count(*) from federal_crime_sections f join reach_decisions d
                      on d.decision_id = 'B67_rules_of_practice_x' and d.cfr_node_id = f.cfr_part_id
                      where list_contains(f.penalty_statute_ids, d.statute_id)""")[0][0] == 0


def test_select_agents():
    con = _db()
    got = _q(con, """select cfr_section_id from federal_crime_sections where list_contains(penalty_statute_ids, 'us:usc:18:175b')
                     and cfr_section_id in ('us:cfr:9:121.5', 'us:cfr:9:121.6', 'us:cfr:42:73.5', 'us:cfr:42:73.6') order by 1""")
    assert len(got) == 4, got


def test_negligent_grade():
    con = _db()
    fits = [r[0] for r in _q(con, f"""with fv as ({FIRST_VIOLATION_SQL}),
        t as (select f.*, fv.extra_element from flat_penalty_tiers f join fv using (tier_id))
        select statute_id from t group by 1
        having count(*) filter (where mental_state = 'none stated' and (max_term_days is not null or offense_class is not null)) = 0
           and min(max_term_days) filter (where mental_state = 'negligent' and extra_element is null)
             < min(max_term_days) filter (where mental_state <> 'negligent' and extra_element is null) order by 1""")]
    assert fits == sorted(NEGLIGENCE_GRADED), fits
    r = _q(con, """select distinct class_first_violation from federal_crime_sections f
                   where penalty_statute_ids = ['us:usc:33:1319'] and cfr_section_id = 'us:cfr:33:221.1'""")
    assert r == [('Class A misdemeanor',)], r
