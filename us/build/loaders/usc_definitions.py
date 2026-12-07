"""Load statutory definitions and the sections they govern."""


import argparse
from us.build.resources import connect
import ast
import collections
import csv
import json
import os
import re
import sys
from pathlib import Path

from us.build.lib import RULES_DB, ROOT, STAGING_DIR, refuse_live, write_typed

READ_ID = 'definitions-read-2026-11-14'
KINDS = {'regulation', 'exemption by regulation', 'standard', 'compendium', 'agency list or designation'}
FAMILIES = {'means', 'deemed', 'status'}
CITE = re.compile(r'^(\d+[A-Za-z]?)\s*U\.\s?S\.\s?C\.?\s*(?:§+\s*)?(\d+[A-Za-z]*(?:-\d+[A-Za-z]*)*)(.*)$')
LABEL = re.compile(r'\(([^()\s]{1,10})\)')


def clean(v):

    if isinstance(v, list):
        v = [clean(x) for x in v]
        v = [x for x in v if x]
        return v or None
    if isinstance(v, str):
        v = re.sub(r'\s+', ' ', v).strip()
    return v or None


def as_list(v):

    if isinstance(v, list):
        return v
    if not v:
        return []
    return list(ast.literal_eval(v))


def statute_of(printed, defining_statute, is_statute):


    s = (printed or '').replace('–', '-').replace('—', '-').strip()
    if re.fullmatch(r'(?i)this section\.?', s):
        return defining_statute
    sid = cite_id(s)
    return sid if sid and is_statute(sid) else None


def cite_id(printed):


    s = (printed or '').replace('–', '-').replace('—', '-').strip()
    m = CITE.match(s)
    if not m or re.search(r'(?i)et seq|chapter|subchapter|\bpart\b|title', m.group(3)):
        return None
    return f'us:usc:{m.group(1)}:{m.group(2)}'


def condition_paragraph(label, statute_id, def_paragraph, is_node):


    toks = LABEL.findall(label or '')
    if not toks:
        return None
    base = def_paragraph.split('#', 1)[1].split('.') if def_paragraph and '#' in def_paragraph else []
    for k in range(len(base), -1, -1):
        pid = f"{statute_id}#{'.'.join(base[:k] + toks)}"
        if is_node(pid):
            return pid
    return None


def scope_units(c):

    u = c.get('scope_unit')

    return [re.sub(r'^title:', 'us:usc:', x) for x in (u if isinstance(u, list) else [u]) if x]


def load_nodes(ids, prefixes):

    import duckdb
    con = connect(refuse_live(str(RULES_DB)), read_only=True)
    con.execute('create temp table want (id varchar)')
    con.executemany('insert into want values (?)', [[i] for i in sorted(ids)])
    con.execute('create temp table pre (statute_id varchar)')
    con.executemany('insert into pre values (?)', [[p] for p in sorted(prefixes)])
    out = dict(con.execute('select n.id, n.kind from nodes n join want w on w.id = n.id').fetchall())
    out.update(con.execute("""select n.id, n.kind from nodes n join pre p on split_part(n.id, '#', 1) = p.statute_id
                              where n.kind = 'usc_paragraph'""").fetchall())
    con.close()
    return out


def load_tiers():

    import duckdb
    con = connect(refuse_live(str(RULES_DB)), read_only=True)
    live = {r[0] for r in con.execute('select tier_id from penalty_tiers').fetchall()}
    moved = dict(con.execute("select tier_id, now_id from penalty_tier_retirements where now_kind = 'tier' and now_id is not null").fetchall())
    con.close()
    return live, moved


