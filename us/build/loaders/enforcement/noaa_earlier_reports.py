"""Load older civil administrative cases from National Oceanic and Atmospheric Administration reports."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
from us.build.atomic import atomic_open, atomic_copy
import os as _os
_RC_ROOT = str(working_root())
import os
import sys
import re
import json
import csv
import shutil
import hashlib
import subprocess
import collections
HERE = os.path.dirname(os.path.abspath(__file__))
from us.build.loaders.enforcement import common as lib
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/'
RAW = ROOT + 'raw/noaa_civil_admin_2010_2021/'
MAIN = ROOT + 'raw/noaa_civil_admin/'
SRC = (os.environ.get('RC_DOWNLOAD_INBOX') or 'unconfigured_inputs') + '/noaa/'
SYS_PY = sys.executable
TAG = 'agency:noaa_civil_admin'
IN_SCOPE = re.compile('^(Enforcement-Actions-|Four-Month-Report-|Civil-Administrative-Enforcement-Actions-(September|October|November|December)-2021\\.pdf)')

def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as fh:
        for b in iter(lambda: fh.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()
if __name__ == '__main__':
    require_working_root()
    os.makedirs(RAW + 'pdf', exist_ok=True)
    if os.path.isdir(SRC):
        for f in sorted(os.listdir(SRC)):
            if f.lower().endswith('.pdf') and IN_SCOPE.match(f):
                atomic_copy(shutil.copyfile, SRC + f, RAW + 'pdf/' + f)
    files = sorted((f for f in os.listdir(RAW + 'pdf') if f.lower().endswith('.pdf')))
    with atomic_open(RAW + 'MANIFEST.tsv', 'w') as m:
        m.write('path\tbytes\tsha256\tcopied\tsource\n')
        for f in files:
            p = RAW + 'pdf/' + f
            m.write(f'{p}\t{os.path.getsize(p)}\t{sha(p)}\t2026-10-26\tNOAA Enforcement Actions report Agency download\n')
    subprocess.run([sys.executable, '-m', 'us.build.loaders.enforcement.noaa_report_text', RAW + 'pdf', RAW + 'txt'], check=True)
    t = RAW + 'aug2010_transcribed.txt'
    if os.path.exists(t):
        atomic_copy(shutil.copyfile, t, RAW + 'txt/Enforcement-Actions-August-December-2010.txt')
    subprocess.run([sys.executable, '-m', 'us.build.loaders.enforcement.noaa_earlier_records', RAW + 'txt', RAW], check=True)
    old = [json.loads(l) for l in open(RAW + 'noaa_old_actions.jsonl')]
    main = [json.loads(l) for l in open(MAIN + 'noaa_parsed_actions.jsonl')]
    have = {a['action_id'] for a in main}
    comb, dropped = (list(main), 0)
    for a in old:
        if a['action_id'] in have:
            dropped += 1
            continue
        comb.append({k: a[k] for k in main[0].keys() if k in a})
    with atomic_open(MAIN + 'parsed_actions.jsonl', 'w') as fh:
        for a in comb:
            fh.write(json.dumps(a) + '\n')
    subprocess.run([sys.executable, '-m', 'us.build.loaders.enforcement.parsed_actions', 'noaa_civil_admin'], check=True)
    con = lib.found()
    entries = json.load(open(RAW + 'noaa_old_build.json'))
    cases = [json.loads(l) for l in open(RAW + 'noaa_old_actions.jsonl')]
    meta = {}
    for e in json.load(open(RAW + 'noaa_old_cases.json')):
        meta[e['case'], e['stage']] = e
    mine = [a['action_id'] for a in cases if a['action_id'] not in have]
    for i in range(0, len(mine), 500):
        con.execute('delete from noaa_case where action_id in (%s)' % ','.join('?' * len(mine[i:i + 500])), mine[i:i + 500])
    ins = 0
    for a in cases:
        if a['action_id'] in have:
            continue
        e = meta[a['docket_raw'], a['action_id'].rsplit(':', 1)[1]]
        con.execute('insert into noaa_case values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (a['action_id'], e['case'], e['stage'], e['period'], e['region'], e['vessel'], e['respondent'], e['statutes'], e['conduct'], e['nova'], e['settlement'], e['amended'], e['outcome'], int(e['written_warning']), int(e['nops']), e['case_group'], e['file'], e['dup_files']))
        ins += 1
    cnt = collections.Counter()
    for s, in con.execute('select statutes_named from noaa_case'):
        for n in (s or '').split('; '):
            if n:
                cnt[n] += 1
    for name, n in cnt.items():
        con.execute('update noaa_statute_map set actions_naming_it=? where statute_named=?', (n, name))
    con.execute('drop table if exists report_check_noaa_report_totals')
    con.execute('create table report_check_noaa_report_totals(report_file text, period text, parser text, charged_items integer, report_says_charged integer, resolved_entries integer, report_says_settled integer, note text)')
    for fn, v in entries['files'].items():
        con.execute('insert into report_check_noaa_report_totals values (?,?,?,?,?,?,?,?)', (fn, v.get('period'), v.get('parser'), v.get('charged_items'), v.get('head_charged'), v.get('resolved_entries'), v.get('head_settled'), v.get('note')))
    lib.move_check_to_out(con, 'report_check_noaa_report_totals')
    con.commit()
    st = dict(files=len(files), old_actions=len(cases), inserted_into_noaa_case=ins, dropped_as_already_loaded=dropped, noaa_actions_total=con.execute('select count(*) from noaa_case').fetchone()[0], charge_rows=con.execute('select count(*) from charge where source=?', (TAG,)).fetchone()[0])
    json.dump(st, atomic_open(ROOT + 'work/load_stats/noaa_civil_admin_2010_2021_load.json', 'w'), indent=1)
    print(st)
