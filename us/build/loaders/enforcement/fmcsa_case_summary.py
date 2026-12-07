"""Load closed case totals from the Federal Motor Carrier Safety Administration workbook tabulations."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
from us.build.atomic import atomic_open
import os as _os
_RC_ROOT = str(working_root())
import os
import sys
import json
import shutil
import hashlib
import collections
from us.build.loaders.enforcement import common as lib
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/'
RAW = ROOT + 'raw/fmcsa_closed_summary/'
SRC = RAW + 'summary_of_closed_enforcement_cases_20261026202006.xlsx'
if __name__ == '__main__':
    require_working_root()
    os.makedirs(RAW, exist_ok=True)
    p = RAW + os.path.basename(SRC)
    with atomic_open(RAW + 'MANIFEST.tsv', 'w') as m:
        m.write('path\tbytes\tsha256\tcopied\tsource\n')
        m.write(f'{p}\t{os.path.getsize(p)}\t{hashlib.sha256(open(p, 'rb').read()).hexdigest()}\t2026-10-26\tFMCSA Summary of Closed Enforcement Cases (report filter: national) Agency download\n')
    d = json.load(open(RAW + 'fmcsa_rows.json'))
    con = lib.found()
    con.execute('drop table if exists fmcsa_closed_case_summary')
    con.execute('create table fmcsa_closed_case_summary(fiscal_year integer, subject_type text, cases integer, amount_settled real, is_total integer, snapshot text, source text)')
    src = 'FMCSA Summary of Closed Enforcement Cases (national), ' + (d.get('source_note') or '') + '  Agency download.'
    con.executemany('insert into fmcsa_closed_case_summary values (?,?,?,?,?,?,?)', [(r['fiscal_year'], r['subject_type'], r['cases'], r['amount_settled'], r['is_total'], d.get('snapshot'), src) for r in d['rows']])
    con.commit()
    st = {}
    st['rows'] = con.execute('select count(*) from fmcsa_closed_case_summary').fetchone()[0]
    st['years'] = [r[0] for r in con.execute('select distinct fiscal_year from fmcsa_closed_case_summary order by 1')]
    foot = []
    for fy, c, a in con.execute('select fiscal_year, sum(cases), sum(amount_settled) from fmcsa_closed_case_summary where is_total=0 group by 1 order by 1').fetchall():
        t = con.execute('select cases, amount_settled from fmcsa_closed_case_summary where is_total=1 and fiscal_year=?', (fy,)).fetchone()
        foot.append(dict(fiscal_year=fy, subject_rows_cases=c, total_row_cases=t[0], subject_rows_dollars=a, total_row_dollars=t[1], ties=bool(c == t[0] and round(a, 2) == round(t[1], 2))))
    st['footing'] = foot
    json.dump(st, atomic_open(ROOT + 'work/load_stats/fmcsa_closed_summary_load.json', 'w'), indent=1)
    print(json.dumps(st, indent=1)[:900])
