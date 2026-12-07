"""Check standards check using example records or a supplied database."""


try:
    from us.build.atomic import atomic_open, atomic_write_text, atomic_copy, own
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_open, atomic_write_text, atomic_copy, own
import csv
from us.build.resources import connect
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from us.build import standards_check as sc

_RUN = {}


def _base():
    root = Path(os.environ.get('RC_ROOT', Path.cwd()))
    return Path(os.environ.get('TMPDIR') or root / 'scratch') / 'standards_check_test'


def _fixture():
    import duckdb
    base = _base()
    if base.exists():
        shutil.rmtree(base)
    tree = base / 'tree'
    rules = Path('US') / 'rules'
    for d in (rules / 'cfr/scripts', rules / 'cfr/out', rules / 'places', Path('US') / 'enforcement', 'us/build', 'empty_dir'):
        (tree / d).mkdir(parents=True, exist_ok=True)
    (tree / 'empty_dir').rmdir()
    (tree / rules / 'old_stuff_v2').mkdir()
    atomic_write_text(tree / rules / 'old_stuff_v2/README.md', 'x\n')
    atomic_write_text(tree / rules / 'README.md', '# Rules\n\nThe database holds 3,194 tiers as of rules build 35.\nPlain line.\n')
    atomic_write_text(tree / rules / 'cfr/INGEST_NOTES.md', 'notes\n')
    atomic_write_text(tree / rules / 'cfr/scripts/merge_pack_fix.py', 'print(1)\n')
    atomic_write_text(tree / 'Makefile', 'build:\n\tpython -m us.build.build\n')
    atomic_write_text(tree / 'us/build/build.py', "from us.build import lib\nSQL = 'create table nodes as select 1'\n")
    atomic_write_text(tree / 'us/build/lib.py', 'X = 1\n')
    atomic_write_text(tree / 'us/build/orphan.py', 'Y = 2\n')
    dbs = {k: base / f'{k}.duckdb' for k in ('rules', 'reference', 'enforcement')}
    c = connect(own(str(dbs['rules'])))
    c.execute("""create table nodes (jurisdiction varchar, id varchar, kind varchar, label varchar, parent varchar, attrs varchar);
        insert into nodes values ('us','us:usc:18:1001','statute','a',null,null), ('us','us:cfr:40:60.1','cfr_section','b','us:cfr:40:60',null),
          ('us','us:cfr:40:60.1#a','paragraph','c','us:cfr:40:60.1',null), ('us','us:cfr:40:60.2','cfr_section','d',null,null),
          ('us','us:case:cl-7','case','e',null,null);
        create table edges (src varchar, dst varchar, kind varchar, source varchar, attrs varchar);
        insert into edges values ('us:cfr:40:60.1','us:agency:epa','issued_by','pipeline',null), ('us:cfr:40:60.1','us:cfr:99:1.1','refers_to','parser',null),
          ('us:cfr:40:60.1','us:usc:18:1001','authorizes','parser',null);
        create table facts (node varchar, field varchar, value varchar, source varchar);
        insert into facts values ('us:usc:18:1001','caseload.fjc.fy2015','3','pipeline:caseload');
        create table node_id_changes (old_id varchar, new_id varchar, kind varchar, why varchar);
        insert into node_id_changes values ('us:cfr:40:60.1#a','us:cfr:40:60.2','paragraph','renumbered'), ('us:cfrch:40:I','us:cfr:40:ch:I','cfr_chapter','x');
        create table build_log (build_number integer, built_at varchar, row_counts json);
        insert into build_log values (1, '2026-11-08 20:14:08', '{"nodes": 99}');
        create table reads (read_id varchar, model varchar, provenance_kind varchar);
        insert into reads values ('statute-read-2026-10-25','opus','model read');
        create table acts (law_id varchar);
        insert into acts values ('us:pl:100-107');
        create table usc_amendments (statute_id varchar, law_id varchar);
        insert into usc_amendments values ('us:usc:18:1001', 'us:pl:100-107');
        create table penalty_tier_retirements (tier_id varchar, now_id varchar);
        insert into penalty_tier_retirements values ('us:usc:18:1001!tier:9', 'us:usc:18:1001!tier:1'),
          ('us:usc:18:1001!tier:2', 'us:usc:18:1001!tier:1');
        create table penalty_tiers (tier_id varchar, statute_node varchar, provenance_kind varchar, provenance varchar);
        insert into penalty_tiers values ('us:usc:18:1001!tier:1','us:usc:18:1001','model read','statute read, rules build 33, prompt v5'),
          ('us:usc:18:1001!tier:2','us:usc:18:1001','model guess','statute read, rules build 33, prompt v5');""")
    c.close()
    prev = base / 'previous_rules.duckdb'
    c = connect(own(str(prev)))
    c.execute("""create table nodes (jurisdiction varchar, id varchar, kind varchar, label varchar, parent varchar, attrs varchar);
        insert into nodes values ('us','us:cfr:40:60.1#a','paragraph','c','us:cfr:40:60.2',null),
          ('us','us:usc:18:1001','statute','a',null,null);""")
    c.close()
    c = connect(own(str(dbs['reference'])))
    c.execute("""create table agencies (agency_id varchar, node_id varchar, name varchar, valid_to varchar, is_cfr_issuer bigint,
          sources varchar, successor_agency_id varchar, details varchar, dead_col varchar, source_lane varchar);
        insert into agencies select 'agency-' || i, 'us:agency:agency-' || i, 'Agency ' || i, '2020-01-0' || (i % 9 + 1), i % 2,
          'ecfr;federal register;usgm', case when i % 5 = 0 then 'none' else null end, '{"a": ' || i || '}', null,
          'nps_compendia_20261012' from range(1, 40) t(i);
        insert into agencies values ('epa', 'us:agency:epa', 'EPA', '', 1, null, null, null, null, 'nps_compendia_20261012');
        create table places (place_id varchar, member_places varchar[]);
        insert into places values ('us:place:nps-yell', ['nps-grte']), ('us:place:nps-grte', null);""")
    c.close()
    c = connect(own(str(dbs['enforcement'])))
    c.execute("""create table agency_actions (action_id varchar, agency_id varchar);
        insert into agency_actions select 'a:' || i, 'epa' from range(0, 100) t(i);
        create table tier_rule (rule_no bigint);
        insert into tier_rule values (1);
        create table cited_ids_not_in_rules (cited_id varchar);
        insert into cited_ids_not_in_rules values ('us:usc:99:9999');
        create table charge_penalty_tiers (charge_id bigint, tier_id varchar);
        insert into charge_penalty_tiers values (1, 'us:usc:18:1001!tier:1'), (2, 'us:usc:18:1001!tier:9');
        create table charges (charge_id bigint, action_id varchar, statute_id varchar, agency_id varchar, fine_dollars double,
          respondent_type varchar, respondent_is_individual varchar, tier varchar, source varchar);
        insert into charges select i, 'a:' || (i % 120), case when i % 50 = 0 then 'us:usc:99:9999' else 'us:usc:18:1001' end,
          case when i % 70 = 0 then 'no-such-agency' else 'epa' end, 100.0,
          ['organization','individual','unknown'][i % 3 + 1], ['no','yes','unknown'][i % 3 + 1], 'inspection_finding',
          'agency:epa' from range(0, 25000) t(i);""")
    c.close()
    return dbs, tree, base


