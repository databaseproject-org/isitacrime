"""Load Environmental Protection Agency air and hazardous waste violations."""
from pathlib import Path
from us.build.loaders.enforcement import paths
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, connect_database, require_working_root
from us.build.atomic import atomic_open
import os as _os
_RC_ROOT = str(working_root())
import os
import sys
import csv
import json
import re
import collections
import datetime
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/'
csv.field_size_limit(10 ** 8)
AS_OF = '2026-10-26'
AIR_MAP = {
    'CAANSPS': ('60', 'part_subpart_code', 'New Source Performance Standards (ECHO program description; NSPS are 40 CFR Part 60)'),
    'CAANSPSM': ('60', 'part_subpart_code', 'New Source Performance Standards, non-major (40 CFR Part 60)'),
    'CAANESH': ('61', 'part_subpart_code', 'NESHAP (ECHO description names 40 CFR Part 61)'),
    'CAAMACT': ('63', 'part_subpart_code', 'MACT standards (ECHO description names 40 CFR Part 63)'),
    'CAAGACTM': ('63', 'part_subpart_code', 'Part 63 area sources (ECHO description names 40 CFR Part 63)'),
    'CAASFP': ('62', 'part_subpart_code', 'State and federal plans for existing facilities (ECHO description names Part 62)'),
    'CAAGHG': ('98', 'part_subpart_code', 'Mandatory greenhouse gas reporting rule (40 CFR Part 98)'),
    'CAASIP': ('52', 'program_code_part', 'State implementation plans: approved plans are codified in 40 CFR Part 52 by state'),
    'CAAFIP': ('52', 'program_code_part', 'Federal implementation plans (40 CFR Part 52)'),
    'CAAPSD': ('52', 'program_code_part', 'Prevention of significant deterioration (40 CFR 52.21 and the approved state plans in Part 52)'),
    'CAANSR': ('52', 'program_code_part', 'New source review (40 CFR 51.160 to 51.166 and 52.21; Part 52 is the plan-codification part)'),
    'CAATVP': ('70', 'program_code_part', 'Title V operating permits (40 CFR Part 70 state programs; Part 71 federal)'),
    'CAACFC': ('82', 'program_code_part', 'Chlorofluorocarbons, stratospheric ozone protection (40 CFR Part 82)'),
}

def iso(d, fmts=('%m/%d/%Y', '%m-%d-%Y')):
    d = (d or '').strip()
    for f in fmts:
        try:
            return datetime.datetime.strptime(d, f).date().isoformat()
        except ValueError:
            pass
    return None

def store_map():
    import duckdb
    from us.build.loaders.enforcement import database as duck
    s = connect_database(duck.RULES_DB, read_only=True)
    ps, pp = (collections.Counter(), collections.Counter())
    for i, a in s.execute('select id, attrs from nodes where kind=\'cfr_section\' and id like \'us:cfr:40:%\' and attrs not like \'%"stub":true%\'').fetchall():
        d = json.loads(a)
        ps[d.get('part'), d.get('subpart')] += 1
        pp[d.get('part')] += 1
    return (ps, pp)

