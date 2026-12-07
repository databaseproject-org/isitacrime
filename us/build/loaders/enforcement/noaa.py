"""Load civil administrative cases from National Oceanic and Atmospheric Administration reports."""
from pathlib import Path
from us.build.loaders.enforcement import paths
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
from us.build.atomic import atomic_open, atomic_copy
import os as _os
_RC_ROOT = str(working_root())
import os
import sys
import json
import csv
import re
import shutil
import subprocess
import hashlib
HERE = os.path.dirname(os.path.abspath(__file__))
from us.build.loaders.enforcement import common as lib
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/'
RAW = ROOT + 'raw/noaa_civil_admin/'
SRC = (os.environ.get('RC_DOWNLOAD_INBOX') or 'unconfigured_inputs') + '/'
SYS_PY = sys.executable
TAG = 'agency:noaa_civil_admin'

def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as fh:
        for b in iter(lambda: fh.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()
if __name__ == '__main__':
    require_working_root()
    os.makedirs(RAW + 'pdf', exist_ok=True)
    if os.path.exists(SRC + 'MANIFEST_batch3.sha256'):
        files = [re.sub('^\\*?noaa/', '', l.split(None, 1)[1].strip()) for l in open(SRC + 'MANIFEST_batch3.sha256') if 'noaa/' in l]
        for f in files:
            atomic_copy(shutil.copyfile, SRC + 'noaa/' + f, RAW + 'pdf/' + f)
    files = sorted((f for f in os.listdir(RAW + 'pdf') if f.lower().endswith('.pdf')))
    with atomic_open(RAW + 'MANIFEST.tsv', 'w') as m:
        m.write('path\tbytes\tsha256\tcopied\tsource\n')
        for f in files:
            p = RAW + 'pdf/' + f
            m.write(f'{p}\t{os.path.getsize(p)}\t{sha(p)}\t2026-10-26\tNOAA monthly Civil Administrative Enforcement Report Agency download\n')
    subprocess.run([sys.executable, '-m', 'us.build.loaders.enforcement.noaa_report_text', RAW + 'pdf', RAW + 'txt'], check=True)
    with atomic_open(RAW + 'files.txt', 'w') as fh:
        fh.write('\n'.join((f[:-4] + '.txt' for f in files)) + '\n')
    subprocess.run([sys.executable, '-m', 'us.build.loaders.enforcement.noaa_report_parse', RAW + 'txt', RAW + 'noaa_entries.json', RAW + 'files.txt'], check=True)
    subprocess.run([sys.executable, '-m', 'us.build.loaders.enforcement.noaa_records', RAW], check=True)
    atomic_copy(shutil.copyfile, RAW + 'noaa_parsed_actions.jsonl', RAW + 'parsed_actions.jsonl')
    atomic_copy(shutil.copyfile, RAW + 'noaa_statute_map.csv', str(Path(paths.DOCS) / 'code_maps' / 'noaa_statute_map.csv'))
    atomic_copy(shutil.copyfile, RAW + 'noaa_conduct_leads.csv', ROOT + 'out/noaa_conduct_leads.csv')
    subprocess.run([sys.executable, '-m', 'us.build.loaders.enforcement.parsed_actions', 'noaa_civil_admin'], check=True)
    cases = json.load(open(RAW + 'noaa_cases.json'))
    con = lib.found()
    for t in ('noaa_case', 'noaa_statute_map'):
        con.execute(f'drop table if exists {t}')
    con.execute("""create table noaa_case(action_id text primary key, case_number text, stage text, report_period text, region text, vessel text, respondent_text text, statutes_named text,
        conduct text, nova real, settlement real, amended_amount real, outcome text, written_warning integer, nops integer, case_group text, report_file text, also_in_files text)""")
    con.execute('create table noaa_statute_map(statute_named text, u_s_code_cite text, kind text, actions_naming_it integer, store_text_start text, basis text)')
    for c in cases:
        con.execute('insert into noaa_case values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (f'noaa:civil_admin:{c['case']}:{c['stage']}', c['case'], c['stage'], c['period'], c['region'], c['vessel'], c['respondent'], c['statutes'], c['conduct'], c['nova'], c['settlement'], c['amended'], c['outcome'], int(c['written_warning']), int(c['nops']), c['case_group'], c['file'], c['dup_files']))
    for r in list(csv.reader(open(RAW + 'noaa_statute_map.csv')))[1:]:
        con.execute('insert into noaa_statute_map values (?,?,?,?,?,?)', (r[0], r[1] or None, r[2], int(r[3]), r[4], r[5]))
    con.commit()
    st = dict(files=len(files), actions=con.execute('select count(*) from noaa_case').fetchone()[0], charge_rows=con.execute('select count(*) from charge where source=?', (TAG,)).fetchone()[0])
    json.dump(st, atomic_open(ROOT + 'work/load_stats/noaa_civil_admin_load.json', 'w'), indent=1)
    print(st)
