"""Load inspection deficiencies from Coast Guard reports."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
from us.build.atomic import atomic_open
import os as _os
_RC_ROOT = str(working_root())
import os
import sys
import json
import re
import collections
import shutil
import hashlib
from us.build.loaders.enforcement import common as lib
from us.build.loaders.enforcement import cites as C
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/'
RAW = ROOT + 'raw/uscg_deficiencies/'
SRCS = [
    'U.S.C.G-DeficiencyData 2018 .xlsx',
    'U.S.C.G-DeficiencyData 2019.xlsx',
    'U.S.C.G-DeficiencyData 2020.xlsx',
    'Website-DeficiencyData-20211231.xlsx',
    'Website-DeficiencyData-20221231.xlsx',
    'Website-DeficiencyData-20231231.xlsx',
    'Website-DeficiencyData-20241231.xlsx',
    'Website_Deficiency_Data_Nov_2025.xlsx',
]
TAG = 'agency:uscg_deficiencies'
AS_OF = '2026-10-26'
URL = 'USCG vessel deficiency data 2018 to 11/29/2025 (yearly workbooks from the Coast Guard website),  Agency download'
INS = lib.INSERT_CHARGES

def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as fh:
        for b in iter(lambda: fh.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()
if __name__ == '__main__':
    require_working_root()
    os.makedirs(RAW, exist_ok=True)
    with atomic_open(RAW + 'MANIFEST.tsv', 'w') as m:
        m.write('path\tbytes\tsha256\tcopied\tsource\n')
        for fn in SRCS:
            p = RAW + fn
            m.write(f'{p}\t{os.path.getsize(p)}\t{sha(p)}\t2026-10-26\t{URL}\n')
    defs = [json.loads(l) for l in open(RAW + 'deficiencies.jsonl')]
    acts = [json.loads(l) for l in open(RAW + 'activities.jsonl')]
    con = lib.found()
    con.execute('pragma synchronous=off')
    ref = lib.Ref()
    st = collections.Counter()
    con.execute('delete from charge_paragraph where charge_id in (select charge_id from charge where source=?)', (TAG,))
    con.execute('delete from charge where source=?', (TAG,))
    con.execute("delete from agency_action where action_id like 'uscg:deficiency:%'")
    con.execute('drop table if exists uscg_deficiency')
    rows = []
    for a in acts:
        aid = 'uscg:deficiency:' + a['activity_id']
        rows.append((aid, 'USCG', 'vessel deficiencies recorded at an inspection or exam (Coast Guard website deficiency data, 2018 to 2025)', a['activity_id'], 'Vessel exam: deficiencies issued (deficiency orders, not penalties)', 'unknown', a['vessel_name'], None, None, None, None, None, a['start'], None, None, None, None, URL, AS_OF, 'unknown'))
    con.executemany(lib.INSERT_ACTIONS, rows)
    lib.set_action_kinds(con, [(r[0], 'administrative', 'uscg_deficiencies') for r in rows])
    st['actions'] = len(rows)
    con.execute("""create table uscg_deficiency(deficiency_id text primary key, action_id text, activity_id text, activity_start text, vessel_misle_id text, vessel_name text, vin text, vin_type text,
        vessel_class text, vessel_type text, flag text, foreign_flag integer, date_issued text, issuing_unit text, system text, subsystem text, component text, action_code text, action_text text,
        due_date text, resolved_date text, source_file text, source_year integer, class_document text, smc text, issc text, n_cfr_sections integer, n_cfr_part_only integer, n_cfr_range integer, n_usc integer, n_intl integer, subpart_refs integer, names_cfr_33_46_49 integer)""")
    drows = []
    for d in defs:
        ac = d['action'] or ''
        m = re.match('^\\s*([0-9A-Za-z]+)\\s*-\\s*(.*)$', ac)
        drows.append((d['deficiency_id'], 'uscg:deficiency:' + d['activity_id'], d['activity_id'], d['activity_start'], d['vessel_misle_id'], d['vessel_name'], d['vin'], d['vin_type'], d['vessel_class'], d['vessel_type'], d['flag'], 0 if (d['flag'] or '').upper() == 'UNITED STATES' else 1, d['date_issued'], d['issuing_unit'], d['system'], d['subsystem'], d['component'], m.group(1) if m else None, m.group(2) if m else ac or None, d['due_date'], d['resolved_date'], d.get('source_file'), d.get('source_year'), d.get('class_document'), d.get('smc'), d.get('issc'), len(d['cfr']), len(d['part']), len(d['ranges']), len(d['usc']), len(d['intl']), d['subpart_refs'], int(any((c.split()[0] in ('33', '46', '49') for c in d['cfr'] + d['part'])))))
    con.executemany('insert into uscg_deficiency values (' + ','.join('?' * 33) + ')', drows)
    proh = {}
    out = []
    for d in defs:
        aid = 'uscg:deficiency:' + d['activity_id']
        ac = d['action'] or ''
        mm = re.match('^\\s*([0-9A-Za-z]+)\\s*-', ac)
        dcode = mm.group(1) if mm else None
        text = ' / '.join((x for x in ((d['system'] or '').split(' - ', 1)[-1], (d['component'] or '').split(' - ', 1)[-1]) if x and (not x.startswith('N/A'))))
        cites = [('cfr', c) for c in d['cfr']] + [('part', c) for c in d['part']] + [('range', c) for c in d['ranges']] + [('usc', c) for c in d['usc']] + [('intl', c) for c in d['intl']]
        if not cites:
            cites = [(None, None)]
            st['no_cite'] += 1
        seq = 0
        for kind, raw in cites:
            seq += 1
            sid = ssub = sm = craw = cpart = rid = cpar = cm = pid = pm = sraw = None
            if kind == 'cfr':
                found = C.find(raw)
                c = C.resolve(found[0], ref)
                craw, cpart, rid, cpar, cm = (c['raw'], f'{int(c['title'])} CFR Part {c['part']}', c['id'], c['para'], c['method'])
                if cm in C.LINKED_CFR:
                    k = (rid, cpar)
                    if k not in proh:
                        proh[k] = ref.prohibition(rid, cpar)[:2]
                    pid, pm = proh[k]
                st['cfr_' + cm] += 1
            elif kind == 'part':
                found = C.find(raw)
                c = found[0]
                craw, cpart, cm = (c['raw'], f'{int(c['title'])} CFR Part {c['part']}', 'part_only')
                st['cfr_part_only'] += 1
            elif kind == 'range':
                sraw, sm = (raw, 'cfr_range')
                st['cfr_range'] += 1
            elif kind == 'usc':
                found = C.find(raw)
                c = C.resolve(found[0], ref)
                sraw, sid, ssub, sm = (c['raw'], c['id'], c['sub'], c['method'])
                st['usc_' + sm] += 1
            elif kind == 'intl':
                sraw, sm = (raw, 'international_convention')
                st['international_convention'] += 1
            else:
                sm = 'no_cite'
            out.append(('agency_action', None, aid, None, None, TAG, f'{d['deficiency_id']}#{seq}', 'cited', seq, sraw, sid, ssub, sm, craw, cpart, rid, cpar, cm, text or None, None, ac or None, dcode, None, None, None, None, d['date_issued'] or d['activity_start'], 'deficiency_issued' if d['date_issued'] else 'inspection_date'))
            st['charge_rows'] += 1
    con.executemany(INS, out)
    con.commit()
    q = lambda s: con.execute(s, (TAG,)).fetchone()[0]
    LK = "('exact','suffix_trimmed','letter_trimmed')"
    st = dict(st)
    st['deficiencies'] = len(defs)
    st['charge_rows_linked_to_cfr_section_with_text'] = q(f'select count(*) from charge where source=? and cfr_method in {LK}')
    st['charge_rows_linked_to_statute_in_store'] = q("select count(*) from charge where source=? and statute_method in ('exact','paragraph_only_in_store','prefix_subsection')")
    st['actions_with_any_link'] = q(f"select count(distinct action_id) from charge where source=? and (cfr_method in {LK} or statute_method in ('exact','paragraph_only_in_store','prefix_subsection'))")
    json.dump(st, atomic_open(ROOT + 'work/load_stats/uscg_deficiencies_load.json', 'w'), indent=1)
    print(json.dumps(st, indent=1))
