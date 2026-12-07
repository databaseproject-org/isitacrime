"""Read Sentencing Commission data and write counts grouped by year and offense."""


from us.build.resources import required_path
try:
    from us.build.atomic import atomic_open
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[4]))
    from us.build.atomic import atomic_open
import collections
import csv
import glob
import json
import os
import re
import sys
from pathlib import Path

SRC = str(required_path('RC_USSC_RESOLVER_DIR'))
WORK = str(required_path('RC_USSC_EXTRACTS'))
USC = str(required_path('RC_USSC_CODE_INDEX'))
APPX = str(required_path('RC_USSC_APPENDIX_A'))
sys.path.insert(0, SRC)
from uscindex import build_index, appendix_a_pairs, resolve

out_path = sys.argv[1]
idx = build_index(USC, os.path.join(WORK, 'usc_sections_index.json'))
appx = appendix_a_pairs(APPX)
files = sorted(glob.glob(os.path.join(WORK, 'fy*.jsonl')))
FYS = [int(re.search(r'fy(\d{4})', f).group(1)) for f in files]

strcount = collections.Counter()
tt = collections.defaultdict(collections.Counter)
for p in files:
    for line in open(p):
        d = json.loads(line)
        for k, j, v, t in d['sta']:
            strcount[v] += 1
            if t:
                tt[v.upper()][t.upper()] += 1
ttsc_map = {v: c.most_common(1)[0][0] for v, c in tt.items()}
prior = collections.Counter()
for v, n in strcount.items():
    t, s, m = resolve(v, '', idx, appx, ttsc_map)
    if t and '+' not in m:
        prior[t] += n
cache = {}


def res(v, t):
    k = (v, t)
    if k not in cache:
        cache[k] = resolve(v, t, idx, appx, ttsc_map, prior)
    return cache[k]


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def kind(d):
    pd = d.get('PRISDUM', '')
    if pd not in ('0', '1'):
        return 'unknown'
    if pd == '1':
        return 'prison'
    prob = num(d.get('PROBATN'))
    fine = num(d.get('FINE'))
    if prob is not None and prob > 0:
        return 'probation_only'
    if fine is not None and 0 < fine < 9999999997:
        return 'fine_only'
    if fine is not None and fine >= 9999999997:
        return 'fine_only'
    return 'other'


KINDS = ['prison', 'probation_only', 'fine_only', 'other', 'unknown']
S = collections.defaultdict(lambda: {'any': 0, 'sole': 0, 'fy': collections.Counter(),
                                     'all': collections.Counter(), 'solek': collections.Counter()})
AIDING = '18 U.S.C. 2'
total = collections.Counter()
for p, fy in zip(files, FYS):
    for line in open(p):
        d = json.loads(line)
        total[fy] += 1
        secs = []
        for k, j, v, t in sorted(d['sta'], key=lambda e: (e[0], e[1])):
            ti, se, m = res(v, t)
            if ti is not None:
                secs.append('%d U.S.C. %s' % (ti, se))
        if not secs:
            continue
        uniq = list(dict.fromkeys(secs))
        nonaid = [s for s in uniq if s != AIDING]
        kd = kind(d)
        for s in uniq:
            r = S[s]
            r['any'] += 1
            r['fy'][fy] += 1
            r['all'][kd] += 1
            if nonaid == [s]:
                r['sole'] += 1
                r['solek'][kd] += 1

cols = ['usc_cite', 'offenders_any', 'offenders_sole'] + ['fy%d' % y for y in FYS] + \
       ['all_' + k for k in KINDS] + ['sole_' + k for k in KINDS]
with atomic_open(out_path, 'w', newline='') as f:
    w = csv.writer(f)
    w.writerow(cols)
    for s, r in sorted(S.items(), key=lambda kv: -kv[1]['any']):
        w.writerow([s, r['any'], r['sole']] + [r['fy'].get(y, 0) for y in FYS] +
                   [r['all'].get(k, 0) for k in KINDS] + [r['solek'].get(k, 0) for k in KINDS])
json.dump({'fys': FYS, 'offenders_by_fy': dict(total), 'sections': len(S)},
          atomic_open(out_path.replace('.csv', '_stats.json'), 'w'))
print('sections', len(S), 'offenders', sum(total.values()))
