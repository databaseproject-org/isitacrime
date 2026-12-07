"""Check usc definitions using example records or a supplied database."""


import json
from us.build.resources import connect
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

READ = 'definitions-read-2026-11-14'


class Skip(Exception):
    pass


def test_under_resolves_cites_and_this_section():
    from us.build.loaders.usc_definitions import statute_of
    have = {'us:usc:21:802', 'us:usc:16:1533', 'us:usc:42:262a', 'us:usc:21:360ccc-1'}
    st = lambda i: i in have
    assert statute_of('21 U.S.C. 802', 'us:usc:21:812', st) == 'us:usc:21:802'
    assert statute_of('16 U.S.C. 1533(b)', 'x', st) == 'us:usc:16:1533'
    assert statute_of('42 U.S.C. 262a(a)(1)', 'x', st) == 'us:usc:42:262a'
    assert statute_of('21 U.S.C. 360ccc–1', 'x', st) == 'us:usc:21:360ccc-1'
    assert statute_of('this section', 'us:usc:33:1316', st) == 'us:usc:33:1316'
    assert statute_of('42 U.S.C. 2011 et seq.', 'x', lambda i: True) is None
    assert statute_of('21 U.S.C. chapter 13, subchapter I, part B', 'x', lambda i: True) is None
    assert statute_of('47 C.F.R. part 100', 'x', lambda i: True) is None
    assert statute_of('21 U.S.C. 999', 'x', st) is None
    from us.build.loaders.usc_definitions import cite_id
    assert cite_id('42 U.S.C. 9602') == 'us:usc:42:9602' and cite_id('21 U.S.C. chapter 13') is None


def test_title_scope_is_the_title_node():
    from us.build.loaders.usc_definitions import scope_units
    assert scope_units({'scope_unit': 'title:18'}) == ['us:usc:18']
    assert scope_units({'scope_unit': ['us:usc:15:52', 'us:usc:15:53']}) == ['us:usc:15:52', 'us:usc:15:53']
    assert scope_units({'scope_unit': None}) == []


def test_condition_label_resolves_to_the_paragraph():
    from us.build.loaders.usc_definitions import condition_paragraph
    nodes = {'us:usc:10:893a#d.5', 'us:usc:21:342#a.3', 'us:usc:21:342#a.2.C.i'}
    isn = lambda i: i in nodes
    assert condition_paragraph('(d)(5)', 'us:usc:10:893a', 'us:usc:10:893a#d.5', isn) == 'us:usc:10:893a#d.5'
    assert condition_paragraph('(C)(i)', 'us:usc:21:342', 'us:usc:21:342#a.2', isn) == 'us:usc:21:342#a.2.C.i'
    assert condition_paragraph('(a)(3)', 'us:usc:21:342', 'us:usc:21:342#a', isn) == 'us:usc:21:342#a.3'
    assert condition_paragraph('the definition', 'us:usc:21:342', 'us:usc:21:342#a', isn) is None
    assert condition_paragraph('(z)', 'us:usc:21:342', 'us:usc:21:342#a', isn) is None


def _fixture(d, answers):
    d = Path(d)
    json.dump(answers, open(d / 'answers.json', 'w'))
    json.dump({'D1': 'B1', 'D2': 'B1'}, open(d / 'def_to_pack.json', 'w'))
    cands = [dict(def_id='D1', family='deemed', term='adulterated', def_statute='us:usc:21:342', def_paragraph='us:usc:21:342#a',
                  scope='chapter', scope_unit='us:usc:21:ch:9', quote='A food shall be deemed to be adulterated'),
             dict(def_id='D2', family='means', term='old cfr', def_statute='us:usc:21:342', def_paragraph='us:cfr:21:1.1#c.3.continued~tX',
                  scope='named sections', scope_unit=['us:usc:21:342', 'us:usc:21:331'], quote='The term')]
    json.dump(cands, open(d / 'candidates_definitions.json', 'w'))
    with open(d / 'candidate_links.csv', 'w', newline='') as f:
        f.write('def_id,term,using_statute,using_paragraph,tier_id,how,context\n'
                'D1,adulterated,us:usc:21:331,us:usc:21:331#a,us:usc:21:333!tier:1,reached conduct,x\n'
                'D1,adulterated,us:usc:21:331,us:usc:21:331#a,us:usc:21:333!tier:2,reached conduct,x\n'
                'D1,adulterated,us:usc:18:1001,us:usc:18:1001#a,us:usc:18:1001!tier:1,reached conduct (broad tier),x\n'
                'D2,old cfr,us:usc:21:331,us:usc:21:331#a,us:usc:21:333!tier:1,own text,x\n')
    import pyarrow as pa
    import pyarrow.parquet as pq
    pq.write_table(pa.table({'old_id': ['us:cfr:21:1.1#c.3.continued~tX'], 'new_id': ['us:cfr:21:1.1#c.continued~tX']}), d / 'xw.parquet')
    return d