def _rows():
    if 'rows' not in _RUN:
        dbs, tree, base = _fixture()
        _RUN['rows'] = sc.Check(dbs=dbs, root=tree, tmp=base / 'tmp', log=False,
                                previous={'rules': base / 'previous_rules.duckdb'}).run()
        _RUN['base'] = base
    return _RUN['rows']


def _has(cls, store=None, table=None, column=None):

    return [r for r in _rows() if r['class'] == cls and (store is None or r['store'] == store) and
            (table is None or r['table_name'] == table) and
            (column is None or column in [x.strip() for x in r['column_name'].split(',')])]


def test_every_class_named_in_classes():
    assert {r['class'] for r in _rows()} <= set(sc.CLASSES)


def test_field_type_classes():
    assert _has('text_date', 'reference', 'agencies', 'valid_to')
    assert _has('text_date', 'rules', 'build_log', 'built_at')
    assert _has('text_boolean', 'reference', 'agencies', 'is_cfr_issuer')
    assert _has('text_boolean', 'enforcement', 'charges', 'respondent_is_individual')
    assert _has('json_as_text', 'reference', 'agencies', 'details')
    assert _has('packed_list', 'reference', 'agencies', 'sources')
    assert _has('empty_string_for_none', 'reference', 'agencies', 'valid_to')
    assert _has('empty_string_for_none', 'reference', 'agencies', 'successor_agency_id')
    assert _has('always_empty_column', 'reference', 'agencies', 'dead_col')


