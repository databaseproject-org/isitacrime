"""Check first violation classes using example records or a supplied database."""


import sys
from us.build.resources import connect
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))


class Skip(Exception):
    pass


def _db():
    import duckdb
    from us.build.lib import RULES_DB
    con = connect(str(RULES_DB), read_only=True)
    if not con.execute("""select count(*) from duckdb_columns() where table_name = 'federal_crime_sections'
                          and column_name = 'class_first_violation'""").fetchone()[0]:
        raise Skip('the supplied rules database lacks this feature')
    return con


def _n(con, sql, p=None):
    return con.execute(sql, p or []).fetchone()[0]


def test_two_grades():
    con = _db()
    r = con.execute("""select offense_class, class_first_violation, first_violation_note from federal_crime_sections
                       where cfr_section_id = 'us:cfr:29:1910.1014'""").fetchone()
    assert r is None or r[1] == 'infraction', r
    assert _n(con, """select count(*) from federal_crime_sections where source = 'CFR' and penalty_statute_ids = ['us:usc:29:666']
                      and (class_first_violation is not null or first_violation_note not like '%death%')""") == 0
    r = con.execute("""select offense_class, class_first_violation from federal_crime_sections where cfr_section_id = 'us:cfr:40:721.1430'""").fetchone()
    assert r is None or r[1] == 'Class A misdemeanor', r
    assert _n(con, """select count(*) from federal_crime_sections where source = 'CFR' and list_contains(penalty_statute_ids, 'us:usc:21:333')
                      and offense_class = 'Class A misdemeanor'""") == 0
    assert _n(con, """select count(*) from federal_crime_sections where source = 'CFR' and class_first_violation is null
                      and first_violation_note is null and offense_class is not null""") == 0


def test_tier_limits():
    con = _db()
    assert _n(con, """select count(*) from federal_crime_sections f where f.source = 'CFR' and f.top_tier_id = 'us:usc:42:7413!tier:1'
                      and f.cfr_section_id in (select cfr_section_id from regulation_reaches where statute_id = 'us:usc:42:7413'
                        and penalty_kind = 'criminal' and reach_status <> 'excluded' group by 1
                        having bool_and(coalesce(try_cast(regexp_extract(grant_statute_id, '^us:usc:42:(75[2-9][0-9])', 1) as integer), 0) between 7521 and 7590))""") == 0


def test_part_ids():
    con = _db()
    assert _n(con, """select count(*) from federal_crime_sections f where f.source = 'CFR' and f.cfr_part_id not in
                      (select id from nodes where kind = 'cfr_part')""") == 0


def test_decisions():
    con = _db()
    assert _n(con, """select count(*) from regulation_reaches where statute_id = 'us:usc:42:7413' and penalty_kind = 'criminal'
                      and reach_status <> 'excluded' and cfr_section_id in ('us:cfr:40:1065.1119', 'us:cfr:40:1066.930', 'us:cfr:40:1068.30')""") == 0
    assert _n(con, "select count(*) from federal_crime_sections where cfr_section_id = 'us:cfr:29:1980.102'") == 0
    assert _n(con, "select count(*) from federal_crime_sections where cfr_section_id in ('us:cfr:29:1981.102', 'us:cfr:29:1992.102')") == 2
    assert _n(con, """select count(*) from regulation_reaches where statute_id = 'us:usc:49:46310' and reach_status = 'settled'
                      and cfr_section_id = 'us:cfr:14:1-1'""") >= 1


def test_willful():
    con = _db()
    assert _n(con, "select mental_state from flat_penalty_tiers where tier_id = 'us:usc:50:1705!tier:1'") == 'willful'


def test_per_day_fine():
    con = _db()
    assert _n(con, "select fine_per_unit from penalty_tier_fines where tier_id = 'us:usc:42:6928!tier:1'") == 'day'
