"""Check compare builds using example records or a supplied database."""


try:
    from us.build.atomic import own
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import own
import csv
from us.build.resources import connect
import json
import os
import shutil
import tempfile
from pathlib import Path


def _dbs(d):
    import duckdb
    o = connect(own(str(d / 'old.duckdb')))
    o.execute("create table nodes (jurisdiction varchar, id varchar, kind varchar, label varchar, text varchar, parent varchar, attrs varchar)")
    o.executemany("insert into nodes values ('us', ?, ?, ?, ?, ?, null)", [
        ('us:cfr:36:2', 'cfr_part', 'Part 2', None, None), ('us:cfr:36:2.1', 'cfr_section', '2.1', 'old text', 'us:cfr:36:2'),
        ('us:cfr:36:2.2', 'cfr_section', '2.2', 'same', 'us:cfr:36:2'), ('us:cfr:36:2.3', 'cfr_section', '2.3', 'gone', 'us:cfr:36:2'),
        ('us:pl:118-1', 'public_law', 'Pub. L. 118-1', None, None), ('us:usc:18:1001', 'statute', '1001', 'x', None)])
    o.execute("create table penalty_tiers (tier_id varchar, statute_node varchar, cite varchar, hand_fixed varchar, provenance varchar)")
    o.executemany("insert into penalty_tiers values (?, 'us:usc:18:1001', ?, ?, 'p')", [
        ('us:usc:18:1001!tier:1', '18 U.S.C. 1001(a)', None), ('us:usc:18:1001!tier:2', '18 U.S.C. 1001(b)', None)])
    o.execute("create table facts (node varchar, field varchar, value varchar)")
    o.close()
    n = connect(own(str(d / 'new.duckdb')))
    n.execute("create table nodes (id varchar, kind varchar, label varchar, text varchar, parent varchar, address varchar)")
    n.executemany("insert into nodes values (?, ?, ?, ?, ?, null)", [
        ('us:cfr:36:2', 'cfr_part', 'Part 2', None, None), ('us:cfr:36:2.1', 'cfr_section', '2.1', 'new text', 'us:cfr:36:2'),
        ('us:cfr:36:2.2', 'cfr_section', '2.2', 'same', 'us:cfr:36:1'), ('us:cfr:36:2.4', 'cfr_section', '2.4', 'added', 'us:cfr:36:2'),
        ('us:usc:18:1001', 'statute', '1001', 'x', None)])
    n.execute("create table acts (law_id varchar, label varchar)")
    n.execute("insert into acts values ('us:pl:118-1', 'Pub. L. 118-1')")
    n.execute("create table penalty_tiers (tier_id varchar, statute_id varchar, cite varchar, is_hand_corrected varchar, load_id varchar)")
    n.executemany("insert into penalty_tiers values (?, 'us:usc:18:1001', ?, null, 'l')", [
        ('us:usc:18:1001!tier:1', '18 U.S.C. 1001(a)(1)'), ('us:usc:18:1001!tier:3', '18 U.S.C. 1001(c)')])
    n.close()


def test_compare_builds_tree_penalty_and_schema():
    from us.build import compare_builds
    d = Path(tempfile.mkdtemp(prefix='unit_compare_', dir=os.environ.get('TMPDIR')))
    try:
        _dbs(d)
        assert compare_builds.main(['--old', str(d / 'old.duckdb'), '--new', str(d / 'new.duckdb'), '--out', str(d / 'out')]) == 0
        s = json.loads((d / 'out' / 'summary.json').read_text())
        sec = s['tree']['cfr_section']
        assert (sec['old'], sec['new'], sec['added'], sec['removed'], sec['moved']) == (3, 3, 1, 1, 0), sec
        assert (sec['parent_changed'], sec['text_changed'], sec['label_changed']) == (1, 1, 0), sec
        pl = s['tree']['public_law']
        assert (pl['old'], pl['new'], pl['removed'], pl['moved']) == (1, None, 1, 1), pl
        t = s['penalty map_keyed']['penalty_tiers']
        assert t['key'] == 'tier_id' and (t['added'], t['removed'], t['changed']) == (1, 1, 1), t
        assert t['changed_columns'] == {'cite': 1}, t
        assert s['rules_tables']['acts'] == [None, 1] and s['rules_tables']['facts'] == [0, None], s['rules_tables']
        rows = list(csv.DictReader(open(d / 'out' / 'changes.csv', encoding='utf-8')))
        whats = {(r['table_name'], r['what'], r['detail']) for r in rows}
        assert ('penalty_tiers', 'column renamed', 'statute_node') in whats and ('penalty_tiers', 'column renamed', 'hand_fixed') in whats, whats
        assert ('nodes', 'column dropped', 'jurisdiction') in whats and ('nodes', 'column added', 'address') in whats, whats
        assert ('nodes', 'nodes moved to a typed table or retired', 'public_law') in whats, whats
        assert '| cfr_section | 3 | 3 | 1 | 1 |' in (d / 'out' / 'report.md').read_text()
    finally:
        shutil.rmtree(d, ignore_errors=True)
