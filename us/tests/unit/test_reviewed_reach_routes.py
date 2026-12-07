"""Check reviewed reach routes using example records or a supplied database."""


import sys
from us.build.resources import connect
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from us.build.authority_scope import (ACT_KINDS, MAX_ACT_SECTIONS, allowed_sections, chapter_of_number, renumber_held,
                                   segments)


class Skip(Exception):
    pass


LINE_19_4 = ('Authority: 5 U.S.C. 301; 19 U.S.C. 66, 1415, 1431; 46 U.S.C. 501, 60105. Section 4.1 also issued under 19 U.S.C. 1581(a); '
             'Section 4.7c and 4.7d also issued under 6 U.S.C. 943. Section 4.20 also issued under 46 U.S.C. 2107(b), 8103, 14306, 14502, '
             '14511-14513, 14701, 14702, 60301-60306, 60312; Section 4.21 also issued under 19 U.S.C. 1441')
SECS_19_4 = [f'us:cfr:19:{s}' for s in ('4.1', '4.5', '4.7c', '4.7d', '4.20', '4.21', '4.24')]


def test_section_sentence_scopes_its_cite():
    assert allowed_sections(LINE_19_4, '46 U.S.C. 14511-14513', SECS_19_4, '19') == {'us:cfr:19:4.20'}
    assert allowed_sections(LINE_19_4, '6 U.S.C. 943', SECS_19_4, '19') == {'us:cfr:19:4.7c', 'us:cfr:19:4.7d'}


def test_general_cite_reaches_the_part():
    assert allowed_sections(LINE_19_4, '46 U.S.C. 60105', SECS_19_4, '19') is None
    assert allowed_sections('Authority: 5 U.S.C. 301; 19 U.S.C. 66.', '19 U.S.C. 66', SECS_19_4, '19') is None
    assert allowed_sections(LINE_19_4, '99 U.S.C. 1', SECS_19_4, '19') is None


def test_section_range_and_subpart_sentences():
    line = ('Authority: 19 U.S.C. 66, 1202. Sections 10.501 through 10.570 also issued under 19 U.S.C. 1202 (General Note 25); '
            'Subpart G also issued under 19 U.S.C. 1618.')
    secs = ['us:cfr:19:10.1', 'us:cfr:19:10.501', 'us:cfr:19:10.535', 'us:cfr:19:10.570', 'us:cfr:19:10.571', 'us:cfr:19:10.700']

    assert allowed_sections(line, '19 U.S.C. 1202', secs, '19') is None
    line2 = line.replace('19 U.S.C. 66, 1202.', '19 U.S.C. 66.')
    assert allowed_sections(line2, '19 U.S.C. 1202', secs, '19') == {'us:cfr:19:10.501', 'us:cfr:19:10.535', 'us:cfr:19:10.570'}
    sub = {'us:cfr:19:10.700': 'us:cfr:19:10:subpart:G', 'us:cfr:19:10.1': 'us:cfr:19:10:subpart:A'}
    assert allowed_sections(line2, '19 U.S.C. 1618', secs, '19', sub) == {'us:cfr:19:10.700'}
    kinds = [sc[0] if sc else None for _, _, sc in segments(line2)]
    assert kinds == [None, 'sections', 'subparts']


def test_statute_secs_are_not_cfr_sections():

    line = 'Authority: 5 U.S.C. 552 and secs. 2(a)(11), 4b, 8a and 17 of the Commodity Exchange Act, 7 U.S.C. 2, 6b, 12a, 21.'
    assert len(segments(line)) == 1


def test_renumbering_into_another_chapter_is_held():
    par = {'us:usc:26:5131': 'us:usc:26:ch:51', 'us:usc:26:5148': 'us:usc:26:ch:51', 'us:usc:26:5732': 'us:usc:26:ch:52',
           'us:usc:26:5731': 'us:usc:26:ch:52', 'us:usc:26:5734': 'us:usc:26:ch:52'}
    assert chapter_of_number('26', '5142', par) == 'us:usc:26:ch:51'
    assert renumber_held('amendment_renumbered', '26', False, '5142', 'us:usc:26:5732', par)

    assert not renumber_held('amendment_renumbered+hnr_code', '26', False, '5142', 'us:usc:26:5732', par)
    assert not renumber_held('olrc_table1', '26', False, '5142', 'us:usc:26:5732', par)

    assert not renumber_held('amendment_renumbered', '26', False, '5733', 'us:usc:26:5732', par)


def test_wide_act_sections_are_held():
    assert MAX_ACT_SECTIONS == 5 and 'act_section' in ACT_KINDS and 'public_law_section' in ACT_KINDS


