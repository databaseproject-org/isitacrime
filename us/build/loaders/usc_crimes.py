"""Load classifications of criminal provisions in the U.S. Code."""


import argparse
from us.build.resources import connect
import collections
import json
import re
import sys
from pathlib import Path

from us.build.lib import ROOT, STAGING_DIR, refuse_live, write_typed

READS = ('statute-crime-screen-2026-10-17', 'statute-crime-reread-sol-2026-11-25', 'statute-crime-reread-sol-2026-12-03')
MODEL = {'haiku': 'Claude Haiku (version not recorded)', 'sonnet': 'Claude Sonnet (version not recorded)',
         'sol': 'GPT-6.2-Sol, reasoning effort low'}
NEW_IN_RELEASE = {'15:45g', '16:410llll', '16:410llll-1', '16:430h-15', '29:570'}
MS_WORDS = [('corrupt', 'corrupt'), ('malic', 'malicious'), ('willful', 'willful'), ('intent', 'intentional'), ('purpose', 'intentional'),
            ('fraudulent', 'intentional'), ('defraud', 'intentional'), ('knowing', 'knowing'), ('knowledge', 'knowing'), ('knows', 'knowing'),
            ('know', 'knowing'), ('reckless', 'reckless'), ('wanton', 'reckless'), ('negligen', 'negligent')]
MS_ORDER = ['none stated', 'negligent', 'reckless', 'knowing', 'intentional', 'willful', 'malicious', 'corrupt']
CITE = re.compile(r'^\s*(\d+[A-Za-z]?)\s*U\.?\s?S\.?\s?C\.?\s*(?:§+\s*)?(\d+[A-Za-z]*(?:-\d+[A-Za-z]*)*)')
FINE3571 = {'Class A felony': 250000, 'Class B felony': 250000, 'Class C felony': 250000, 'Class D felony': 250000, 'Class E felony': 250000,
            'Class A misdemeanor': 100000, 'Class B misdemeanor': 5000, 'Class C misdemeanor': 5000, 'infraction': 5000}


def ival(v):
    try:
        return int(float(v or 0))
    except (TypeError, ValueError):
        return 0


def klass(months, fine_only=False):


    if months >= 9999: return 'Class A felony'
    if months >= 300: return 'Class B felony'
    if months >= 120: return 'Class C felony'
    if months >= 60: return 'Class D felony'
    if months > 12: return 'Class E felony'
    if months > 6: return 'Class A misdemeanor'
    if months > 1: return 'Class B misdemeanor'
    if months == 1: return 'Class C misdemeanor'
    return 'infraction' if fine_only else None


def dollars(s):
    v = [int(x.replace(',', '')) for x in re.findall(r'\$\s?([\d,]{3,})', s or '')]
    return max(v) if v else None


def has_fine(o):
    return bool(dollars(o.get('fine'))) or 'under this title' in (o.get('fine') or '').lower()


def mental_state(words):


    got = set()
    for w in words or []:
        w = w.lower()
        for k, v in MS_WORDS:
            if k in w:
                got.add(v)
                break
    return max(got, key=MS_ORDER.index) if got else 'none stated'


def clean(v):
    if isinstance(v, str):
        v = re.sub(r'\s+', ' ', v).strip()
    return v or None


