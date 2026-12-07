"""Check rules database using example records or a supplied database."""


import json
from us.build.resources import connect
import os
import shutil
import tempfile
from pathlib import Path

from us.build.lib import cfr_id, cfr_part_level, usc_id, usc_section_id, write_table


def test_cfr_section_sign():
    assert cfr_id('36 CFR § 2.1') == 'us:cfr:36:2.1'
    assert cfr_id('36 CFR 2.1') == 'us:cfr:36:2.1'


def test_cfr_part_and_subpart_are_part_level():
    assert cfr_part_level(cfr_id('41 CFR 102-74 subpart C').split(':', 3)[3])
    assert cfr_part_level(cfr_id('41 CFR 102-74').split(':', 3)[3])
    assert cfr_part_level('Part 86')
    assert not cfr_part_level('102-74.385')
    assert not cfr_part_level('2.1')


def test_statute_letter_case_one_key():
    assert usc_section_id('18 U.S.C. 2252A') == ('us:usc:18:2252a', '')
    assert usc_section_id('18 U.S.C. 2252a')[0] == usc_section_id('18 U.S.C. 2252A')[0]
    assert usc_section_id('15 U.S.C. 78J')[0] == 'us:usc:15:78j'
    assert usc_section_id('42 U.S.C. 1320A-7B')[0] == 'us:usc:42:1320a-7b'


def test_statute_paragraph_is_section_level():
    assert usc_section_id('30 U.S.C. 820(d)') == ('us:usc:30:820', '(d)')
    assert usc_section_id('30 U.S.C. 820') == ('us:usc:30:820', '')
    assert usc_section_id('16 U.S.C. 3372 et seq.') == ('us:usc:16:3372', '')


def test_usc_id_still_keeps_case_and_paragraph():

    assert usc_id('18 U.S.C. 2252A') != usc_id('18 U.S.C. 2252a')
    assert usc_id('30 U.S.C. 820(d)') == 'us:usc:30:820(d)'


def _tidy(rows_facts, nodes=None):


    import duckdb
    from us.build import tidy
    d = Path(tempfile.mkdtemp(prefix='unit_tidy_', dir=os.environ.get('TMPDIR')))
    try:
        for t, rows in (('facts', rows_facts), ('nodes', nodes or [{'jurisdiction': 'us', 'id': 'us:cfr:20:655.175', 'kind': 'cfr_section'}])):
            (d / t).mkdir()
            write_table(rows, t, d / t / 'x.parquet')
        con = connect()
        for t in ('facts', 'nodes'):
            con.execute(f"create table {t} as select * from read_parquet('{d / t}/*.parquet', union_by_name=true)")
        tidy.facts_and_history(con)
        tidy.stage_columns(con)
        return con, d
    except BaseException:
        shutil.rmtree(d, ignore_errors=True)
        raise


def _fact(field, value, stage, node='us:cfr:20:655.175', chosen=True, role='value', status=None):
    return {'jurisdiction': 'us', 'node': node, 'field': field, 'value': value, 'source': 'test', 'source_kind': 'rule',
            'stage': stage, 'chosen': chosen, 'status': status, 'role': role}


