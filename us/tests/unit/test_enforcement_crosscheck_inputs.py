"""Check enforcement crosscheck inputs using example records or a supplied database."""


import subprocess
from us.build.resources import connect
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
RID = 'prohibition-read-sol-2026-11-24'


class Skip(Exception):
    pass


def _db():
    import duckdb
    from us.build.lib import RULES_DB
    con = connect(str(RULES_DB), read_only=True)
    if not con.execute("select count(*) from prohibition_sections where read_id = ?", [RID]).fetchone()[0]:
        raise Skip('the supplied rules database lacks this feature')
    return con


def _n(con, sql, p=None):
    return con.execute(sql, p or []).fetchone()[0]


def test_former_rules_leave_the_headline():
    con = _db()
    groups = dict(con.execute("select reach_group, n_sections from prohibition_counts").fetchall())
    assert 'former rules (not in force): criminal' in groups and 'former rules (not in force): civil' in groups
    assert not _n(con, """select count(*) from prohibition_section_reaches p join nodes n on n.id = p.cfr_section_id
                          where p.is_in_force and coalesce(json_extract(n.attrs, '$.stub')::boolean, false)""")
    stub_crim = _n(con, """select count(*) from prohibition_section_reaches where has_conduct and not is_in_force
                           and criminal_reach in ('settled route', 'read yes')""")
    assert groups['former rules (not in force): criminal'] == stub_crim

    assert not _n(con, """select count(*) from prohibition_section_reaches where cfr_section_id = 'us:cfr:21:820.75' and is_in_force""")


def test_targeted_read_loaded_and_registered():
    con = _db()
    assert _n(con, "select count(*) from reads where read_id = ?", [RID]) == 1
    n = _n(con, "select count(*) from prohibition_sections where read_id = ?", [RID])
    assert n == 595, n
    assert _n(con, "select count(*) from prohibition_sections where read_id = ? and provenance_kind = 'model read + hand fix'", [RID]) == 2

    assert not _n(con, """select count(*) from prohibition_route_answers a join prohibition_sections s using (cfr_section_id)
                          where s.read_id = ? and a.read_id <> ? and a.asked_as = 'open'""", [RID, RID])


def test_loader_orders_answers_by_set():
    src = (ROOT / 'us' / 'build' / 'loaders' / 'prohibition_read.py').read_text()
    assert "_order=order[e['_set']]" in src and "_order=order[x['_set']]" in src
    assert "hold_sections" in src and "_prov" in src


def test_crosscheck_gate_options():
    out = subprocess.run([sys.executable, str(ROOT / 'us' / 'build' / 'enforcement_crosscheck.py'), '--help'], capture_output=True, text=True)
    assert out.returncode == 0 and '--gate-groups' in out.stdout and '--gate-baseline' in out.stdout
    src = (ROOT / 'us' / 'build' / 'enforcement_crosscheck.py').read_text()
    assert "'2a counted through its successor'" in src and "'1a part cite resolved, counted'" in src
    assert 'no baseline for this group: this build sets it' in src