def parse():
    ps, pp = store_map()
    fac = {}
    for r in csv.DictReader(open(ROOT + 'raw/echo_rcra/x/RCRA_FACILITIES.csv', encoding='latin-1')):
        fac[r['ID_NUMBER']] = (r['FACILITY_NAME'], r['STATE_CODE'] or r['ACTIVITY_LOCATION'], r['CITY_NAME'])
    os.makedirs(ROOT + 'raw/epa_rcra', exist_ok=True)
    out = atomic_open(ROOT + 'raw/epa_rcra/parsed_actions.jsonl', 'w')
    codes = collections.OrderedDict()
    seq = collections.Counter()
    for r in csv.DictReader(open(ROOT + 'raw/echo_rcra/x/RCRA_VIOLATIONS.csv', encoding='latin-1')):
        hid, code = (r['ID_NUMBER'], r['VIOLATION_TYPE'].strip())
        seq[hid] += 1
        m = re.match('^(\\d{3})\\.([A-Z]{1,3})$', code)
        part = sub = None
        if m:
            part, sub = (m.group(1), m.group(2))
        c = codes.setdefault(code, dict(desc=r['VIOLATION_TYPE_DESC'].strip(), rows=0, part=part, sub=sub))
        c['rows'] += 1
        f = fac.get(hid, (None, r['ACTIVITY_LOCATION'], None))
        agency = {'S': 'state', 'E': 'EPA', 'C': 'EPA/state', 'N': 'unknown'}.get(r['VIOL_DETERMINED_BY_AGENCY'].strip()[:1], r['VIOL_DETERMINED_BY_AGENCY'].strip())
        out.write(json.dumps(dict(action_id=f'epa:rcra_viol:{hid}:{seq[hid]}', agency='EPA', dataset='ECHO RCRA violations (rcra_downloads.zip, file read 2026-10-26)', native_id=f'{hid}:{seq[hid]}', action_type=f'RCRA violation determined by {agency}', kind='civil', respondent=f[0] or hid, state=r['ACTIVITY_LOCATION'], date=iso(r['DATE_VIOLATION_DETERMINED']), closed_date=iso(r['ACTUAL_RTC_DATE']), url='https://echo.epa.gov/facilities/facility-search/results?' if False else 'https://echo.epa.gov/files/echodownloads/rcra_downloads.zip', charge_text=c['desc'], code=code, part=part, subpart=sub, handler_id=hid)) + '\n')
    out.close()
    w = csv.writer(atomic_open(str(Path(paths.DOCS) / 'code_maps' / 'epa_rcra_code_map.csv'), 'w', newline=''))
    w.writerow([
        'violation_type_code',
        'meaning_as_printed',
        'rows',
        'maps_to',
        'basis',
        'sections_in_store_for_that_subpart',
        'sections_in_store_for_that_part',
    ])
    for k, c in sorted(codes.items(), key=lambda kv: -kv[1]['rows']):
        if c['part']:
            w.writerow([
                k,
                c['desc'],
                c['rows'],
                f'40 CFR Part {c['part']} Subpart {c['sub']}',
                'part_subpart_code',
                ps[c['part'], c['sub']],
                pp[c['part']],
            ])
        else:
            w.writerow([k, c['desc'], c['rows'], '', 'unmapped_code', 0, 0])
    afac = {}
    for r in csv.DictReader(open(ROOT + 'raw/echo_air/x/ICIS-AIR_FACILITIES.csv', encoding='latin-1')):
        afac[r['PGM_SYS_ID']] = (r['FACILITY_NAME'], r['STATE'])
    os.makedirs(ROOT + 'raw/epa_air', exist_ok=True)
    out = atomic_open(ROOT + 'raw/epa_air/parsed_actions.jsonl', 'w')
    pc = collections.OrderedDict()
    seen = set()
    for r in csv.DictReader(open(ROOT + 'raw/echo_air/x/ICIS-AIR_VIOLATION_HISTORY.csv', encoding='latin-1')):
        uid = r['COMP_DETERMINATION_UID']
        if uid in seen:
            continue
        seen.add(uid)
        progs = r['PROGRAM_CODES'].split()
        descs = r['PROGRAM_DESCS']
        for p in progs:
            pc.setdefault(p, 0)
            pc[p] += 1
        f = afac.get(r['PGM_SYS_ID'], (None, r['STATE_CODE']))
        d = iso(r['EARLIEST_FRV_DETERM_DATE']) or iso(r['HPV_DAYZERO_DATE']) or iso(r['DSCV_PATHWAY_DATE'])
        out.write(json.dumps(dict(action_id=f'epa:air_viol:{uid}', agency='EPA', dataset='ECHO ICIS-Air violation history (ICIS-AIR_downloads.zip, file read 2026-10-26)', native_id=uid, action_type=f'Clean Air Act compliance determination ({r['ENF_RESPONSE_POLICY_CODE'] or 'violation'}; {r['AGENCY_TYPE_DESC']})', kind='civil', respondent=f[0] or r['PGM_SYS_ID'], state=r['STATE_CODE'], date=d, closed_date=iso(r['HPV_RESOLVED_DATE'], ('%m-%d-%Y', '%m/%d/%Y')), url='https://echo.epa.gov/files/echodownloads/ICIS-AIR_downloads.zip', programs=progs, program_descs=descs, pollutants=r['POLLUTANT_DESCS'], facility_id=r['PGM_SYS_ID'])) + '\n')
    out.close()
    w = csv.writer(atomic_open(str(Path(paths.DOCS) / 'code_maps' / 'epa_air_code_map.csv'), 'w', newline=''))
    w.writerow(['program_code', 'violation_records_naming_it', 'maps_to', 'basis', 'meaning', 'sections_in_store_for_that_part'])
    for k, n in sorted(pc.items(), key=lambda kv: -kv[1]):
        if k in AIR_MAP:
            p, tier, mean = AIR_MAP[k]
            w.writerow([k, n, f'40 CFR Part {p}', tier, mean, pp[p]])
        else:
            w.writerow([k, n, '', 'unmapped_code', '', 0])
    print('parsed', len(seq), len(seen))

