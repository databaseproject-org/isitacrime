"""Apply documented date and source corrections to enforcement records."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import require_working_root
from us.build.atomic import atomic_open
import json
import os
import sys
from us.build.loaders.enforcement import derived as D
from us.build.loaders.enforcement import paths as paths
EPA_SOURCES = ('epa_icis_fec', 'epa_air', 'epa_rcra', 'epa_sdwa')
PROGRAM_START = {'epa_icis_fec': ('1970-12-02', "EPA set up: title 42 notes, 'Reorg. Plan No. 3 of 1970 ... eff. Dec. 2, 1970'"), 'epa_air': ('1970-12-02', "EPA set up: title 42 notes, 'Reorg. Plan No. 3 of 1970 ... eff. Dec. 2, 1970'"), 'epa_sdwa': ('1974-12-16', 'Safe Drinking Water Act: source credit of 42 U.S.C. 300f, as added Pub. L. 93-523, Dec. 16, 1974'), 'epa_rcra': ('1976-10-21', 'Resource Conservation and Recovery Act: source credit of 42 U.S.C. 6901, as added Pub. L. 94-580, Oct. 21, 1976')}
RULES = {'date_before_program': 'an EPA date before its program could act (EPA set up 1970-12-02; drinking water 1974-12-16; RCRA 1976-10-21; dates from the U.S. Code): a placeholder or a misread year (1950-01-01, 1970-01-01, 1900-01-01, 0001-01-01); set to NULL', 'date_after_2030': 'a date after 2030-12-31: no file in this database was fetched after 2026, so the year is misprinted (3021-05-01); set to NULL, the year is not known'}
NHTSA_QUERY = 'RQ17-003'
FJC_CRIMINAL = 'FJC IDB criminal file cr96on'
FJC_CIVIL = 'FJC IDB civil file cv88on (United States plaintiff)'

def dates(con, st):
    con.execute("""create table if not exists date_corrections (action_id varchar not null, column_name varchar not null, loaded_date date,
                   rule varchar not null, primary key (action_id, column_name))""")
    found = []
    floor = ' or '.join((f"(source_id = '{k}' and {{col}} < date '{v[0]}')" for k, v in PROGRAM_START.items()))
    for col in ('opened_date', 'closed_date'):
        found += con.execute(f"select action_id, '{col}', {col}, 'date_before_program' from agency_actions\n                                 where {floor.format(col=col)}").fetchall()
        found += con.execute(f"select action_id, '{col}', {col}, 'date_after_2030' from agency_actions\n                                 where {col} > date '2030-12-31'").fetchall()
    con.execute('create or replace temp table _new (action_id varchar, column_name varchar, loaded_date date, rule varchar)')
    if found:
        con.executemany('insert into _new values (?, ?, ?, ?)', found)
    found_ch = con.execute("""select distinct c.action_id, 'charge_date', c.charge_date, n.rule from charges c
                              join _new n on n.action_id = c.action_id and n.column_name = 'opened_date' and c.charge_date = n.loaded_date""").fetchall()
    found_ch += con.execute(f"select distinct c.action_id, 'charge_date', c.charge_date, 'date_after_2030' from charges c\n                                where c.action_id is not null and c.charge_date > date '2030-12-31'").fetchall()
    found_ch += con.execute(f"select distinct c.action_id, 'charge_date', c.charge_date, 'date_before_program' from charges c\n                                where {floor.format(col='c.charge_date').replace('source_id', 'c.source_id')}").fetchall()
    if found_ch:
        con.executemany('insert into _new values (?, ?, ?, ?)', found_ch)
    n_new = con.execute("""insert into date_corrections select distinct action_id, column_name, loaded_date, rule from _new n
                           where not exists (select 1 from date_corrections d where d.action_id = n.action_id and d.column_name = n.column_name)""").fetchone()[0]
    applied = {}
    for col in ('opened_date', 'closed_date'):
        applied[col] = con.execute(f"update agency_actions a set {col} = null, {col}_precision = null from date_corrections d\n                                       where d.action_id = a.action_id and d.column_name = '{col}' and a.{col} = d.loaded_date").fetchone()[0]
    applied['charge_date'] = con.execute("""update charges c set charge_date = null, charge_date_precision = null, rule_version_id = null
                                            from date_corrections d where d.action_id = c.action_id and d.column_name = 'charge_date'
                                            and c.charge_date = d.loaded_date""").fetchone()[0]
    D.method_def(con, 'date_corrections.rule', list(RULES.items()))
    st['dates'] = dict(rows_recorded_now=n_new, applied=applied, table=[list(r) for r in con.execute('select rule, column_name, count(*) from date_corrections group by all order by all').fetchall()])
    D.log('dates', st['dates'])

def source_urls(con, st):
    url = os.environ.get('RC_NHTSA_RELATED_RELEASE')
    n = 0
    if url:
        n = con.execute("update agency_actions set source_url = ? where source_id = 'nhtsa_consent_orders' and native_id = ? and source_url is null", [url, NHTSA_QUERY]).fetchone()[0]
    st['source_urls'] = dict(filled=n, left_without=con.execute('select count(*) from agency_actions where source_url is null').fetchone()[0])
    D.log('source URLs', st['source_urls'])

def case_source_keys(con, st):
    cols = [r[0] for r in con.execute("select column_name from duckdb_columns() where database_name = current_database() and table_name = 'case_sources'").fetchall()]
    if 'source_office' not in cols:
        con.execute('alter table case_sources add column source_office varchar')
    fjc = f"method in ('{FJC_CRIMINAL}', '{FJC_CIVIL}')"
    con.execute(f"update case_sources set source_office = string_split(source_record_id, '|')[2]\n                    where {fjc} and source_record_id is not null and source_office is null")
    rebuilt = f"case when method = '{FJC_CRIMINAL}' then concat_ws('|', string_split(case_id, ':')[1], source_office,\n                         string_split(case_id, ':')[3], string_split(case_id, ':')[4], cast(cast(string_split(case_id, ':')[5] as bigint) as varchar))\n                       else concat_ws('|', string_split(case_id, ':')[1], source_office,\n                         right(string_split(case_id, ':')[3], 2) || lpad(string_split(case_id, ':')[5], 5, '0')) end"
    n, bad = con.execute(f'select count(*), count(*) filter (where ({rebuilt}) is distinct from source_record_id) from case_sources\n                             where {fjc} and source_record_id is not null').fetchone()
    if bad:
        ex = con.execute(f'select case_id, source_record_id, {rebuilt} from case_sources where {fjc} and source_record_id is not null and ({rebuilt}) is distinct from source_record_id limit 5').fetchall()
        raise SystemExit(f'case_sources: {bad} of {n} FJC keys do not rebuild from case_id and source_office: {ex}; nothing emptied')
    emptied = con.execute(f'update case_sources set source_record_id = null where {fjc} and source_record_id is not null').fetchone()[0]
    D.method_def(con, 'case_sources.source_record_id', [('definition', "the source's own key of the record that names the case: a CourtListener docket id or a Case Locator page id. Empty on the FJC rows: their key is the FJC record's district, office, docket year, case type and number, all parts of case_id except the office, which is source_office (record_corrections.py; the packed form was 'district|office|year|type|number', civil 'district|office|yy+number')")])
    st['case_sources'] = dict(fjc_rows_checked=n, keys_not_rebuilt=bad, source_record_id_emptied=emptied, fjc_rows=con.execute(f'select count(*) from case_sources where {fjc}').fetchone()[0], office_differs_from_case_id=con.execute(f"select count(*) from case_sources where {fjc}\n                                  and source_office is distinct from string_split(case_id, ':')[2]").fetchone()[0])
    D.log('case_sources', st['case_sources'])

def main():
    con = D.connect()
    st = {}
    con.execute('begin transaction')
    dates(con, st)
    source_urls(con, st)
    case_source_keys(con, st)
    con.execute('commit')
    con.execute('checkpoint')
    os.makedirs(paths.LOAD_STATS, exist_ok=True)
    json.dump(st, atomic_open(f'{paths.LOAD_STATS}/record_corrections.json', 'w'), indent=1, default=str)
    con.close()
    D.log('done')
if __name__ == '__main__':
    require_working_root()
    main()
