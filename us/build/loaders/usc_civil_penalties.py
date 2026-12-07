"""Load U.S. Code civil penalties and their statutory targets."""


import argparse
from us.build.resources import connect
import collections
import json
import re
import sys
from pathlib import Path

import duckdb

from us.build.lib import CIVIL_TABLES, RULES_DB, STAGING_DIR, write_typed

KINDS = {'civil penalty section', 'points elsewhere', 'no civil penalty'}
IMPOSED = {'agency assessment', 'civil action', 'either'}
BASES = {'per violation', 'per day', 'per violation per day', 'total'}
TARGET_KIND = {'section': ('statute', None), 'unit': ('unit', None), 'regulations under': ('regulation', None),
               'standards under': ('regulation', None), 'order under': ('instrument', 'order'),
               'permit or license under': ('instrument', 'permit or license'), 'other': ('other', None)}
CITE = re.compile(r'^(\d+[A-Za-z]?) U\.S\.C\. (\d+[A-Za-z0-9\-]*)((?:\([^)\s]{1,8}\))*)')
MONEY = re.compile(r'^\$\s?\$?([\d,]+(?:\.\d+)?)$')


def clean(v):
    if isinstance(v, list):
        v = [x.strip() for x in v if isinstance(x, str) and x.strip()]
        return v or None
    if isinstance(v, str):
        v = re.sub(r'\s+', ' ', v).strip()
    return v or None


def usd(s):

    m = MONEY.match((s or '').strip())
    return float(m.group(1).replace(',', '')) if m else None


def basis(unit):
    u = clean(unit) or ''
    if u in BASES:
        return u, None
    if u.startswith('as printed:'):
        return 'as printed', clean(u[len('as printed:'):])
    return ('as printed', u) if u else (None, None)


