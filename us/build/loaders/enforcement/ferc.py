"""Load civil penalty actions from Federal Energy Regulatory Commission reports."""
from pathlib import Path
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
import collections
HERE = os.path.dirname(os.path.abspath(__file__))
from us.build.loaders.enforcement import common as lib
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/'
RAW = ROOT + 'raw/ferc_civil_penalty/'
SRC = (os.environ.get('RC_DOWNLOAD_INBOX') or 'unconfigured_inputs') + '/ferc/'
PDFS = {'full': 'Alphabetical List of Civil Penalty Actions _ Federal Energy Regulatory Commission.pdf', 'y2026': 'All Civil Penalty Actions - 2026 _ Federal Energy Regulatory Commission_2026.pdf'}
SYS_PY = sys.executable
TAG = 'agency:ferc_civil_penalty'

def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as fh:
        for b in iter(lambda: fh.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()

def aid_of(key):
    return 'ferc:civil_penalty:' + re.sub('[^A-Za-z0-9.-]+', '_', key)
if __name__ == '__main__':
    require_working_root()
    os.makedirs(RAW, exist_ok=True)
    with atomic_open(RAW + 'MANIFEST.tsv', 'w') as m:
        m.write('path\tbytes\tsha256\tcopied\tsource\n')
        for k, f in PDFS.items():
            if os.path.exists(SRC + f):
                atomic_copy(shutil.copyfile, SRC + f, RAW + f)
            m.write(f'{RAW + f}\t{os.path.getsize(RAW + f)}\t{sha(RAW + f)}\t2026-10-26\tferc.gov browser print ({k}) Agency download\n')
    subprocess.run([sys.executable, '-m', 'us.build.loaders.enforcement.ferc_report_text', RAW + PDFS['full'], RAW + 'ferc_rows.json'], check=True)
    subprocess.run([sys.executable, '-m', 'us.build.loaders.enforcement.ferc_report_text', RAW + PDFS['y2026'], RAW + 'ferc2026_rows.json'], check=True)
    subprocess.run([sys.executable, '-m', 'us.build.loaders.enforcement.ferc_records', RAW], check=True)
    atomic_copy(shutil.copyfile, RAW + 'ferc_parsed_actions.jsonl', RAW + 'parsed_actions.jsonl')
    subprocess.run([sys.executable, '-m', 'us.build.loaders.enforcement.parsed_actions', 'ferc_civil_penalty'], check=True)
    d = json.load(open(RAW + 'ferc_actions.json'))
    acts = d['acts']
    con = lib.found()
    for t in ('ferc_action', 'ferc_cite_basis', 'ferc_procedure_cite'):
        con.execute(f'drop table if exists {t}')
    con.execute("""create table ferc_action(action_id text primary key, docket text, action_key text, subject text, order_cites text, order_date text, closed_date text, sanctions_text text,
        civil_penalty_text_total real, civil_penalty_clean real, disgorgement_text_total real, other_payment_text_total real, unclassified_amount_total real, penalty_parse text,
        findings_text text, names_cfr integer, names_statute integer, names_reliability_standard integer, names_tariff integer, names_other_text integer, in_2026_list integer,
        rows_merged integer)""")
    con.execute('create table ferc_cite_basis(charge_id integer, action_id text, seq integer, cite_text text, basis text)')
    con.execute('create table ferc_procedure_cite(action_id text, cite_text text)')
    in26 = set()
    for r in json.load(open(RAW + 'ferc2026_rows.json')):
        pass
    for k in d['order']:
        a = acts[k]
        if 'y2026' in a['src']:
            in26.add(k)
    for k in d['order']:
        a = acts[k]
        aid = aid_of(k)
        clean = a.get('civil_penalty_clean')
        pp = 'one dollar figure, called a penalty' if clean else 'amounts found, not unambiguous (read the sanctions text)' if a['civil_penalty'] or a['disgorgement'] or a['other_payment'] or a['unclassified'] else 'no dollar figure in the sanctions text'
        con.execute('insert into ferc_action values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (aid, a['docket'], k, a['subject'], '; '.join(a['order_cites']), a['date'], a.get('closed_date'), a['sanctions'], a['civil_penalty'], clean, a['disgorgement'], a['other_payment'], a['unclassified'], pp, a['findings'], int(bool(a['cfr'])), int(bool(a['usc'])), int(bool(a['std'])), int(bool(a['tariff'])), int(bool(a['other'])), int(k in in26), a.get('merged_rows', 1)))
        for p in a['proc']:
            con.execute('insert into ferc_procedure_cite values (?,?)', (aid, p))
    n = 0
    for line in open(RAW + 'parsed_actions.jsonl'):
        r = json.loads(line)
        rows = {s: cid for cid, s in con.execute('select charge_id, seq from charge where action_id = ? and source = ?', (r['action_id'], TAG))}
        cs, bs = (r['cites'], r['bases'])
        if not cs:
            for s, cid in rows.items():
                con.execute('insert into ferc_cite_basis values (?,?,?,?,?)', (cid, r['action_id'], s, None, 'no_cite'))
                n += 1
        for i, (c, b) in enumerate(zip(cs, bs)):
            if i + 1 in rows:
                con.execute('insert into ferc_cite_basis values (?,?,?,?,?)', (rows[i + 1], r['action_id'], i + 1, c, b))
                n += 1
    con.commit()
    q = lambda s, *a: con.execute(s, a).fetchone()[0]
    st = dict(actions=q('select count(*) from ferc_action'), basis_rows=n, charge_rows=q('select count(*) from charge where source=?', TAG), actions_in_2026_list=len(in26), rows_in_full_print=len(json.load(open(RAW + 'ferc_rows.json'))) - 1)
    json.dump(st, atomic_open(ROOT + 'work/load_stats/ferc_civil_penalty_load.json', 'w'), indent=1)
    print(st)
