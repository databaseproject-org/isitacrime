"""Load Safe Drinking Water Act violations from Environmental Protection Agency records."""
from pathlib import Path
from us.build.loaders.enforcement import paths
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
from us.build.atomic import atomic_open
import os as _os
_RC_ROOT = str(working_root())
import os
import sys
import io
import csv
import json
import zipfile
import collections
import datetime
from us.build.loaders.enforcement import common as lib
csv.field_size_limit(10 ** 8)
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/'
ZIP = ROOT + 'raw/echo_sdwa/SDWA_latest_downloads.zip'
AS_OF = '2026-10-26'
RULES = {
    '110': (None, 'Total Coliform Rule: sampling is Subpart C (141.21), the MCL is Subpart G (141.63): part level'),
    '111': ('Y', 'Revised Total Coliform Rule is Subpart Y (141.851 to 141.861)'),
    '121': ('H', 'Surface Water Treatment Rule is Subpart H (141.70 to 141.76)'),
    '122': (None, 'Interim and Long Term 1 Enhanced SWTR are Subparts P and T: part level'),
    '123': ('W', 'Long Term 2 Enhanced SWTR is Subpart W (141.700 to 141.723)'),
    '130': ('H', 'Filter Backwash Rule is 141.76 (recycle provisions), Subpart H'),
    '140': ('S', 'Ground Water Rule is Subpart S (141.400 to 141.405)'),
    '210': ('L', 'Stage 1 DBP Rule is Subpart L (141.130 to 141.135)'),
    '220': ('V', 'Stage 2 DBP Rule is Subpart V (141.620 to 141.629)'),
    '230': ('B', 'Former TTHM rule is 141.12, Subpart B'),
    '310': (None, 'Volatile organic chemicals: MCL Subpart G (141.61), monitoring Subpart C: part level'),
    '320': (None, 'Synthetic organic chemicals: MCL Subpart G (141.61), monitoring Subpart C: part level'),
    '331': (None, 'Nitrate: MCL Subpart G (141.62), monitoring Subpart C: part level'),
    '332': (None, 'Arsenic: MCL Subpart G (141.62), monitoring Subpart C: part level'),
    '333': (None, 'Other inorganic chemicals: MCL Subpart G (141.62), monitoring Subpart C: part level'),
    '340': (None, 'Radionuclides: MCL Subpart G (141.66), monitoring Subpart C: part level'),
    '350': ('I', 'Lead and Copper Rule is Subpart I (141.80 to 141.93)'),
    '351': ('I', 'Lead and Copper Rule Revisions are Subpart I'),
    '410': ('Q', 'Public notification is Subpart Q (141.201 to 141.211)'),
    '420': ('O', 'Consumer confidence reports are Subpart O (141.151 to 141.156)'),
}
INS = lib.INSERT_CHARGES_CODE

def iso(d):
    d = (d or '').strip()
    try:
        return datetime.datetime.strptime(d, '%m/%d/%Y').date().isoformat()
    except ValueError:
        return None