def _decision_db(decisions):
    import duckdb
    from us.build import views
    c = connect()
    c.execute("""create table penalty_targets as select * from (values ('s!1#1', 's!1', 'us:usc:49:46316', 'conduct'),
                 ('s!2#1', 's!2', 'us:usc:49:46316', 'conduct')) t(target_id, owner_id, statute_id, role)""")
    c.execute("create table edges (src varchar, dst varchar, kind varchar, attrs json)")
    cols = ('cfr_section_id varchar, target_id varchar, owner_id varchar, statute_id varchar, role varchar, grant_statute_id varchar, '
            'grant_from varchar, scope_id varchar, cfr_part_id varchar, precision_rank integer, precision varchar, pair_check varchar, '
            'unit_check varchar, is_cite_within_grants boolean, in_agency_chapters boolean, is_subject_matched boolean, reach_status varchar, '
            'reach_rank integer, reach_basis varchar, penalty_kind varchar, cfr_subpart_id varchar')
    c.execute(f"create table reach_engine_rows ({cols})")
    rows = [('us:cfr:14:27.65', 's!1#1', 's!1', 'us:usc:49:46316', 'conduct', 'us:usc:49:44701', 'scope', None, 'us:cfr:14:27', 2, 'x', None, None,
             False, None, None, 'settled', 1, 'exact cite', 'criminal', None),
            ('us:cfr:14:27.65', 's!1#1', 's!1', 'us:usc:49:46316', 'conduct', 'us:usc:49:40103', 'scope', None, 'us:cfr:14:27', 6, 'x', None, None,
             False, None, None, 'unsettled', 6, 'broad cite', 'criminal', None),
            ('us:cfr:14:27.65', 's!2#1', 's!2', 'us:usc:49:46316', 'conduct', 'us:usc:49:44702', 'scope', None, 'us:cfr:14:27', 1, 'x', None, None,
             False, None, None, 'settled', 1, 'exact cite', 'criminal', None),
            ('us:cfr:14:29.1', 's!1#1', 's!1', 'us:usc:49:46316', 'conduct', 'us:usc:49:44701', 'scope', None, 'us:cfr:14:29', 1, 'x', None, None,
             False, None, None, 'settled', 1, 'exact cite', 'criminal', None)]
    c.executemany(f"insert into reach_engine_rows values ({', '.join('?' * 21)})", rows)
    dcols = ('decision_id varchar, statute_id varchar, target_id varchar, grant_statute_id varchar, grant_from varchar, penalty_kind varchar, '
             'cfr_node_id varchar, node_level varchar, cfr_part_id varchar, when_status varchar, when_basis varchar, action varchar, '
             'reach_status varchar, reach_rank integer, reach_basis varchar, priority integer')
    c.execute(f"create table dec ({dcols})")
    c.executemany(f"insert into dec values ({', '.join('?' * 16)})", decisions)
    out = c.execute(f"select cfr_section_id, target_id, grant_statute_id, reach_status, reach_basis from ({views.DECISION_SQL.format(decisions='dec')})"
                    " order by all").fetchall()
    return {(r[0], r[1], r[2]): (r[3], r[4]) for r in out}


def test_decision_holds_the_route_against_rows_it_does_not_name():


    d = ('S7', 'us:usc:49:46316', 's!1#1', 'us:usc:49:44701', None, None, 'us:cfr:14:27.65', 'section', 'us:cfr:14:27', None, None, 'set',
         'excluded', 9, '46316(b) nonapplication', 15)
    r = _decision_db([d])
    assert r[('us:cfr:14:27.65', 's!1#1', 'us:usc:49:44701')][0] == 'excluded'
    assert r[('us:cfr:14:27.65', 's!1#1', 'us:usc:49:40103')] == ('excluded', '46316(b) nonapplication (the decision on this section holds the route)')
    assert r[('us:cfr:14:27.65', 's!2#1', 'us:usc:49:44702')][0] == 'settled'
    assert r[('us:cfr:14:29.1', 's!1#1', 'us:usc:49:44701')][0] == 'settled'

    d2 = d[:2] + (None,) + d[3:]
    r = _decision_db([d2])
    assert r[('us:cfr:14:27.65', 's!2#1', 'us:usc:49:44702')][0] == 'excluded'


def test_conditional_decisions_hold_nothing_else():
    d = ('X', 'us:usc:49:46316', 's!1#1', 'us:usc:49:44701', None, None, 'us:cfr:14:27.65', 'section', 'us:cfr:14:27', 'settled', None, 'set',
         'excluded', 9, 'when settled', 15)
    r = _decision_db([d])
    assert r[('us:cfr:14:27.65', 's!1#1', 'us:usc:49:44701')][0] == 'excluded'
    assert r[('us:cfr:14:27.65', 's!2#1', 'us:usc:49:44702')][0] == 'settled'


