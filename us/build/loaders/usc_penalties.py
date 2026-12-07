"""Load U.S. Code penalties, offenses, targets and sentencing tiers."""


try:
    from us.build.atomic import atomic_open
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_open
import argparse
import collections
import json
import os
import re
from pathlib import Path

from us.build.lib import ROOT, write_typed

SRC = 'statutory penalty source records'
READ = {'astra': 'GPT-6-Astra statute read, 2026-11-06', 'opus': 'Claude Opus reread, 2026-11-06'}
REACH_READ = 'GPT-6-Astra reach read, 2026-11-06'
EXCERPT_READ = 'Claude Opus 5.5 reread of statutory excerpts and penalty provisions, 2026-11-08'

READ_ID = {'astra': 'statute-read-2026-11-06', 'opus': 'statute-reread-low-priority-2026-11-06',
           'excerpt': 'excerpt-reread-2026-11-08', 'reach': 'reach-read-2026-11-06', 'residue': 'residue-pass-2026-11-06',
           'open targets': 'open-target-decisions-2026-11-07', 'reread': 'applies-to-reread-2026-11-08',
           'first read': 'applies-to-first-read-2026-11-07', 'targeted reread': 'applies-to-reread-2026-11-15',
           'fix4': 'penalty-fix4-reread-2026-11-15', 'reach fix': 'penalty-reach-reread-2026-11-15'}
FIX4_READ = 'GPT-6-Astra reread of 40 statutory penalty sections using longer excerpts'
REACH_FIX_READ = 'GPT-6-Astra reread of the scope of 670 penalty tiers'
CROSSWALK_NOTE = 'penalty tier matched by offense and statutory paragraph'


USE_SCOPE_READINGS = True

APPLIES_READS = {
    'reread': {'file': f'{SRC}/applies_to_reread.json', 'reader': 'GPT-6-Astra', 'date': '2026-11-08',
               'what': 'applies-to reread (369 tiers in 82 packs; each limit with its kind, scope, quote and where the quote is from)'},


    'targeted reread': {'file': f'{SRC}/applies_to_targeted_reread.json', 'reader': 'GPT-6-Astra', 'date': '2026-11-15',
                        'what': 'applies-to targeted reread (174 tiers covering named places, posting, notice and emergency '
                                'conditions, jurisdiction clauses; each limit with its kind, scope, quote and where the quote is from)'},
    'first read': {'file': f'{SRC}/applies_to.json', 'date': '2026-11-07',
                   'reader': 'Model inferred to be GPT-6-Astra',
                   'what': 'applies-to first read (740 tiers in 61 packs; each limit a "kind: text" string)'},
}


def add_fixed_tiers(excerpt, fixes):

    adds = collections.defaultdict(list)
    for f in fixes:
        if f.get('add'):
            if f['add'].get('id') != f['tier']:
                raise SystemExit(f'corrections to the longer-excerpt reading: the added tier of {f["statute"]} must carry the id {f["tier"]}')
            adds[f['statute']].append(f['add'])
    if not adds:
        return excerpt
    out = dict(excerpt)
    for cite, ts in adds.items():
        if cite not in out:
            raise SystemExit(f'corrections to the longer-excerpt reading adds a tier to {cite}, a section the reread did not read')
        have = {t['id'] for t in out[cite]['answer'].get('tiers', [])}
        if have & {t['id'] for t in ts}:
            raise SystemExit(f'corrections to the longer-excerpt reading adds a tier {cite} already has')
        out[cite] = dict(out[cite], answer=dict(out[cite]['answer'], tiers=out[cite]['answer'].get('tiers', []) + ts))
    return out


def apply_limit_fixes(limits, fixes, tier_ids):

    meta = dict(read='hand fix', reader='hand reading of the statute text', source_file=f'{SRC}/corrections to the scope reading', read_id=None)
    n_set = n_add = n_drop = 0
    for f in fixes:
        tid = f['tier_id']
        if tid not in tier_ids:
            raise SystemExit(f'corrections to the scope reading names a tier the penalty map does not hold: {tid}')
        note = f'hand fix {f["date"]} ({SRC}/corrections to the scope reading): {f["why"]}'
        if f.get('set'):
            hit = [l for l in limits if l['tier_id'] == tid and all(l.get(k) == v for k, v in f['match'].items())]
            if len(hit) != 1:
                raise SystemExit(f'corrections to the scope reading: {len(hit)} limits of {tid} match {f["match"]} (one expected)')
            l = hit[0]
            l.update(f['set'])
            l['provenance_kind'] = l['provenance_kind'] + ' + hand fix' if 'hand fix' not in l['provenance_kind'] else l['provenance_kind']
            l['provenance'] = f"{l['provenance']}; {note} (set {', '.join(sorted(f['set']))})"
            n_set += 1
        if f.get('add'):
            limits.append(dict(f['add'], tier_id=tid, restates_authorization=False, read_date=f['date'], **meta,
                               **prov('hand fix', note)))
            n_add += 1
        if f.get('drop'):
            hit = [l for l in limits if l['tier_id'] == tid and all(l.get(k) == v for k, v in f['match'].items())]
            if len(hit) != 1:
                raise SystemExit(f'corrections to the scope reading: {len(hit)} limits of {tid} match {f["match"]} (one expected)')
            limits.remove(hit[0])
            n_drop += 1
    return {'limits set': n_set, 'limits added': n_add, 'limits dropped': n_drop}


def _norm(s):
    return re.sub(r'\s+', ' ', s or '').strip().lower()
