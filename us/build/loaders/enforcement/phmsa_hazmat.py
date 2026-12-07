"""Load parsed transportation hazardous materials case details and citations."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
from us.build.atomic import atomic_open
import os as _os
_RC_ROOT = str(working_root())
import os
import sys
import csv
import json
import collections
from us.build.loaders.enforcement import common as lib
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/'
RAW = ROOT + 'raw/phmsa_hazmat_penalty/'
TAG = 'agency:phmsa_hazmat_penalty'

def rows(name):
    return list(csv.DictReader(open(RAW + name)))

def num(x):
    return float(x) if x not in (None, '') else None
if __name__ == '__main__':
    require_working_root()
    con = lib.found()
    for t in ('phmsa_hazmat_case', 'phmsa_hazmat_cite_other', 'report_check_phmsa_hazmat_report_totals', 'phmsa_hazmat_order_list'):
        con.execute(f'drop table if exists {t}')
    con.execute("""create table phmsa_hazmat_case(action_id text, report_year integer, report_page integer, case_number text, kind text, company text, location text, state text, opened_yy text,
        type_code text, region_code text, penalty_collected real, cites_as_printed text, n_cfr_cites integer, n_other_cites integer, dup_of text)""")
    for r in rows('hazmat_case.csv'):
        con.execute('insert into phmsa_hazmat_case values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (r.get('action_id') or None, int(r['year']), int(r['page']) if r.get('page') else None, r['number'], r.get('kind') or None, r['company'], r.get('location') or None, r.get('state') or None, r.get('opened_yy') or None, r.get('type_code') or None, r.get('region_code') or None, num(r.get('penalty_collected')), r.get('cites_as_printed') or None, int(r['n_cfr_cites']) if r.get('n_cfr_cites') else None, int(r['n_other_cites']) if r.get('n_other_cites') else None, r.get('dup_of') or None))
    con.execute('create table phmsa_hazmat_cite_other(action_id text, cite_text text, basis text)')
    other = rows('hazmat_cite_other.csv')
    con.executemany('insert into phmsa_hazmat_cite_other values (?,?,?)', [(r['action_id'], r['cite_text'], r['basis']) for r in other])
    con.execute("""create table report_check_phmsa_hazmat_report_totals(report_year integer, report_cases integer, report_tickets integer, report_collected real, rows_cases integer, rows_tickets integer, rows_collected real,
        cases_diff integer, tickets_diff integer, collected_diff real)""")
    for r in rows('tie_out.csv'):
        con.execute('insert into report_check_phmsa_hazmat_report_totals values (?,?,?,?,?,?,?,?,?,?)', (int(r['year']), int(r['report_says_cases']), int(r['report_says_tickets']), num(r['report_says_collected']), int(r['rows_cases']), int(r['rows_tickets']), num(r['rows_collected']), int(r['cases_diff']), int(r['tickets_diff']), num(r['collected_diff'])))
    lib.move_check_to_out(con, 'report_check_phmsa_hazmat_report_totals')
    con.execute('create table phmsa_hazmat_order_list(case_number text, order_date text, order_type text, print_file text, in_annual_reports integer)')
    con.executemany('insert into phmsa_hazmat_order_list values (?,?,?,?,?)', [(r['case_number'], r['order_date'], r['order_type'], r['file'], int(r['in_annual_reports'])) for r in rows('orders_list.csv')])
    st = collections.Counter()
    for r in other:
        if r['basis'] in ('permit', 'standard'):
            n = con.execute("update charge set statute_method=? where source=? and action_id=? and statute_raw=? and statute_method='other_body_rule'", (r['basis'], TAG, r['action_id'], r['cite_text'])).rowcount
            st['charge_rows_marked_' + r['basis']] += n
    con.commit()
    q = lambda s, *a: con.execute(s, a).fetchone()[0]
    st['actions'] = q('select count(*) from agency_action where action_id like ?', 'phmsa:hazmat_penalty:%')
    st['charge_rows'] = q('select count(*) from charge where source=?', TAG)
    st['case_rows_printed'] = q('select count(*) from phmsa_hazmat_case')
    json.dump(dict(st), atomic_open(ROOT + 'work/load_stats/phmsa_hazmat_penalty_load.json', 'w'), indent=1)
    print(dict(st))