def build(read_dir, crosswalk, nodes_for, tiers_for=None):


    rd = Path(read_dir)
    answers = json.load(open(rd / 'answers.json', encoding='utf-8'))
    packs = json.load(open(rd / 'def_to_pack.json', encoding='utf-8'))
    cands = {r['def_id']: r for r in json.load(open(rd / 'candidates_definitions.json', encoding='utf-8'))}
    problems = collections.defaultdict(list)
    got = {}
    for pack, v in sorted(answers.items()):
        if 'error' in v or not isinstance(v.get('answer'), dict):
            problems['packs without a usable answer'].append(pack)
            continue
        for a in v['answer'].get('answers') or []:
            if a.get('def_id') in got:
                problems['definitions answered twice'].append(a.get('def_id'))
            got[a.get('def_id')] = a
    problems['definitions of a pack not answered'] += sorted(set(packs) - set(got))
    problems['answers naming no candidate of a pack'] += sorted(set(got) - set(packs))
    problems['answers naming no candidate'] += sorted(set(got) - set(cands))
    links = collections.defaultdict(lambda: (set(), set()))
    with open(rd / 'candidate_links.csv', encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f):
            if r['def_id'] in got and 'broad tier' not in r['how']:
                links[r['def_id']][0].add(r['using_statute'])
                links[r['def_id']][1].add(r['tier_id'])
    xw = {}
    if crosswalk and Path(crosswalk).exists():
        import pyarrow.parquet as pq
        t = pq.read_table(crosswalk, columns=['old_id', 'new_id']).to_pydict()
        xw = {o: n for o, n in zip(t['old_id'], t['new_id']) if o and n and o != n}
    moved = collections.Counter()

    def para(pid):
        if pid in xw:
            moved[pid] += 1
            return xw[pid]
        return pid

    want, statutes = set(), set()
    for d in got:
        c = cands.get(d) or {}
        statutes.add(c.get('def_statute'))
        want.update([c.get('def_statute'), para(c.get('def_paragraph'))] + scope_units(c) + list(links[d][0]))
        want.update(cite_id(x) for i in got[d].get('incorporates') or [] for x in [i.get('under')] + list(i.get('also') or []))
    moved.clear()
    kinds = nodes_for({i for i in want if i}, {s for s in statutes if s})
    new_ids = set(xw.values())
    is_node = lambda i: i in kinds or i in new_ids
    is_statute = lambda i: kinds.get(i) == 'statute'
    live_tiers, successor = tiers_for() if tiers_for else (None, {})
    carried = collections.Counter()

    def tier(t):
        if live_tiers is None or t in live_tiers:
            return t
        if t in successor:
            carried[t] += 1
            return successor[t]
        problems['tier not a tier of the penalty map'].append(t)
        return t

    rows, seen_terms = [], collections.Counter()
    n_under = collections.Counter()
    for d in sorted(got, key=lambda x: (cands.get(x, {}).get('def_statute') or '', int(re.sub(r'\D', '', x) or 0))):
        a, c = got[d], cands.get(d)
        if not c:
            continue
        sid, pid = c['def_statute'], para(c['def_paragraph'])
        if a.get('defines_term_used') not in ('yes', 'no'):
            problems['term call not yes or no'].append(d)
        if c['family'] not in FAMILIES:
            problems['kind outside the vocabulary'].append(d)
        for col, v in [('statute_id', sid), ('paragraph_id', pid)] + [('scope unit', u) for u in scope_units(c)]:
            if v and not is_node(v):
                problems[f'{col} not a node'].append(f'{d} {v}')
        conds = []
        for i in a.get('incorporates') or []:
            if i.get('kind') not in KINDS:
                problems['condition kind outside the vocabulary'].append(f"{d} {i.get('kind')}")
            printed = [x for x in [clean(i.get('under'))] + [clean(y) for y in (i.get('also') or [])] if x and x.lower() != 'not stated']
            ids = []
            for p in printed:
                s = statute_of(p, sid, is_statute)
                n_under['resolved' if s else 'printed only'] += 1
                if s and s not in ids:
                    ids.append(s)
            if not printed:
                n_under['not stated'] += 1
            conds.append({'paragraph_id': condition_paragraph(i.get('condition'), sid, pid, is_node),
                          'condition_printed': clean(i.get('condition')), 'incorporation_kind': i.get('kind'),
                          'under_statute_ids': ids or None, 'under_printed': printed or None, 'quote': clean(i.get('quote'))})
        using = sorted(links[d][0])
        for u in using:
            if not is_node(u):
                problems['using statute not a node'].append(f'{d} {u}')
        seen_terms[sid] += 1
        rows.append({'definition_id': f'{sid}!definition:{seen_terms[sid]}', 'statute_id': sid, 'paragraph_id': pid,
                     'term': clean(c['term']), 'kind': c['family'], 'scope_kind': clean(c.get('scope')),
                     'scope_node_ids': scope_units(c) or None, 'scope_quote': clean(a.get('scope')), 'quote': clean(c.get('quote')),
                     'using_statute_ids': using, 'tier_ids': sorted({tier(t) for t in links[d][1]}),
                     'is_term_of_punished_conduct': a.get('defines_term_used') == 'yes', 'why': clean(a.get('why')),
                     'agency_law_conditions': conds or None, 'reader_notes': clean(a.get('notes'))})
    ids = collections.Counter(r['definition_id'] for r in rows)
    problems['definition ids repeated'] += [k for k, n in ids.items() if n > 1]
    key = collections.Counter((r['paragraph_id'], r['term']) for r in rows)
    problems['paragraph and term repeated'] += [f'{k}' for k, n in key.items() if n > 1]
    report = {'read_id': READ_ID, 'rows': len(rows), 'packs': len(answers), 'answered': len(got),
              'term_call': dict(collections.Counter('yes' if r['is_term_of_punished_conduct'] else 'no' for r in rows)),
              'with_conditions': sum(1 for r in rows if r['agency_law_conditions']),
              'conditions': sum(len(r['agency_law_conditions'] or []) for r in rows),
              'conditions_by_kind': dict(collections.Counter(c['incorporation_kind'] for r in rows for c in r['agency_law_conditions'] or [])),
              'condition_paragraph_resolved': sum(1 for r in rows for c in r['agency_law_conditions'] or [] if c['paragraph_id']),
              'under': dict(n_under), 'definition_tier_links': sum(len(r['tier_ids']) for r in rows),
              'paragraph_ids_moved_by_crosswalk': sum(moved.values()), 'crosswalk_rows': len(xw),
              'tier_ids_carried_to_successor': sum(carried.values())}
    return rows, report, {k: v[:20] for k, v in problems.items() if v}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--read-dir', required=True)
    ap.add_argument('--crosswalk', default=os.environ.get('RC_PARAGRAPH_CROSSWALK'), required=not os.environ.get('RC_PARAGRAPH_CROSSWALK'))
    ap.add_argument('--staging', default=str(STAGING_DIR))
    a = ap.parse_args()
    if not Path(a.crosswalk).exists():
        sys.exit(f'{a.crosswalk}: no paragraph id crosswalk (the ids must be the current tree\'s)')
    rows, report, problems = build(a.read_dir, a.crosswalk, load_nodes, load_tiers)
    print(json.dumps({**report, 'problems': problems}, indent=1, ensure_ascii=False))
    if problems:
        sys.exit(1)
    out = Path(a.staging) / 'usc_definitions'
    out.mkdir(parents=True, exist_ok=True)
    write_typed(rows, 'statute_definitions', out / 'statute_definitions.parquet')
    tmp = out / f'.load_report.json.{os.getpid()}'
    tmp.write_text(json.dumps(report, indent=1), encoding='utf-8')
    os.replace(tmp, out / 'load_report.json')


if __name__ == '__main__':
    main()