NUM = {'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10}
UNIT_DAYS = {'year': 365, 'month': 30, 'day': 1}
TARGET_KIND = {'usc_section': 'statute', 'usc_act': 'statute', 'usc_unit': 'unit', 'usc_title': 'whole title',
               'regulations': 'regulation', 'instrument': 'instrument', 'body_of_law': 'body of law', 'treaty': 'treaty',
               'old_cite': 'old cite'}
ROUTE = {'usc_section': 'section', 'usc_act': 'act', 'usc_unit': 'unit', 'usc_title': 'title'}


def sid(cite):
    t, s = cite.split(' U.S.C. ', 1)
    return f'us:usc:{t}:{s}'


def term(text):

    t = (text or '').strip().lower()
    if not t:
        return None, False
    if re.search(r'\blife\b', t):
        return None, True
    m = re.fullmatch(r'(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+(year|month|day)s?'
                     r'(\s+and\s+(?:a|1|one)\s+day|\s+(\d+)\s+months?)?', t)
    if not m:
        return None, False
    n = int(m.group(1)) if m.group(1).isdigit() else NUM[m.group(1)]
    extra = 1 if (m.group(3) or '').strip().endswith('day') else (int(m.group(4)) * 30 if m.group(4) else 0)
    return n * UNIT_DAYS[m.group(2)] + extra, False


def dollars(text):
    m = re.fullmatch(r'(?:not more than |up to )?\$([\d,]+)', (text or '').strip())
    return int(m.group(1).replace(',', '')) if m else None


def txt(v):

    return ' | '.join(str(x) for x in v) if isinstance(v, list) else v


def _reads_by_tier(limits):
    out = collections.defaultdict(set)
    for l in limits:
        if l.get('read') in ('targeted reread', 'reread', 'first read'):
            out[l['tier_id']].add(l['read'])
    return out


def prov(kind, text):
    return {'provenance_kind': kind, 'provenance': text}


OFFENSE_FIELDS = ['mental_state', 'alternatives', 'further_intent', 'knowledge_of_law', 'purpose_required', 'also_willful']

GRADE_GROUPS = {'max_term': ['max_term', 'max_term_days', 'life_term', 'offense_class', 'offense_class_rule'],
                'min_term': ['min_term', 'min_term_days'], 'fine': ['fine', 'fine_max_dollars', 'fine_basis'], 'term_basis': ['term_basis']}
GRADE_FIELDS = [f for g in GRADE_GROUPS.values() for f in g]
NO_PRISON = re.compile(r'^(no imprisonment|none\b|fine only|probation)', re.I)
LETTER = re.compile(r'\bclass ([A-E]) (felony|misdemeanor)\b', re.I)


def offense_class(max_term, days, life, term_basis, classes):

    m = LETTER.search(term_basis or '')
    if m:
        return f'Class {m.group(1).upper()} {m.group(2).lower()}', "the section's own letter grade (term_basis)"
    t = (max_term or '').lower()
    if life or 'death' in t:
        return 'Class A felony', '18 U.S.C. 3559(a)(1): life or death'
    if days is not None:
        for c in classes:
            lo, hi = c['term_more_than_days'], c['term_up_to_days']
            if c['life_or_death']:
                continue
            if (lo is None or days > lo) and (hi is None or days <= hi):
                return c['offense_class'], '18 U.S.C. 3559(a) by the maximum term'
    if NO_PRISON.match(t):
        return 'infraction', '18 U.S.C. 3559(a)(9): no imprisonment authorized'
    return None, (f'no class: the maximum term is not a number ("{max_term}")' if max_term else 'no class: no maximum term')


def fine_basis(fine, dollars_):

    f = (fine or '').strip()
    if f == 'under title 18':
        return 'schedule'
    if dollars_ is not None:
        return 'amount'
    if 'title 18' in f:
        return 'schedule or amount'
    if not f or f.lower() in ('none stated', 'not stated'):
        return 'none stated'
    return 'as read'


def _k(v):
    return json.dumps(v, sort_keys=True, ensure_ascii=False)


def decompose(sections, tiers, steps, targets, schedule):


    classes = schedule['offense_classes']
    for t in tiers + steps:
        t['offense_class'], t['offense_class_rule'] = offense_class(t.get('max_term'), t.get('max_term_days'), t.get('life_term'),
                                                                    t.get('term_basis'), classes)
        t['fine_basis'] = fine_basis(t.get('fine'), t.get('fine_max_dollars'))
    by_sec = collections.defaultdict(list)
    for t in tiers:
        by_sec[t['statute_node']].append(t)
    steps_of = collections.defaultdict(list)
    for s_ in steps:
        steps_of[s_['tier_id']].append(s_)
    tg_of = collections.defaultdict(list)
    for x in targets:
        tg_of[x['tier_id']].append(x)
    tgk = ('target_id', 'tier_id', 'position', 'statute_node')
    sig = {t['tier_id']: _k([{k: v for k, v in x.items() if k not in tgk} for x in tg_of[t['tier_id']]]) for t in tiers}
    out = {'sections': [], 'offenses': [], 'grades': [], 'ladders': [], 'tiers': [], 'targets': []}
    lift = 'values every tier of the section shares lifted to the section by script (us.build.loaders.usc_penalties)'
    for sec in sections:
        st = sec['statute_node']
        ts = by_sec.get(st, [])
        row = dict(sec)
        shared = []
        if ts:
            for f in OFFENSE_FIELDS:
                if len({_k(t.get(f)) for t in ts}) == 1:
                    row[f] = ts[0].get(f)
                    shared.append(f)
            for fs in GRADE_GROUPS.values():
                if len({_k([t.get(f) for f in fs]) for t in ts}) == 1:
                    row.update({f: ts[0].get(f) for f in fs})
                    shared += fs
            if len({sig[t['tier_id']] for t in ts}) == 1:
                shared.append('targets')
            row['provenance'] += f'; {lift}'
        row['shared_fields'] = shared
        offenses, grades, ladders, off_rows, lad_rows = {}, {}, {}, {}, {}
        n_grade = 0
        for t in ts:
            okey = _k([None if f in shared else t.get(f) for f in OFFENSE_FIELDS] + [None if 'targets' in shared else sig[t['tier_id']]])
            if okey not in offenses:
                oid = f'{st}!offense:{len(offenses) + 1}'
                offenses[okey] = oid
                o = dict(offense_id=oid, statute_node=st, position=len(offenses), tier_count=0, provenance_kind=t['provenance_kind'], read_id=t.get('read_id'),
                         provenance=t['provenance'] + '; offense = the tiers of the section with the same mental state and the same reach (script)')
                o.update({f: (None if f in shared else t.get(f)) for f in OFFENSE_FIELDS})
                out['offenses'].append(o)
                off_rows[oid] = o
                if 'targets' not in shared:
                    for i, x in enumerate(tg_of[t['tier_id']], 1):
                        out['targets'].append(dict({k: v for k, v in x.items() if k not in tgk}, target_id=f'{oid}#{i}',
                                                   owner_level='offense', owner_id=oid, statute_node=st, position=i))
            oid = offenses[okey]
            off_rows[oid]['tier_count'] += 1
            gkey = _k([None if f in shared else t.get(f) for f in GRADE_FIELDS] + [t['provenance']])
            if gkey not in grades:
                n_grade += 1
                gid = f'{st}!grade:{n_grade}'
                grades[gkey] = gid
                g = dict(grade_id=gid, statute_node=st, grade_kind='base', provenance_kind=t['provenance_kind'], read_id=t.get('read_id'),
                         provenance=t['provenance'])
                g.update({f: (None if f in shared else t.get(f)) for f in GRADE_FIELDS})
                out['grades'].append(g)
            lid = None
            ss = steps_of.get(t['tier_id'], [])
            if ss:
                lkey = _k([{k: v for k, v in x.items() if k != 'tier_id'} for x in ss])
                if lkey not in ladders:
                    lid = f'{st}!ladder:{len(ladders) + 1}'
                    ladders[lkey] = lid
                    lr = dict(ladder_id=lid, statute_node=st, position=len(ladders), step_count=len(ss), tier_count=0,
                              provenance_kind=ss[0]['provenance_kind'], read_id=ss[0].get('read_id'),
                              provenance=ss[0]['provenance'] + '; ladder = steps read identically on every tier that uses it (script)')
                    out['ladders'].append(lr)
                    lad_rows[lid] = lr
                    for x in ss:
                        n_grade += 1
                        out['grades'].append(dict({f: x.get(f) for f in GRADE_FIELDS if f != 'term_basis'}, grade_id=f'{st}!grade:{n_grade}',
                                                  statute_node=st, grade_kind='step', ladder_id=lid, step=x['step'],
                                                  circumstance=x.get('circumstance'), condition=x.get('condition'), quote=x.get('quote'),
                                                  provenance_kind=x['provenance_kind'], read_id=x.get('read_id'),
                                                  provenance=x['provenance']))
                lid = ladders[lkey]
                lad_rows[lid]['tier_count'] += 1
            out['tiers'].append(dict(tier_id=t['tier_id'], statute_node=st, position=t['position'], cite=t['cite'], offense_id=oid,
                                     base_grade_id=grades[gkey], ladder_id=lid, paragraphs=t.get('paragraphs'), act_quote=t.get('act_quote'),
                                     term_quote=t.get('term_quote'), mental_state_quote=t.get('mental_state_quote'), pending=t.get('pending'),
                                     lower_rung_of=t.get('lower_rung_of'), lower_rung_of_tier=t.get('lower_rung_of_tier'),
                                     hand_fixed=t.get('hand_fixed'), reader=t.get('reader'), provenance_kind=t['provenance_kind'], read_id=t.get('read_id'),
                                     provenance=t['provenance']))
        if ts and 'targets' in shared:
            for i, x in enumerate(tg_of[ts[0]['tier_id']], 1):
                out['targets'].append(dict({k: v for k, v in x.items() if k not in tgk}, target_id=f'{st}#{i}', owner_level='section',
                                           owner_id=st, statute_node=st, position=i))
        row['offense_count'], row['grade_count'], row['ladder_count'] = len(offenses), n_grade, len(ladders)
        out['sections'].append(row)
    return out


NOW_KINDS = {'tier', 'step', 'enhancement', 'section', 'none'}
FATES = {'conduct punished elsewhere', 'enhancement', 'step of another tier', 'part of another tier', 'not a crime'}


def retire_hand(h, retire_ids, tier_node):

    rows = []
    gone = set(retire_ids)
    h['tiers'] = [t for t in h['tiers'] if t['tier_id'] not in gone]
    live_off = {t['offense_id'] for t in h['tiers']}
    live_grade = {t['base_grade_id'] for t in h['tiers']}
    stats = {t['statute_node'] for tid, f in retire_ids.items() for t in [{'statute_node': tid.split('!')[0]}]}
    drop_off = {o['offense_id'] for o in h['offenses'] if o['statute_node'] in stats and o['offense_id'] not in live_off}
    h['offenses'] = [o for o in h['offenses'] if o['offense_id'] not in drop_off]
    h['grades'] = [g for g in h['grades'] if not (g['statute_node'] in stats and g.get('grade_kind') == 'base' and g['grade_id'] not in live_grade)]
    h['targets'] = [x for x in h['targets'] if x.get('owner_id') not in drop_off]
    for o in h['offenses']:
        if o['statute_node'] in stats:
            o['tier_count'] = sum(1 for t in h['tiers'] if t['offense_id'] == o['offense_id'])
    for sec in h['sections']:
        if sec['statute_node'] in stats:
            sec['offense_count'] = sum(1 for o in h['offenses'] if o['statute_node'] == sec['statute_node'])
            sec['grade_count'] = sum(1 for g in h['grades'] if g['statute_node'] == sec['statute_node'])
            sec['tier_count'] = sum(1 for t in h['tiers'] if t['statute_node'] == sec['statute_node']) if 'tier_count' in sec else sec.get('tier_count')
    for tid, f in sorted(retire_ids.items()):
        r = f['retire']
        now = tier_node.get((f['statute'], r['now']))
        if not now:
            raise SystemExit(f"corrections from the statute: {f['tier']} retires to {r['now']}, not a tier of the map")
        rows.append(dict(tier_id=tid, statute_node=tid.split('!')[0], cite=f['tier'], read_id=None, fate=r['fate'], now_kind='tier', now_id=now,
                         why=f['why'], quote=f.get('quote'), quote_statute_id=tid.split('!')[0] if f.get('quote') else None,
                         target_quote=f.get('target_quote'), target_quote_statute_id=f.get('target_quote_statute_id', f.get('target_quote_from')),
                         **prov('hand fix', f"hand fix {f['date']} ({SRC}/corrections from the statute, retire: {f.get('source', '')})")))
    return rows


def retirement_rows(xwalk, tier_steps=None, enhancement_ids=None):


    rows, bad = [], []
    for cite, x in sorted(xwalk.items()):
        st = x['statute_node']
        own = {e['tier_id'] for e in x['tiers']}
        for r in x.get('retired', []):
            base = dict(tier_id=r['tier_id'], statute_node=st, cite=r['label'], read_id=READ_ID['excerpt'])
            hand = r.get('hand') or {}
            if r['successors']:
                for tid in r['successors']:
                    e = next((e for e in x['tiers'] if e['tier_id'] == tid), None)
                    by_hand = e is not None and r['label'] in e.get('mapped_by_hand', [])
                    if by_hand:
                        why = hand.get('why') or 'mapped by hand'
                    elif e is not None and r['label'] in e.get('folded_across_mental_state', []):
                        why = 'the reread tier covers its paragraphs under another act mental state or further intent (folded across mental state)'
                    else:
                        why = 'the reread tier lists it among its sources: its paragraphs overlap and the crime reads the same'
                    rows.append(dict(base, fate='successor tier', now_kind='tier', now_id=tid, why=why,
                                     quote=hand.get('quote_old') if by_hand else None, quote_statute_id=st if by_hand and hand.get('quote_old') else None,
                                     target_quote=hand.get('quote_new') if by_hand else None,
                                     target_quote_statute_id=st if by_hand and hand.get('quote_new') else None,
                                     **prov('hand fix' if by_hand else 'script',
                                            'Successor verified against the statute.' if by_hand else 'Shared statutory paragraphs identify the successor.')))
                continue
            now, fate = hand.get('now') or [], hand.get('fate')
            if not now or fate not in FATES:
                bad.append(f'{cite} {r["label"]}: no decision for this retired tier in the penalty crosswalk')
                continue
            for n in now:
                kind, target, step = n.get('kind'), n.get('target'), n.get('step')
                if kind not in NOW_KINDS or (kind == 'none') != (target is None) or (kind == 'step') != (step is not None):
                    bad.append(f'{cite} {r["label"]}: bad now entry {n}')
                    continue
                if tier_steps is not None and kind in ('tier', 'step') and target not in tier_steps:
                    bad.append(f'{cite} {r["label"]}: now names {target}, not a tier of the map')
                if tier_steps is not None and kind == 'step' and not 1 <= step <= tier_steps.get(target, 0):
                    bad.append(f'{cite} {r["label"]}: now names step {step} of {target}, which has {tier_steps.get(target)}')
                if enhancement_ids is not None and kind == 'enhancement' and target not in enhancement_ids:
                    bad.append(f'{cite} {r["label"]}: now names {target}, not an enhancement of the map')
                if kind == 'tier' and target in own:
                    bad.append(f'{cite} {r["label"]}: a tier of its own section is a successor, not a now entry')
                rows.append(dict(base, fate=fate, now_kind=kind, now_id=target, now_step=step, why=hand.get('why'),
                                 quote=n.get('quote'), quote_statute_id=n.get('quote_statute_id', n.get('quote_from')), target_quote=n.get('target_quote'),
                                 target_quote_statute_id=n.get('target_quote_statute_id', n.get('target_quote_from')),
                                 **prov('hand fix', 'The cited section explains where the retired offense is now covered.')))
    if bad:
        raise SystemExit('retired tiers: ' + '; '.join(bad))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', required=True)
    ap.add_argument('--staging', required=True)
    ap.add_argument('--penalty-crosswalk', type=Path, help='the penalty crosswalk, outside this release')
    a = ap.parse_args()
    src, out = Path(a.src), Path(a.staging) / 'usc_penalties'
    out.mkdir(parents=True, exist_ok=True)
    for old in ('nodes__tiers', 'facts__tiers', 'edges__reach'):
        p = out / f'{old}.parquet'
        if p.exists():
            p.unlink()
    def load(filename):
        try:
            return json.loads((src / filename).read_text(encoding='utf-8'))
        except FileNotFoundError:
            ap.error('This loader needs the original statutory penalty inputs, which are outside this release.')

    answers, reach, links = load('tiers.json'), load('reach.json'), load('enhancement_links.json')
    corrections = {r['section']: r for r in load('section_kind_corrections.json')['relabels']}
    hand = {(f['statute'], f['tier']): f for f in load('tier_manual_fixes.json')['fixes']}
    retire_ids = {}
    reread = load('applies_to_reread.json') if USE_SCOPE_READINGS else {}
    first = load('applies_to.json') if USE_SCOPE_READINGS else {}
    open_rows = collections.defaultdict(list)
    for r in load('open_targets.json'):
        open_rows[r['key']].append(r)

    reach_fix = load('reach_fixes.json') if (src / 'reach_fixes.json').exists() else {'replaces_tiers': [], 'rows': []}
    replaced = {t['tier_id'] for t in reach_fix['replaces_tiers']}
    open_fix = collections.defaultdict(list)
    if (src / 'open_targets_fixes.json').exists():
        for r in load('open_targets_fixes.json'):
            open_fix[r['key']].append(r)
    details = load('target_details.json')
    basis_fix = {(f['tier_node'], f['words']): f for f in load('basis_fixes.json')['fixes']}
    schedule = load('fine_schedule.json')

    excerpt = load('excerpt_reread.json') if (src / 'excerpt_reread.json').exists() else {}
    if excerpt and (a.penalty_crosswalk is None or not a.penalty_crosswalk.is_file()):
        ap.error('Longer-excerpt readings need the penalty crosswalk, which is outside this release.')
    xwalk = json.loads(a.penalty_crosswalk.read_text(encoding='utf-8'))['sections'] if excerpt else {}
    fixes_file = load('excerpt_reread_fixes.json') if excerpt else {}
    xfix = {(f['statute'], f['tier']): f for f in fixes_file.get('fixes', [])}

    excerpt = add_fixed_tiers(excerpt, fixes_file.get('fixes', []))
    skind = {f['statute']: f for f in fixes_file.get('section_kinds', [])}
    if set(excerpt) != set(xwalk):
        raise SystemExit('The penalty crosswalk and longer-excerpt readings must cover the same sections.')
    old_node = {}
    reach_dest, limit_dest = collections.defaultdict(list), collections.defaultdict(list)
    for cite, x in xwalk.items():
        for i, o in enumerate(answers[cite]['answer'].get('tiers', []), 1):
            old_node[(cite, o['id'])] = f"{x['statute_node']}!tier:{i}"
        for e in x['tiers']:
            for lab in e['reach_from']:
                reach_dest[old_node[(cite, lab)]].append(e['tier_id'])
            for lab in e['limits_from']:
                limit_dest[old_node[(cite, lab)]].append(e['tier_id'])
    reread_statutes = {x['statute_node'] for x in xwalk.values()}

    def dest_nodes(nid, kind='reach'):

        if nid.split('!')[0] not in reread_statutes:
            return [nid]
        return (reach_dest if kind == 'reach' else limit_dest).get(nid, [])

    sections, tiers, steps, enhs = [], [], [], []
    tier_node, tier_by_label = {}, collections.defaultdict(list)
    enh_node, enh_old = {}, {}
    for cite, r in sorted(answers.items()):
        if 'error' in r:
            continue
        statute = sid(cite)
        if cite in excerpt:
            r = excerpt[cite]
            ans, reader, rid = r['answer'], 'opus', READ_ID['excerpt']
            read_prov = f'model read: {EXCERPT_READ}, {SRC}/excerpt_reread.json'
            if r.get('read_id') == READ_ID['fix4']:
                reader, rid = 'astra', READ_ID['fix4']
                read_prov = f'model read: {FIX4_READ}'
            reason = ('excerpt reread 2026-11-08: the statute read of 2026-11-06 saw this section, or a section it points to for its '
                      'punishment, only in part ')
        else:
            ans, reader = r['answer'], r.get('reader', 'astra')
            rid = READ_ID[reader]
            read_prov = f'model read: {READ[reader]}, {SRC}/tiers.json'
            reason = r.get('reread') or ''
        c = corrections.get(cite)
        if c and (cite not in excerpt or ans.get('kind') == c['was']):

            kind, basis, ksrc = c['now'], c.get('basis', ''), 'residue pass correction'
            p = prov('model read', f'{read_prov}; classification from the GPT-6-Astra statutory penalty read of 2026-11-06')
        elif cite in excerpt and cite in skind and ans.get('kind') == skind[cite]['was']:
            sk = skind[cite]
            kind, basis, ksrc = sk['now'], sk['why'], 'reading decision'
            p = prov('model read + hand fix', f'{read_prov}; kind: {sk["kind"]} {sk["date"]} ({SRC}/corrections to the longer-excerpt reading, section_kinds): '
                                              f'"{sk["was"]}" read as "{sk["now"]}"')
        else:
            kind, basis, ksrc = ans.get('kind', ''), ans.get('why', ''), ('excerpt reread' if cite in excerpt else 'statute read')
            p = prov('model read', read_prov)
        n_tiers = sum(1 for t in ans.get('tiers', []) if not (cite in excerpt and xfix.get((cite, t['id']), {}).get('drop')))
        sections.append(dict(statute_node=statute, cite=cite, kind=kind, kind_basis=basis, kind_source=ksrc, reader_notes=ans.get('notes', ''),
                             reread_reason=reason, tier_count=n_tiers,
                             enhancement_count=len(ans.get('enhancements', [])), reader=reader, read_id=rid, **p))
        xs = xwalk.get(cite)
        xpos = {e['position']: e for e in xs['tiers']} if xs else {}
        for i, t in enumerate(ans.get('tiers', []), 1):
            if xs and xfix.get((cite, t['id']), {}).get('drop'):
                continue
            if xs:
                e = xpos.get(i)
                if not e or e['label'] != t['id']:
                    raise SystemExit(f'{cite}: the penalty crosswalk disagrees with longer-excerpt reading at tier {i}')
                nid = e['tier_id']
                f = xfix.get((cite, t['id']))
                if f:
                    t = dict(t, **f.get('set', {}))
                fixed = bool(f)
                added = bool(f and f.get('add'))
                what = 'tier added' if added else ', '.join(sorted(f.get('set', {}))) if f else ''
                tp = ('' if added else read_prov) + (f'{"" if added else "; "}{f["kind"]} {f["date"]} ({SRC}/corrections to the longer-excerpt reading: {what}): {f["why"]}' if f else '')
                tp += f'; {CROSSWALK_NOTE} ({e["match"]})'
            else:
                nid = f'{statute}!tier:{i}'
                fixed = (cite, t['id']) in hand and 'set' in hand[(cite, t['id'])]
                added = False
                tp = read_prov + (f'; hand fix 2026-11-07 ({SRC}/corrections from the statute: {", ".join(sorted(hand[(cite, t["id"])]["set"]))})'
                                  if fixed else '')
                if hand.get((cite, t['id']), {}).get('retire'):
                    retire_ids[nid] = hand[(cite, t['id'])]

            pk = 'hand fix' if added else 'model read + hand fix' if fixed else 'model read'
            trid = None if added else rid
            tier_node[(cite, t['id'])] = nid
            tier_by_label[t['id']].append(nid)
            mx, life = term(t.get('max_term'))
            mn, _ = term(t.get('min_term'))
            tiers.append(dict(tier_id=nid, statute_node=statute, position=i, cite=t['id'],
                              paragraphs=[x.strip() for x in (t.get('paragraphs') or '').split(',') if x.strip()],
                              act_quote=t.get('act_quote'), max_term=t.get('max_term'), max_term_days=mx, life_term=life,
                              min_term=t.get('min_term'), min_term_days=mn, fine=t.get('fine'), fine_max_dollars=dollars(t.get('fine')),
                              fine_under_title_18=t.get('fine') == 'under title 18', term_basis=t.get('term_basis'),
                              term_quote=t.get('term_quote'), mental_state=t.get('act'), alternatives=t.get('alternatives') or [],
                              further_intent=t.get('further_intent'), knowledge_of_law=t.get('knowledge_of_law'),
                              also_willful=bool(t.get('also_willful')), purpose_required=t.get('purpose_required'),
                              mental_state_quote=t.get('mental_state_quote'), pending=t.get('pending'),
                              lower_rung_of=t.get('lower_rung_of'), step_count=len(t.get('steps') or []), hand_fixed=fixed,
                              reader=None if added else reader, read_id=trid, **prov(pk, tp)))
            for j, s in enumerate(t.get('steps') or [], 1):
                mx, life = term(s.get('max_term'))
                mn, _ = term(s.get('min_term'))
                steps.append(dict(tier_id=nid, step=j, circumstance=s.get('circumstance'), condition=s.get('condition'),
                                  max_term=s.get('max_term'), max_term_days=mx, life_term=life, min_term=s.get('min_term'),
                                  min_term_days=mn, fine=s.get('fine'), fine_max_dollars=dollars(s.get('fine')), quote=s.get('quote'),
                                  read_id=trid, **prov(pk, tp)))
        for i, e in enumerate(ans.get('enhancements', []), 1):
            if xs:
                xe = xs['enhancements'][i - 1]
                nid = xe['enhancement_id']
                if xe['keeps_id_of']:
                    enh_old[(cite, xe['keeps_id_of'])] = nid
            else:
                nid = f'{statute}!enhancement:{i}'
            enh_node[(cite, e.get('id') or cite)] = nid
            enhs.append(dict(enhancement_id=nid, statute_node=statute, position=i, cite=e.get('id') or cite, quote=e.get('quote'),
                             applies_to=e.get('applies_to'), condition=e.get('condition'), effect=e.get('effect'), reader=reader,
                             read_id=rid, **prov('model read', read_prov)))

    by_cite = {(t['statute_node'], t['cite']): t['tier_id'] for t in tiers}
    for t in tiers:
        if t['lower_rung_of']:
            t['lower_rung_of_tier'] = by_cite.get((t['statute_node'], t['lower_rung_of']))


    subsec = {(d['tier_node'], d['target'], d['words']): d for d in details['subsections']}
    flags = collections.defaultdict(list)
    for f in details['flags']:
        flags[(f['tier_node'], f['words'])].append(f['flag'])
    targets, pos = [], collections.Counter()

    carry = {'reach rows dropped': [], 'residue links dropped': [], 'limits dropped': [], 'enhancement links dropped': [],
             'reach rows carried': 0, 'limits carried': 0, 'reach rows replaced by the reach reread of 11/15': 0,
             'residue links replaced by the reach reread of 11/15': 0}

    def add(tier, statute, row):
        pos[tier] += 1
        row.update(target_id=f'{tier}#{pos[tier]}', tier_id=tier, statute_node=statute, position=pos[tier])
        targets.append(row)

    for r in reach:
        if r['tier'].endswith('(residue link)'):
            continue
        if r['statute'] in excerpt:

            nid = old_node.get((r['statute'], r['tier']))
            if not nid:
                raise SystemExit(f'reach row for an unknown tier: {r["statute"]} / {r["tier"]}')
            dests = dest_nodes(nid)
            if not dests:
                carry['reach rows dropped'].append({'old_tier': nid, 'label': r['tier'], 'kind': r['kind'], 'words': r.get('words'),
                                                    'target': r['target'] if isinstance(r['target'], str) else json.dumps(r['target'])})
        else:
            nid = tier_node.get((r['statute'], r['tier']))
            if not nid:
                raise SystemExit(f'reach row for an unknown tier: {r["statute"]} / {r["tier"]}')
            dests = [nid]
        if replaced and dests:
            kept = [d for d in dests if d not in replaced]
            carry['reach rows replaced by the reach reread of 11/15'] += len(dests) - len(kept)
            if not kept:

                key = f"{r['tier']}|{r['kind']}|{r['words']}"
                if r['kind'] not in ('usc_section', 'usc_unit', 'usc_title', 'usc_act') and open_rows.get(key):
                    open_rows[key].pop(0)
                continue
            dests = kept
        st = sid(r['statute'])
        k = r['kind']
        rb = r.get('resolved_by', '')
        if rb.startswith('manual fix'):
            pk, pt = 'hand fix', f'hand fix 2026-11-06 (statutory reach corrections) on the {REACH_READ}'
        elif rb.startswith('residue pass'):
            pk, pt = 'model read', f'model read: GPT-6-Astra statutory penalty analysis, 2026-11-06, on the {REACH_READ}'
        else:
            pk, pt = 'model read', f'model read: {REACH_READ}, {SRC}/reach.json; tree ids by script (the statutory penalty analysis; resolved_by names the rule)'
        base = dict(target_kind=TARGET_KIND.get(k, k), route=ROUTE.get(k), subject_words=r.get('words'), role=r.get('role'),
                    resolved_by=rb, quote=r.get('quote'), scope_basis=None,
                    read_id=READ_ID['residue'] if rb.startswith('residue pass') else READ_ID['reach'], **prov(pk, pt))

        def put(row):
            for d in dests:
                x = dict(row)
                if r['statute'] in excerpt:
                    x['provenance'] += f'; {CROSSWALK_NOTE}'
                    carry['reach rows carried'] += 1
                add(d, st, x)
        if k in ('usc_section', 'usc_unit', 'usc_title'):
            row = dict(base, target_node=r['target'])
            d = subsec.get((nid, r['target'], r.get('words')))
            if d:
                row.update(subsection=d['subsection'], target_paragraph=d['paragraph'])
                row['provenance'] += '; subsection by script (target_details.py: the quote names the section with this designator)'
            put(row)
        elif k == 'usc_act':
            for s_ in r['target']:
                put(dict(base, target_node=s_, target_text=r['words']))
        else:
            row = dict(base, target_text=r['target'] if isinstance(r['target'], str) else json.dumps(r['target']),
                       issued_under=r.get('basis') or ([r['basis_title']] if r.get('basis_title') else []),
                       issued_under_rule=('the whole title, not expanded' if r.get('basis_title') else (rb if r.get('basis') else None)))
            key = f"{r['tier']}|{k}|{r['words']}"
            ops = open_rows.get(key)
            if ops:
                o = ops.pop(0)
                model = o.get('model')
                row.update(instrument_class=o['instrument_class'], cfr_map=o.get('cfr_map'), issuing_officer=o.get('officer'),
                           issuing_agencies=o.get('agencies') or [], officer_rule=o.get('officer_rule'),
                           officer_definition_node=o.get('definition_node'), officer_definition_quote=o.get('definition_quote'),
                           cfr_chapters=o.get('cfr_chapters') or [], open_group=o['group'], other_kind=o.get('other_kind'),
                           confidence=o.get('confidence'))
                if o.get('issued_under'):
                    row.update(issued_under=o['issued_under'], issued_under_rule=o.get('issued_under_rule'))
                how = (f'model decision: {model} (model_decisions.json), the officer and agency' if model
                       else 'script: the statutory penalty analysis, 2026-11-07 (rules in officer_rule, issued_under_rule, instrument_class)')
                row['provenance_kind'] = 'model read + model decision' if model else 'model read + script'
                row['provenance'] += f'; open target resolved: {how}'
            bf = basis_fix.get((nid, r.get('words')))
            if bf and k == 'regulations':
                row.update(issued_under=bf['after'], issued_under_subsection=bf.get('subsection'), issued_under_rule=bf['rule'])
                row['provenance_kind'] = 'model read + script'
                row['provenance'] += (f'; issued_under corrected by script (fix_this_section.py, 2026-11-07: {bf["rule"]}; before, '
                                      f'{bf["before_count"]} sections by the rule "{bf["before_rule"]}")')
            else:
                fl = flags.get((nid, r.get('words')))
                if fl:
                    row['flags'] = fl
            put(row)
    for link in details['residue_links']:
        for old in link['tier_nodes']:
            dests = dest_nodes(old)
            if replaced:
                carry['residue links replaced by the reach reread of 11/15'] += sum(d in replaced for d in dests)
                dests = [d for d in dests if d not in replaced]
            if not dests:
                carry['residue links dropped'].append({'old_tier': old, 'target': link['target']})
            for nid in dests:
                row = dict(target_kind='statute', route='residue', target_node=link['target'], subject_words=link['target'], role='conduct',
                           resolved_by=link['resolved_by'], quote=link['quote'], confidence=link['confidence'], read_id=READ_ID['residue'],
                           **prov('model read + script', 'model read: GPT-6-Astra statutory penalty analysis, 2026-11-06; '
                                  f'tier by script (target_details.py: {link["rule"]})'))
                if old.split('!')[0] in reread_statutes:
                    row['provenance'] += f'; {CROSSWALK_NOTE}'
                add(nid, sid(link['statute']), row)

    tier_ids_all = {t['tier_id'] for t in tiers}
    for r in reach_fix['rows']:
        tid, st, k, rb = r['tier_id'], sid(r['statute']), r['kind'], r.get('resolved_by', '')
        if tid not in tier_ids_all:
            raise SystemExit(f'The supplied reach corrections refer to an unknown penalty tier: {tid}')
        base = dict(target_kind=TARGET_KIND.get(k, k), route=ROUTE.get(k), subject_words=r.get('words'), role=r.get('role'),
                    resolved_by=rb, quote=r.get('quote'), scope_basis=None, read_id=READ_ID['reach fix'],
                    **prov('model read', f'model read: {REACH_FIX_READ}, {SRC}/reach_fixes.json; tree ids by script '
                                         f'(reach_resolve.py with fix 3\'s Act rule; resolved_by names the rule); quote check: {r.get("quote_in_tier")}'))
        if k in ('usc_section', 'usc_unit', 'usc_title'):
            add(tid, st, dict(base, target_node=r['target']))
        elif k == 'usc_act':
            for s_ in r['target']:
                add(tid, st, dict(base, target_node=s_, target_text=r['words']))
        else:
            row = dict(base, target_text=r['target'] if isinstance(r['target'], str) else json.dumps(r['target']),
                       issued_under=r.get('basis') or ([r['basis_title']] if r.get('basis_title') else []),
                       issued_under_rule=('the whole title, not expanded' if r.get('basis_title') else (rb if r.get('basis') else None)))
            ops = open_fix.get(f"{tid}|{k}|{r['words']}")
            if ops:
                o = ops.pop(0)
                row.update(instrument_class=o['instrument_class'], cfr_map=o.get('cfr_map'), issuing_officer=o.get('officer'),
                           issuing_agencies=o.get('agencies') or [], officer_rule=o.get('officer_rule'),
                           officer_definition_node=o.get('definition_node'), officer_definition_quote=o.get('definition_quote'),
                           cfr_chapters=o.get('cfr_chapters') or [], open_group=o['group'], other_kind=o.get('other_kind'),
                           confidence=o.get('confidence'))
                if o.get('issued_under'):
                    row.update(issued_under=o['issued_under'], issued_under_rule=o.get('issued_under_rule'))
                row['provenance_kind'] = 'model read + script'
                row['provenance'] += ('; open target resolved: follow-up reading identified the issuing authority')
            add(tid, st, row)
    left = sum(len(v) for v in open_rows.values())
    if left:
        raise SystemExit(f'{left} open-target rows matched no reach row')


    limits = []
    tier_ids = {t['tier_id'] for t in tiers}


    auth_quotes = collections.defaultdict(list)
    for x in targets:
        if x.get('role') == 'authorization' and _norm(x.get('quote')):
            auth_quotes[x['tier_id']].append(_norm(x['quote']))

    def restates(tid, kind, quote):
        q = _norm(quote)
        return kind == 'excludes' and bool(q) and any(a in q or q in a for a in auth_quotes.get(tid, ()))

    def read_rows(name, packs, skip=(), identity_ids=False):
        R = APPLIES_READS[name]
        base = f"model read: {R['what']}, {R['reader']}, {R['date']}, {R['file']}"
        if name == 'first read':
            base += '; kept for this tier because the reread of 2026-11-08 did not read it'
        meta = dict(read=name, reader=R['reader'], read_date=R['date'], source_file=R['file'], read_id=READ_ID[name])
        seen = set()
        old_ids = set(old_node.values())

        def put(row, old):
            dests = [old] if identity_ids else dest_nodes(old, 'limits')
            if not dests:
                carry['limits dropped'].append({'old_tier': old, 'read': name, 'limit_kind': row['limit_kind'], 'limit_text': row.get('limit_text')})
            for d in dests:
                x = dict(row, tier_id=d)
                if old.split('!')[0] in reread_statutes and not identity_ids:
                    x['provenance'] += f'; {CROSSWALK_NOTE}, from {old}'
                    carry['limits carried'] += 1
                limits.append(x)
        for pack in packs.values():
            if 'error' in pack:
                raise SystemExit(f'The supplied penalty scope answers report an error in {R["file"]}: {pack["error"]}')
            for t in pack['answer'].get('tiers', []):
                nid = t['tier_id']
                if nid in skip:
                    continue
                if nid not in tier_ids and nid not in old_ids:
                    raise SystemExit(f'{R["file"]} reads a tier the penalty map does not hold: {nid}')
                if nid in seen:
                    raise SystemExit(f'{R["file"]} reads tier {nid} twice')
                seen.add(nid)
                notes = txt(t.get('notes'))
                if not t['applies_to']:
                    put(dict(tier_id=nid, limit_kind='none', quote=txt(t.get('quote')), notes=notes, restates_authorization=False,
                             **meta, **prov('model read', base)), nid)
                for e in t['applies_to']:
                    if isinstance(e, dict):
                        row = dict(tier_id=nid, limit_kind=e['kind'], limit_text=e.get('limit'), covers=e.get('covers'), quote=txt(e.get('quote')),
                                   quote_from=e.get('quote_from'), defined_as=e.get('defined_as'), definition_cite=e.get('definition_cite'),
                                   notes=notes)
                    else:
                        kind, _, rest = e.partition(':')
                        row = dict(tier_id=nid, limit_kind=kind.strip(), limit_text=rest.strip(), quote=txt(t.get('quote')), notes=notes)
                    rr = nid.split('!')[0] in reread_statutes and not identity_ids
                    dests_ = [nid] if identity_ids else dest_nodes(nid, 'limits')
                    if rr and not dests_:
                        carry['limits dropped'].append({'old_tier': nid, 'read': name, 'limit_kind': row['limit_kind'],
                                                        'limit_text': row.get('limit_text')})
                    for d in dests_:
                        flag = restates(d, row['limit_kind'], row['quote'])
                        p = prov('model read + script', base + '; restates_authorization by script (us.build.loaders.usc_penalties: the quote '
                                 'matches a quote the reach read gives the role authorization on this tier)') if flag else prov('model read', base)
                        x = dict(row, tier_id=d, restates_authorization=flag, **meta, **p)
                        if rr:
                            x['provenance'] += f'; {CROSSWALK_NOTE}, from {nid}'
                            carry['limits carried'] += 1
                        limits.append(x)
        return seen

    if USE_SCOPE_READINGS:
        targeted = load('applies_to_targeted_reread.json') if (src / 'applies_to_targeted_reread.json').exists() else {}
        r3_tiers = read_rows('targeted reread', targeted, identity_ids=True) if targeted else set()
        reread_tiers = read_rows('reread', reread, skip=r3_tiers)
        first_tiers = read_rows('first read', first, skip=reread_tiers | r3_tiers)
        print(json.dumps({'applies_to_tiers': {'reread': len(reread_tiers), 'first read kept': len(first_tiers),
                                               'first read replaced': sum(1 for p in first.values() for t in p['answer'].get('tiers', [])
                                                                          if t['tier_id'] in reread_tiers)}}))
    for t in targets:
        m = re.search(r'\bless ([^,;]+)', t.get('resolved_by') or '')
        if m and t['target_kind'] == 'regulation':
            limits.append(dict(tier_id=t['tier_id'], limit_kind='excludes', limit_text=m.group(1).strip(), quote=t.get('quote'),
                               restates_authorization=False, read='reach read', reader='GPT-6-Astra',
                               read_date='2026-11-06', source_file=f'{SRC}/reach.json', read_id=READ_ID['reach'],
                               **prov('script', 'script: the statutory penalty analysis (sections in an "except" clause are taken out of '
                                                'the regulation basis), on the ' + REACH_READ)))


    by_tier = _reads_by_tier(limits)
    t3 = {tid for tid, rs in by_tier.items() if 'targeted reread' in rs and rs - {'targeted reread'}}
    if t3:
        carry['limits dropped'] += [{'tier': l['tier_id'], 'read': l.get('read'), 'limit_kind': l['limit_kind'], 'limit_text': l.get('limit_text'),
                                     'why': 'the tier took limits of the targeted reread of 2026-11-15'}
                                    for l in limits if l['tier_id'] in t3 and l.get('read') in ('reread', 'first read')]
        limits[:] = [l for l in limits if not (l['tier_id'] in t3 and l.get('read') in ('reread', 'first read'))]
    both = {tid for tid, rs in _reads_by_tier(limits).items() if {'reread', 'first read'} <= rs}
    if both:
        carry['limits dropped'] += [{'tier': l['tier_id'], 'read': 'first read', 'limit_kind': l['limit_kind'], 'limit_text': l.get('limit_text'),
                                     'why': 'the tier also took limits of the reread of 2026-11-08'}
                                    for l in limits if l['tier_id'] in both and l.get('read') == 'first read']
        limits[:] = [l for l in limits if not (l['tier_id'] in both and l.get('read') == 'first read')]
    dedup, kept = set(), []
    for l in limits:
        k_ = (l['tier_id'], l.get('read'), l['limit_kind'], l.get('limit_text'), l.get('quote'), l.get('covers'))
        if k_ in dedup:
            continue
        dedup.add(k_)
        kept.append(l)
    limits[:] = kept
    if (src / 'applies_to_fixes.json').exists():
        print(json.dumps({'applies_to_fixes': apply_limit_fixes(limits, load('applies_to_fixes.json')['fixes'], tier_ids)}))
    n = collections.Counter()
    for l in limits:
        n[l['tier_id']] += 1
        l['limit_id'] = f"{l['tier_id']}#limit:{n[l['tier_id']]}"


    raises, seen, relinked = [], set(), set()
    enh_now = {(cite, e['label']): e.get('now_tiers') or [] for cite, x in xwalk.items() for e in x['enhancements_retired']}
    carry['enhancement links relinked as reach'] = 0
    carry['retired enhancement links'] = collections.Counter()
    carry['enhancement links absorbed as steps of their own section'] = 0
    for l in links:

        en = enh_old.get((l['section'], l['enhancement'])) if l['section'] in excerpt else enh_node.get((l['section'], l['enhancement']))
        if not en:
            if l['section'] in excerpt:
                now = enh_now.get((l['section'], l['enhancement'])) or []
                tsec = l['tier'].split('(')[0].split(' clause')[0].split(' sentence')[0] if l['kind'] == 'tier' else None
                if now and tsec:
                    cat = 'absorbed as steps' if all(sid(tsec) == n_.split('!')[0] for n_ in now) else 'relinked as reach'
                    carry['retired enhancement links'][cat] += 1


                    for nid in now:
                        k = (nid, sid(tsec))
                        if sid(tsec) == nid.split('!')[0]:


                            carry['enhancement links absorbed as steps of their own section'] += 1 if k not in relinked else 0
                            relinked.add(k)
                            continue
                        if k in relinked:
                            continue
                        relinked.add(k)
                        add(nid, nid.split('!')[0], dict(
                                target_kind='statute', route='former enhancement', target_node=sid(tsec), subject_words=tsec, role='conduct',
                                resolved_by=f"enhancement link of the statute read ({l['enhancement']} raised {l['tier']}: {l['via']}), carried to "
                                            'the tier the excerpt reread reads in its place', quote=l.get('quote'), read_id=READ_ID['excerpt'],
                                **prov('model read + script', f'script: the statutory penalty analysis, 2026-11-06 ({SRC}/enhancement_links.json); '
                                       f'{CROSSWALK_NOTE} (now_tiers of the retired enhancement {l["enhancement"]})')))
                        carry['enhancement links relinked as reach'] += 1
                    continue
                carry['retired enhancement links']['dropped'] += 1
                carry['enhancement links dropped'].append({'enhancement': l['enhancement'], 'tier': l.get('tier') or l.get('via'),
                                                           'why': 'enhancement retired; ' + ('no reread tier reads it' if not now else 'a scope link, not carried')})
            continue
        rid = READ_ID['excerpt'] if l['section'] in excerpt else READ_ID[answers[l['section']].get('reader', 'astra')]
        p = prov('script', f'script: the statutory penalty analysis, 2026-11-06 ({SRC}/enhancement_links.json), rule: {l["via"]}'
                 + (f'; {CROSSWALK_NOTE}' if l['section'] in excerpt else ''))
        if l['kind'] == 'tier':
            tsec = l['tier'].split('(')[0].split(' clause')[0].split(' sentence')[0]
            if tsec in excerpt:
                old = old_node.get((tsec, l['tier']))
                tns = dest_nodes(old) if old else []
                if not tns:
                    carry['enhancement links dropped'].append({'enhancement': l['enhancement'], 'tier': l['tier'], 'why': 'raised tier retired'})
                p = dict(p, provenance=p['provenance'] + f'; raised tier {CROSSWALK_NOTE}')
            else:
                cands = tier_by_label.get(l['tier'], [])

                tn = next((c for c in cands if c.startswith(sid(tsec) + '!')), cands[0] if cands else None)
                tns = [tn] if tn else []
            for tn in tns:
                k = (en, tn, 'named' if 'named' in l['via'] else 'reach')
                if k in seen:
                    continue
                seen.add(k)
                raises.append(dict(enhancement_id=en, tier_id=tn, route=k[2], via=l['via'], quote=l.get('quote'), read_id=rid, **p))
        else:
            raises.append(dict(enhancement_id=en, scope=l['via'], route='scope', via=l.get('applies_to'), quote=l.get('quote'), read_id=rid, **p))
    if os.environ.get('EXCERPT_CARRY_REPORT'):
        json.dump(carry, atomic_open(os.environ['EXCERPT_CARRY_REPORT'], 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    print(json.dumps({'excerpt_reread_carry': {k: (len(v) if isinstance(v, list) else v) for k, v in carry.items()}}))

    retired = retirement_rows(xwalk, tier_steps={t['tier_id']: t['step_count'] for t in tiers},
                              enhancement_ids={e['enhancement_id'] for e in enhs})
    h = decompose(sections, tiers, steps, targets, schedule)


    if (src / 'target_overrides.json').exists():
        from us.build.loaders.target_overrides import apply_target_overrides
        had_shared = {r['owner_id'] for r in h['targets'] if r['owner_level'] == 'section'}
        h['targets'] = apply_target_overrides(h['targets'], load('target_overrides.json'))
        shared_owners = {r['owner_id'] for r in h['targets'] if r['owner_level'] == 'section'}
        for section in h['sections']:
            if section['statute_node'] in had_shared - shared_owners:
                section['shared_fields'] = [f for f in section['shared_fields'] if f != 'targets']
    if retire_ids:
        retired += retire_hand(h, retire_ids, tier_node)

        print(json.dumps({'limits of retired tiers dropped': sum(1 for l in limits if l['tier_id'] in retire_ids)}))
        limits[:] = [l for l in limits if l['tier_id'] not in retire_ids]


    fact_rungs = []
    if (src / 'fact_keyed_ladders.json').exists():
        n_steps = {t['tier_id']: t['step_count'] for t in tiers}
        for r in load('fact_keyed_ladders.json')['tiers']:
            tid = tier_node.get((r['cite'], r['tier']))
            if tid is None:
                raise SystemExit(f"penalty alternatives keyed to a specific fact names a tier the map does not hold: {r['cite']} {r['tier']} (rerun the statutory penalty analysis)")
            for g in r['rungs']:
                if g['step'] > n_steps.get(tid, 0):
                    raise SystemExit(f"penalty alternatives keyed to a specific fact: {tid} has no step {g['step']} (rerun the statutory penalty analysis)")
                fact_rungs.append(dict(tier_id=tid, rung_step=g['step'], fact_kind=g['fact_kind'], deciding_fact=g['deciding_fact'],
                                       quote=g['quote'], rule=r['rule'], provenance_kind=r['provenance_kind'], provenance=r['provenance'],
                                       read_id=None))
    counts = {}
    for name, rows in (('penalty_sections', h['sections']), ('penalty_offenses', h['offenses']), ('penalty_grades', h['grades']),
                       ('penalty_ladders', h['ladders']), ('penalty_tiers', h['tiers']), ('penalty_targets', h['targets']),
                       ('penalty_limits', limits), ('penalty_enhancements', enhs), ('penalty_raises', raises),
                       ('penalty_tier_retirements', retired), ('penalty_fact_rungs', fact_rungs),
                       ('penalty_offense_classes', schedule['offense_classes']), ('penalty_fine_schedules', schedule['fine_schedules'])):
        counts[name] = write_typed(rows, name, out / f'{name}.parquet')
    p = out / 'penalty_steps.parquet'
    if p.exists():
        p.unlink()
    counts['applies_to_loaded'] = USE_SCOPE_READINGS
    print(json.dumps(counts))

if __name__ == '__main__':
    main()