class Resolver:
    def __init__(self, con):
        self.con = con
        self.statutes = {r[0] for r in con.execute("select id from nodes where kind = 'statute'").fetchall()}
        self.paras = {}

    def paragraphs(self, sid):
        if sid not in self.paras:
            self.paras[sid] = {r[0] for r in self.con.execute(
                "select id from nodes where kind = 'usc_paragraph' and starts_with(id, ? || '#')", [sid]).fetchall()}
        return self.paras[sid]

    def cite(self, text, own_title=None):

        m = CITE.match((text or '').strip())
        if not m:
            return None, None, None
        sid = f'us:usc:{m.group(1)}:{m.group(2)}'
        if sid not in self.statutes:
            return None, None, None
        sub = m.group(3) or None
        para = None
        if sub:
            parts = re.findall(r'\(([^)]+)\)', sub)
            for k in range(len(parts), 0, -1):
                p = f"{sid}#{'.'.join(parts[:k])}"
                if p in self.paragraphs(sid):
                    para = p
                    break
        return sid, sub, para


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--answers', required=True)
    ap.add_argument('--read-id', required=True)
    ap.add_argument('--staging', default=str(STAGING_DIR))
    a = ap.parse_args()
    if not re.fullmatch(r'[a-z0-9\-]+-\d{4}-\d{2}-\d{2}', a.read_id):
        sys.exit(f'read id {a.read_id!r} is not <what>-<YYYY-MM-DD>')
    answers = json.load(open(a.answers, encoding='utf-8'))
    con = connect(str(RULES_DB), read_only=True)
    R = Resolver(con)
    T = {t: [] for t in CIVIL_TABLES}
    problems = collections.defaultdict(list)
    report = collections.Counter()

    def add_targets(owner_id, sid, targets):
        for j, t in enumerate(targets or [], 1):
            if isinstance(t, str):
                k, _, c = t.partition(':')
                t = {'kind': k, 'cite': c}
            k = clean(t.get('kind')) or ''
            if k not in TARGET_KIND:
                problems['target kind outside the vocabulary'].append(f'{owner_id}: {k}')
                continue
            tk, ik = TARGET_KIND[k]
            c = clean(t.get('cite'))
            tsid, sub, para = R.cite(c)
            unit = c if (tk == 'unit' or (c and re.search(r'\b(this|such) (chapter|subchapter|part|subpart|title|subtitle|Act)\b', c))) else None
            if c and not tsid and not unit:
                report['target cites not resolved to a statute (kept as printed in unit_words or quote)'] += 1
            T['civil_penalty_targets'].append({
                'target_id': f'{owner_id}#{j}', 'owner_id': owner_id, 'statute_id': sid, 'position': j, 'target_kind': tk,
                'instrument_kind': ik, 'target_statute_id': tsid, 'subsection': sub, 'target_paragraph_id': para,
                'unit_words': unit if not tsid else None, 'unit_named': clean(t.get('unit_named')),
                'quote': clean(t.get('quote')) or (c if not tsid and not unit else None)})
            report[f'targets {tk}'] += 1

    for cite, res in sorted(answers.items()):
        if 'error' in res or not (res.get('answer') or {}).get('kind'):
            problems['answer missing or an error'].append(cite)
            continue
        ans = res['answer']
        sid, _, _ = R.cite(cite)
        if not sid:
            problems['section not a statute node'].append(cite)
            continue
        kind = clean(ans.get('kind'))
        if kind not in KINDS:
            problems['kind outside the vocabulary'].append(f'{cite}: {kind}')
        entries, pointers = ans.get('entries') or [], [p for p in ans.get('pointers') or [] if isinstance(p, dict)]
        T['civil_penalty_sections'].append({'statute_id': sid, 'kind': kind, 'reader_notes': clean(ans.get('notes'))})
        for i, e in enumerate(entries, 1):
            pid = f'{sid}!civil:{i}'
            esid, _, para = R.cite(clean(e.get('id')) or '')
            if esid and esid != sid:
                problems['entry cite in another section'].append(f"{cite}: {e.get('id')}")
                para = None
            imp = clean(e.get('imposed_by'))
            if imp is not None and imp not in IMPOSED:
                problems['imposed_by outside the vocabulary'].append(f'{pid}: {imp}')
            T['civil_penalties'].append({
                'civil_penalty_id': pid, 'statute_id': sid, 'position': i, 'cite': clean(e.get('id')), 'paragraph_id': para,
                'conduct_quote': clean(e.get('conduct_quote')), 'liable': clean(e.get('liable')),
                'mental_state': clean(e.get('mental_state')), 'imposed_by': imp, 'imposing_officials': clean([x for x in re.split(r';', e.get('agency') or '')]),
                'amount_quote': clean(e.get('amount_quote'))})
            b, bp = basis(e.get('unit'))
            rungs = [({'max_amount': e.get('max_amount'), 'unit': e.get('unit'), 'quote': e.get('amount_quote')}, None, e.get('min_amount'))]
            rungs += [(g, clean(g.get('condition')), None) for g in e.get('graded') or [] if isinstance(g, dict)]
            for r, (g, cond, mn) in enumerate(rungs):
                b, bp = basis(g.get('unit'))
                T['civil_penalty_amounts'].append({
                    'civil_penalty_id': pid, 'rung': r, 'condition': cond, 'max_amount_printed': clean(g.get('max_amount')),
                    'max_usd': usd(clean(g.get('max_amount'))), 'min_amount_printed': clean(mn), 'min_usd': usd(clean(mn)),
                    'amount_basis': b, 'amount_basis_printed': bp, 'quote': clean(g.get('quote'))})
            add_targets(pid, sid, e.get('targets'))
        for i, p in enumerate(pointers, 1):
            qid = f'{sid}!civil_pointer:{i}'
            psid, psub, _ = R.cite(clean(p.get('to')) or '')
            T['civil_penalty_pointers'].append({'civil_pointer_id': qid, 'statute_id': sid, 'position': i,
                                                'quote': clean(p.get('quote')), 'penalty_cite_printed': clean(p.get('to')),
                                                'penalty_statute_id': psid, 'penalty_subsection': psub})
            add_targets(qid, sid, p.get('targets'))
        report[f'sections {kind}'] += 1

    for t, key in (('civil_penalties', 'civil_penalty_id'), ('civil_penalty_pointers', 'civil_pointer_id'),
                   ('civil_penalty_targets', 'target_id'), ('civil_penalty_sections', 'statute_id')):
        dup = [k for k, n in collections.Counter(r[key] for r in T[t]).items() if n > 1]
        if dup:
            problems[f'{t}: {key} repeated'] += dup
    dup = [k for k, n in collections.Counter((r['civil_penalty_id'], r['rung']) for r in T['civil_penalty_amounts']).items() if n > 1]
    if dup:
        problems['civil_penalty_amounts: (civil_penalty_id, rung) repeated'] += [str(d) for d in dup]
    problems = {k: v[:20] for k, v in problems.items() if v}
    counts = {t: len(r) for t, r in T.items()}
    rep = {'read_id': a.read_id, 'answers': a.answers, 'rows': counts, 'report': dict(report), 'problems': problems}
    print(json.dumps(rep, indent=1, ensure_ascii=False))
    if problems:
        sys.exit(1)
    out = Path(a.staging) / 'usc_civil_penalties'
    out.mkdir(parents=True, exist_ok=True)
    for t, rows in T.items():
        write_typed(rows, t, out / f'{t}.parquet')
    tmp = out / 'load_report.json.tmp'
    tmp.write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding='utf-8')
    tmp.replace(out / 'load_report.json')


if __name__ == '__main__':
    main()