def test_clean_columns_not_flagged():
    for cls in ('text_date', 'text_boolean', 'json_as_text', 'packed_list', 'empty_string_for_none'):
        assert not _has(cls, 'reference', 'agencies', 'agency_id'), cls
        assert not _has(cls, 'rules', 'nodes', 'label'), cls
    assert not [r for r in _rows() if r['class'] == 'vanished_link_target' and r['table_name'] == 'penalty_tiers']


def test_names_and_labels():
    assert _has('version_label', 'reference', 'agencies', 'source_lane')
    assert _has('version_label', 'rules', 'penalty_tiers', 'provenance')
    assert _has('stale_build_reference', 'rules', 'penalty_tiers', 'provenance')
    assert _has('singular_table_name', 'enforcement', 'tier_rule')
    assert not _has('singular_table_name', 'rules', 'nodes')
    assert _has('name_outside_dictionary', 'rules', 'penalty_tiers', 'statute_node')
    assert _has('name_outside_dictionary', 'enforcement', 'charges', 'fine_dollars')
    assert _has('name_outside_dictionary', 'enforcement', 'charges', 'tier')


def test_links_and_ids():
    assert _has('dangling_reference', 'enforcement', 'charges', 'statute_id')
    assert _has('dangling_reference', 'enforcement', 'charges', 'agency_id')
    assert _has('vanished_link_target', 'enforcement', 'charges', 'action_id')
    assert _has('vanished_link_target', 'rules', 'nodes', 'parent')
    assert _has('vanished_link_target', 'rules', 'edges', 'dst')
    assert _has('cross_database_edge', 'rules', 'edges', 'dst')
    assert _has('reused_id', 'rules', 'node_id_changes', 'old_id')
    assert _has('reused_id', 'rules', 'nodes', 'id')
    assert _has('duplicate_id_kind', 'reference', 'agencies', 'node_id')
    assert _has('duplicate_id_kind', 'reference', 'places', 'member_places')
    assert not _has('vanished_link_target', 'reference', 'places', 'member_places')


def test_repetition_provenance_graph():
    rep = _has('repeated_fact', 'enforcement', 'charges')
    assert any('respondent_is_individual' in r['column_name'] or 'respondent_type' in r['column_name'] for r in rep), rep
    assert any(r['column_name'] == 'tier' for r in rep)
    assert _has('provenance_missing', 'enforcement', 'charges')
    assert _has('provenance_missing', 'rules', 'penalty_tiers', 'provenance_kind')
    assert _has('model_table_not_registered', 'rules', 'penalty_tiers')
    assert _has('typed_data_in_graph', 'rules', 'facts')
    assert _has('build_log_out_of_date', 'rules', 'nodes')
    assert _has('typed_data_in_graph', 'rules', 'nodes', 'kind case')
    assert _has('duplicate_id_kind', 'rules', 'nodes', 'id')


def test_tree_classes():
    rules = Path('US') / 'rules'
    assert _has('doc_states_live_count', 'rules', str(rules / 'README.md'))
    assert _has('unreachable_script', 'code', 'us/build/orphan.py')
    assert not _has('unreachable_script', 'code', 'us/build/lib.py')
    assert _has('version_label', 'rules', str(rules / 'cfr/scripts/merge_pack_fix.py'))
    assert _has('version_label', 'rules', str(rules / 'old_stuff_v2'))
    assert _has('layout', 'rules', str(rules / 'cfr/INGEST_NOTES.md'))
    assert _has('layout', 'reference', 'US/reference')
    assert _has('table_without_builder', 'enforcement', 'charges')
    assert not _has('table_without_builder', 'rules', 'nodes')


def test_failures_baseline_and_report_only():
    rows = _rows()
    fail = set(sc.FAIL_CLASSES)
    bad = sc.failures(rows, fail)
    assert bad and not [r for r in bad if r['store'] in sc.REPORT_ONLY]
    assert all(r['class'] in fail for r in bad)
    path = _RUN['base'] / 'baseline.csv'
    with atomic_open(path, 'w', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, fieldnames=['store', 'table_name', 'column_name', 'class', 'count'])
        w.writeheader()
        for r in bad:
            w.writerow({k: r[k] for k in w.fieldnames})
    assert sc.failures(rows, fail, path) == []
    grown = [dict(r, count=r['count'] + 1) for r in rows]
    assert sc.failures(grown, fail, path)
    assert sc.failures(rows, set()) == []


