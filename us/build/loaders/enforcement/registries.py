"""Register the sources and methods used by the enforcement tables."""
from pathlib import Path
from us.build.resources import configured_path, required_path
import datetime
import hashlib
import json
import os
import re
from us.build.loaders.enforcement import paths as paths
from us.build.loaders.enforcement import table_layout as ts
TODAY = datetime.date.today().isoformat()
SCRIPTS = os.path.dirname(os.path.abspath(__file__))
READS = [{
    'read_id': 'caselaw-opinions-2026-10-16',
    'what_it_read': 'criminal opinions citing statutes and CFR sections: which cite each opinion construes, the holding, a quote, relevance',
    'model': 'not recorded',
    'interface': 'not recorded',
    'effort': 'not recorded',
    'read_date': '2026-10-16',
    'prompt_file': 'not recorded',
    'pack_builder': 'not recorded',
    'scope': 'the opinions in opinions with a link of read caselaw-opinions-2026-10-16',
    'answers_file': 'not recorded',
    'grade_files': [],
    'grade_results': 'not graded',
    'notes': 'Links identify the statutes and regulations the opinions interpret.',
}, {
    'read_id': 'caselaw-second-pass-2026-10-16',
    'what_it_read': 'Opinions citing CFR sections with the holding, outcome, type of challenge and a quotation with private names withheld.',
    'model': 'not recorded',
    'interface': 'not recorded',
    'effort': 'not recorded',
    'read_date': '2026-10-16',
    'prompt_file': 'not recorded',
    'pack_builder': 'not recorded',
    'scope': 'the opinion links of read caselaw-second-pass-2026-10-16',
    'answers_file': 'not recorded',
    'grade_files': [],
    'grade_results': 'not graded',
    'notes': '',
}, {
    'read_id': 'action-type-definitions-2026-11-08',
    'what_it_read': "each agency's own definition of the instrument behind every (dataset, action type) of agency_actions, quoted from official pages, and its enforcement classification",
    'model': 'not recorded',
    'interface': 'not recorded',
    'effort': 'not recorded',
    'read_date': '2026-11-08',
    'prompt_file': 'not recorded',
    'pack_builder': 'Enforcement classification loader',
    'scope': '237 instruments, 876 (dataset, action type) pairs',
    'answers_file': 'not recorded',
    'grade_files': [],
    'grade_results': 'The quotations match the saved agency pages. The classifications were ungraded.',
    'notes': 'the lookup sets enforcement_tier',
}]
READ_COLUMNS = [
    'read_id',
    'what_it_read',
    'model',
    'interface',
    'effort',
    'read_date',
    'prompt_file',
    'prompt_sha256',
    'pack_builder',
    'pack_builder_sha256',
    'scope',
    'answers_file',
    'answers_sha256',
    'grade_files',
    'grade_results',
    'notes',
]
OTHER_TABLES = {
    'unresolved_case_candidates': ('official source + script', 'justice_caseload.py', None, 'candidate court cases of a record not tied to one (LIONS matters); never counted as cases'),
    'source_discrepancies': ('script', 'case_count_checks.py', None, 'where two court sources disagree on a case: a statute one charges and the other does not (statute_id), or the number of defendants (n_defendants_a, n_defendants_b)'),
    'action_datasets': ('official source + script', 'table_layout.py', None, 'one row per dataset an agency loader wrote'),
    'enforcement_tier_rules': ('official source + model read + hand fix', 'us/build/loaders/enforcement/table_shapes.py, us/build/loaders/enforcement/document_tiers.py', 'action-type-definitions-2026-11-08', 'the action type lookup and the court case and document rules'),
    'case_relevance_reasons': ('script', 'table_layout.py (from case_relevance.py)', None, ''),
    'id_changes': ('script', 'table_layout.py, opinions_and_caseload.py', None, 'every id this database changed: old id, new id, kind, why, build'),
    'case_source_methods': ('script', 'table_layout.py (from initialize.py, fjc_charges.py)', None, ''),
    'document_kinds': ('script', 'table_layout.py', None, ''),
    'document_agency_codes': ('hand fix', 'table_layout.py (from document_agencies.py)', None, ''),
    'penalty_owners': ('script', 'table_layout.py (from charge_penalty_links.py)', None, ''),
    'opinions': ('official source + script', 'opinions_and_caseload.py', None, 'Court opinions and their printed context from the supplied extract.'),
    'opinion_links': ('official source + model read', 'opinions_and_caseload.py', 'caselaw-opinions-2026-10-16', 'per row: read_id (caselaw-opinions-2026-10-16 or caselaw-second-pass-2026-10-16)'),
    'opinion_panels': ('script', 'opinions_and_caseload.py', None, 'opinion summaries by statute and CFR section'),
    'statute_caseloads': ('official source + script', 'opinions_and_caseload.py', None, 'FJC and Sentencing Commission counts per statute'),
    'statute_caseload_statuses': ('script', 'opinions_and_caseload.py', None, ''),
    'caseload_measures': ('official source + script', 'opinions_and_caseload.py', None, 'what each measure of a source counts'),
    'cite_readings': ('official source + hand fix', 'us/build/loaders/enforcement/resolve_citations.py', None, 'Citation decisions based on quotations from source records.'),
    'date_corrections': ('script', 'record_corrections.py', None, 'dates no record can hold, set to NULL in agency_actions and charges (the loaded value and the rule)'),
}
DERIVED_COLUMNS = {'agency_actions': {
    'entity_id': ('script', 'respondent_entities.py'),
    'event_id': ('script', 'event_groups.py'),
    'is_event_primary': ('script', 'event_groups.py'),
    'agency_id': ('script', 'agency_identifiers.py'),
    'penalty_kind': ('hand fix', 'penalty_amounts.py'),
    'penalty_best_usd': ('script', 'penalty_amounts.py'),
    'penalty_best_basis': ('script', 'penalty_amounts.py'),
    'penalty_best_year': ('script', 'penalty_amounts.py'),
    'penalty_best_in_2025_usd': ('script', 'penalty_amounts.py'),
    'case_id': ('script', 'action_case_links.py and the loaders'),
    'case_link_method': ('script', 'action_case_links.py and the loaders'),
    'case_link_confidence': ('script', 'action_case_links.py'),
    'is_respondent_individual': ('script', 'lib.respondent_is_individual'),
    'source_id': ('script', 'table_layout.py'),
    'opened_date': ('official source + script', 'the loaders; record_corrections.py sets impossible dates to NULL (date_corrections)'),
    'closed_date': ('official source + script', 'the loaders; record_corrections.py sets impossible dates to NULL (date_corrections)'),
    'source_url': ('official source + hand fix', 'the loaders; record_corrections.py SOURCE_URLS (1 NHTSA row, from a held page)'),
}, 'case_sources': {'source_office': ('official source + script', 'record_corrections.py (the office of the FJC record key)')}, 'fec_mur_respondents': {'is_penalty_counted': ('script', 'penalty_deduplication.py')}, 'charges': {
    'statute_id': ('script', 'lib.Ref, resolve_citations.py, settle_citations.py'),
    'statute_sub': ('script', 'lib.Ref, settle_citations.py'),
    'statute_method': ('script', 'us/build/lib.py, resolve_citations.py, settle_citations.py'),
    'cfr_section_id': ('script', 'us/build/lib.py, resolve_citations.py, settle_citations.py'),
    'cfr_part_id': ('script', 'us/build/lib.py, resolve_citations.py, settle_citations.py'),
    'cfr_paragraph': ('script', 'lib.Ref'),
    'cfr_method': ('script', 'us/build/lib.py, resolve_citations.py, settle_citations.py, epa.py, epa_part_violations.py, drinking_water.py'),
    'source_rule_code': ('official source', 'epa.py, epa_part_violations.py, drinking_water.py: the EPA code as printed (SDWA rule codes after the label RULE_CODE; ICIS-FE&C statute code and law-section code joined by a space)'),
    'count_group_id': ('script', 'rule_enforcement_counts.py'),
    'offense_group_id': ('script', 'rule_enforcement_counts.py'),
    'link_level': ('script', 'charge_link_levels.py'),
    'link_basis': ('script', 'charge_link_levels.py'),
    'rule_version_id': ('script', 'charge_link_levels.py'),
    'case_id': ('script', 'the loaders, magistrate_case_links.py'),
    'charge_date': ('official source + script', 'the loaders; record_corrections.py sets impossible dates to NULL'),
    'source_id': ('script', 'table_layout.py'),
}}

