"""Check civil routing using example records or a supplied database."""


import sys
from us.build.resources import connect
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))


class Skip(Exception):
    pass


def _db():
    import duckdb
    from us.build.lib import RULES_DB
    con = connect(str(RULES_DB), read_only=True)
    if not con.execute("select count(*) from duckdb_tables() where table_name = 'civil_penalties'").fetchone()[0]:
        raise Skip('the rules database has no civil penalties')
    return con


def test_reach_sql_marks_penalty_kind():
    from us.build.views import REACH_SQL
    assert 'as penalty_kind' in REACH_SQL and "!civil(_pointer)?:" in REACH_SQL
    assert chr(8) not in REACH_SQL


def test_fold_moves_civil_targets_into_penalty_targets():
    import duckdb
    from us.build import civil_routing
    con = connect()
    con.execute("""create table penalty_targets (target_id varchar, owner_level varchar, owner_id varchar, statute_id varchar, position integer,
                   target_kind varchar, route varchar, subsection varchar, target_paragraph_id varchar, subject_words varchar, target_text varchar,
                   role varchar, resolved_by varchar, issued_under_statute_ids varchar[], issued_under_rule varchar, quote varchar,
                   instrument_class varchar, other_kind varchar, target_statute_id varchar, provenance_kind varchar, read_id varchar, load_id varchar, scope_basis varchar)""")
    con.execute("insert into penalty_targets (target_id, owner_level, owner_id, statute_id, target_kind, subject_words, quote, issued_under_statute_ids, role) "
                "values ('us:usc:30:820!offense:1#1', 'offense', 'us:usc:30:820!offense:1', 'us:usc:30:820', 'regulation', "
                "'mandatory health or safety standard', 'violates a mandatory health or safety standard', ['us:usc:30:811'], 'conduct')")
    con.execute("create table penalty_scopes (scope_id varchar, target_ids varchar[], scope_basis varchar)")
    con.execute("create table penalty_scope_sections (scope_id varchar, statute_id varchar, in_scope boolean)")
    con.execute("create table nodes (id varchar, kind varchar, parent varchar)")
    con.execute("""create table civil_penalty_targets (target_id varchar, owner_id varchar, statute_id varchar, position integer, target_kind varchar,
                   instrument_kind varchar, target_statute_id varchar, subsection varchar, target_paragraph_id varchar, unit_words varchar,
                   unit_named varchar, quote varchar)""")
    con.execute("""insert into civil_penalty_targets values
        ('us:usc:30:820!civil:1#1', 'us:usc:30:820!civil:1', 'us:usc:30:820', 1, 'regulation', null, null, null, null, null, null, 'a mandatory health or safety standard'),
        ('us:usc:30:820!civil:2#1', 'us:usc:30:820!civil:2', 'us:usc:30:820', 1, 'statute', null, 'us:usc:30:813', '(j)', null, null, null, 'section 813(j)'),
        ('us:usc:15:45f!civil_pointer:1#1', 'us:usc:15:45f!civil_pointer:1', 'us:usc:15:45f', 1, 'other', null, null, null, null, null, null, 'the Act')""")
    con.execute("create table table_sources (table_name varchar, read_id varchar)")
    con.execute("insert into table_sources values ('civil_penalty_targets', 'civil-test-2026-11-13')")
    con.execute("create table column_sources (table_name varchar)")
    out = civil_routing.fold(con)
    assert out['civil targets folded'] == 3, out
    assert not con.execute("select count(*) from duckdb_tables() where table_name = 'civil_penalty_targets'").fetchone()[0]
    rows = {r[0]: r[1:] for r in con.execute("""select target_id, owner_level, target_kind, issued_under_statute_ids, target_text, read_id
                                                from penalty_targets where owner_level <> 'offense'""").fetchall()}
    assert rows['us:usc:30:820!civil:1#1'][:3] == ('civil penalty', 'regulation', ['us:usc:30:811']), rows
    assert rows['us:usc:30:820!civil:2#1'][1:] == ('statute', None, '30 U.S.C. 813(j)', 'civil-test-2026-11-13'), rows
    assert rows['us:usc:15:45f!civil_pointer:1#1'][:2] == ('civil pointer', 'body of law'), rows


def test_820_settles_on_mine_act_standards():
    con = _db()
    n = con.execute("""select count(*) from regulation_reaches where penalty_kind = 'civil' and statute_id = 'us:usc:30:820'
                       and cfr_section_id = 'us:cfr:30:56.16005' and reach_status = 'settled'""").fetchone()[0]
    if not con.execute("select count(*) from civil_penalties where statute_id = 'us:usc:30:820'").fetchone()[0]:
        raise Skip('30 U.S.C. 820 not in this civil read')
    assert n > 0


def test_820g_smoking_only_on_smoking_rules():
    con = _db()
    t = con.execute("""select owner_id from reach_subject_terms where owner_kind = 'target' and owner_id like 'us:usc:30:820!civil:%'
                       and list_contains(terms, 'smok')""").fetchall()
    if not t:
        raise Skip('no civil 30 U.S.C. 820 target limited to smoking in this read')
    bad = con.execute("""select r.cfr_section_id, json_extract_string(s.attrs, '$.heading') from regulation_reaches r join nodes s on s.id = r.cfr_section_id
                         where r.target_id = ? and r.reach_status = 'settled'""", [t[0][0]]).fetchall()
    assert bad, 'the smoking target settles nothing'
    import re
    off = [h for _, h in bad if not re.search(r'smok|match|lighter|flame|ignit|fire', (h or '').lower())]
    assert len(off) <= len(bad) // 10, off[:10]


def test_1540_three_entries_routed():
    con = _db()
    owners = [r[0] for r in con.execute("select civil_penalty_id from civil_penalties where statute_id = 'us:usc:16:1540' order by 1").fetchall()]
    if len(owners) < 3:
        raise Skip('16 U.S.C. 1540 has fewer than three civil entries in this read')
    for o in owners[:3]:
        n = con.execute("select count(*) from regulation_reaches where owner_id = ?", [o]).fetchone()[0] + \
            con.execute("select count(*) from penalty_targets where owner_id = ? and target_kind in ('statute', 'unit')", [o]).fetchone()[0]
        assert n > 0, o


def test_penalty_kind_follows_the_owner():
    con = _db()
    bad = con.execute("""select count(*) from regulation_reaches where (penalty_kind = 'civil') <> regexp_matches(owner_id, '!civil(_pointer)?:')""").fetchone()[0]
    assert bad == 0, bad
