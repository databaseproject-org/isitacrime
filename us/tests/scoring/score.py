"""Read supplied rules and answer records. Write classification scores and confidence intervals."""


from us.build.resources import required_path
try:
    from us.build.atomic import atomic_write_text
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_write_text
import argparse
import os
import csv
import json
import math
import random
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from us.build.lib import ROOT, column_list, connect_store, database_path, STORE, cfr_id
from us.tests.scoring import guard

BLIND = Path(os.environ.get('RC_SCORING_INPUTS', ROOT / 'scoring_inputs'))
STAGING = STORE / 'staging'
CORE_DIR = STORE
DEFAULT_OUT = STORE / 'scores'
DRAWS = 2000
SEED = 7
NEEDED = ['cfr_cite', 'reserved', 'criminal_exposure', 'conduct_rule', 'distinct_prohibitions', 'mens_rea_category',
          'misdemeanor_felony', 'penalty_class_category', 'penalty_class_highest_tier', 'penalty_class_no_intent_tier',
          'plain_max_days', 'highest_max_days', 'prohib_r1_r5']
SNAPSHOT_FILES = {
    'current': 'RC_SCORE_CFR_TABLE',
    'earlier': 'RC_SCORE_TRIAGE_TABLE',
    'validation': 'RC_SCORE_VALIDATION_TABLE',
}
SNAPSHOT_VIEWS = {
    'current': 'sections_main_table_wide',
    'earlier': 'sections_main_table_wide_after_triage',
}
REPORT_FILES = {
    'current': 'baseline_current.json',
    'earlier': 'baseline_earlier.json',
    'validation': 'baseline_snapshot.json',
}


STORE_FIELD = {'exposure': 'criminal_exposure', 'conduct': 'conduct_rule', 'mens': 'mens_rea_category',
               'class': 'penalty_class_category', 'term': None, 'civil': None}


def wilson(k, n, z=1.96):
    if n == 0:
        return (None, None, None)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(100 * p, 1), round(100 * (c - h), 1), round(100 * (c + h), 1))


def mr(x):
    x = (x or '').lower()
    for k in ('none stated', 'knowing', 'willful', 'tiered', 'other'):
        if x.startswith(k):
            return k
    return x or 'n/a'


def c3(x):
    x = (x or 'n/a').lower()
    for k in ('felony', 'misdemeanor', 'infraction'):
        if x.startswith(k):
            return k
    if x.startswith('aggravated') or x.startswith('none'):
        return 'aggravated only'
    return x