def build(component, statute_ids, activity_ids):
    comp = Path(component)
    answers, model_of, route = {}, {}, {}
    for rid in READS:
        d = comp / 'reads' / rid
        for line in open(d / 'answers.jsonl', encoding='utf-8'):
            if not line.strip():
                continue
            a = json.loads(line)
            sid = a.get('sid') or a['id']
            if rid == READS[0]:
                model_of[sid] = MODEL[a.get('chosen_reader') or 'haiku']
                route[sid] = 'penalty words' if a.get('pass') == 1 else 'named by a penalty section'
                a['review_status'] = a.get('status')
            else:
                if sid in answers and answers[sid]['_read'] == rid:
                    raise SystemExit(f'{sid} answered twice in {rid}')
                model_of[sid] = MODEL['sol']
                route.setdefault(sid, 'new section in release 119-142' if sid in NEW_IN_RELEASE else None)
                a['review_status'] = 'single read'
            a['_read'] = rid
            answers[sid] = a
    hand = json.load(open(comp / 'out/regulation_penalty_items.json', encoding='utf-8'))
    hand_keys = {(h['statute_id'], h['conduct']): h['reason'] for h in hand['items']}
    seen_hand = set()
    secs, items, bad = [], [], []
    for sid, a in sorted(answers.items()):
        t, n = sid.split(':', 1)
        statute_id = f'us:usc:{t}:{n}'
        if statute_id not in statute_ids:
            bad.append(f'{statute_id}: not a statute node')
        cc = a['creates_crime']
        if cc not in ('yes', 'penalty_only', 'no'):
            bad.append(f'{statute_id}: creates_crime {cc!r}')
        offs = a.get('offenses') or [] if cc == 'yes' else []
        months = max([ival(o.get('max_prison_months')) for o in offs] or [0])
        court_martial = t == '10' and any('court-martial' in ((o.get('max_prison') or '') + ' ' + (o.get('prison_quote') or '') + ' ' +
                                                              (a.get('crime_quote') or '')).lower() for o in offs)
        top = next((o for o in offs if ival(o.get('max_prison_months')) == months), {})
        fine_only = any(has_fine(o) for o in offs) and not court_martial and 'as provided' not in (top.get('max_prison') or '').lower()
        k = klass(months, fine_only) if offs else None
        stated = max([x for x in (dollars(o.get('fine')) for o in offs) if x] or [0]) or None
        pen = [clean(x) for x in (a.get('penalizes_sections') or []) if clean(x)]
        pen_ids = sorted({f'us:usc:{m.group(1)}:{m.group(2)}' for x in pen for m in [CITE.match(x)] if m} & statute_ids)
        act = (a.get('activity') or '').strip()
        rid = a['_read']
        secs.append({'statute_id': statute_id, 'creates_crime': cc, 'crime_quote': clean(a.get('crime_quote')),
                     'n_crimes_baker': ival(a.get('baker_count')) if cc == 'yes' else 0,
                     'n_acts': ival(a.get('finer_count')) if cc == 'yes' else 0, 'n_items': len(offs),
                     'max_prison_months': months if offs else None, 'offense_class': k,
                     'fine_stated_max_usd': float(stated) if stated else None,
                     'fine_max_individual_usd': float(max([x for x in (stated, FINE3571.get(k)) if x] or [0])) or None,
                     'penalized_statute_ids': pen_ids, 'penalized_printed': pen, 'is_regulation_penalty': bool(a.get('penalizes_regulations')),
                     'regulation_quote': clean(a.get('regulation_quote')),
                     'activity_id': f'us:activity:{act}' if act and f'us:activity:{act}' in activity_ids else None,
                     'confidence': clean(a.get('confidence')), 'review_status': a.get('review_status'), 'model': model_of[sid],
                     'screen_route': route.get(sid), 'reader_notes': clean(a.get('note')), 'read_id': rid, 'provenance_kind': 'model read + script'})
        for i, o in enumerate(offs, 1):
            m = ival(o.get('max_prison_months'))
            conduct = clean(o.get('conduct'))
            why = hand_keys.get((statute_id, conduct))
            if why:
                seen_hand.add((statute_id, conduct))
            items.append({'statute_id': statute_id, 'item_number': i, 'paragraph_printed': clean(o.get('label')), 'conduct': conduct,
                          'conduct_quote': clean(o.get('conduct_quote')), 'n_acts': ival(o.get('acts')),
                          'max_prison_printed': clean(o.get('max_prison')), 'max_prison_months': m,
                          'prison_quote': clean(o.get('prison_quote')),
                          'offense_class': klass(m, has_fine(o) and not court_martial and 'as provided' not in (o.get('max_prison') or '').lower()),
                          'fine_printed': clean(o.get('fine')), 'fine_quote': clean(o.get('fine_quote')),
                          'mental_state_words': [clean(x) for x in (o.get('mens_rea') or []) if clean(x)],
                          'mental_state': mental_state(o.get('mens_rea')), 'mental_state_quote': clean(o.get('mens_rea_quote')),
                          'is_counted': why is None, 'not_counted_reason': why, 'read_id': rid,
                          'provenance_kind': 'model read + script + hand fix' if why else 'model read + script'})
    missing = set(hand_keys) - seen_hand
    if missing:
        bad.append(f'hand list items not found: {sorted(missing)[:5]}')
    if bad:
        raise SystemExit('usc_crimes gate failed:\n  ' + '\n  '.join(bad[:30]))
    rep = {'read_ids': list(READS), 'sections': len(secs), 'by_answer': dict(collections.Counter(s['creates_crime'] for s in secs)),
           'items': len(items), 'items_counted': sum(i['is_counted'] for i in items),
           'n_crimes_baker': sum(s['n_crimes_baker'] for s in secs), 'n_acts_sections': sum(s['n_acts'] for s in secs),
           'n_acts_counted_items': sum(i['n_acts'] for i in items if i['is_counted']),
           'by_read': dict(collections.Counter(s['read_id'] for s in secs)), 'hand_items': len(hand_keys)}
    return secs, items, rep


def main():
    import duckdb
    ap = argparse.ArgumentParser()
    ap.add_argument('--component', required=True)
    ap.add_argument('--db', required=True, help='read-only rules database copy containing the statute identifiers')
    ap.add_argument('--reference-db', help='a copy of the reference database (activity ids); default: the --db folder\'s')
    ap.add_argument('--staging', default=str(STAGING_DIR))
    a = ap.parse_args()
    c = connect(str(refuse_live(Path(a.db), 'the rules database')), read_only=True)
    statute_ids = {r[0] for r in c.execute("select id from nodes where kind = 'statute'").fetchall()}
    ref = Path(a.reference_db) if a.reference_db else Path(a.db).parent / 'federal_reference.duckdb'
    r = connect(str(refuse_live(ref, 'the reference database')), read_only=True)
    activity_ids = {x[0] for x in r.execute("select activity_id from activities").fetchall()}
    secs, items, rep = build(a.component, statute_ids, activity_ids)
    out = Path(a.staging) / 'usc_crimes'
    out.mkdir(parents=True, exist_ok=True)
    write_typed(secs, 'statute_crime_sections', out / 'statute_crime_sections.parquet')
    write_typed(items, 'statute_crime_items', out / 'statute_crime_items.parquet')
    json.dump(rep, open(out / 'load_report.json', 'w'), indent=1)
    print(json.dumps(rep, indent=1))


if __name__ == '__main__':
    sys.exit(main())
