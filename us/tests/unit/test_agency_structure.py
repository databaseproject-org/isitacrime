"""Check agency structure using example records or a supplied database."""


import csv
from us.build.resources import connect, configured_path

import duckdb

from us.build import reference
from us.build.lib import REFERENCE_DB

P = 'president-of-the-united-states'
BRANCHES = {'executive', 'legislative', 'judicial', 'other', 'mixed'}
BRANCH_RULES = {'', 'appointing authority', 'appropriations placement', 'Government Manual grouping', 'mixed (no test settles)'}
RELATIONS = {'', 'independent establishment', 'government corporation', 'independent regulatory commission', 'executive department',
             'executive office of the president', 'constitutional office', 'head of the executive branch',
             'interagency council', 'interagency committee', 'advisory committee'}
VERDICTS = {'confirmed', 'corrected', 'unsettled'}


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


def _db():
    if not REFERENCE_DB.exists():
        raise Skip('reference database not built')
    c = connect(str(REFERENCE_DB), read_only=True)
    cols = {r[0] for r in c.execute("select column_name from duckdb_columns() where table_name = 'agencies'").fetchall()}
    if 'branch' not in cols:
        raise Skip('supply a reference database with the agency branch columns')
    return c


def test_structure_file_values():
    rows = _rows('agency_structure.csv')
    ids = [r['agency_id'] for r in rows]
    assert len(ids) == len(set(ids)) and P in ids
    for r in rows:
        assert r['branch'] in BRANCHES and r['branch_basis'] and r['branch_source'], r['agency_id']
        assert r['oversight_relation'] in RELATIONS, r['agency_id']
        assert r['oversight_by'] in ('', P), r['agency_id']
        if r['oversight_relation'] or r['oversight_by']:
            assert r['oversight_source'], r['agency_id']
        if r['branch'] in ('legislative', 'judicial', 'mixed'):
            assert not r['oversight_by'], r['agency_id']
        if 'branch_rule' in r:
            assert r['branch_rule'] in BRANCH_RULES, r['agency_id']
            assert (r['branch'] == 'mixed') == (r['branch_rule'] == 'mixed (no test settles)'), r['agency_id']
            assert (r['branch_basis'] == 'branch rule') == bool(r['branch_rule']), r['agency_id']
            if r['branch'] == 'mixed':
                assert not r['oversight_relation'], r['agency_id']


def test_judgment_calls_were_checked():
    rows = _rows('agency_structure.csv')
    if 'check_status' not in rows[0]:
        raise Skip('agency_structure.csv has no check columns yet')
    judged = {r['agency_id'] for r in rows if r['judgment']}
    assert {r['agency_id'] for r in rows if r['check_status']} == judged
    assert all(r['check_status'] in VERDICTS for r in rows if r['check_status'])
    checks = _rows('agency_structure_checks.csv')
    keys = [(c['agency_id'], c['field']) for c in checks]
    assert len(keys) == len(set(keys)) and {k[0] for k in keys} == judged
    for c in checks:
        assert c['verdict'] in VERDICTS and c['field'] in ('branch', 'oversight_relation', 'oversight_by', 'parent_agency_id'), c
        if c['verdict'] == 'corrected':
            assert c['old_value'] != c['new_value'] and c['basis_cite'] and c['basis_quote'], c
        elif c.get('rule_test') == 'branch: no test settles (mixed)':
            assert c['field'] == 'branch' and c['new_value'] == 'mixed' and c['verdict'] == 'unsettled', c
        else:
            assert c['old_value'] == c['new_value'], c
        if c.get('lane') == 'third check (branch rule)':
            assert c['rule_test'] and c['basis_quote'], c


def test_parent_changes_name_what_they_replace():
    for r in _rows('agency_parents.csv'):
        assert r['agency_id'] and r['link_kind'] and r['source'], r


def test_every_agency_has_a_branch_and_chains_have_no_loops():
    c = _db()
    assert c.execute('select count(*) from agencies where branch is null').fetchone()[0] == 0
    for aid, chain, level in c.execute('select agency_id, chain, level from agencies').fetchall():
        assert chain[0] == aid and len(chain) == len(set(chain)) == level, aid
    roots = c.execute('select count(*) from agencies a where a.chain[len(a.chain)] in (select agency_id from agencies where parent_agency_id is not null)').fetchone()[0]
    assert roots == 0


def test_president_departments_and_the_corps():
    c = _db()
    p = c.execute('select parent_agency_id, org_type, is_independent, branch, level from agencies where agency_id = ?', [P]).fetchone()
    assert p == (None, 'president', False, 'executive', 1)
    deps = c.execute("select agency_id, parent_agency_id, chain[len(chain)], department_id, level from agencies where org_type = 'department'").fetchall()
    assert len(deps) == 15 and all(d[1] == P and d[2] == P and d[3] == d[0] and d[4] == 2 for d in deps), deps
    assert c.execute("select parent_agency_id from agencies where agency_id = 'executive-office-of-the-president'").fetchone()[0] == P
    assert c.execute("select parent_agency_id, department_id from agencies where agency_id = 'engineers-corps'").fetchone() == ('army-department', 'defense-department')

    assert c.execute("select count(*) from agencies where branch in ('legislative', 'judicial') and list_contains(chain, ?)", [P]).fetchone()[0] == 0
    assert c.execute("select count(*) from agencies where department_id is not null and not list_contains(chain, ?)", [P]).fetchone()[0] == 0
    assert c.execute("select count(*) from agencies where is_independent and list_contains(chain, ?)", [P]).fetchone()[0] == 0