def test_loader_builds_rows_on_a_fixture():
    from us.build.loaders.usc_definitions import build
    ans = {'B1': {'answer': {'answers': [
        {'def_id': 'D1', 'defines_term_used': 'yes', 'why': 'w', 'scope': 'As used in this chapter', 'notes': '',
         'incorporates': [{'condition': '(a)(3)', 'kind': 'regulation', 'under': '21 U.S.C. 802', 'also': ['not stated'], 'quote': 'q'},
                          {'condition': '(a)(4)', 'kind': 'standard', 'under': 'not stated', 'also': [], 'quote': 'q2'}]},
        {'def_id': 'D2', 'defines_term_used': 'no', 'why': 'w2', 'scope': '', 'notes': 'n', 'incorporates': []}]}}}
    kinds = {'us:usc:21:342': 'statute', 'us:usc:21:802': 'statute', 'us:usc:21:331': 'statute', 'us:usc:21:ch:9': 'usc_chapter',
             'us:usc:21:342#a': 'usc_paragraph', 'us:usc:21:342#a.3': 'usc_paragraph'}
    with tempfile.TemporaryDirectory() as d:
        _fixture(d, ans)
        rows, rep, problems = build(d, Path(d) / 'xw.parquet', lambda ids, pre: dict(kinds),
                                    lambda: ({'us:usc:21:333!tier:1'}, {'us:usc:21:333!tier:2': 'us:usc:21:333!tier:1'}))
    assert problems == {}, problems
    assert [r['definition_id'] for r in rows] == ['us:usc:21:342!definition:1', 'us:usc:21:342!definition:2']
    r1, r2 = rows

    assert r1['using_statute_ids'] == ['us:usc:21:331'] and r1['tier_ids'] == ['us:usc:21:333!tier:1'], r1['tier_ids']
    assert r1['is_term_of_punished_conduct'] is True and r2['is_term_of_punished_conduct'] is False
    c1, c2 = r1['agency_law_conditions']
    assert c1['paragraph_id'] == 'us:usc:21:342#a.3' and c1['under_statute_ids'] == ['us:usc:21:802'] and c1['under_printed'] == ['21 U.S.C. 802']
    assert c2['under_statute_ids'] is None and c2['under_printed'] is None
    assert r2['paragraph_id'] == 'us:cfr:21:1.1#c.continued~tX'
    assert r1['scope_node_ids'] == ['us:usc:21:ch:9'] and r2['scope_node_ids'] == ['us:usc:21:342', 'us:usc:21:331']
    assert r2['agency_law_conditions'] is None and r2['scope_quote'] is None and r2['reader_notes'] == 'n'
    assert rep['paragraph_ids_moved_by_crosswalk'] == 1 and rep['tier_ids_carried_to_successor'] == 1


def test_loader_gate_refuses_unknown_kind_and_missing_answer():
    from us.build.loaders.usc_definitions import build
    ans = {'B1': {'answer': {'answers': [
        {'def_id': 'D1', 'defines_term_used': 'maybe', 'why': 'w', 'scope': 's', 'notes': '',
         'incorporates': [{'condition': '(a)', 'kind': 'guidance', 'under': 'not stated', 'also': [], 'quote': 'q'}]}]}}}
    with tempfile.TemporaryDirectory() as d:
        _fixture(d, ans)
        _, _, problems = build(d, Path(d) / 'xw.parquet', lambda ids, pre: {i: 'statute' for i in ids})
    assert 'term call not yes or no' in problems and 'condition kind outside the vocabulary' in problems
    assert problems.get('definitions of a pack not answered') == ['D2']