def fnum(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def term_days(x):

    x = (x or '').lower()
    if x.startswith('fine only'):
        return 0
    m = re.search(r'(\d+(?:\.\d+)?)\s*(year|month|day)', x)
    if not m:
        return None
    v = float(m.group(1))
    return round(v * {'year': 365, 'month': 30, 'day': 1}[m.group(2)])


def rev_fel(b, reading):
    pc = (b.get('plain_penalty_class') or b.get('penalty_class') or '')
    if reading == 'plain':
        return pc.startswith('felony')
    if reading == 'highest':
        return (b.get('penalty_class') or '').startswith('felony')
    return pc.startswith('felony') and (b.get('plain_needs_specific_intent') or 'no').lower() != 'yes'


def pipe_vals(p):
    y = p['criminal_exposure'] == 'yes'
    c = y and p['conduct_rule'] == 'yes'
    return {'b': 1.0 if y else 0.0, 'c': 1.0 if c else 0.0, 'd': fnum(p['distinct_prohibitions']) if c else 0.0,
            'f': 1.0 if c and p['penalty_class_category'] == 'felony' else 0.0,
            'fh': 1.0 if c and c3(p.get('penalty_class_highest_tier')) == 'felony' else 0.0,
            'fn': 1.0 if c and c3(p.get('penalty_class_no_intent_tier')) == 'felony' else 0.0}


def rev_vals(b):
    y = b['exposure'] == 'yes'
    c = y and (b.get('conduct_rule') or '').lower() == 'yes'
    d = b.get('distinct_prohibitions')
    d = float(d) if isinstance(d, (int, float)) else 0.0
    return {'b': 1.0 if y else 0.0, 'c': 1.0 if c else 0.0, 'd': d if c else 0.0,
            'f': 1.0 if c and rev_fel(b, 'plain') else 0.0, 'fh': 1.0 if c and rev_fel(b, 'highest') else 0.0,
            'fn': 1.0 if c and rev_fel(b, 'noint') else 0.0}


KEYS = ['b', 'c', 'd', 'f', 'fh', 'fn']
NAMES = {'b': 'sections_with_exposure', 'c': 'criminal_conduct_rules', 'd': 'prohibitions_D2',
         'f': 'felony_conduct_rules_plain', 'fh': 'felony_conduct_rules_highest_tier',
         'fn': 'felony_conduct_rules_no_specific_intent_tier'}


def civ_rev(x):
    x = (x or '').lower()
    return 'yes' if x == 'yes' else ('cfr-stated' if x.startswith('cfr-stated') else ('uncertain' if x == 'uncertain' else 'none found'))


def civ_pipe(x):
    x = (x or '').lower()
    return 'yes' if x == 'yes' else ('cfr-stated' if x.startswith('cfr-stated') else 'none found')


def isnum(x):
    return isinstance(x, (int, float))


def d2(x):
    return int(x or 0) if isnum(x) or x in (None, '') else int(float(x))


def term_match(a, b):
    return abs(a - b) <= max(5, 0.02 * max(a, b))


def core_ready(core_dir):
    return database_path(core_dir).exists()


def load_pipe(stage, core_dir=CORE_DIR, force_adapter=False):

    snapshot = stage
    import pandas as pd
    if core_ready(core_dir) and snapshot in SNAPSHOT_VIEWS and not force_adapter:
        import duckdb
        con = connect_store(core_dir)
        df = con.execute(f"SELECT cfr_cite_from_node AS cfr_cite, {', '.join(c for c in NEEDED if c != 'cfr_cite')} FROM {SNAPSHOT_VIEWS[snapshot]} WHERE reserved = 'no'").df()
        con.close()
        src = f'store view {SNAPSHOT_VIEWS[snapshot]}'
    else:
        f = required_path(SNAPSHOT_FILES[snapshot])
        if f.suffix == '.parquet':
            df = pd.read_parquet(f, columns=NEEDED)
        else:
            df = pd.read_csv(f, usecols=NEEDED, dtype=str, keep_default_na=False)
        df = df[df.reserved == 'no']
        src = f'adapter: {f.name}'
    df = df.fillna('').astype(str)
    return {r['cfr_cite']: r for r in df.to_dict('records')}, src


def load_confidence(core_dir=CORE_DIR):

    if not core_ready(core_dir):
        return None
    import duckdb
    con = connect_store(core_dir)
    try:
        rows = con.execute("SELECT node, field, status FROM section_confidence").fetchall()
    except Exception:
        return None
    finally:
        con.close()
    out = {}
    for node, field, status in rows:
        m = re.match(r'^[a-z-]+:cfr:(\d+):(.+)$', node)
        if m:
            out[(f'{m.group(1)} CFR {m.group(2)}', field)] = status
    return out


def snapshot_frame_lead(pipe):

    import pandas as pd
    snap = pd.read_parquet(required_path(SNAPSHOT_FILES['validation']), columns=['cfr_cite', 'reserved', 'criminal_exposure', 'conduct_rule'])
    snap = snap[(snap.reserved == 'no') & (snap.criminal_exposure == 'yes') & (snap.conduct_rule == 'yes')]
    return sum(fnum(pipe[c]['prohib_r1_r5']) for c in snap.cfr_cite if c in pipe), len(snap)


def make_fields(with_civil_term=True):

    F = []
    both_yes = lambda s, b, p: b['exposure'] == 'yes' and p['criminal_exposure'] == 'yes'
    F += [
        ('exp_yn', 'exposure, yes vs not', 'exposure', lambda s, b, p: b['exposure'] != 'uncertain',
         lambda s, b, p: (b['exposure'] == 'yes') != (p['criminal_exposure'] == 'yes'), False),
        ('exp_4', 'exposure, four labels', 'exposure', lambda s, b, p: b['exposure'] != 'uncertain',
         lambda s, b, p: b['exposure'] != p['criminal_exposure'], False),
        ('exp_py', 'pipeline yes, reviewer not (share of pipeline yes)', 'exposure',
         lambda s, b, p: b['exposure'] != 'uncertain' and p['criminal_exposure'] == 'yes', lambda s, b, p: b['exposure'] != 'yes', False),
        ('exp_pn', 'pipeline not, reviewer yes (share of pipeline not)', 'exposure',
         lambda s, b, p: b['exposure'] != 'uncertain' and p['criminal_exposure'] != 'yes', lambda s, b, p: b['exposure'] == 'yes', False),
        ('conduct', 'conduct rule', 'conduct', lambda s, b, p: True,
         lambda s, b, p: (b.get('conduct_rule') or '').lower() != p['conduct_rule'], False),
    ]
    bothc = lambda s, b, p: ((b.get('conduct_rule') or '').lower() == 'yes' and p['conduct_rule'] == 'yes'
                             and isnum(b.get('distinct_prohibitions')))
    F += [
        ('d2_exact', 'prohibitions D2, exact (both say conduct rule)', None, bothc,
         lambda s, b, p: d2(b['distinct_prohibitions']) != d2(p['distinct_prohibitions']), False),
        ('d2_off1', 'prohibitions D2, off by more than 1 (both say conduct rule)', None, bothc,
         lambda s, b, p: abs(d2(b['distinct_prohibitions']) - d2(p['distinct_prohibitions'])) > 1, False),
        ('mens', 'mental state (both say exposure yes)', 'mens', both_yes,
         lambda s, b, p: mr(b.get('mens_rea')) != mr(p['mens_rea_category']), False),
        ('cls_plain', 'penalty class, plain first violation (both yes)', 'class', both_yes,
         lambda s, b, p: c3(b.get('plain_penalty_class') or b.get('penalty_class')) != c3(p['misdemeanor_felony']), False),
        ('cls_high', 'penalty class, highest tier (both yes)', 'class', both_yes,
         lambda s, b, p: c3(b.get('penalty_class')) != c3(p.get('penalty_class_highest_tier')), False),
        ('term_plain', 'max prison term, plain first violation (both yes) [added]', 'term',
         lambda s, b, p: both_yes(s, b, p) and term_days(b.get('plain_max_term')) is not None,
         lambda s, b, p: not term_match(term_days(b.get('plain_max_term')), int(fnum(p['plain_max_days']))), True),
        ('term_high', 'max prison term, highest tier (both yes) [added]', 'term',
         lambda s, b, p: both_yes(s, b, p) and term_days(b.get('max_term')) is not None,
         lambda s, b, p: not term_match(term_days(b.get('max_term')), int(fnum(p['highest_max_days']))), True),
    ]
    has_civ = lambda s, b, p: (s['title'] in ('36', '40') and 'civil_exposure' in b and p.get('_civil') is not None
                               and civ_rev(b.get('civil_exposure')) != 'uncertain')
    F += [
        ('civ_yn', 'civil exposure, yes vs not (titles 36 and 40)', 'civil', has_civ,
         lambda s, b, p: (civ_rev(b.get('civil_exposure')) == 'yes') != (civ_pipe(p['_civil']) == 'yes'), False),
        ('civ_3', 'civil exposure, three labels (titles 36 and 40)', 'civil', has_civ,
         lambda s, b, p: civ_rev(b.get('civil_exposure')) != civ_pipe(p['_civil']), False),
    ]
    return F


FIELDS = make_fields()


def load_main():
    sample = {s['sample_id']: s for s in json.load(open(BLIND / 'main' / 'sample.json'))}
    meta = json.load(open(BLIND / 'main' / 'sample_meta.json'))
    blind = {}
    for k in '12345':
        for r in json.load(open(BLIND / 'main' / 'results' / f'merged_pack_{k}.json')):
            blind[int(r['sample_id'])] = r
    return sample, meta, blind


def load_count():
    cs = {s['id']: s for s in json.load(open(BLIND / 'count' / 'sample.json'))}
    cr = {r['id']: r for r in json.load(open(BLIND / 'count' / 'results' / 'merged.json'))}
    return cs, cr, json.load(open(BLIND / 'count' / 'sample_meta.json'))


def load_civil():
    return {r['cfr_cite']: r for r in csv.DictReader(open(BLIND / 'snapshot' / 'civil_sections_t36_t40.csv'))}


def load_old(folder):
    import glob
    csv.field_size_limit(10 ** 9)
    sample = {int(s['sample_id']): s for s in json.load(open(f'{folder}/sample.json'))}
    blind = {}
    for f in glob.glob(f'{folder}/results_pack_*.json'):
        for r in json.load(open(f)):
            blind[int(r['sample_id'])] = r
    return sample, blind


def calibrated_design(sample, meta):

    pop_v = meta['population_by_verdict']
    cov, seen = defaultdict(float), set()
    for s in sample.values():
        if s['stratum'] not in seen:
            seen.add(s['stratum'])
            cov[s['verdict_stratum']] += s['stratum_size']
    for s in sample.values():
        s['w_cal'] = s['weight'] * pop_v[s['verdict_stratum']] / cov[s['verdict_stratum']]
        s['N_cal'] = s['stratum_size'] * pop_v[s['verdict_stratum']] / cov[s['verdict_stratum']]


def build_rows(items, mode, pop_v=None):

    rows = [{'s': s, 'b': b, 'p': p} for s, b, p in items]
    if mode == 'calibrated':
        cnt = Counter(r['s']['stratum'] for r in rows)
        for r in rows:
            r['st'], r['w'], r['coef'] = r['s']['stratum'], r['s']['w_cal'], r['s']['N_cal'] / cnt[r['s']['stratum']]
    elif mode == 'verdict':
        cnt = Counter(r['s']['verdict_stratum'] for r in rows)
        for r in rows:
            v = r['s']['verdict_stratum']
            r['st'], r['w'], r['coef'] = v, pop_v[v] / cnt[v], pop_v[v] / cnt[v]
    elif mode == 'plain':
        cnt = Counter(r['s']['stratum'] for r in rows)
        for r in rows:
            r['st'], r['w'], r['coef'] = r['s']['stratum'], r['s']['weight'], r['s']['stratum_size'] / cnt[r['s']['stratum']]
    return rows


def bootstrap_idx(rows, draws=DRAWS, seed=SEED):

    by = {}
    for i, r in enumerate(rows):
        by.setdefault(r['st'], []).append(i)
    rnd = random.Random(seed)
    return [np.array([rnd.choice(v) for v in by.values() for _ in v], dtype=np.int64) for _ in range(draws)]


def quant(a):
    a = np.sort(np.asarray([x for x in a if x == x]))
    return (float(a[int(0.025 * len(a))]), float(a[int(0.975 * len(a)) - 1])) if len(a) else (None, None)


def score_set(rows, boots, totals, conf=None, with_status=False):

    n = len(rows)
    names, inc_rows, wr_rows, meta_rows = [], [], [], []
    for key, name, sf, sub, wrong, added in FIELDS:
        inc = np.zeros(n, bool)
        wr = np.zeros(n, bool)
        for i, r in enumerate(rows):
            try:
                if sub(r['s'], r['b'], r['p']):
                    inc[i] = True
                    wr[i] = bool(wrong(r['s'], r['b'], r['p']))
            except (KeyError, ValueError, TypeError):
                inc[i] = False
        names.append(name)
        inc_rows.append(inc)
        wr_rows.append(wr)
        meta_rows.append((name, sf, added))
        if with_status and sf and STORE_FIELD.get(sf) and conf is not None:
            st = np.array([conf.get((r['p']['cfr_cite'], STORE_FIELD[sf]), 'missing') for r in rows])
            for status in ('settled', 'probable', 'uncertain', 'missing'):
                names.append(f'{name} || {status}')
                inc_rows.append(inc & (st == status))
                wr_rows.append(wr)
                meta_rows.append((f'{name} || {status}', sf, added))
    INC, WR = np.array(inc_rows), np.array(wr_rows)
    w = np.array([r['w'] for r in rows])
    num0, den0 = (INC * WR * w).sum(1), (INC * w).sum(1)
    with np.errstate(invalid='ignore', divide='ignore'):
        point = 100 * num0 / den0
        bnum = np.array([(INC[:, ix] * WR[:, ix] * w[ix]).sum(1) for ix in boots])
        bden = np.array([(INC[:, ix] * w[ix]).sum(1) for ix in boots])
        brate = 100 * bnum / bden
    fields = {}
    for j, (name, sf, added) in enumerate(meta_rows):
        k, m = int((INC[j] & WR[j]).sum()), int(INC[j].sum())
        lo, hi = quant(brate[:, j]) if m else (None, None)
        fields[name] = {'wrong': k, 'n': m, 'raw_pct_and_95': list(wilson(k, m)),
                        'weighted_pct': None if den0[j] == 0 else round(float(point[j]), 1),
                        'weighted_95': None if lo is None else [round(lo, 1), round(hi, 1)],
                        'store_field': sf, 'added': added}

    coef = np.array([r['coef'] for r in rows])
    RV = np.array([[rev_vals(r['b'])[k] for r in rows] for k in KEYS])
    PV = np.array([[pipe_vals(r['p'])[k] for r in rows] for k in KEYS])
    des0, dif0 = (RV * coef).sum(1), (RV - PV).dot(coef)
    bdes = np.array([(RV[:, ix] * coef[ix]).sum(1) for ix in boots])
    bdif = np.array([(RV[:, ix] - PV[:, ix]).dot(coef[ix]) for ix in boots])
    lo, hi = int(0.025 * DRAWS), int(0.975 * DRAWS) - 1
    tot = np.array([totals[k] for k in KEYS])
    est = {'design': {}, 'difference': {}}
    for j, k in enumerate(KEYS):
        sd, sf_ = np.sort(bdes[:, j]), np.sort(bdif[:, j] + tot[j])
        est['design'][NAMES[k]] = [round(float(des0[j])), round(float(sd[lo])), round(float(sd[hi]))]
        est['difference'][NAMES[k]] = [round(float(tot[j] + dif0[j])), round(float(sf_[lo])), round(float(sf_[hi]))]
    est['_design_c_raw'] = float(des0[KEYS.index('c')])
    return fields, est, bdes[:, KEYS.index('c')]


def score_count(items, lead_total, boot_seed=SEED):

    st = {}
    for x in items:
        st.setdefault(x[0]['band'], []).append(x)

    def est(d):
        des = dif = 0.0
        for lst in d.values():
            N, n = lst[0][0]['stratum_size'], len(lst)
            des += N * sum(x[1] for x in lst) / n
            dif += N * sum(x[1] - x[2] for x in lst) / n
        return des, lead_total + dif
    cd, cf = est(st)
    raw_cf = cf
    rnd = random.Random(boot_seed)
    cbs = [est({k: [rnd.choice(v) for _ in v] for k, v in st.items()}) for _ in range(DRAWS)]
    dd, ff = sorted(x[0] for x in cbs), sorted(x[1] for x in cbs)
    lo, hi = int(0.025 * DRAWS), int(0.975 * DRAWS) - 1
    exact = sum(1 for x in items if x[1] == x[2])
    w20 = sum(1 for x in items if abs(x[1] - x[2]) <= max(1, 0.2 * x[1]))
    cnt = Counter(x[0]['band'] for x in items)
    wt = lambda x: x[0]['stratum_size'] / cnt[x[0]['band']]
    out = {'n': len(items), 'pipeline_lead_total_on_frame': round(lead_total),
           'design_estimate_lead_definition': [round(cd), round(dd[lo]), round(dd[hi])],
           'difference_estimate_lead_definition': [round(cf), round(ff[lo]), round(ff[hi])],
           'per_section_exact_match': list(wilson(exact, len(items))),
           'per_section_within_20pct_or_1': list(wilson(w20, len(items))),
           'weighted_ratio_reviewer_to_lead': round(sum(wt(x) * x[1] for x in items) / max(1e-9, sum(wt(x) * x[2] for x in items)), 3),
           'weighted_ratio_reviewer_to_D2': round(sum(wt(x) * x[1] for x in items) / max(1e-9, sum(wt(x) * max(1, x[3]) for x in items)), 3),
           'by_band': {b: {'N': v[0][0]['stratum_size'], 'n': len(v), 'reviewer_mean': round(sum(x[1] for x in v) / len(v), 2),
                           'store_lead_mean': round(sum(x[2] for x in v) / len(v), 2)} for b, v in st.items()}}
    out['_cf_raw'] = raw_cf
    return out, ff


def adjusted_lead(count_ff, main_bdes_c, cf_point, des_c_point, total_c):
    rr = random.Random(11)
    comb = sorted(rr.choice(count_ff) * rr.choice(list(main_bdes_c)) / total_c for _ in range(DRAWS))
    lo, hi = int(0.025 * DRAWS), int(0.975 * DRAWS) - 1
    return {'point': round(cf_point * des_c_point / total_c), 'low': round(comb[lo]), 'high': round(comb[hi])}


def verdict_breakdown(rows):
    out = {}
    for v in sorted({r['s']['verdict_stratum'] for r in rows}):
        sel = [r for r in rows if r['s']['verdict_stratum'] == v and r['b']['exposure'] != 'uncertain']
        k = sum(1 for r in sel if (r['b']['exposure'] == 'yes') != (r['p']['criminal_exposure'] == 'yes'))
        out[v] = {'wrong': k, 'n': len(sel), 'raw_pct_and_95': list(wilson(k, len(sel)))}
    return out


def totals_of(pipe):
    t = {k: 0.0 for k in KEYS}
    for p in pipe.values():
        v = pipe_vals(p)
        for k in KEYS:
            t[k] += v[k]
    return t


def run_stage(stage, core_dir=CORE_DIR, force_adapter=False, fake_conf=False):
    t0 = time.time()
    pipe, src = load_pipe(stage, core_dir, force_adapter)
    totals = totals_of(pipe)
    civil = load_civil()
    for c, p in pipe.items():
        p['_civil'] = civil[c]['civil_exposure'] if c in civil else None
    conf = load_confidence(core_dir) if not force_adapter else None
    if fake_conf:
        conf = {(c, f): 'settled' for c in pipe for f in STORE_FIELD.values() if f}
    frozen = json.loads(guard.FROZEN.read_text())
    seed = frozen['seed']
    test_main, dev_main = set(frozen['main_test']), set(frozen['main_dev'])
    test_cnt, dev_cnt = set(frozen['count_test']), set(frozen['count_dev'])
    out = {'stage': stage, 'store_source': src, 'built_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
           'split_seed': seed, 'draws': DRAWS, 'bootstrap_seed': SEED, 'store_columns': NEEDED,
           'pipeline_totals': {NAMES[k]: round(v) for k, v in totals.items()},
           'confidence': ('from section_confidence' if conf is not None else
                          'TODO: view section_confidence (node, field, status) not available; settled/probable/uncertain '
                          'accuracy not computed'),
           'civil_source': 'Civil table in the validation snapshot',
           'sets': {}}


    sample, meta, blind = load_main()
    calibrated_design(sample, meta)
    items = []
    skipped = []
    for sid in sorted(sample):
        s = sample[sid]
        if s['cfr_cite'] not in pipe:
            skipped.append(s['cfr_cite'])
            continue
        items.append((s, blind[sid], pipe[s['cfr_cite']]))
    out['skipped_not_in_store'] = skipped
    pop_v = meta['population_by_verdict']
    all_rows = build_rows(items, 'calibrated')
    cs, cr, cmeta = load_count()
    lead_total, frame_n = snapshot_frame_lead(pipe)
    citems = []
    for i, s in cs.items():
        if s['cfr_cite'] in pipe:
            p = pipe[s['cfr_cite']]
            citems.append((s, int(cr[i]['total']), int(fnum(p['prohib_r1_r5'])), int(fnum(p['distinct_prohibitions']))))

    def main_block(rows, mode, citem_sub, with_status):
        boots = bootstrap_idx(rows)
        fields, est, bdes_c = score_set(rows, boots, totals, conf, with_status)
        block = {'n_main': len(rows), 'weights': mode, 'fields': {k: v for k, v in fields.items() if ' || ' not in k},
                 'estimates': est, 'exposure_yes_vs_not_by_verdict': verdict_breakdown(rows)}
        if with_status:
            if conf is None:
                block['by_confidence'] = 'TODO: section_confidence not available yet; nothing computed'
            else:
                bc = {}
                for k, v in fields.items():
                    if ' || ' in k:
                        a, b = k.split(' || ')
                        bc.setdefault(a, {'all': fields[a]})[b] = v
                block['by_confidence'] = bc
        cb, ff = score_count(citem_sub, lead_total)
        cb['lead_total_adjusted_for_conduct_rule_set'] = adjusted_lead(ff, bdes_c, cb.pop('_cf_raw'), est.pop('_design_c_raw'), totals['c'])
        block['count_sample'] = cb
        return block

    test_items = [x for x in items if x[0]['cfr_cite'] in test_main]
    dev_items = [x for x in items if x[0]['cfr_cite'] in dev_main]
    out['sets']['TEST (validation half)'] = main_block(build_rows(test_items, 'verdict', pop_v), 'verdict-stratum reweighting',
                                                     [x for x in citems if x[0]['cfr_cite'] in test_cnt], True)
    out['sets']['DEV (validation half)'] = main_block(build_rows(dev_items, 'verdict', pop_v), 'verdict-stratum reweighting',
                                                    [x for x in citems if x[0]['cfr_cite'] in dev_cnt], True)
    out['sets']['ALL (DEV+TEST, reproduction)'] = main_block(all_rows, 'original validation weights', citems, False)

    for folder in sorted((BLIND / 'development').glob('*/')):
        sm, bl = load_old(folder)
        its = [(s, bl[sid], pipe[s['cfr_cite']]) for sid, s in sorted(sm.items()) if sid in bl and s['cfr_cite'] in pipe]
        rows = build_rows(its, 'plain')
        boots = bootstrap_idx(rows)
        fields, est, _ = score_set(rows, boots, totals)
        est.pop('_design_c_raw', None)
        out['sets'][f'DEV {folder.name}'] = {'n_main': len(rows), 'weights': 'sample strata and weights', 'note': 'development comparison sample',
                                      'fields': {k: v for k, v in fields.items() if v['n'] > 0}, 'estimates': est}
    out['seconds'] = round(time.time() - t0)
    return out


def flatten(d, prefix=''):
    if isinstance(d, dict):
        for k, v in d.items():
            yield from flatten(v, f'{prefix}{k}/')
    elif isinstance(d, (list, tuple)):
        for i, v in enumerate(d):
            yield from flatten(v, f'{prefix}{i}/')
    elif isinstance(d, (int, float)) and not isinstance(d, bool):
        yield prefix.rstrip('/'), d


def reproduction(out):

    pub = json.load(open(BLIND / 'work' / 'scores.json'))
    mine = out['sets']['ALL (DEV+TEST, reproduction)']
    want = {'error_rates': {k: {kk: vv for kk, vv in v.items() if kk in ('wrong', 'n', 'raw_pct_and_95', 'weighted_pct', 'weighted_95')}
                            for k, v in pub['error_rates'].items() if ' sections under' not in k},
            'design_estimates': pub['design_estimates'], 'difference_estimates': pub['difference_estimates'],
            'count_sample': {k: pub['count_sample'][k] for k in ('design_estimate_lead_definition', 'difference_estimate_lead_definition',
                                                                  'per_section_exact_match', 'per_section_within_20pct_or_1',
                                                                  'weighted_ratio_reviewer_to_lead', 'weighted_ratio_reviewer_to_D2')},
            'count_adjusted': pub['count_sample']['lead_total_adjusted_for_conduct_rule_set'],
            'pipeline_totals': pub['pipeline_totals']}
    have = {'error_rates': {k: {kk: vv for kk, vv in v.items() if kk in ('wrong', 'n', 'raw_pct_and_95', 'weighted_pct', 'weighted_95')}
                            for k, v in mine['fields'].items()},
            'design_estimates': mine['estimates']['design'], 'difference_estimates': mine['estimates']['difference'],
            'count_sample': {k: mine['count_sample'][k] for k in want['count_sample']},
            'count_adjusted': {k: mine['count_sample']['lead_total_adjusted_for_conduct_rule_set'][k] for k in ('point', 'low', 'high')},
            'pipeline_totals': out['pipeline_totals']}
    wf, hf = dict(flatten(want)), dict(flatten(have))

    diffs = {k: {'published': wf[k], 'here': hf.get(k)} for k in wf if k not in hf or abs(hf[k] - wf[k]) > 0.051}
    return {'compared_numbers': len(wf), 'identical_within_0.05': len(wf) - len(diffs), 'differences': diffs}


def fmt(f):
    if not f or not f.get('n'):
        return 'n/a'
    r = f['raw_pct_and_95']
    w = f['weighted_pct']
    ws = '' if w is None else f"; wtd {w} ({f['weighted_95'][0]} to {f['weighted_95'][1]})"
    return f"{f['wrong']}/{f['n']} = {r[0]} ({r[1]} to {r[2]}){ws}"


REPRO_NOTE = {
    'earlier': (
        'The original validation compared 400 sections. The earlier snapshot reproduces their scores. '
        'The difference estimates and population totals differ because other sections changed.'
    ),
    'current': (
        'Changes in conduct classifications affect the rule and prohibition scores. Exposure, mental state '
        'and class scores match the original validation. One section changed after the conduct correction.'
    ),
}


def write_report(outdir):
    outdir = Path(outdir)
    docs = {}
    for st in ('current', 'earlier'):
        f = outdir / REPORT_FILES[st]
        if f.exists():
            docs[st] = json.load(open(f))
    L = ['# Baseline: store accuracy on the frozen TEST half and on DEV', '',
         'The original validation and the conduct correction were scored against the frozen answers. A later correction changed '
         'one test label. The scoring records do not establish whether that correction used the frozen answer.', '',
         'Wrong rate = the store differs from the blind reviewer. Each cell: wrong/scored = raw % (Wilson 95%); wtd = weighted to '
         'the whole CFR (2,000-draw bootstrap 95%). Lower is better.', '']
    for st, d in docs.items():
        L += [f'## {st.title()} snapshot', '', f"Store source: {d['store_source']}. Built {d['built_utc']}. Split seed {d['split_seed']}. "
              f"Confidence: {d['confidence']}", '', 'Pipeline totals: ' + ', '.join(f'{k} {v:,}' for k, v in d['pipeline_totals'].items()), '']
        order = ['TEST (validation half)', 'DEV (validation half)', 'ALL (DEV+TEST, reproduction)'] + [k for k in d['sets'] if k.startswith('DEV f') or k.startswith('DEV r')]
        names = [k for k in d['sets'][order[0]]['fields']]
        L += ['| Field | ' + ' | '.join(f"{o} (n={d['sets'][o]['n_main']})" for o in order) + ' |', '|---|' + '---|' * len(order)]
        for nme in names:
            L.append(f'| {nme} | ' + ' | '.join(fmt(d['sets'][o]['fields'].get(nme)) for o in order) + ' |')
        L.append('')
        L += ['### Headline counts (difference estimator, 95% bootstrap) ', '', '| Count | ' + ' | '.join(order[:3]) + ' |', '|---|---|---|---|']
        for nme in d['sets'][order[0]]['estimates']['difference']:
            L.append(f'| {nme} | ' + ' | '.join('{:,} ({:,} to {:,})'.format(*d['sets'][o]['estimates']['difference'][nme]) for o in order[:3]) + ' |')
        L += ['', '### Count sample (prohibition lead count, rules 1 to 5)', '', '| | TEST | DEV | ALL |', '|---|---|---|---|']
        for key in ('n', 'design_estimate_lead_definition', 'difference_estimate_lead_definition', 'lead_total_adjusted_for_conduct_rule_set',
                    'per_section_exact_match', 'per_section_within_20pct_or_1', 'weighted_ratio_reviewer_to_lead'):
            L.append(f'| {key} | ' + ' | '.join(str(d['sets'][o]['count_sample'][key]) for o in order[:3]) + ' |')
        L += ['', '### Exposure yes-vs-not by verdict stratum (raw)', '', '| Verdict | TEST | DEV |', '|---|---|---|']
        for v in d['sets'][order[0]]['exposure_yes_vs_not_by_verdict']:
            L.append(f'| {v} | ' + ' | '.join('{wrong}/{n} = {raw_pct_and_95[0]}'.format(**d['sets'][o]['exposure_yes_vs_not_by_verdict'][v]) for o in order[:2]) + ' |')
        L += ['', '### TEST accuracy by confidence (settled vs all)', '']
        bc = d['sets'][order[0]].get('by_confidence')
        if isinstance(bc, str) or bc is None:
            L.append(f'{bc or "TODO"}')
        else:
            L += ['| Field | all | settled | probable | uncertain | no status |', '|---|---|---|---|---|---|']
            for nme, v in bc.items():
                L.append(f'| {nme} | ' + ' | '.join(fmt(v.get(x)) for x in ('all', 'settled', 'probable', 'uncertain', 'missing')) + ' |')
        L.append('')
        rep = d.get('reproduction')
        if rep:
            L += ['### Reproduction of the original scores on the full sample', '',
                  f"Compared {rep['compared_numbers']} numbers; identical within 0.05: {rep['identical_within_0.05']}; "
                  f"different: {len(rep['differences'])}.", '']
            groups = Counter(k.split('/')[0] + ('/' + k.split('/')[1] if k.startswith('error_rates') else '') for k in rep['differences'])
            L.append('Differences by group: ' + (', '.join(f'{g} ({c})' for g, c in sorted(groups.items())) or 'none') + '.')
            L.append('')
            L.append(REPRO_NOTE.get(st, ''))
            L.append('')
    atomic_write_text(outdir / 'baseline.md', '\n'.join(L))
    return outdir / 'baseline.md'


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--snapshot', choices=tuple(SNAPSHOT_FILES), default='current')
    ap.add_argument('--out', default=str(DEFAULT_OUT))
    ap.add_argument('--core', default=str(CORE_DIR), help='rules database file, or a store folder holding one (us.build.lib.database_path)')
    ap.add_argument('--adapter', action='store_true', help='ignore the core store and read the published files')
    ap.add_argument('--report', action='store_true', help='only rebuild baseline.md from baseline_*.json')
    ap.add_argument('--selftest-conf', action='store_true', help=argparse.SUPPRESS)
    a = ap.parse_args()
    problems = guard.run_guard()
    if problems:
        sys.exit('Scoring requires isolated answer keys')
    out_dir = Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    if a.report:
        print(write_report(out_dir))
        return
    snapshot = a.snapshot
    res = run_stage(snapshot, Path(a.core), a.adapter, a.selftest_conf)
    res['reproduction'] = reproduction(res)
    f = out_dir / REPORT_FILES[snapshot]
    atomic_write_text(f, json.dumps(res, indent=1))
    write_report(out_dir)
    t = res['sets']['TEST (validation half)']['fields']
    print(f'{snapshot} snapshot: wrote {f}')
    for k in ('exposure, yes vs not', 'conduct rule'):
        print(' TEST', k, fmt(t[k]))
    print(' reproduction:', res['reproduction']['identical_within_0.05'], 'of', res['reproduction']['compared_numbers'], 'numbers identical')


if __name__ == '__main__':
    main()
