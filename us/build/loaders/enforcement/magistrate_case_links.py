"""Link magistrate and district case numbers from Federal Judicial Center records."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
import os as _os
_RC_ROOT = str(working_root())
import os as _os
import sys as _sys
from us.build.loaders.enforcement import database as duck
import csv
import io
import subprocess
import sys
import collections
from us.build.loaders.enforcement import common as lib
DIST = lib.DIST
MAX_YEAR = 2026

def dk(d):
    d = d.strip()
    if not (len(d) == 7 and d.isdigit()):
        return (None, None)
    y = 2000 + int(d[:2]) if int(d[:2]) < 50 else 1900 + int(d[:2])
    return (None, None) if y > MAX_YEAR else (y, int(d[2:]))
R = _RC_ROOT + '/US/enforcement/caseload/raw/fjc_idb/'
FIRST_DOCKET_YEAR = lib.FIRST_DOCKET_YEAR
F = duck.ENFORCEMENT_DB

def main():
    con = duck.connect(F)
    mode = {(c, t, y): m for c, t, y, m in con.execute('select court, case_type, year, mode from case_number_scheme')}
    keys = {r[0] for r in con.execute("select case_uid from case_index where case_type in ('cr','mj')")}

    def uid(court, office, t, y, n):
        off = office or '-' if mode.get((court, t, y), 'court') == 'office' else '-'
        return f'{court}:{off}:{y}:{t}:{n:05d}'
    pairs = {}
    stats = collections.Counter()
    p = subprocess.Popen(['unzip', '-p', R + 'cr96on.zip', 'cr96on.txt'], stdout=subprocess.PIPE)
    rd = csv.reader(io.TextIOWrapper(p.stdout, encoding='latin-1', newline=''), delimiter='\t')
    h = next(rd)
    ix = {k: i for i, k in enumerate(h)}
    for row in rd:
        if len(row) <= ix['MAGDOCK'] or row[ix['TYPEREG']].strip().lower() != 'cr':
            continue
        y, n = dk(row[ix['DOCKET']])
        if y is None or y < FIRST_DOCKET_YEAR:
            continue
        court = DIST.get(row[ix['DISTRICT']], '?' + row[ix['DISTRICT']])
        office = row[ix['OFFICE']].strip()
        cr = uid(court, office, 'cr', y, n)
        stats['cr_defendant_rows'] += 1
        md = row[ix['MAGDOCK']].strip()
        if md in ('', '-8'):
            stats['no_magdock'] += 1
            continue
        my, mn = dk(md)
        if my is None:
            stats['magdock_unparsed'] += 1
            pairs.setdefault((cr, None, md), (court, office, row[ix['TYPEMAG']].strip()))
            continue
        mj = uid(court, office, 'mj', my, mn)
        pairs.setdefault((cr, mj if mj in keys else None, md), (court, office, row[ix['TYPEMAG']].strip()))
        stats['magdock_in_index' if mj in keys else 'magdock_not_in_index'] += 1
    con.executescript('drop table if exists magistrate_case_link; create table magistrate_case_link(cr_case_uid text, mj_case_uid text, mag_docket_raw text, court text, office text, typemag text);')
    con.executemany('insert into magistrate_case_link values (?,?,?,?,?,?)', [(k[0], k[1], k[2], *v) for k, v in pairs.items()])
    con.commit()
    stats['cr_cases_with_a_magistrate_link'] = con.execute('select count(distinct cr_case_uid) from magistrate_case_link where mj_case_uid is not null').fetchone()[0]
    stats['mj_cases_linked'] = con.execute('select count(distinct mj_case_uid) from magistrate_case_link where mj_case_uid is not null').fetchone()[0]
    stats['typemag_values'] = dict(collections.Counter((v[2] for v in pairs.values())).most_common(6))
    print(dict(stats))
if __name__ == '__main__':
    require_working_root()
    main()
