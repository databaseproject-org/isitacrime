"""Check penalty scopes and fines using example records or a supplied database."""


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
    if not con.execute("""select count(*) from duckdb_columns() where table_name = 'prohibition_sections'
                          and column_name = 'duty_kind_provisional'""").fetchone()[0]:
        raise Skip('the supplied rules database lacks this feature')
    return con


def _n(con, sql, p=None):
    return con.execute(sql, p or []).fetchone()[0]


def _expand(text):
    from us.sources.incremental import authority as A
    T = A.title('42', '119-142')
    if not T.ok:
        raise Skip('no U.S. Code parse of release 119-142')
    items, _ = A.parse_text(text)
    return [A.expand(it, '119-142')[0] for it in items]


def test_letter_section():
    assert _expand('42 U.S.C. 6991(b)') == [['6991b']]
    assert _expand('42 U.S.C. 7413(c)') == [['7413']]
    assert _expand('33 U.S.C. 1319(c)') == [['1319']]


def test_scoped_clauses():
    from us.sources.incremental import authority as A
    sec = {'n': '1.61-1', 'authority': [{'level': 'part', 'text': 'Authority: 26 U.S.C. 7805, unless otherwise noted. Section 1.6046-1 '
                                         'also issued 26 U.S.C. 6046(b). Section 1.1061-0 added under 26 U.S.C. 1061(f).'}]}
    assert A.section_authority(sec) == ['Authority: 26 U.S.C. 7805, unless otherwise noted']
    own = dict(sec, n='1.6046-1')
    assert any('6046(b)' in t for t in A.section_authority(own))


def test_3571_fines():
    con = _db()
    r = con.execute("""select fine_stated_usd, fine_3571_individual_usd, fine_3571_organization_usd from penalty_tier_fines
                       where tier_id = 'us:usc:42:7270b!tier:1'""").fetchone()
    assert r == (5000.0, 100000.0, 200000.0), r
    assert not _n(con, """select count(*) from penalty_tier_fines f join penalty_tiers t using (tier_id)
                          where t.statute_id = 'us:usc:42:2273' and f.fine_3571_individual_usd is distinct from f.fine_stated_usd""")


def test_reach_fixes():
    con = _db()
    assert _n(con, """select count(*) from regulation_reaches where cfr_section_id = 'us:cfr:21:211.22' and statute_id = 'us:usc:21:333'
                      and reach_status = 'settled' and reach_basis like '%agency statement%'""")
    assert not _n(con, "select count(*) from edges where kind = 'authorizes' and src = 'us:usc:26:6046' and dst = 'us:cfr:26:1.61-1'")
    t = con.execute("select top_tier_id from federal_crime_sections where cfr_section_id = 'us:cfr:30:77.1000'").fetchone()
    if t:
        assert t[0] != 'us:usc:30:820!tier:6', t
    t = con.execute("select top_tier_id from federal_crime_sections where cfr_section_id = 'us:cfr:26:1.6050I-1'").fetchone()
    if t:
        assert t[0] == 'us:usc:26:7203!tier:2', t


def test_civil_views():
    con = _db()
    civ = _n(con, "select n_sections from prohibition_counts where reach_group = 'civil'")
    assert _n(con, "select count(*) from section_civil_summaries") == civ
    assert {r[0] for r in con.execute("select distinct civil_imposed_by from section_civil_summaries").fetchall()} <= \
        {'either', 'agency assessment', 'civil action', 'not stated'}


def test_duty_kind():
    con = _db()
    crim = _n(con, "select n_sections from prohibition_counts where reach_group = 'criminal'")
    assert _n(con, "select sum(n_sections) from crime_rule_duty_kinds") == crim
    assert _n(con, """select count(*) from prohibition_section_reaches where has_conduct and is_in_force
                      and criminal_reach in ('settled route', 'read yes') and coalesce(n_counted_items, 0) = 0
                      and duty_kind_provisional is null""") < 20