def test_helpers():
    assert sc.is_plural('agencies') and sc.is_plural('nodes') and not sc.is_plural('charge') and not sc.is_plural('case_index')
    assert not sc.is_plural('build_status') and sc.plural_of('agency_action') == 'agency_actions'
    assert not sc.version_labels('Source (https://example.gov/api/v4/records)')
    assert sc.version_labels('pipeline:v8.6 https://example.gov/api/v4/records') == ['v8.6']
    assert sc.version_labels('pipeline:v8.6') and sc.version_labels('activity_mapping_second_round')
    assert sc.version_labels('nps_compendia_20261012') and sc.version_labels('make_final.py', name=True)
    assert not sc.version_labels('us:usc:18:1001') and not sc.version_labels('ecfr 2026-11-03 (us.build.loaders.cfr_tree)')
    assert sc.provenance_kind_ok('model read + script') and not sc.provenance_kind_ok('model read + model decision')


def test_typed_homes_and_retired_ids():

    assert not _has('vanished_link_target', 'rules', 'usc_amendments', 'law_id')
    assert not _has('vanished_link_target', 'rules', 'acts', 'law_id')

    assert not _has('vanished_link_target', 'rules', 'penalty_tier_retirements', 'tier_id')
    assert not _has('dangling_reference', 'enforcement', 'charge_penalty_tiers', 'tier_id')
    assert [r for r in _has('duplicate_id_kind', 'enforcement', 'charge_penalty_tiers', 'tier_id') if 'retired' in r['detail']]

    assert _has('reused_id', 'rules', 'penalty_tier_retirements', 'tier_id')

    assert not _has('dangling_reference', 'enforcement', 'cited_ids_not_in_rules')
    assert _has('dangling_reference', 'enforcement', 'charges', 'statute_id')


def test_failing_classes_per_database_and_baseline_file():
    rows = _rows()
    spec = sc.parse_fail('reused_id,rules:text_date')
    assert spec == {'*': {'reused_id'}, 'rules': {'text_date'}}
    bad = sc.failures(rows, spec)
    assert [r for r in bad if r['class'] == 'text_date' and r['store'] == 'rules']
    assert not [r for r in bad if r['class'] == 'text_date' and r['store'] != 'rules']
    assert sc.parse_fail('none') == {} and sc.failures(rows, sc.parse_fail('none')) == []
    path = _RUN['base'] / 'written_baseline.csv'
    n = sc.write_baseline(rows, 'reused_id,rules:text_date', path, {('rules', 'reused_id'): 'test reason'})
    assert n == len({(r['store'], r['table_name'], r['column_name'], r['class']) for r in bad})
    with open(path, newline='', encoding='utf-8') as fh:
        got = list(csv.DictReader(fh))
    assert {r['reason'] for r in got if r['class'] == 'reused_id'} == {'test reason'}
    assert sc.failures(rows, spec, path) == []

    two = [dict(rows[0], **{'class': 'reused_id', 'store': 'rules', 'count': 2}),
           dict(rows[0], **{'class': 'reused_id', 'store': 'rules', 'count': 3})]
    k = (two[0]['store'], two[0]['table_name'], two[0]['column_name'], 'reused_id')
    with atomic_open(path, 'w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh)
        w.writerow(['store', 'table_name', 'column_name', 'class', 'count', 'example', 'reason'])
        w.writerow([*k, 5, '', 'two prefixes'])
    assert sc.failures(two, {'reused_id'}, path) == []
    assert sc.failures(two + [dict(two[0], count=1)], {'reused_id'}, path)


def test_gate_passes_unchanged_and_fails_a_planted_id():
    import duckdb
    rows = _rows()
    base = _RUN['base']
    dbs = {k: base / f'{k}.duckdb' for k in ('rules', 'reference', 'enforcement')}
    spec = sc.default_fail()
    path = base / 'gate_baseline.csv'


    sc.write_baseline(rows, spec, path)
    assert sc.gate(dbs['rules'], dbs['reference'], enforcement_db=dbs['enforcement'], baseline=path, fail=spec, log=False) == []
    planted = base / 'planted_enforcement.duckdb'
    atomic_copy(shutil.copy, dbs['enforcement'], planted)
    c = connect(own(str(planted)))
    c.execute("insert into charges (charge_id, action_id, statute_id, agency_id) values (99999, 'a:1', 'us:usc:77:7777', 'epa')")
    c.close()
    bad = sc.gate(dbs['rules'], dbs['reference'], enforcement_db=planted, baseline=path, fail=spec, log=False)
    assert [r for r in bad if r['class'] == 'dangling_reference' and r['table_name'] == 'charges' and 'grew' in r['detail']], bad
