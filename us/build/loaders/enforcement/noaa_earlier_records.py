"""Build fisheries case records from older enforcement reports."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import require_working_root
from us.build.atomic import atomic_open
import importlib.util
import glob
import os
import re
import sys
import json
import collections
import csv

def main():
    TXT, OUT = sys.argv[1:3]
    os.makedirs(OUT, exist_ok=True)

    def charged_type(a):
        if (a.get('nova') or 0) > 0:
            return 'Charged (NOVA)'
        if a.get('nops'):
            return 'Charged (NOPS)'
        if a.get('written_warning'):
            return 'Charged (written warning)'
        return 'Charged (no instrument recorded)'
    from us.build.loaders.enforcement import noaa_earlier_parse as old
    from us.build.loaders.enforcement.noaa_earlier_parse import np3
    from us.build.loaders.enforcement.noaa_records import SMAP, pdate
    NEW_FORMAT = ('Enforcement-Actions-July-December-2020', 'Enforcement-Actions-January-April-2021', 'Four-Month-Report-for-May-August-2021', 'Civil-Administrative-Enforcement-Actions-')
    PERIOD = {'Enforcement-Actions-March-July-2010': ('March 18 to July 31, 2010', '2010-03-18', '2010-07-31'), 'Enforcement-Actions-August-December-2010': ('August to December 2010', '2010-08-01', '2010-12-31'), 'Enforcement-Actions-January-April-2021': ('January to April 2021', '2021-01-01', '2021-04-30'), 'Four-Month-Report-for-May-August-2021': ('May to August 2021', '2021-05-01', '2021-08-31')}
    for y in range(2011, 2021):
        PERIOD[f'Enforcement-Actions-January-June-{y}'] = (f'January to June {y}', f'{y}-01-01', f'{y}-06-30')
        PERIOD[f'Enforcement-Actions-July-December-{y}'] = (f'July to December {y}', f'{y}-07-01', f'{y}-12-31')
    PERIOD['Enforcement-Actions-July-Dec-2018'] = PERIOD.pop('Enforcement-Actions-July-December-2018')
    MONTHS = 'January February March April May June July August September October November December'.split()
    for i, mo in enumerate(MONTHS):
        if mo in ('September', 'October', 'November', 'December'):
            PERIOD[f'Civil-Administrative-Enforcement-Actions-{mo}-2021'] = (f'{mo} 2021', f'2021-{i + 1:02d}-01', f'2021-{i + 1:02d}-28')

    def period_of(fn):
        return PERIOD.get(fn[:-4])
    files = sorted(glob.glob(TXT + '/*.txt'), key=lambda f: (period_of(os.path.basename(f)) or ('', '9999'))[1])
    ents, perfile = ([], {})
    for f in files:
        fn = os.path.basename(f)
        if os.path.getsize(f) < 100:
            perfile[fn] = dict(note='no text layer (scanned images)', entries=0)
            continue
        per = period_of(fn)
        use_new = fn.startswith(NEW_FORMAT)
        if use_new:
            t = re.sub('(\\b[A-Z]{2,6}\\d{4,8}[A-Z]?) \\((?:merged with|see also|formerly|consolidated with)[^)]*\\)\\s*;', '\\1;', open(f).read())
            cf = os.path.join(OUT, 'txt_clean')
            os.makedirs(cf, exist_ok=True)
            atomic_open(os.path.join(cf, fn), 'w').write(t)
            _, es = np3.parse_file(os.path.join(cf, fn))
        else:
            es = old.parse_file(f)
        for e in es:
            e['period'] = per[0]
            e['start'] = per[1]
            e['file'] = fn
        h = old.head_counts(f)
        c = collections.Counter((e['stage'] for e in es))
        ns = sorted({e['n'] for e in es if e['stage'] == 'charged'})
        gaps = [k for k in range(1, (max(ns) if ns else 0) + 1) if k not in ns]
        perfile[fn] = dict(period=per[0], parser='manual3_monthly' if use_new else 'old_halfyear', charged_entries=c['charged'], charged_items=len({e['n'] for e in es if e['stage'] == 'charged'}), resolved_entries=c['resolved'], head_charged=h[0], head_settled=h[1], charged_item_gaps=gaps)
        ents += es
    ents = [np3.enrich(e) for e in ents]
    acts = collections.OrderedDict()
    dups = collections.Counter()
    for e in ents:
        k = (e['case'], e['stage'])
        if k in acts:
            acts[k]['dups'].append(e['file'])
            dups[e['stage']] += 1
            continue
        e['dups'] = []
        acts[k] = e
    via = 0
    for (case, stage), a in acts.items():
        if stage == 'resolved' and (not a['statutes']) and ((case, 'charged') in acts) and acts[case, 'charged']['statutes']:
            a['statutes'] = list(acts[case, 'charged']['statutes'])
            a['via_charged'] = True
            via += 1
    out, sm = ([], collections.Counter())
    for (case, stage), a in acts.items():
        cites, bases = ([], [])
        for s in a['statutes']:
            cite, kind, basis = SMAP.get(s, (None, 'unmapped', ''))
            cites.append(cite if cite else s)
            bases.append('statute_map:' + kind + (':via_charged_entry' if a.get('via_charged') else ''))
            sm[s] += 1
        resp = a['respondent_text'] or a['vessel'] or None
        pa = a['settlement'] if a['settlement'] is not None else a['amended']
        out.append(dict(action_id=f'noaa:civil_admin:{case}:{stage}', agency='NOAA', dataset='civil administrative enforcement reports', native_id=f'{case}:{stage}', action_type=charged_type(a) if stage == 'charged' else 'Resolved (' + a['outcome'] + ')', kind='administrative', respondent=resp, date=a['start'], date_kind='report_period_start', closed_date=None, penalty_proposed=a['nova'], penalty_assessed=pa, penalty_paid=a['amended'] if a['paid_in_full'] else None, url='https://www.noaa.gov/enforcement-actions (Enforcement Actions report ' + a['period'] + ' Agency download)', state=None, docket_raw=case, cites=cites, bases=bases, charge_text=a['conduct'][:300] or None, charge_disposition=a['outcome'], region=a['region'], vessel=a['vessel'], period=a['period'], file=a['file']))
    with atomic_open(OUT + '/noaa_old_actions.jsonl', 'w') as fh:
        for r in out:
            fh.write(json.dumps(r) + '\n')
    json.dump([dict(case=a['case'], stage=a['stage'], period=a['period'], region=a['region'], vessel=a['vessel'], respondent=a['respondent_text'], statutes='; '.join(a['statutes']), conduct=a['conduct'], nova=a['nova'], settlement=a['settlement'], amended=a['amended'], outcome=a['outcome'], written_warning=a['written_warning'], nops=a['nops'], file=a['file'], case_group=a.get('case_group'), dup_files='; '.join(a['dups'])) for a in acts.values()], atomic_open(OUT + '/noaa_old_cases.json', 'w'))
    json.dump(dict(files=perfile, statutes=sm, duplicates=dict(dups), resolved_statute_from_charged_entry=via), atomic_open(OUT + '/noaa_old_build.json', 'w'), indent=1)
    print(len(out), 'actions', collections.Counter((a['stage'] for a in acts.values())), 'dups', dict(dups))
    for k, v in perfile.items():
        print(k[:55].ljust(55), v)
    print(sm.most_common())
if __name__ == '__main__':
    require_working_root()
    main()
