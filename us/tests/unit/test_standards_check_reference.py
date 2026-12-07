"""Check standards check reference using example records or a supplied database."""


try:
    from us.build.atomic import own
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import own
import os
from us.build.resources import connect
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from us.build import standards_check as sc

_RUN = {}


def _rows():
    if 'rows' in _RUN:
        return _RUN['rows']
    import duckdb
    root = Path(os.environ.get('RC_ROOT', Path.cwd()))
    base = Path(os.environ.get('TMPDIR') or root / 'scratch') / 'standards_check_reference_test'
    if base.exists():
        shutil.rmtree(base)
    (base / 'tree').mkdir(parents=True)
    ref = base / 'federal_reference.duckdb'
    c = connect(own(str(ref)))
    c.execute("""
        create table places (place_id varchar, name varchar, member_place_ids varchar[]);
        insert into places values ('us:place:nps-yose', 'Yosemite', null), ('us:place:state-ca', 'California', ['us:place:nps-yose']);
        create table place_rules (place_rule_id varchar, title varchar, provenance_kind varchar, read_id varchar, load_id varchar);
        insert into place_rules values ('us:pentry:nps-yose:a', 'Hours', 'official source + script', null, 'places-loader-2026-11-09'),
                                       ('us:pentry:nps-yose:b', 'Camping', 'official source + model read', 'place-rule-types-2026-10-17', null);
        create table place_rule_places (place_rule_id varchar, place_id varchar);
        insert into place_rule_places values ('us:pentry:nps-yose:a', 'us:place:nps-yose'), ('us:pentry:nps-yose:b', 'us:place:nps-yose'),
                                             ('us:pentry:nps-yose:gone', 'us:place:nps-yose');
        create table place_rule_types (place_rule_id varchar, model varchar, provenance_kind varchar, read_id varchar, load_id varchar);
        insert into place_rule_types values ('us:pentry:nps-yose:b', 'haiku', 'official source + model read', 'place-rule-types-2026-10-17', null);
        create table id_changes (old_id varchar, new_id varchar, id_kind varchar, build_number integer);
        insert into id_changes values ('us:pentry:lr:nps_000001', 'us:pentry:nps-yose:a', 'place_rule', 16),
                                      ('us:pentry:lr:feeds-x', 'ofac_sdn:1', 'place_rule to designation', 16);
        create table reads (read_id varchar, model varchar, read_date date);
        insert into reads values ('place-rule-types-2026-10-17', 'haiku and sonnet', date '2026-10-17');
        create table table_sources (table_name varchar, provenance_kind varchar, load_id varchar, read_id varchar, is_per_row boolean);
        insert into table_sources values ('places', 'official source + script', 'place-lists-2026-11-09', null, false),
                                         ('place_rule_places', 'official source + script', 'place-lists-2026-11-09', null, false),
                                         ('id_changes', 'script', 'agency-lists-2026-11-09', null, false),
                                         ('place_rules', 'official source + script + model read', null, 'place-rule-types-2026-10-17', true),
                                         ('place_rule_types', 'official source + model read', null, 'place-rule-types-2026-10-17', true);
        create table column_sources (table_name varchar, column_name varchar, provenance_kind varchar, read_id varchar, load_id varchar);
        insert into column_sources values ('place_rule_types', 'model', 'model read', 'place-rule-types-2026-10-17', null),
                                          ('place_rules', 'title', 'model read', 'place-rule-types-2026-10-17', null);
    """)
    c.close()
    _RUN['rows'] = sc.Check(dbs={'reference': ref}, root=base / 'tree', tmp=base, log=False, previous={}).run(tree=False)
    return _RUN['rows']


def _found(cls, table, column=None):
    return [r for r in _rows() if r['class'] == cls and r['table_name'] == table and (column is None or r['column_name'] == column)]


def test_place_rule_home_is_place_rule_id():
    assert sc.NAME_REFERENCES['place_rule'][0] == ('reference', 'place_rules', 'place_rule_id')
    assert 'member_place_ids' in sc.NAME_REFERENCES['place'][1] and 'issuing_agency_id' in sc.NAME_REFERENCES['agency'][1]


def test_planted_dangling_place_rule_found_and_live_ones_resolve():
    bad = _found('vanished_link_target', 'place_rule_places', 'place_rule_id') + _found('dangling_reference', 'place_rule_places', 'place_rule_id')
    assert bad and bad[0]['count'] == 1, _rows()
    assert not _found('vanished_link_target', 'place_rule_types') and not _found('dangling_reference', 'place_rule_types')
    assert not _found('vanished_link_target', 'places', 'member_place_ids')


def test_registries_and_reads_of_the_reference_database():
    for t in ('places', 'place_rules', 'place_rule_types', 'place_rule_places', 'id_changes'):
        assert not _found('provenance_missing', t), (t, _found('provenance_missing', t))
    assert not _found('model_table_not_registered', 'place_rule_types')
    assert not _found('dangling_reference', 'place_rule_types', 'read_id') and not _found('dangling_reference', 'place_rules', 'read_id')


def test_id_map_new_id_holds_several_kinds():
    assert not _found('vanished_link_target', 'id_changes', 'new_id') and not _found('dangling_reference', 'id_changes', 'new_id')
