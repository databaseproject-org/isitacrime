"""Load pipeline enforcement case details from the Pipeline and Hazardous Materials Safety Administration bulk file."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
import os as _os
_RC_ROOT = str(working_root())
import os
import sys
import csv
import re
from us.build.loaders.enforcement import common as lib
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/'
F = ROOT + 'raw/phmsa_pipeline/PHMSA Pipeline Enforcement Raw Data.txt'
import datetime

def mdy(s):
    s = (s or '').strip()
    for f in ('%m/%d/%y', '%m/%d/%Y'):
        try:
            return datetime.datetime.strptime(s, f).date().isoformat()
        except ValueError:
            pass
    return None

def money(s):
    try:
        return float(str(s).replace(',', '').replace('$', '').strip())
    except ValueError:
        return None

def colname(h):
    return re.sub('[^a-z0-9]+', '_', h.lower()).strip('_')
if __name__ == '__main__':
    require_working_root()
    with open(F, encoding='latin-1', newline='') as fh:
        rd = csv.DictReader(fh, delimiter='\t')
        heads = rd.fieldnames
        rows = list(rd)
    cols = [colname(h) for h in heads]
    kinds = {}
    for h, c in zip(heads, cols):
        kinds[c] = 'date' if re.search('_Date$', h) or h == 'Data_as_of' else 'money' if h.endswith('_Penalties') else 'int' if h.endswith('_Year') else 'text'
    con = lib.found()
    con.execute('drop table if exists phmsa_case')
    ddl = ', '.join((f'{c} {('real' if kinds[c] == 'money' else 'integer' if kinds[c] == 'int' else 'text')}' for c in cols))
    con.execute(f'create table phmsa_case(action_id text primary key, {ddl})')
    n = 0
    for r in rows:
        vals = []
        for h, c in zip(heads, cols):
            v = (r[h] or '').strip()
            k = kinds[c]
            vals.append(mdy(v[:10] if c == 'data_as_of' else v) if k == 'date' else money(v) if k == 'money' else (int(v) if v.isdigit() else None) if k == 'int' else v or None)
        con.execute('insert into phmsa_case values (' + ','.join('?' * (len(cols) + 1)) + ')', [f'phmsa:pipeline:{r['CPF_Number'].strip()}'] + vals)
        n += 1
    con.commit()
    print('phmsa_case rows', n, 'columns', len(cols) + 1)