def _db():
    import duckdb
    from us.build.lib import RULES_DB
    con = connect(str(RULES_DB), read_only=True)
    if not con.execute("select count(*) from duckdb_tables() where table_name = 'statute_definitions'").fetchone()[0]:
        raise Skip('no statute_definitions table')
    return con


def test_ids_unique_and_shaped():
    con = _db()
    ids = [r[0] for r in con.execute('select definition_id from statute_definitions').fetchall()]
    assert ids and len(ids) == len(set(ids))
    assert all(re.fullmatch(r'us:usc:[^!\s]+!definition:\d+', i) for i in ids), [i for i in ids if not re.fullmatch(r'us:usc:[^!\s]+!definition:\d+', i)][:5]


def test_every_id_is_a_node_of_its_kind():
    con = _db()
    for col, kinds in (('statute_id', ('statute',)), ('paragraph_id', ('usc_paragraph', 'paragraph', 'statute')),
                       ):
        cond = '' if kinds is None else f"or n.kind not in ({', '.join(repr(k) for k in kinds)})"
        bad = con.execute(f"""select count(*) from statute_definitions d left join nodes n on n.id = d.{col}
                              where d.{col} is not null and (n.id is null {cond})""").fetchone()[0]
        assert bad == 0, (col, bad)
    for sql in ("select unnest(using_statute_ids) i from statute_definitions", "select unnest(scope_node_ids) i from statute_definitions",
                "select c.paragraph_id i from (select unnest(agency_law_conditions) c from statute_definitions)",
                "select unnest(c.under_statute_ids) i from (select unnest(agency_law_conditions) c from statute_definitions)"):
        bad = con.execute(f"select count(*) from ({sql}) q where i is not null and i not in (select id from nodes)").fetchone()[0]
        assert bad == 0, (sql, bad)
    bad = con.execute("""select count(*) from (select unnest(tier_ids) t from statute_definitions) q
                         where t not in (select tier_id from penalty_tiers)""").fetchone()[0]
    assert bad == 0, bad


def test_paragraph_ids_are_current():

    con = _db()
    bad = con.execute("""select count(*) from statute_definitions d join node_id_changes m on m.old_id = d.paragraph_id
                         where d.paragraph_id not in (select id from nodes)""").fetchone()[0]
    assert bad == 0, bad


def test_vocabularies_and_no_empty_strings():
    con = _db()
    assert {r[0] for r in con.execute('select distinct kind from statute_definitions').fetchall()} <= {'means', 'deemed', 'status'}
    kinds = {r[0] for r in con.execute('select distinct c.incorporation_kind from (select unnest(agency_law_conditions) c from statute_definitions)').fetchall()}
    assert kinds <= {'regulation', 'exemption by regulation', 'standard', 'compendium', 'agency list or designation'}, kinds
    assert con.execute('select count(*) from statute_definitions where is_term_of_punished_conduct is null').fetchone()[0] == 0
    for (c,) in con.execute("select column_name from duckdb_columns() where database_name = current_database() and table_name = 'statute_definitions' and data_type = 'VARCHAR'").fetchall():
        assert con.execute(f"select count(*) from statute_definitions where trim({c}) = ''").fetchone()[0] == 0, c


def test_registered_to_the_read():
    con = _db()
    assert con.execute('select count(*) from reads where read_id = ?', [READ]).fetchone()[0] == 1
    r = con.execute("select provenance_kind, read_id from table_sources where table_name = 'statute_definitions'").fetchone()
    assert r == ('model read + script', READ), r
    cols = {x[0] for x in con.execute("select column_name from duckdb_columns() where database_name = current_database() and table_name = 'statute_definitions'").fetchall()}
    have = {x[0] for x in con.execute("select column_name from column_sources where table_name = 'statute_definitions'").fetchall()}
    assert cols <= have, cols - have
