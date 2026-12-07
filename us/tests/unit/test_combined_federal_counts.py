"""Check combined federal counts using example records or a supplied database."""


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
    if not con.execute("select count(*) from information_schema.tables where table_catalog = current_database() and table_name = 'statute_crime_sections'").fetchone()[0]:
        raise Skip('the supplied rules database lacks this feature')
    return con


def _n(con, sql, p=None):
    return con.execute(sql, p or []).fetchone()[0]


def test_mental_state_words():
    from us.build.loaders.usc_crimes import mental_state
    assert mental_state([]) == 'none stated'
    assert mental_state(['knowingly']) == 'knowing'
    assert mental_state(['knowingly and willfully']) == 'willful'
    assert mental_state(['knowingly', 'with intent to defraud']) == 'intentional'
    assert mental_state(['recklessly']) == 'reckless'
    assert mental_state(['corruptly']) == 'corrupt'


def test_class_rule():
    from us.build.loaders.usc_crimes import klass
    assert klass(9999) == 'Class A felony' and klass(60) == 'Class D felony' and klass(12) == 'Class A misdemeanor'
    assert klass(0, fine_only=True) == 'infraction' and klass(0) is None


def test_combined_count_is_the_sum_of_its_slices():
    con = _db()
    rows = {r[0]: r[1:] for r in con.execute("select source, n_sections, n_paragraph_items, n_acts from federal_crime_counts where sort_order <= 3").fetchall()}
    tot, usc, cfr = rows['USC and CFR'], rows['USC'], rows['CFR']
    assert all(t == u + c for t, u, c in zip(tot, usc, cfr)), rows
    crim = con.execute("select n_sections, n_paragraph_items, n_acts from prohibition_counts where reach_group = 'criminal'").fetchone()
    assert tuple(cfr) == tuple(crim), (cfr, crim)
    baker = con.execute("select n_crimes_baker from federal_crime_counts where sort_order = 4").fetchone()[0]
    assert baker == _n(con, "select sum(n_crimes_baker) from statute_crime_sections where creates_crime = 'yes'") and baker > 3000
    groups = [r[0] for r in con.execute("select reach_group from prohibition_counts").fetchall()]
    assert any(g.startswith('U.S. Code: sections that define a crime') for g in groups)
    assert any(g.startswith('federal crimes: U.S. Code and regulations') for g in groups)


def test_slices_add_up_by_title_and_class():
    con = _db()
    tot = _n(con, "select sum(n_items) from federal_crime_sections")
    assert tot == _n(con, "select sum(n) from (select title_number, offense_class, source, sum(n_items) n from federal_crime_sections group by all)")
    assert _n(con, "select count(*) from federal_crime_sections where title_number is null") == 0


def test_statute_crimes():
    con = _db()
    assert not _n(con, """select count(*) from federal_crime_sections f join statute_crime_sections s using (statute_id)
                          where s.creates_crime <> 'yes'""")
    assert not _n(con, """select count(*) from statute_crime_sections s where statute_id not in (select id from nodes where kind = 'statute')""")
    assert _n(con, "select count(*) from statute_crime_items where not is_counted") >= 20
    assert not _n(con, """select count(*) from statute_crime_items where not is_counted and not_counted_reason is null""")

    assert _n(con, "select count(*) from statute_crime_items where statute_id = 'us:usc:16:1538' and is_counted") > 5
    assert _n(con, "select count(*) from statute_crime_items where statute_id = 'us:usc:16:1538' and not is_counted") == 2
    ok = {'none stated', 'negligent', 'reckless', 'knowing', 'intentional', 'willful', 'malicious', 'corrupt'}
    assert {r[0] for r in con.execute("select distinct mental_state from statute_crime_items").fetchall()} <= ok
    assert _n(con, "select count(*) from reads where read_id in ('statute-crime-screen-2026-10-17', 'statute-crime-reread-sol-2026-11-25')") == 2


def test_release():
    con = _db()
    assert _n(con, "select count(*) from nodes where kind = 'statute' and json_extract_string(attrs, '$.release_point') = '119-142'") > 60000


def test_287c_only_on_un_measures():
    con = _db()
    settled = {r[0] for r in con.execute("""select distinct cfr_part_id from regulation_reaches where statute_id = 'us:usc:22:287c'
                                            and reach_status = 'settled' and penalty_kind = 'criminal'""").fetchall()}
    assert 'us:cfr:31:510' in settled and not settled & {'us:cfr:15:730', 'us:cfr:15:738', 'us:cfr:15:774'}
    assert not _n(con, """select count(*) from regulation_reaches where statute_id = 'us:usc:22:287c' and reach_status = 'settled'
                          and cfr_section_id = 'us:cfr:22:126.14'""")
    assert not _n(con, "select count(*) from regulation_reaches where reach_basis like '%apply only to Southern Rhodesia%' and reach_status = 'settled'")


def test_further_intent_counts_as_intentional():
    con = _db()
    ms = con.execute("select mental_state from federal_crime_sections where cfr_section_id = 'us:cfr:31:1010.340'").fetchone()
    if ms is None:
        raise Skip('31 CFR 1010.340 is not a crime rule in this build')
    assert ms[0] == 'intentional', ms
