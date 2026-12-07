"""Check unread reached sections using example records or a supplied database."""


import sys
from us.build.resources import connect
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
RID = 'prohibition-read-sol-2026-11-23'


class Skip(Exception):
    pass


def _db():
    import duckdb
    from us.build.lib import RULES_DB
    con = connect(str(RULES_DB), read_only=True)
    if not con.execute("select count(*) from reads where read_id = ?", [RID]).fetchone()[0]:
        raise Skip('the supplied rules database lacks this feature')
    return con


def test_gap_read_rows():
    con = _db()
    n, d = con.execute("select count(*), count(distinct cfr_section_id) from prohibition_sections where read_id = ?", [RID]).fetchone()
    assert n == d == 1324
    assert not con.execute("select count(*) from prohibition_route_answers where read_id = ? and asked_as <> 'script-made link'", [RID]).fetchone()[0]
    assert con.execute("select count(*) from prohibition_route_answers where read_id = ?", [RID]).fetchone()[0] == 1290
    assert not con.execute("""select count(*) from prohibition_items i where i.read_id = ? and i.cfr_section_id not in
                              (select cfr_section_id from prohibition_sections where read_id = ?)""", [RID, RID]).fetchone()[0]


def test_no_reached_section_unread():
    con = _db()


    assert not con.execute("""select count(distinct cfr_section_id) from regulation_reaches where role = 'conduct' and reach_status = 'settled'
                              and cfr_section_id not in (select cfr_section_id from prohibition_sections)
                              and statute_id <> 'us:usc:16:1858'
                              and not (reach_basis = 'agency statement' and regexp_matches(cfr_section_id, '^us:cfr:21:(213|225|226)[.]'))""").fetchone()[0]


    assert con.execute("""select count(distinct cfr_section_id) from regulation_reaches where role = 'conduct' and reach_status = 'settled'
                          and reach_basis = 'agency statement' and cfr_section_id not in (select cfr_section_id from prohibition_sections)""").fetchone()[0] <= 45
    assert con.execute("""select count(distinct cfr_section_id) from regulation_reaches where role = 'conduct' and reach_status = 'settled'
                          and statute_id = 'us:usc:16:1858' and cfr_section_id not in (select cfr_section_id from prohibition_sections)""").fetchone()[0] <= 700


def test_recall_checker_brief_carries_the_readings():

    from us.build import recall_gates
    brief = (Path(recall_gates.__file__).resolve().parent / recall_gates.BRIEF).read_text()
    for words in ('46316', 'chapter 447 (except section 44718(a))', '15 U.S.C. 50', 'in obedience to an order of a district court',
                  '7413(c)(2)', '46 U.S.C. 2115', 'Carve-outs'):
        assert words in brief, words
    assert "checker_brief.md" in Path(recall_gates.__file__).read_text()
