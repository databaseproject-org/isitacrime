"""Load federal court charge records from Wyoming docket summaries."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
import os as _os
_RC_ROOT = str(working_root())
import csv
import json
import re
from us.build.loaders.enforcement import common as lib
C = str(configured_path('RC_WYOMING_DOCKETS') or working_root() / 'US/enforcement/wyoming_dockets') + '/'

def main():
    con = lib.found()
    keys = lib.Keys(con)
    ref = lib.Ref()
    known = {r[0] for r in con.execute("select case_uid from case_index where court='wyd'")}
    bought = json.load(open(C + 'docket_index.json'))
    h2case = {v['hash']: k for k, v in bought.items()}
    STAGE = {'payment entry': 'payment', 'pending counts': 'pending', 'terminated counts': 'terminated', 'offense-update entry': 'offense_update'}
    dk = {}
    for r in csv.DictReader(open(C + 'docket_records.csv')):
        case = h2case[r['docket_key']]
        off, rest = case.split(':')
        m = re.match('^(\\d{4})(po|mj|cr)(\\d+)$', rest)
        y, t, n = (int(m.group(1)), m.group(2), int(m.group(3)))
        u = keys.uid('wyd', off, t, y, n)
        dk[r['docket_key']] = (u, r)
        con.execute('insert into document(document_id, kind, source, source_url, date, court, court_level, stage) values (?,?,?,?,?,?,?,?)', (f'pacer-docket:{r['docket_key']}', 'docket', 'pacer_wy', None, str(r['filing_year']), 'wyd', 'district', None))
        con.execute('insert into document_case values (?,?,?,?,?)', (f'pacer-docket:{r['docket_key']}', u if u in known else None, f'{off}:{y}-{t}-{n:05d}', 'docket_number' if u in known else 'docket_number_not_in_index', 'high'))
    rows = []
    seen_dockets = set()
    for i, r in enumerate(csv.DictReader(open(C + 'docket_charges.csv'))):
        u, d = dk[r['docket_key']]
        seen_dockets.add(r['docket_key'])
        rid = part = para = cm = pid = pm = sid = sm = sraw = None
        if r['cfr_section']:
            rid, part, para0, cm = ref.cfr_text(r['cfr_section'])
            para = r['paragraph'] or para0
            pid, pm, _ = ref.prohibition(rid, para)
        if r['wyoming_statute']:
            sraw = r['wyoming_statute']
            m = re.match('^WSS\\s+(\\d+-\\d+-\\d+)', sraw)
            sid, sm = (f'us-wy:wss:{m.group(1)}', 'wyoming_statute_id') if m else (None, 'unparsed')
        rows.append(('case', u, None, f'pacer-docket:{r['docket_key']}', None, 'pacer_wy', f'{r['docket_key']}#{i}', STAGE.get(r['source'], r['source']), None, sraw, sid, None, sm, r['cfr_section'] or None, part, rid, para, cm, r['offense_description'] or None, 'petty', d['disposition'] or None, None, None, None, None, d['sentence_type'] if d['sentence_type'] != 'none shown' else None, str(r['filing_year']), 'filing year'))
    for h, (u, d) in dk.items():
        if h not in seen_dockets:
            rows.append(('case', u, None, f'pacer-docket:{h}', None, 'pacer_wy', f'{h}#none', 'docket', None, None, None, None, None, None, None, None, None, None, None, 'petty', d['disposition'] or None, None, None, None, None, None, str(d['filing_year']), 'filing year'))
    con.executemany(lib.INSERT_CHARGES, rows)
    con.commit()
    print('dockets', len(dk), 'in case_index', sum((u in known for u, _ in dk.values())), 'charge rows', len(rows))
    print(con.execute("select cfr_method, count(*) from charge where source='pacer_wy' group by 1").fetchall())
if __name__ == '__main__':
    require_working_root()
    main()
