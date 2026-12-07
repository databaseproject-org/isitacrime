"""Check agency heads using example records or a supplied database."""


import csv
from us.build.resources import connect, configured_path
import json

import duckdb

from us.build import reference
from us.build.lib import REFERENCE_DB

STAT = {'Executive Schedule', 'organic statute', 'statute usage', 'agency name', 'U.S. Constitution', 'not found'}
ADMIN = {'Government Manual 2025', 'agency page', 'agency name', 'not found'}
KINDS = {'department head', 'single head', 'multi-member body', ''}


class Skip(Exception):
    pass


def _rows(name):
    folder = configured_path('RC_AGENCY_DIR')
    if folder is None:
        raise Skip('Set RC_AGENCY_DIR to run this input check')
    p = folder / name
    if not p.exists():
        raise Skip(f'{name} not built')
    return list(csv.DictReader(open(p)))


def _agencies():
    folder = configured_path('RC_AGENCY_DIR')
    if folder is None:
        raise Skip('Set RC_AGENCY_DIR to run this input check')
    path = folder / 'agency_table.json'
    if not path.is_file():
        raise Skip('requires the source agency directory')
    fin = json.loads(path.read_text())
    ids = {a['agency_id']: a for a in fin['agencies']}
    folder = configured_path('RC_AGENCY_DIR')
    if folder is None:
        raise Skip('Set RC_AGENCY_DIR to run this input check')
    add = folder / 'agency_additions.csv'
    if add.exists():
        for r in csv.DictReader(open(add)):
            ids[r['agency_id']] = {'agency_id': r['agency_id'], 'org_type': r['org_type'], 'valid_to': r.get('valid_to')}
    folder = configured_path('RC_AGENCY_DIR')
    if folder is None:
        raise Skip('Set RC_AGENCY_DIR to run this input check')
    merged = folder / 'agency_merges.csv'
    if merged.exists():
        for r in csv.DictReader(open(merged)):
            ids.pop(r['agency_id'], None)
    return ids


def test_one_row_per_agency_and_known_ids():
    ids = [r['agency_id'] for r in _rows('agency_heads.csv')]
    assert len(ids) == len(set(ids))
    assert set(ids) == set(_agencies())


def test_each_field_carries_its_basis_and_source():
    for r in _rows('agency_heads.csv'):
        for side, bases in (('statutory', STAT), ('administrative', ADMIN)):
            assert r[f'{side}_head_basis'] in bases, (r['agency_id'], side)
            assert r[f'{side}_head_source'], (r['agency_id'], side)
            if r[f'{side}_head_basis'] == 'not found':
                assert not r[f'{side}_head_office'] and r[f'{side}_head_source'] == 'not found'
            else:
                assert r[f'{side}_head_office'] and r[f'{side}_head_short'] and r[f'{side}_head_cite_text'], (r['agency_id'], side)
        if r['statutory_head_basis'] == 'Executive Schedule':
            assert r['executive_schedule_level'] in ('I', 'II', 'III', 'IV', 'V') and r['statutory_head_source'].startswith('5 U.S.C. 531')
        else:
            assert not r['executive_schedule_level']
        both = r['statutory_head_office'] and r['administrative_head_office']
        assert bool(r['head_relation']) == bool(r['statutory_head_office'] or r['administrative_head_office']), r['agency_id']
        if both:
            assert r['head_relation'] not in ('statutory only', 'administrative only')
        assert r['head_kind'] in KINDS
        if r['deputy_office']:
            assert r['deputy_source'], r['agency_id']


def test_departments_are_headed_by_their_secretary():
    ids = _agencies()
    deps = {r['agency_id']: r for r in _rows('agency_heads.csv') if ids[r['agency_id']].get('org_type') == 'department'}
    assert len(deps) == 15
    for aid, r in deps.items():
        assert r['head_kind'] == 'department head' and r['executive_schedule_level'] == 'I', aid
        assert r['statutory_head_short'] == ('Attorney General' if aid == 'justice-department' else 'Secretary'), aid
        assert r['head_relation'] == 'same office', aid


def test_spot_checks_against_the_sources():
    h = {r['agency_id']: r for r in _rows('agency_heads.csv')}
    assert h['environmental-protection-agency']['statutory_head_office'] == 'Administrator of the Environmental Protection Agency'
    assert h['environmental-protection-agency']['deputy_office'] == 'Deputy Administrator'
    assert h['securities-and-exchange-commission']['statutory_head_office'] == 'Chairman, Securities and Exchange Commission'
    assert h['mine-safety-and-health-administration']['statutory_head_source'] == '29 U.S.C. 557a'
    assert h['postal-service']['statutory_head_office'] == 'Postmaster General'
    assert h['postal-service']['administrative_head_short'] == 'Chair'
    assert h['postal-service']['head_relation'].startswith('board chair over chief executive')
    assert h['indian-affairs-bureau']['head_relation'].startswith('renamed office')
    assert h['occupational-safety-and-health-administration']['administrative_head_short'] == 'Assistant Secretary'


def test_successors_cover_every_ended_agency():
    ag = _agencies()
    ended = {a for a, v in ag.items() if v.get('valid_to')}
    rows = {r['agency_id']: r for r in _rows('agency_successors.csv')}
    assert ended <= set(rows), sorted(ended - set(rows))[:5]
    for aid, r in rows.items():
        assert r['successor_agency_id'] and r['successor_basis'] and r['successor_source'], aid
        for s in r['successor_agency_id'].split(';'):
            assert s in ('none', 'not checked') or s in ag, (aid, s)


def test_corrections_name_what_they_replace():
    for r in _rows('agency_corrections.csv'):
        assert r['agency_id'] and r['field'] and r['source'], r
        assert r['old_value'] or r['field'] in ('alias_add', 'valid_to', 'valid_source'), r


def test_reference_database_carries_the_heads():
    if not REFERENCE_DB.exists():
        raise Skip('reference database not built')
    c = connect(str(REFERENCE_DB), read_only=True)
    cols = {r[0] for r in c.execute("select column_name from duckdb_columns() where table_name = 'agencies'").fetchall()}
    if 'statutory_head_office' not in cols:
        raise Skip('supply a reference database with the agency head columns')
    rows = _rows('agency_heads.csv')
    for side in ('statutory', 'administrative'):
        n = sum(1 for r in rows if r[f'{side}_head_office'])
        assert c.execute(f'select count(*) from agencies where {side}_head_office is not null').fetchone()[0] == n
    assert c.execute("select short_name from agencies where agency_id = 'national-counterintelligence-center'").fetchone()[0] == 'NACIC'
    assert c.execute("select count(*) from agency_aliases where agency_id = 'national-counterintelligence-center' and alias = 'NCTC'").fetchone()[0] == 0
    assert c.execute('select count(*) from agencies where end_date is not null and successor_status is null').fetchone()[0] == 0
    assert c.execute("select count(*) from agencies where agency_id in ('overseas-private-investment-corporation', 'thrift-supervision-office') and end_date is not null").fetchone()[0] == 2