def load():
    from us.build.loaders.enforcement import common as lib
    from us.build.loaders.enforcement import cites as C
    from us.build.loaders.enforcement.common import respondent_is_individual as ri
    con = lib.found()
    con.execute('pragma synchronous=off')
    stats = {}
    for src, pre in (('epa_rcra', 'epa:rcra_viol:'), ('epa_air', 'epa:air_viol:')):
        tag = 'agency:' + src
        con.execute('delete from charge where source=?', (tag,))
        con.execute('delete from agency_action where action_id like ?', (pre + '%',))
        st = collections.Counter()
        acts, kinds, rows = ([], [], [])
        for line in open(ROOT + f'raw/{src}/parsed_actions.jsonl'):
            d = json.loads(line)
            aid = d['action_id']
            ind = ri(d['respondent'])
            acts.append((aid, d['agency'], d['dataset'], d['native_id'], d['action_type'], {'no': 'organization', 'yes': 'individual', 'unknown': 'unknown'}[ind], d['respondent'], d.get('state'), None, None, None, None, d['date'], d.get('closed_date'), None, None, None, d['url'], AS_OF, ind))
            kinds.append((aid, d['kind'], src))
            st['actions'] += 1
            if src == 'epa_rcra':
                items = [(d['code'], d['charge_text'], d['part'], d['subpart'])]
            else:
                ds = d['program_descs'] or ''
                items = [(p, None, AIR_MAP[p][0] if p in AIR_MAP else None, None) for p in d['programs']] or [(None, None, None, None)]
            seq = 0
            for code, text, part, sub in items:
                seq += 1
                sm = craw = cpart = cm = None
                if code is None:
                    sm = 'no_cite'
                elif part:
                    if src == 'epa_rcra':
                        cm = 'part_subpart_code'
                        craw = f'40 CFR Part {part} Subpart {sub}'
                    else:
                        cm = AIR_MAP[code][1]
                        craw = f'40 CFR Part {part}'
                        text = AIR_MAP[code][2]
                    cpart = f'40 CFR Part {part}'
                else:
                    cm = 'unmapped_code'
                    if src == 'epa_air':
                        text = 'Air program code with no CFR part assigned: ' + code
                st[f'charge_{sm or cm}'] += 1
                rows.append(('agency_action', None, aid, None, None, tag, aid if len(items) == 1 else f'{aid}#{seq}', 'cited', seq, None, None, None, sm, craw, cpart, None, None, cm, text, None, None, None, None, None, None, None, d['date'], 'action_date', code))
                st['charge_rows'] += 1
            if len(acts) >= 50000:
                con.executemany(lib.INSERT_ACTIONS, acts)
                lib.set_action_kinds(con, kinds)
                con.executemany(lib.INSERT_CHARGES_CODE, rows)
                acts, kinds, rows = ([], [], [])
        con.executemany(lib.INSERT_ACTIONS, acts)
        lib.set_action_kinds(con, kinds)
        con.executemany(lib.INSERT_CHARGES_CODE, rows)
        con.commit()
        st['actions_with_part_link'] = con.execute('select count(distinct action_id) from charge where source=? and cfr_part is not null', (tag,)).fetchone()[0]
        stats[src] = dict(st)
        print(src, dict(st))
    json.dump(stats, atomic_open(ROOT + 'work/load_stats/epa_part_load.json', 'w'), indent=1)
if __name__ == '__main__':
    require_working_root()
    {'parse': parse, 'load': load}[sys.argv[1]]()
