"""Load federal court charges and case source records from the Federal Judicial Center archive."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
import os as _os
_RC_ROOT = str(working_root())
import csv
import io
import subprocess
import collections
import sys
from us.build.loaders.enforcement import common as lib
FIRST_DOCKET_YEAR = 2010
ZIP = _RC_ROOT + '/US/enforcement/caseload/raw/fjc_idb/cr96on.zip'
LVL = {'1': 'petty', '3': 'misdemeanor (Class A)', '4': 'felony'}
DISP = {
    '0': 'transferred (Rule 20/21)',
    '1': 'dismissed',
    '2': 'acquitted by court',
    '3': 'acquitted by jury',
    '4': 'convicted, guilty plea',
    '5': 'convicted, nolo contendere',
    '8': 'convicted by court after trial',
    '9': 'convicted by jury',
    '10': 'NARA Titles I and III',
    '11': 'nolle prosequi',
    '12': 'pretrial diversion',
    '13': 'mistrial',
    '14': 'statistically closed',
    '15': 'dismissed without prejudice',
    '16': 'not guilty by reason of insanity (court)',
    '17': 'guilty but insane (court)',
    '18': 'not guilty by reason of insanity (jury)',
    '19': 'guilty but insane (jury)',
    '20': 'dismissal superseded',
    '21': 'reassigned to magistrate judge',
}
PRIS = {'-1': 'prison under one month', '-2': 'guilty, no sentence imposed', '-3': 'sealed sentence', '-4': 'life', '-5': 'death'}
KEEP = ['FISCALYR', 'DISTRICT', 'OFFICE', 'DOCKET', 'TYPEREG', 'DEFLGKY', 'FILEDATE', 'TERMDATE'] + [f'{p}{i}' for i in range(1, 6) for p in ('FTITLE', 'FOFFLVL', 'TTITLE', 'TOFFLVL', 'DISP', 'PRISTIM', 'PROBMON', 'FINEAMT')]

def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None

def d8(x):
    x = (x or '').strip()
    return f'{x[:4]}-{x[4:6]}-{x[6:8]}' if len(x) == 8 and x.isdigit() else None

def main():
    con = lib.found()
    keys = lib.Keys(con)
    known = {r[0] for r in con.execute("select case_uid from case_index where case_type in ('cr','mj')")}
    ref = lib.Ref()
    latest = {}
    proc = subprocess.Popen(['unzip', '-p', ZIP, 'cr96on.txt'], stdout=subprocess.PIPE)
    rows = 0
    with proc.stdout as raw:
        rd = csv.reader(io.TextIOWrapper(raw, encoding='latin-1', newline=''), delimiter='\t')
        h = next(rd)
        ix = {k: i for i, k in enumerate(h)}
        need = max((ix[k] for k in KEEP))
        for row in rd:
            rows += 1
            if len(row) <= need:
                continue
            t = row[ix['TYPEREG']].strip().lower()
            if t not in ('cr', 'mj'):
                continue
            d = row[ix['DOCKET']].strip()
            if len(d) != 7 or not d.isdigit():
                continue
            yy = int(d[:2])
            y = 2000 + yy if yy < 50 else 1900 + yy
            if y < FIRST_DOCKET_YEAR:
                continue
            k = row[ix['DEFLGKY']].strip()
            fy = row[ix['FISCALYR']]
            if k in latest and latest[k]['FISCALYR'] >= fy:
                continue
            latest[k] = {f: row[ix[f]].strip() for f in KEEP}
            latest[k]['_y'], latest[k]['_n'], latest[k]['_t'] = (y, int(d[2:]), t)
    print('rows read', rows, 'defendants', FIRST_DOCKET_YEAR, 'on', len(latest), file=sys.stderr)
    xw = collections.Counter()
    xres = {}
    out = []
    nolink = 0
    for k, r in latest.items():
        court = lib.DIST.get(r['DISTRICT'], '?' + r['DISTRICT'])
        u = keys.uid(court, r['OFFICE'], r['_t'], r['_y'], r['_n'])
        if u not in known:
            nolink += 1
        for i in range(1, 6):
            for stage, tf, lf in (('filing', 'FTITLE', 'FOFFLVL'), ('termination', 'TTITLE', 'TOFFLVL')):
                raw = r[f'{tf}{i}']
                if not raw or raw in ('-8', '0'):
                    continue
                if raw not in xres:
                    xres[raw] = ref.statute_fjc(raw)
                sid, sub, meth, _ = xres[raw]
                xw[raw] += 1
                lvl = LVL.get(r[f'{lf}{i}'])
                if stage == 'filing':
                    out.append(('case', u, None, None, k, 'fjc_criminal', k, 'filing', i, raw, sid, sub, meth, None, None, None, None, None, None, lvl, None, None, None, None, None, None, d8(r['FILEDATE']), 'filed'))
                else:
                    dc = r[f'DISP{i}']
                    pm = r[f'PRISTIM{i}']
                    pmn = num(pm)
                    fine = num(r[f'FINEAMT{i}'])
                    prob = num(r[f'PROBMON{i}'])
                    out.append(('case', u, None, None, k, 'fjc_criminal', k, 'termination', i, raw, sid, sub, meth, None, None, None, None, None, None, lvl, DISP.get(dc, dc or None), dc or None, pmn if pmn is not None and pmn >= 0 else None, prob if prob is not None and prob >= 0 else None, fine if fine is not None and fine >= 0 else None, PRIS.get(pm), d8(r['TERMDATE']), 'terminated'))
        if len(out) > 500000:
            con.executemany(lib.INSERT_CHARGES, out)
            out = []
    con.executemany(lib.INSERT_CHARGES, out)
    con.executemany('insert into statute_cite_crosswalk values (?,?,?,?,?,?)', [(raw, 'fjc_criminal', xres[raw][0], xres[raw][1], xres[raw][2], n) for raw, n in xw.items()])
    con.execute("insert or replace into database_notes values ('fjc_charges_meaning', ?)", ("FJC charges are the Federal Judicial Center's coded filing offenses: at most five per defendant, taken from the defendant's latest FJC record, which can reflect a superseding indictment. They are not the counts of the indictment.",))
    con.commit()
    print('defendants', len(latest), 'not in case_index', nolink, file=sys.stderr)
    print(con.execute("select stage, count(*), sum(statute_method in ('exact','prefix_subsection')) from charge where source='fjc_criminal' group by 1").fetchall(), file=sys.stderr)
if __name__ == '__main__':
    require_working_root()
    main()
