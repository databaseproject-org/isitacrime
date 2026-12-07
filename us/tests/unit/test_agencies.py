"""Check agencies using example records or a supplied database."""


import json
from us.build.resources import connect, configured_path

import duckdb

from us.build.lib import ROOT
from us.build.steps import agency_common as C


class Skip(Exception):
    pass


def _fin():
    folder = configured_path('RC_AGENCY_DIR')
    if folder is None:
        raise Skip('Set RC_AGENCY_DIR to run this input check')
    p = folder / 'agency_table.json'
    if not p.exists():
        raise Skip('agency_table.json not built')
    return json.load(open(p))


def test_ids_are_clean_and_unique():
    fin = _fin()
    ids = [a['agency_id'] for a in fin['agencies']]
    assert len(ids) == len(set(ids))
    assert all(i and i == ''.join(ch for ch in i if ch.islower() or ch.isdigit() or ch == '-') for i in ids)


def test_chain_is_a_tree_and_levels_match():
    fin = _fin()
    A = {a['agency_id']: a for a in fin['agencies']}
    for a in A.values():
        ch = a['chain']
        assert ch[0] == a['agency_id'] and len(ch) == len(set(ch)) and a['level'] == len(ch)
        if a['parent_agency_id']:
            assert a['parent_agency_id'] in A and ch[1] == a['parent_agency_id']
        else:
            assert len(ch) == 1

        assert (a['department_id'] is None) == bool(a['independent'])


def test_every_chapter_row_and_site_entry_points_at_an_agency():
    fin = _fin()
    ids = {a['agency_id'] for a in fin['agencies']}
    assert all(r['agency_id'] in ids for r in fin['chap_rows'])
    assert all((d['agency_id'] in ids) for d in fin['disp'] if d['agency_id'])
    assert not fin['unmapped']
    primaries = [(r['title'], r['chapter'], r['part']) for r in fin['chap_rows'] if r['role'] == 'primary']
    assert len(primaries) == len(set(primaries))


def test_every_parent_link_has_a_source():
    fin = _fin()
    for l in fin['links']:
        if l['chosen']:
            assert l['source'] and l['source'] != 'none'


def test_section_map_chapter_part_subtitle_and_borrowed_chapter():
    tmp = ROOT / 'scratch/agency_test_nodes'
    (tmp / 'nodes').mkdir(parents=True, exist_ok=True)
    con = connect()
    con.execute("create table n as select * from (values "
                "('us','us:cfr:40:60.11','cfr_section','{\"chapter\":\"I\",\"part\":\"60\",\"_title\":\"40\"}'),"
                "('us','us:cfr:1:425.1','cfr_section','{\"chapter\":\"IV\",\"part\":\"425\",\"_title\":\"1\"}'),"
                "('us','us:cfr:7:1.1','cfr_section','{\"chapter\":\"\",\"part\":\"1\",\"_title\":\"7\"}'),"
                "('us','us:cfr:40:60.99','cfr_section','{\"stub\":true}'),"
                "('us','us:cfr:99:1.1','cfr_section','{\"stub\":true}'),"
                "('fictional','fictional:rule:1/s1','cfr_section','{\"row\":0}')) t(jurisdiction,id,kind,attrs)")
    con.execute("copy n to '%s' (format parquet)" % (tmp / 'nodes/part.parquet'))
    fin = {'chap_rows': [
        dict(title='40', chapter='I', part='', agency_id='epa', role='primary', basis='chapter'),
        dict(title='1', chapter='IV', part='425', agency_id='whf', role='primary', basis='part'),
        dict(title='7', chapter='', part='', agency_id='usda', role='primary', basis='subtitle_a'),
        dict(title='40', chapter='I', part='', agency_id='doj', role='co_issuer', basis='chapter')]}
    got = {r[0]: r for r in C.section_agency_rows(con, fin, tables=str(tmp))}
    assert got['us:cfr:40:60.11'][1] == 'epa' and got['us:cfr:40:60.11'][3] == ['doj']
    assert got['us:cfr:1:425.1'][1] == 'whf'
    assert got['us:cfr:7:1.1'][1] == 'usda'
    assert 'fictional:rule:1/s1' not in got
    assert got['us:cfr:40:60.99'][1] == 'epa' and 'chapter from part' in got['us:cfr:40:60.99'][2]
    assert got['us:cfr:99:1.1'][1] is None