def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()

def scripts_named(text):
    out = {}
    repo = Path(__file__).resolve().parents[4]
    for name in sorted(set(re.findall(r'(?:[a-z0-9_]+/)*[a-z0-9_]+[.]py', text or ''))):
        path = repo / name if '/' in name else Path(SCRIPTS) / name
        if path.is_file():
            out[path.relative_to(repo).as_posix()] = sha256(path)
    return out

def write(con, proof=None):
    have = {r[0] for r in con.execute('select table_name from duckdb_tables() where database_name = current_database()').fetchall()}
    build = con.execute('select coalesce(max(build_number), 0) + 1 from build_log').fetchone()[0] if os.environ.get('RC_BUILD_NUMBER') is None else int(os.environ['RC_BUILD_NUMBER'])
    rows_t, rows_l = ([], [])
    spec = {sh.name: sh for sh in ts.TABLES.values()}
    for t in sorted(have):
        if t in ts.META:
            continue
        if t in spec:
            kind, script, note = (spec[t].provenance['provenance_kind'], spec[t].provenance['script'], spec[t].provenance['note'])
            read = None
            drops = '; '.join((f'{k}: {v}' for k, v in spec[t].drop.items() if 'one value on every row' in v))
            note = '; '.join((x for x in (note, drops) if x))
        elif t in OTHER_TABLES:
            kind, script, read, note = OTHER_TABLES[t]
        else:
            kind, script, read, note = ('script', 'not recorded', None, '')
        load_id = f'{t.replace('_', '-')}-{TODAY}'
        per_row = 'read_id' in [r[0] for r in con.execute(f"select column_name from duckdb_columns() where database_name = current_database() and table_name = '{t}'").fetchall()]
        rows_t.append((t, kind, load_id, read, per_row, note or None))
        rows_l.append((load_id, script, json.dumps({'scripts': scripts_named(script)}), build))
    con.execute('create or replace table loads (load_id varchar primary key, script varchar, inputs json, build_number integer)')
    con.executemany('insert into loads values (?,?,?,?)', rows_l)
    con.execute('create or replace table table_sources (table_name varchar primary key, provenance_kind varchar not null, load_id varchar, read_id varchar, is_per_row boolean, note varchar)')
    con.executemany('insert into table_sources values (?,?,?,?,?,?)', rows_t)
    con.execute('create or replace table reads (read_id varchar primary key, what_it_read varchar, model varchar, interface varchar, effort varchar, read_date date, prompt_file varchar, prompt_sha256 varchar, pack_builder varchar, pack_builder_sha256 varchar, scope varchar, answers_file varchar, answers_sha256 varchar, grade_files varchar[], grade_results varchar, notes varchar)')
    for r in READS:
        con.execute(f'insert into reads ({', '.join(READ_COLUMNS)}) values ({', '.join('?' * len(READ_COLUMNS))})', [r.get(c) or None if c == 'grade_files' else r.get(c, 'not recorded' if c.endswith('sha256') else None) for c in READ_COLUMNS])
    cols = con.execute("""select table_name, column_name from duckdb_columns() where database_name = current_database()
                          and table_name in (select table_name from table_sources) order by table_name, column_index""").fetchall()
    tsrc = {r[0]: r for r in rows_t}
    rows_c = []
    for t, c in cols:
        _t, kind, load_id, read, _p, _n = tsrc[t]
        note = None
        if t in DERIVED_COLUMNS and c in DERIVED_COLUMNS[t]:
            kind, note = (DERIVED_COLUMNS[t][c][0], DERIVED_COLUMNS[t][c][1])
        if t in spec:
            for col in spec[t].cols:
                if col.name == c and col.kind != 'same':
                    note = '; '.join((x for x in (note, f'from {'/'.join(col.reads)} ({col.kind}{(': ' + col.note if col.note else '')})') if x))
        rows_c.append((t, c, kind, read if c != 'read_id' else None, load_id, note))
    con.execute('create or replace table column_sources (table_name varchar, column_name varchar, provenance_kind varchar, read_id varchar, load_id varchar, note varchar)')
    con.executemany('insert into column_sources values (?,?,?,?,?,?)', rows_c)
    if proof is not None:
        proof['registries'] = {'loads': len(rows_l), 'table_sources': len(rows_t), 'column_sources': len(rows_c), 'reads': len(READS)}