def main():
    limit = int(sys.argv[sys.argv.index('--limit') + 1]) if '--limit' in sys.argv else None
    z = zipfile.ZipFile(ZIP)
    ref = {}
    for r in csv.reader(io.TextIOWrapper(z.open('SDWA_REF_CODE_VALUES.csv'), encoding='latin-1', newline='')):
        if len(r) >= 3:
            ref[r[0], r[1]] = r[2]
    names = {}
    for r in csv.DictReader(io.TextIOWrapper(z.open('SDWA_PUB_WATER_SYSTEMS.csv'), encoding='latin-1', newline='')):
        names[r['PWSID']] = r['PWS_NAME']
    viol = {}
    nrows = 0
    for r in csv.DictReader(io.TextIOWrapper(z.open('SDWA_VIOLATIONS_ENFORCEMENT.csv'), encoding='latin-1', newline='')):
        nrows += 1
        k = (r['PWSID'], r['VIOLATION_ID'])
        v = viol.get(k)
        if v is None:
            v = viol[k] = [
                r['RULE_CODE'],
                r['VIOLATION_CODE'],
                r['VIOLATION_CATEGORY_CODE'],
                r['IS_HEALTH_BASED_IND'],
                r['CONTAMINANT_CODE'],
                r['NON_COMPL_PER_BEGIN_DATE'],
                r['CALCULATED_RTC_DATE'],
                r['VIOLATION_STATUS'],
                set(),
            ]
        if r['ENFORCEMENT_ID']:
            v[8].add(r['ENFORCEMENT_ACTION_TYPE_CODE'])
        if limit and nrows >= limit:
            break
    print('read', nrows, 'violations', len(viol), flush=True)
    con = lib.found()
    con.execute('pragma synchronous=off')
    tag = 'agency:epa_sdwa'
    con.execute('delete from charge where source=?', (tag,))
    con.execute("delete from agency_action where action_id like 'epa:sdwa_viol:%'")
    st = collections.Counter()
    byrule = collections.Counter()
    acts, kinds, rows = ([], [], [])
    for (pws, vid), v in viol.items():
        rule, vcode, cat, hb, cont, begin, rtc, status, enf = v
        aid = f'epa:sdwa_viol:{pws}:{vid}'
        name = names.get(pws) or pws
        rname = ref.get(('RULE_CODE', rule)) if rule else None
        catname = ref.get(('VIOLATION_CATEGORY_CODE', cat)) or cat
        vname = ref.get(('VIOLATION_CODE', vcode)) or vcode
        acts.append((aid, 'EPA', 'ECHO SDWA violations (SDWA_latest_downloads.zip, file read 2026-10-26)', f'{pws}:{vid}', f'Safe Drinking Water Act violation ({catname})' + (', health based' if hb == 'Y' else ''), 'organization', name, pws[:2], None, None, None, None, iso(begin), iso(rtc), None, None, None, 'https://echo.epa.gov/files/echodownloads/SDWA_latest_downloads.zip', AS_OF, 'no'))
        kinds.append((aid, 'civil', 'epa_sdwa'))
        code = sm = craw = cpart = cm = None
        text = f'{vname}; status {status}' + (f'; enforcement actions: {', '.join(sorted((e for e in enf if e)))}' if enf else '')
        if rule in RULES or rule in ('110',):
            sub, why = RULES[rule]
            code, cm = (f'RULE_CODE {rule}', 'part_subpart_code')
            craw = '40 CFR Part 141' + (f' Subpart {sub}' if sub else '')
            cpart = '40 CFR Part 141'
            text = f'{rname}: {text}'
            st['charge_part_subpart_code'] += 1
            byrule[rule, rname, craw] += 1
        elif rule:
            code, cm = (f'RULE_CODE {rule}', 'unmapped_code')
            st['charge_unmapped_code'] += 1
            byrule[rule, rname, ''] += 1
        else:
            sm = 'no_cite'
            st['charge_no_rule_code'] += 1
            byrule['', 'blank rule code', ''] += 1
        rows.append(('agency_action', None, aid, None, None, tag, aid, 'cited', 1, None, None, None, sm, craw, cpart, None, None, cm, text, None, None, None, None, None, None, None, iso(begin), 'noncompliance_period_begin', code))
        st['actions'] += 1
        if len(acts) >= 100000:
            con.executemany(lib.INSERT_ACTIONS, acts)
            lib.set_action_kinds(con, kinds)
            con.executemany(INS, rows)
            con.commit()
            acts, kinds, rows = ([], [], [])
    con.executemany(lib.INSERT_ACTIONS, acts)
    lib.set_action_kinds(con, kinds)
    con.executemany(INS, rows)
    con.commit()
    st['file_rows'] = nrows
    json.dump(dict(st), atomic_open(ROOT + 'work/load_stats/epa_sdwa_load.json', 'w'), indent=1)
    w = csv.writer(atomic_open(str(Path(paths.DOCS) / 'code_maps' / 'epa_sdwa_code_map.csv'), 'w', newline=''))
    w.writerow(['rule_code', 'rule_name', 'violations', 'maps_to', 'basis', 'why'])
    for (rule, rname, craw), n in byrule.most_common():
        w.writerow([rule, rname, n, craw, 'part_subpart_code' if craw else 'unmapped_code', RULES[rule][1] if rule in RULES else ''])
    print(dict(st))
if __name__ == '__main__':
    require_working_root()
    main()