def test_tidy_lists_layers_and_history():


    entry = 'us:pentry:yell:2'
    fr = 'us:fr:89:35987'
    facts = [_fact('ecfr.amendment_date', '2024-04-29', 'cfr_amendments'), _fact('ecfr.amendment_date', '2024-06-28', 'cfr_amendments'),
             _fact('fr.title', 'Temporary Agricultural Employment', 'fr_lookup', node=fr),
             _fact('restriction_type', 'us:rtype:closure', 'placetype_v2', node=entry),
             _fact('restriction_type', 'us:rtype:permit', 'places_tree', node=entry, chosen=False),
             _fact('criminal', 'no', 'v7t', node=entry), _fact('criminal', 'yes', 'v8', node=entry),
             _fact('agency_id', 'national-park-service', 'v88', node=entry)]
    con, d = _tidy(facts)
    try:
        cur = set(con.execute('select node, field, item, value, build from facts').fetchall())
        assert {(i, v) for n, f, i, v, b in cur if f == 'ecfr.amendment_date'} == {('1', '2024-04-29'), ('2', '2024-06-28')}, cur
        assert (fr, 'fr.title', '', 'Temporary Agricultural Employment', 26) in cur, cur
        assert (entry, 'restriction_type', '', 'us:rtype:closure', 1) in cur, cur
        assert (entry, 'criminal', '', 'yes', 1) in cur, cur
        assert (entry, 'agency_id', '', 'national-park-service', 8) in cur, cur
        hist = set(con.execute('select node, field, value, layer, reason from facts_history').fetchall())
        assert hist == {(entry, 'restriction_type', 'us:rtype:permit', 'place_rules_tree', 'superseded'),
                        (entry, 'criminal', 'no', 'after_triage', 'superseded')}, hist
        assert con.execute('select count(*) from readings').fetchone()[0] == 0
        layers = {r[0] for r in con.execute('select layer from facts_history').fetchall()}
        assert not any(c.isdigit() for l in layers for c in l), layers
        from us.build import tidy
        assert tidy.version_label_check(con) == [], tidy.version_label_check(con)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_tidy_refuses_an_unnamed_stage():

    try:
        con, d = _tidy([_fact('ecfr.amendment_date', '2024-04-29', 'a_stage_nobody_named')])
    except SystemExit as e:
        assert 'a_stage_nobody_named' in str(e), e
    else:
        shutil.rmtree(d, ignore_errors=True)
        raise AssertionError('an unnamed stage was accepted')


def test_implied_paragraph_levels():


    import duckdb
    from us.build import tidy
    con = connect()
    con.execute("""create table nodes (jurisdiction varchar, id varchar, kind varchar, label varchar, text varchar, source_url varchar,
                   fingerprint varchar, parent varchar, attrs varchar)""")
    con.execute("""create table facts (jurisdiction varchar, node varchar, field varchar, item varchar, value varchar, source varchar,
                   source_kind varchar, evidence varchar, date varchar, build integer, status varchar, fingerprint varchar, provenance varchar)""")
    s = 'us:cfr:36:2.1'
    rows = [(s, 'cfr_section', None, '{}'),
            (s + '#a', 'paragraph', s, '{"role":"structural","section":"us:cfr:36:2.1","order":0}'),
            (s + '#c.1', 'paragraph', s, '{"role":"structural","section":"us:cfr:36:2.1","order":1,"implicit":["(c)"],"chain":"(c)(1)"}'),
            (s + '#c.2', 'paragraph', s, '{"role":"structural","section":"us:cfr:36:2.1","order":2,"implicit":["(c)"],"chain":"(c)(2)"}'),
            (s + '#c.2.i', 'paragraph', s + '#c.2', '{"role":"structural","section":"us:cfr:36:2.1","order":3}'),
            (s + '#d.1.i', 'paragraph', s + '#d', '{"role":"structural","section":"us:cfr:36:2.1","order":4,"implicit":["(d)(1)"]}'),
            (s + '#d', 'paragraph', s, '{"role":"structural","section":"us:cfr:36:2.1","order":5}'),
            (s + '#d.1', 'paragraph', s + '#d', '{"role":"structural","section":"us:cfr:36:2.1","order":6}')]
    con.executemany("insert into nodes values ('us', ?, ?, null, null, null, null, ?, ?)", rows)
    con.execute("insert into facts (jurisdiction, node, field, item, value, build) values ('us', 'us:cfr:36:2.1#c.1', 'address', '', '36 CFR 2.1(c)(1)', 4)")
    st = tidy.implied_paragraphs(con)
    par = dict(con.execute('select id, parent from nodes').fetchall())
    assert par[s + '#c'] == s and par[s + '#c.1'] == s + '#c' and par[s + '#c.2'] == s + '#c', par
    assert par[s + '#c.2.i'] == s + '#c.2' and par[s + '#d.1.i'] == s + '#d.1', par
    assert st['implied_nodes_added'] == 1 and st['children_to_existing_node'] == 1, st
    imp = con.execute("select label, text, json_extract_string(attrs, '$.implicit') from nodes where id = ?", [s + '#c']).fetchone()
    assert imp == ('(c)', None, 'true'), imp
    assert con.execute("select value, source from facts where node = ?", [s + '#c']).fetchone() == ('36 CFR 2.1(c)', 'implied_level')