def test_keep_wins_over_a_wider_exclusion():
    wide = ('RF', 'us:usc:49:46316', None, None, None, None, None, 'all', None, None, None, 'set', 'excluded', 9, 'only part 29', 25)
    keep = ('RF_keep', 'us:usc:49:46316', None, None, None, None, 'us:cfr:14:29', 'part', None, None, None, 'keep', None, None, 'part 29', 25)
    r = _decision_db([wide, keep])
    assert r[('us:cfr:14:27.65', 's!1#1', 'us:usc:49:44701')][0] == 'excluded'
    assert r[('us:cfr:14:29.1', 's!1#1', 'us:usc:49:44701')] == ('settled', 'exact cite')


def test_reserved_sections_found():
    import duckdb
    from us.build import views
    c = connect()
    c.execute("""create table nodes as select * from (values
        ('us:cfr:19:4.13', 'cfr_section', null, '{"heading": "[Reserved]"}', null),
        ('us:cfr:40:471.74', 'cfr_section', null, '{"heading": "Pretreatment standards (PSES). [Reserved]"}', ''),
        ('us:cfr:19:4.14', 'cfr_section', null, '{"heading": "Equipment purchases"}', 'text'),
        ('us:cfr:19:4.15', 'cfr_section', null, '{"heading": "[Reserved]"}', null),
        ('us:cfr:19:4.15(a)', 'cfr_paragraph', 'us:cfr:19:4.15', '{}', 'a paragraph')) t(id, kind, parent, attrs, text)""")
    got = {r[0] for r in c.execute(views.RESERVED_SQL).fetchall()}
    assert got == {'us:cfr:19:4.13', 'us:cfr:40:471.74'}
    assert 'RESERVED_SQL' in views.create_linking_views.__code__.co_names or 'RESERVED_SQL' in open(views.__file__).read()


def test_362_unit_is_part_ii():
    from us.build.civil_routing import UNIT_OVERRIDES
    assert UNIT_OVERRIDES['us:usc:47:362'] == 'us:usc:47:ch:5:subch:III:part:II'


def test_unit_grants_and_r150_exemption_move_together():


    from us.build.civil_routing import UNIT_GRANTS
    from us.build.views import R150_IMPOSING_EXEMPTION
    assert UNIT_GRANTS is (not R150_IMPOSING_EXEMPTION)


def _db():
    import duckdb
    from us.build.lib import RULES_DB
    con = connect(str(RULES_DB), read_only=True)
    if not con.execute("select count(*) from reach_decisions where decision_id = 'RF7272'").fetchone()[0]:
        raise Skip('supply a rules database with the statutory reach records tested here')
    return con


def _status(con, sec, st, kind):
    r = con.execute("""select count(*), case when bool_or(reach_status = 'settled') then 'settled' when bool_or(reach_status = 'unsettled') then 'unsettled'
                       else 'excluded' end from regulation_reaches where cfr_section_id = ? and statute_id = ? and penalty_kind = ?""",
                    [sec, st, kind]).fetchone()
    return r[1] if r[0] else 'none'


def test_db_resolver_routes():
    con = _db()
    assert _status(con, 'us:cfr:14:27.65', 'us:usc:49:521', 'criminal') in ('none', 'excluded')
    assert _status(con, 'us:cfr:14:27.1547', 'us:usc:49:1155', 'civil') in ('none', 'excluded')
    assert _status(con, 'us:cfr:27:19.221', 'us:usc:26:5762', 'criminal') != 'settled'


def test_db_decisions_win():
    con = _db()
    for sec in ('us:cfr:14:27.1351', 'us:cfr:14:29.1521', 'us:cfr:14:63.35'):
        assert _status(con, sec, 'us:usc:49:46316', 'criminal') in ('none', 'excluded'), sec
    assert _status(con, 'us:cfr:20:725.713', 'us:usc:30:820', 'civil') != 'settled'


def test_db_rule_families():
    con = _db()
    no = ('none', 'excluded')
    assert _status(con, 'us:cfr:47:25.228', 'us:usc:47:362', 'civil') in no
    assert _status(con, 'us:cfr:10:602.8', 'us:usc:42:2282a', 'civil') in no
    assert _status(con, 'us:cfr:27:479.51', 'us:usc:26:7272', 'civil') in no
    assert _status(con, 'us:cfr:49:511.56', 'us:usc:49:114', 'civil') in no
    assert _status(con, 'us:cfr:19:161.14', 'us:usc:50:4315', 'civil') in no
    assert _status(con, 'us:cfr:50:27.63', 'us:usc:18:1922', 'criminal') in no
    assert _status(con, 'us:cfr:14:27.1545', 'us:usc:49:524', 'criminal') in no
    assert _status(con, 'us:cfr:47:1.786', 'us:usc:47:386', 'civil') in no


def test_db_reserved_never_settled():
    con = _db()
    n = con.execute(f"""select count(*) from regulation_reaches r join ({__import__('us.build.views', fromlist=['x']).RESERVED_SQL}) rs
                        on rs.id = r.cfr_section_id where r.reach_status <> 'excluded'""").fetchone()[0]
    assert n == 0, n
