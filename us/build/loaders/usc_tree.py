"""Read U.S. Code XML and write the hierarchy, sections and legislative notes."""


try:
    from us.build.atomic import atomic_open, atomic_path
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_open, atomic_path
import argparse
from us.build.resources import connect, required_path
import collections
import copy
import hashlib
import json
import os
import re
import time
from pathlib import Path

from lxml import etree

from us.build import lib
from us.build.lib import fingerprint, jdump, write_table
from us.build.loaders.usc_ranges import is_range, range_members, span_bounds

from us.sources.statutes import usc_uslm as U

LOADER = 'us.build.loaders.usc_tree'
STAGE = 'usc_tree'
J = 'us'
NS = U.NS
TEXT_IS = 'the whole section, U.S. Code release point {rp} (paragraphs joined by newlines; heading, notes and source credit apart)'
HEAD_STATUS = re.compile(r'^§+\s*[^.]*?\.\s*(Repealed|Omitted|Transferred|Renumbered|Reserved)\s*(?:\.|;|$)', re.I)
FN_MARK = re.compile('\ue000(\\d+)\ue001')
FN_RUN = re.compile('(?:\ue000\\d+\ue001)+')


def footnote_notes(root):

    out = {}
    for n in root.iter(NS + 'note'):
        if n.get('type') != 'footnote' or not n.get('id'):
            continue
        parts = [n.text or '']
        for c in n:
            if U.ln(c) != 'num':
                parts.append(' ' + U.block_text(c) + ' ')
            parts.append(c.tail or '')
        out[n.get('id')] = U.norm(''.join(parts))
    return out


def mark_footnotes(sec, notes):


    el = copy.deepcopy(sec)
    refs = []
    for r in el.iter(NS + 'ref'):
        if r.get('class') != 'footnoteRef':
            continue
        refs.append({'number': (r.text or '').strip(), 'id': r.get('idref') or '', 'text': notes.get(r.get('idref') or '', '')})
        for c in list(r):
            r.remove(c)
        r.text = f'\ue000{len(refs) - 1}\ue001'
    return el, refs


def unmark(s, refs):

    return FN_MARK.sub(lambda m: refs[int(m.group(1))]['number'], s)


def strip_marks(s, refs, seen=None):


    fns, floor = [], 0
    while True:
        m = FN_RUN.search(s)
        if not m:
            return s, fns
        ks = [int(x) for x in FN_MARK.findall(m.group(0))]
        if seen is not None:
            seen.update(ks)
        a, b = m.start(), m.end()
        before = a > 0 and s[a - 1] == ' '
        after = b < len(s) and s[b] == ' '
        lead = trail = ''
        if before and (after or b == len(s)) and a - 1 >= floor:
            a, lead = a - 1, ' '
        elif after and (before or a == 0):
            b, trail = b + 1, ' '
        s = s[:a] + s[b:]
        floor = a
        for i, k in enumerate(ks):
            num = refs[k]['number']
            printed = (lead if i == 0 else '') + num + (trail if i == len(ks) - 1 else '')
            fns.append({'number': num, 'at': a, 'printed': printed, 'id': refs[k]['id'], 'text': refs[k]['text']})


def restore_marks(s, fns):

    for f in reversed(fns):
        s = s[:f['at']] + f['printed'] + s[f['at']:]
    return s


def para_footnotes(idxs, paras, pfn, where=''):

    out, off = [], 0
    for j in idxs:
        for f in pfn.get(j, ()):
            g = dict(f, at=f['at'] + off)
            if where:
                g['in'] = where
            out.append(g)
        off += len(paras[j]) + 1
    return out


class _Paras(list):
    def __init__(self, walk):
        super().__init__()
        self.walk = walk

    def append(self, x):
        super().append(x)
        self.walk.assign(len(self) - 1)


class UnitWalk(U._Walk):


    def __init__(self):
        super().__init__()
        self.paras = _Paras(self)
        self.units, self.stack, self.root, self.root_children = [], [], [], 0

    def assign(self, i):
        if not self.stack:
            self.root.append((self.root_children, i))
            return
        u = self.units[self.stack[-1]]
        (u['cont'].append((u['nchild'], i)) if u['nchild'] else u['own'].append(i))

    def level(self, el, path):
        num = el.find(NS + 'num')
        head = el.find(NS + 'heading')
        val = (num.get('value') if num is not None else '') or ''
        ntxt = U.norm(U.inline_text(num)) if num is not None else ''
        htxt = U.norm(U.inline_text(head, skip_blocks=False)) if head is not None else ''
        if self.stack:
            self.units[self.stack[-1]]['nchild'] += 1
            parent = self.stack[-1]
        else:
            self.root_children += 1
            parent = -1
        self.units.append({'level': U.ln(el), 'num': ntxt, 'value': val, 'heading': htxt, 'parent': parent, 'own': [], 'cont': [], 'nchild': 0})
        self.stack.append(len(self.units) - 1)
        super().level(el, path)
        self.stack.pop()


def safe(v):


    return re.sub(r'[\s#!]+', '_', v).replace('–', '-').replace('—', '-')


DASH_CHANGES = []


def build_units(sid, cite, w, url, src, date, refs=(), pfn=None, seen=None):


    paras = w.paras
    pfn = pfn or {}
    seen = seen if seen is not None else {'heading': set(), 'num': set()}
    for u in w.units:
        u['fn'] = []
        if refs and FN_MARK.search(u['num']):
            u['num'], f = strip_marks(u['num'], refs, seen['num'])
            u['fn'] += [dict(x, **{'in': 'label'}) for x in f]
        if refs and FN_MARK.search(u['heading']):
            u['heading'], f = strip_marks(u['heading'], refs, seen['heading'])
            u['fn'] += [dict(x, **{'in': 'heading'}) for x in f]
    ids = [None] * len(w.units)
    old_ids = {}
    kids = collections.defaultdict(int)
    taken = collections.Counter()
    for i, u in enumerate(w.units):
        k = kids[u['parent']]
        kids[u['parent']] += 1
        u['order'] = k
        v = safe(u['value']) if u['value'] else f'_{k + 1}'
        u['unnumbered'] = not u['value']
        pid = ids[u['parent']] if u['parent'] >= 0 else None
        path = (pid.split('#', 1)[1] + '.' if pid else '') + v
        taken[path] += 1
        if taken[path] > 1:
            path += f'~{taken[path]}'
            u['dup'] = True
        ids[i] = f'{sid}#{path}'
        old_v = re.sub(r'[\s#!]+', '_', u['value']) if u['value'] else v
        old_pid = old_ids.get(u['parent']) if u['parent'] >= 0 else None
        old_ids[i] = f'{sid}#' + (old_pid.split('#', 1)[1] + '.' if old_pid else '') + old_v + (f'~{taken[path.split("~")[0]]}' if u.get('dup') else '')
        if old_ids[i] != ids[i]:
            DASH_CHANGES.append((old_ids[i], ids[i]))
    rows, facts, desig, depth = [], [], [], []
    for i, u in enumerate(w.units):
        par = u['parent']
        depth.append((depth[par] + 1) if par >= 0 else 0)
        desig.append((desig[par] if par >= 0 else '') + u['num'])
        own = '\n'.join(paras[j] for j in u['own'])
        cont = '\n'.join(paras[j] for k, j in u['cont'] if k == u['nchild'])
        mid = collections.defaultdict(list)
        for k, j in u['cont']:
            if k != u['nchild']:
                mid[str(k)].append(paras[j])
        a = {'section': sid, 'level': u['level'], 'depth': depth[i], 'order': u['order'], 'seq': i, 'value': u['value']}
        if u['heading']:
            a['heading'] = u['heading']
        if cont:
            a['continuation'] = cont
        if mid:
            a['between'] = {k: '\n'.join(v) for k, v in mid.items()}
        if u.get('unnumbered'):
            a['unnumbered'] = True
        if u.get('dup'):
            a['repeated_value'] = True
        m = re.match(r'((?:\([^)\s]{1,12}\))+)', own)
        pre, mine = (m.group(1) if m else ''), u['num']
        if pre and mine and pre.endswith(mine) and pre != mine:
            a['prefix'] = pre[:-len(mine)]
        if pfn or u['fn']:
            fns = para_footnotes(u['own'], paras, pfn)
            fns += para_footnotes([j for k, j in u['cont'] if k == u['nchild']], paras, pfn, 'continuation')
            for k in mid:
                fns += para_footnotes([j for kk, j in u['cont'] if str(kk) == k], paras, pfn, f'between {k}')
            fns += u['fn']
            if fns:
                a['footnotes'] = fns
        rows.append({'jurisdiction': J, 'id': ids[i], 'kind': 'usc_paragraph', 'label': u['num'], 'text': own, 'source_url': url,
                     'fingerprint': fingerprint(own), 'parent': ids[par] if par >= 0 else sid, 'attrs': a})
        facts.append({'jurisdiction': J, 'node': ids[i], 'field': 'address', 'value': f'{cite}{desig[i]}', 'source': src,
                      'source_kind': 'pipeline', 'date': date, 'stage': STAGE, 'chosen': True, 'role': 'value'})
    top = w.root_children
    patch = {'structure_units': len(w.units)}
    lead = '\n'.join(paras[j] for k, j in w.root if k == 0)
    tail = '\n'.join(paras[j] for k, j in w.root if k == top)
    mid = collections.defaultdict(list)
    for k, j in w.root:
        if 0 < k < top:
            mid[str(k)].append(paras[j])
    if lead:
        patch['lead_text'] = lead
    if tail:
        patch['tail_text'] = tail
    if mid:
        patch['between_text'] = {k: '\n'.join(v) for k, v in mid.items()}
    return rows, facts, patch


def join_text(sid, patch, rows):

    by = collections.defaultdict(list)
    for r in rows:
        by[r['parent']].append(r)
    for v in by.values():
        v.sort(key=lambda r: r['attrs']['order'])
    out = [patch['lead_text']] if patch.get('lead_text') else []

    def walk(r):
        if r['text']:
            out.append(r['text'])
        a = r['attrs']
        mid = a.get('between') or {}
        kids = by.get(r['id'], [])
        for j, c in enumerate(kids):
            if str(j) in mid:
                out.append(mid[str(j)])
            walk(c)
        if str(len(kids)) in mid:
            out.append(mid[str(len(kids))])
        if a.get('continuation'):
            out.append(a['continuation'])
    mid = patch.get('between_text') or {}
    for j, r in enumerate(by.get(sid, [])):
        if str(j) in mid:
            out.append(mid[str(j)])
        walk(r)
    if patch.get('tail_text'):
        out.append(patch['tail_text'])
    return '\n'.join(out)


def first_diff(a, b):
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return i, a[max(0, i - 30):i + 30], b[max(0, i - 30):i + 30]
    return min(len(a), len(b)), a[-30:], b[-30:]


def ordinal(n):
    s = 'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')
    return f'{n}{s}'


def unique_addresses(rows, facts):


    addr = {f['node']: f for f in facts}
    by_id = {r['id']: r for r in rows}
    order = sorted(by_id, key=lambda i: by_id[i]['attrs']['seq'])
    groups = collections.defaultdict(list)
    for i in order:
        groups[addr[i]['value']].append(i)
    shared = {a: ids for a, ids in groups.items() if len(ids) > 1}
    if not shared:
        return 0
    old = {i: addr[i]['value'] for i in order}
    new, ordinal_of, taken, holders = {}, {}, set(), collections.Counter()
    for nid in order:
        cand = old[nid]
        p = by_id[nid]['parent']
        if p in old and new[p] != old[p] and cand.startswith(old[p]):
            cand = new[p] + cand[len(old[p]):]
        final = cand
        if final in taken:
            k = holders[cand] + 1
            while f'{cand} ({ordinal(k)})' in taken:
                k += 1
            final = f'{cand} ({ordinal(k)})'
            ordinal_of[nid] = k
        holders[cand] += 1
        taken.add(final)
        new[nid] = final
    for a, ids in shared.items():
        by_id[ids[0]]['attrs']['address_shared'] = len(ids)
    n = 0
    for i in order:
        if new[i] == old[i]:
            continue
        n += 1
        a = by_id[i]['attrs']
        a['address_printed'] = old[i]
        fo = shared.get(old[i], [None])[0]
        if fo and fo != i:
            a['address_duplicate_of'] = fo
        if i in ordinal_of:
            a['address_ordinal'] = ordinal_of[i]
        else:
            a['address_inherited_from_parent'] = True
        addr[i]['value'] = new[i]
    return n


DES = r'\([A-Za-z0-9]{1,6}\)'
CH = rf'(?:{DES}\s?)+'
LIST = rf'{CH}(?:(?:\s*,\s*(?:and\s+|or\s+)?|\s+(?:and|or|through|and/or)\s+|\s*,?\s*(?:and|or)\s+){CH})*'
USC_SCOPE = re.compile(rf'\b(subsections?|paragraphs?|subparagraphs?|clauses?|subclauses?)\s+({LIST})\s*of\s+this\s+(section|subsection|paragraph|subparagraph|clause|subclause)\b', re.I)


USC_OF_SUB = re.compile(rf'\b(paragraphs?|subparagraphs?|clauses?|subclauses?)\s+({LIST})\s*of\s+subsection\s+((?>{CH}))(?!\s*of\s+(?:title|section|this\s+title|chapter|the\b|that\b|such\b|any\b|an?\b|part|subchapter|\d))', re.I)
USC_SUB = re.compile(rf'\bsubsections?\s+((?>{LIST}))(?!\s*of\s+(?:title|section|this\s+title|chapter|the\b|that\b|such\b|any\b|an?\b|part|subchapter|\d|[A-Z]))', re.I)


def _norm(t):
    return re.sub(r'\(\s+([A-Za-z0-9]+)\s+\)', r'(\1)', t or '')


def chains_of(lst):
    items, prev = [], None
    parts = re.split(r'(\s*,\s*(?:and\s+|or\s+)?|\s+(?:and/or|and|or|through)\s+|\s*,?\s*(?:and|or)\s+)', lst)
    for i in range(0, len(parts), 2):
        toks = re.findall(DES, parts[i])
        if not toks:
            continue
        chain = prev[:-1] + toks if (i > 0 and len(toks) == 1 and prev) else toks
        items.append(''.join(chain))
        prev = chain
    return items


def refers_to(rows, facts, src, stats):

    addr = {f['node']: f['value'] for f in facts}

    def chain_part(a):
        return a[a.index('(') if '(' in a else len(a):]
    real, printed, info = {}, collections.defaultdict(list), {}
    for r in rows:
        a = r['attrs']
        ch = chain_part(addr[r['id']])
        real[ch] = r['id']
        printed[chain_part(a.get('address_printed') or addr[r['id']])].append((r['id'], a['seq']))
        info[r['id']] = (r['text'] or '', a['level'], r['parent'], ch, a['seq'])
    edges = []
    for uid, (text, lvl, parent, chain, sod) in info.items():
        t = _norm(text)
        if not re.search(r'(?i)\b(subsection|paragraph|subparagraph|clause|subclause)s?\s+\(', t):
            continue
        anc, p = {}, uid
        while p in info:
            anc[info[p][1]] = info[p][3]
            p = info[p][2]
        found = []
        for m in USC_SCOPE.finditer(t):
            scope = m.group(3).lower()
            for ch in chains_of(m.group(2)):
                if scope == 'section':
                    found.append((m.group(0), ch, ch, None, 'printed'))
                elif scope in anc:
                    found.append((m.group(0), ch, anc[scope] + ch, None, 'real'))
                else:
                    found.append((m.group(0), ch, None, 'no_enclosing_unit', ''))
        for m in USC_OF_SUB.finditer(t):
            for sub in chains_of(m.group(3)):
                for ch in chains_of(m.group(2)):
                    found.append((m.group(0), ch, sub + ch, None, 'printed'))
        for m in USC_SUB.finditer(t):
            for ch in chains_of(m.group(1)):
                found.append((m.group(0), ch, ch, None, 'printed'))
        pairs = {}
        for phrase, ch, key, err, how in found:
            stats['refers_to_targets'] += 1
            if err or key is None:
                stats['refers_to_unresolved'] += 1
                continue
            if how == 'real':
                dst, ncand = real.get(key), 1
            else:
                cands = printed.get(key) or []
                ncand = len(cands)
                dst = min(cands, key=lambda c: (abs(c[1] - sod), c[1]))[0] if cands else None
            if dst is None:
                stats['refers_to_unresolved'] += 1
                continue
            if dst == uid:
                continue
            e = pairs.setdefault(dst, {'phrases': [], 'designation': key, 'cands': ncand})
            e['phrases'].append(phrase)
        for dst, e in pairs.items():
            at = {'designation': e['designation'], 'phrases': e['phrases']}
            if e['cands'] > 1:
                at.update({'target_candidates': e['cands'], 'target_pick': 'nearest_in_document_order'})
            edges.append({'jurisdiction': J, 'src': uid, 'dst': dst, 'kind': 'refers_to', 'route': 'usc_inside_section',
                          'evidence': e['phrases'][0], 'source': src, 'attrs': at})
    return edges


LAW_RE = re.compile(r'^/us/pl/(\d+)/(\d+)')
ACT_RE = re.compile(r'^/us/act/(\d{4}-\d\d-\d\d)/([^/]+)')
YEAR_RE = re.compile(r'^\s*(\d{4})\s*[—–-]\s*')
UNIT_LEAD = re.compile(r'^\s*(?:Subsecs?|Pars?|Subpars?|Cls?|Subcls?|Items?|Subitems?|Subsubitems?|Sections?|Secs?)\.\s+(?P<d>.+?)\.(?:\s|$)')
DESIG = re.compile(r'(?:\([^()\s]{1,12}\))+')
ORD = re.compile(r'\((?:\d*(?:1st|2nd|3rd)|\d+th)\)$')
VERBS = [('substituted', r'\bsubstituted\b'), ('struck out', r'\bstruck out\b|\bstriking out\b'), ('inserted', r'\binserted\b'), ('added', r'\badded\b'),
         ('repealed', r'\brepealed\b'), ('redesignated', r'\bredesignated\b|\brenumbered\b'), ('amended', r'\bamended\b'), ('revised', r'\brevised\b|\brewrote\b')]
SUBST = re.compile(r'substituted\s+“([^”]{1,300})”\s+for\s+“([^”]{1,300})”')
STRUCK = re.compile(r'struck out\s+“([^”]{1,300})”')
INSERT = re.compile(r'inserted\s+“([^”]{1,300})”')
EFFECTIVE = {'effectiveDateOfAmendment', 'effectiveDate'}
SHORT = {'shortTitle', 'shortTitleOfAmendment'}
ROMAN = re.compile(r'^(?:i|ii|iii|iv|v|vi|vii|viii|ix|x|xi|xii|xiii|xiv|xv|xvi|xvii|xviii|xix|xx)$')
ROMAN_U = re.compile(r'^(?:I|II|III|IV|V|VI|VII|VIII|IX|X|XI|XII|XIII|XIV|XV|XVI|XVII|XVIII|XIX|XX)$')


def plain(el):
    return re.sub(r'\s+', ' ', ''.join(el.itertext())).strip()


def law_of(href):
    m = LAW_RE.match(href or '')
    if m:
        return f'us:pl:{m.group(1)}-{m.group(2)}', {'congress': int(m.group(1)), 'number': int(m.group(2)), 'kind': 'public_law'}
    m = ACT_RE.match(href or '')
    if m:
        return f'us:act:{m.group(1)}:{m.group(2)}', {'date': m.group(1), 'chapter': m.group(2), 'kind': 'act'}
    return None, None


def source_credit(sc):

    entries, cur = [], None

    def start(el):
        nonlocal cur
        lid, info = law_of(el.get('href'))
        if lid is None:
            return False
        if cur is not None and cur['law'] == lid and not cur['date'] and not cur['stat']:
            cur['pieces'].append(el.text or '')
            return True
        cur = {'law': lid, 'info': info, 'pieces': [el.text or ''], 'section_of_law': plain(el), 'date': '', 'stat': ''}
        entries.append(cur)
        return True

    for el in sc:
        tag = etree.QName(el).localname
        if tag == 'ref' and start(el):
            pass
        elif cur is not None:
            if tag == 'date' and not cur['date']:
                cur['date'] = el.get('date') or ''
            if tag == 'ref' and (el.get('href') or '').startswith('/us/stat/') and not cur['stat']:
                p = el.get('href').split('/')
                if len(p) >= 5:
                    cur['stat'] = f'{p[3]} Stat. {p[4]}'
            cur['pieces'].append(plain(el))
        if cur is not None and el.tail:
            cur['pieces'].append(el.tail)
    for e in entries:
        e['text'] = re.sub(r'\s+', ' ', ''.join(e.pop('pieces'))).strip(' ;,.()')
    return entries


def depth_of(part, prev):
    x = part[1:-1]
    if x.isdigit():
        return 1
    if x.isupper():
        return 4 if ROMAN_U.match(x) and len(prev) >= 4 else 2
    return 3 if ROMAN.match(x) and len(prev) >= 3 else 0


def designations(d):
    out, prev = [], []
    for tok in re.split(r',\s*|\s+and\s+|\s+(?:to|through)\s+', d):
        if not DESIG.fullmatch(tok.strip()):
            continue
        parts = re.findall(r'\([^()\s]{1,12}\)', tok)
        if prev:
            dp = depth_of(parts[0], prev)
            if dp > 0 and dp <= len(prev):
                parts = prev[:dp] + parts
        out.append(''.join(parts))
        prev = parts
    return out, bool(re.search(r'\s(?:to|through)\s', d))


class Laws:
    def __init__(self):
        self.laws = {}

    def get(self, lid, info):
        return self.laws.setdefault(lid, dict(info, dates=collections.Counter(), stats=collections.Counter(), sections=set(), notes=0))


def history(sec, sid, units, laws, src, date, cnt):

    per, law_date, facts = {}, {}, []
    for ch in sec:
        tag = etree.QName(ch).localname
        if tag == 'sourceCredit':
            ents = source_credit(ch)
            if not ents:
                continue
            cnt['sections_with_credit'] += 1
            for i, e in enumerate(ents):
                L = laws.get(e['law'], e['info'])
                L['sections'].add(sid)
                if e['date']:
                    L['dates'][e['date']] += 1
                    law_date[e['law']] = e['date']
                if e['stat']:
                    L['stats'][e['stat']] += 1
                kind = 'enacted_by' if i == 0 else 'amended_by'


                a = per.setdefault((sid, e['law'], kind, 'source_credit'), {'evidence': e['text'], 'law_sections': []})
                if e['section_of_law'] not in a['law_sections']:
                    a['law_sections'].append(e['section_of_law'])
        elif tag == 'notes':
            effective, short = [], []
            for ni, nt in enumerate(ch.iter(NS + 'note')):
                topic = nt.get('topic')
                if topic in EFFECTIVE or topic in SHORT:
                    head = nt.find(NS + 'heading')
                    body = ' '.join(plain(x) for x in nt.findall(NS + 'p'))
                    (effective if topic in EFFECTIVE else short).append((plain(head) + ': ' if head is not None else '') + body)
                if topic != 'amendments':
                    continue
                year = ''
                for pi, pp in enumerate(nt.findall(NS + 'p')):
                    text = plain(pp)
                    if not text:
                        continue
                    cnt['amendment_paragraphs'] += 1
                    m = YEAR_RE.match(text)
                    if m:
                        year, text_u = m.group(1), text[m.end():]
                    else:
                        text_u = text
                    refs = [r for r in pp.iter(NS + 'ref') if law_of(r.get('href'))[0]]
                    if not refs:
                        cnt['amendment_paragraphs_without_law'] += 1
                        continue
                    rest, desig, rng = text_u, [], False
                    m2 = UNIT_LEAD.match(rest)
                    while m2 and not re.match(r'\s*(?:Secs?|Sections?)\.', rest):
                        d2, r2 = designations(m2.group('d'))
                        if not d2:
                            break
                        rng = rng or r2
                        lvl = m2.group(0).split('.', 1)[0].strip().lower()
                        desig = d2 if (not desig or lvl.startswith('subsec')) else [x + y for x in desig for y in d2]
                        rest = rest[m2.end():]
                        m2 = UNIT_LEAD.match(rest)
                    subs = [{'new': a, 'old': b} for a, b in SUBST.findall(text_u)]
                    struck, ins = STRUCK.findall(text_u), INSERT.findall(text_u)
                    change = next((n for n, rx in VERBS if re.search(rx, text_u)), '')
                    seen_laws = []
                    for r in refs:
                        lid, info = law_of(r.get('href'))
                        if lid in seen_laws:
                            continue
                        seen_laws.append(lid)
                        laws.get(lid, info)['notes'] += 1
                        targets = []
                        for d in desig:
                            uid = units.get(d)
                            targets.append((uid or sid, d, bool(uid)))
                            cnt['units_resolved' if uid else 'units_unresolved'] += 1
                        if not desig:
                            targets = [(sid, '', True)]
                        for s_, d, ok in targets:

                            per[(s_, lid, 'amended_by', f'amendment_note:{ni}:{pi}:{d}')] = {
                                'evidence': text, 'designation': d, 'law_section': plain(r), 'change': change, 'substituted': subs,
                                'struck_out': struck, 'inserted': ins, 'unit_unresolved': (not ok), 'range': rng,
                                'section': sid if s_ != sid else ''}
            for field, vals, ev in (('effective_date_note', effective, 'effectiveDate / effectiveDateOfAmendment'),
                                    ('short_title_note', short, 'shortTitle / shortTitleOfAmendment')):
                if vals:
                    facts.append({'jurisdiction': J, 'node': sid, 'field': field, 'value': '\n\n'.join(vals), 'source': src, 'source_kind': 'pipeline',
                                  'evidence': f'USLM notes of the section ({ev})', 'date': date, 'stage': STAGE, 'chosen': True, 'role': 'value'})
                    cnt[field + 's'] += len(vals)
    edges = []
    for (s_, lid, kind, route), a in per.items():
        rt = 'source_credit' if route == 'source_credit' else 'amendment_note'
        at = {k: v for k, v in a.items() if k != 'evidence' and v not in ('', [], False, None)}
        edges.append({'jurisdiction': J, 'src': s_, 'dst': lid, 'kind': kind, 'route': rt, 'evidence': a['evidence'][:1500], 'source': src, 'attrs': at})
        cnt[f'edges {kind} {rt}'] += 1
    return edges, facts


COURT_RULE = {'18': 'points to the Federal Rules of Criminal Procedure'}

EXTERNAL = {('19', '1202'): 'points to the Harmonized Tariff Schedule, published separately by the U.S. International Trade Commission'}
HEAD_SPLIT = re.compile(r'^(§+\s*.*?)\.\s+(.*)$')
TRANSFER = re.compile(r'(transferred|renumbered|redesignated)\s+(?:to\s+|as\s+)?section\s+([0-9A-Za-z][0-9A-Za-z\-–]*)'
                      r'(?:\s+of\s+(this title|[Tt]itle\s+(\d+[A-Za-z]?)))?')


def status_attrs(t, rec):


    head = rec.get('heading') or ''
    out = {}
    m = HEAD_SPLIT.match(head)
    if m:
        out['printed_as'] = m.group(1).strip()
        out['status_text'] = m.group(2).strip()
    note = (rec.get('notes') or '').strip()
    printed = rec.get('heading_printed') or head
    if note.startswith(printed):
        note = note[len(printed):].strip()
    note = re.sub(r'^(Editorial Notes\s+)?(Codification\s+)?', '', note)
    if note:
        out['status_note'] = note[:1500]
    mt = TRANSFER.search(note)
    if mt and rec.get('status') in ('transferred', 'renumbered'):
        tt = mt.group(4) or t
        out['now_at_cited'] = mt.group(0)
        out['_now_at'] = f"us:usc:{tt}:{mt.group(2).replace('–', '-')}"
    return out


def load_title(t, rp, rdate, src, stats, laws, checks):
    p = required_path('RC_USLM_PARSED') / f'title{t}.uslm{rp}.v4.json'
    d = json.load(open(p, encoding='utf-8'))
    secs, order = d['sections'], d['order']
    ranges = range_members(secs, order)
    xml = U.xml_path(t, rp)
    tree = etree.parse(xml)
    fnotes = footnote_notes(tree.getroot())
    elems = {}
    for sec in tree.getroot().iter(NS + 'section'):
        ident = sec.get('identifier') or ''
        if not ident.startswith(f'/us/usc/t{t}/s'):
            continue
        if any(U.ln(a) in ('quotedContent', 'notes', 'note') for a in sec.iterancestors()):
            continue
        k = U.sec_number(ident, t)
        if k not in elems:
            elems[k] = sec
    nodes, units, addrs, refs, hist, notes = [], [], [], [], [], []
    for k in order:
        rec = secs[k]
        url = d['section_url_template'].replace('{sec}', k)
        text = '\n'.join(rec.get('paras') or [])
        if not text and not rec.get('status') and re.search(r'\bVacant\b', rec.get('heading') or ''):
            rec = dict(rec, status='vacant')
        if not text and not rec.get('status') and re.search(r'[—-]\s*\(Rule\)\s*$', rec.get('heading') or ''):
            rec = dict(rec, status='court_rule')
        if not text and not rec.get('status') and (t, k) in EXTERNAL:
            rec = dict(rec, status='external_schedule')

        members, how = ranges.get(k, ([k], ''))
        el = elems.get(k)
        unit_map, e_, f_ = {}, [], []
        sid = f'us:usc:{t}:{members[0]}'
        sec_fn = []
        if el is None:
            checks['no_xml'].append(f'us:usc:{t}:{k}')
        else:

            mel, fnrefs = mark_footnotes(el, fnotes)
            seen = {'text': set(), 'heading': set(), 'num': set(), 'section heading': set()}
            if fnrefs:
                stats['footnote refs in the sections read'] += len(fnrefs)
                hn, hh = mel.find(NS + 'num'), mel.find(NS + 'heading')
                mhead = U.norm((U.inline_text(hn) if hn is not None else '') + ' '
                               + (U.inline_text(hh, skip_blocks=False) if hh is not None else ''))
                if FN_MARK.search(mhead):
                    if unmark(mhead, fnrefs) == (rec.get('heading') or ''):
                        h, f = strip_marks(mhead, fnrefs, seen['section heading'])
                        rec = dict(rec, heading=h, heading_printed=rec.get('heading'))
                        sec_fn += [dict(x, **{'in': 'heading'}) for x in f]
                    else:
                        checks['footnote_heading_differs'].append(sid)
            if not how or fnrefs:
                w = UnitWalk()
                w.body(mel, '')
                cite = f'{t} U.S.C. {k}'
                printed = unmark('\n'.join(w.paras), fnrefs)
                if printed != text:
                    if how:
                        checks['footnotes_left_in_range_text'].append(sid)
                    else:
                        checks['flat_differs'].append((sid, *first_diff(printed, text)))
                    w = None
                elif fnrefs:
                    pfn = {}
                    for j, p in enumerate(w.paras):
                        if FN_MARK.search(p):
                            w.paras[j], pfn[j] = strip_marks(p, fnrefs, seen['text'])
                    text = '\n'.join(w.paras)
                    body_fn = para_footnotes(range(len(w.paras)), w.paras, pfn)
                    if restore_marks(text, body_fn) != printed:
                        checks['footnote_restore_fails'].append(sid)
                    sec_fn = body_fn + sec_fn
                else:
                    pfn = {}
                if w is not None and not how and w.units:
                    urows, ufacts, patch = build_units(sid, cite, w, url, src, rdate, fnrefs, pfn, seen)
                    joined = join_text(sid, patch, urows)
                    if joined != text:
                        checks['join_fails'].append((sid, *first_diff(joined, text)))
                    else:
                        rec = dict(rec, _units_patch=patch)
                        stats['addresses_made_unique'] += unique_addresses(urows, ufacts)
                        refs += refers_to(urows, ufacts, src, stats)
                        for f in ufacts:
                            v = f['value']
                            if ORD.search(v):
                                continue
                            mm = re.search(r'((?:\([^()\s]{1,12}\))+)$', v)
                            if mm:
                                unit_map[mm.group(1)] = f['node']
                        for r in urows:
                            r['attrs']['source'] = src
                            r['attrs'] = jdump(r['attrs'])
                        units += urows
                        addrs += ufacts
                        stats['sections_with_units'] += 1
            if fnrefs:
                out_ = seen['text'] | seen['heading'] | seen['num'] | seen['section heading']
                stats['footnote marks taken out (distinct refs)'] += len(out_)
                stats['footnote marks taken out: in the section text'] += len(seen['text'])
                stats['footnote marks taken out: in a unit heading'] += len(seen['heading'])
                stats['footnote marks taken out: in a unit heading only (not printed in the text)'] += len(seen['heading'] - seen['text'])
                stats['footnote marks taken out: in a unit num'] += len(seen['num'])
                stats['footnote marks taken out: in the section heading'] += len(seen['section heading'])
                stats['footnote refs of the section not in its printed text (notes, source credit)'] += len(fnrefs) - len(out_)
            e_, f_ = history(el, sid, unit_map, laws, src, rdate, stats)
        if how:
            stats['range placeholders expanded'] += 1
            stats['range members made (' + how + ')'] += len(members)
        elif is_range(k):
            stats['range placeholders kept as one node' + (' (has text)' if text else '')] += 1
        for m in members:
            mid = f'us:usc:{t}:{m}'
            cite = f'{t} U.S.C. {m}'
            attrs = {'cite': cite, 'heading': rec.get('heading') or '', 'code_section': m, 'chapter': rec.get('chapter') or '',
                     'subchapter': rec.get('subchapter') or '', 'release_point': rp, 'source': src}
            if text:
                attrs['text_is'] = TEXT_IS.format(rp=rp)
            else:
                attrs['no_text'] = True
            if rec.get('status'):
                attrs['status'] = rec['status']
                attrs.update(status_attrs(t, rec))
                if rec['status'] == 'court_rule':
                    attrs['status_text'] = COURT_RULE.get(t, 'points to a federal court rule')
                elif rec['status'] == 'external_schedule':
                    attrs['status_text'] = EXTERNAL[(t, k)]
            hm = HEAD_STATUS.match(rec.get('heading') or '')
            if hm and not rec.get('status'):
                attrs['heading_status'] = hm.group(1).lower()
            if how:
                attrs['expanded_from'] = f'us:usc:{t}:{k}'
                attrs['expanded_by'] = how
            elif is_range(m):
                attrs['span_from'], attrs['span_to'] = span_bounds(m)
            attrs.update(rec.get('_units_patch') or {})
            if sec_fn:
                attrs['footnotes'] = sec_fn
                stats['section nodes with footnotes'] += 1
            stats['sections'] += 1
            stats['status ' + (rec.get('status') or 'in force')] += 1
            nodes.append({'jurisdiction': J, 'id': mid, 'kind': 'statute', 'label': cite, 'text': text, 'source_url': url,
                          'fingerprint': fingerprint(text), 'parent': None, 'attrs': attrs})

            for e in e_:
                hist.append(dict(e, src=mid) if e['src'] == sid else e)
            for f in f_:
                notes.append(dict(f, node=mid))
    extra = sorted(set(elems) - set(secs))
    if extra:
        checks['in_xml_not_in_parse'] += [f'us:usc:{t}:{k}' for k in extra]
    return nodes, units, addrs, refs, hist, notes


def law_rows(laws, src):
    rows = []
    for lid, L in sorted(laws.laws.items()):
        date = L['dates'].most_common(1)[0][0] if L['dates'] else L.get('date', '')
        if L['kind'] == 'public_law':
            label = f'Pub. L. {L["congress"]}–{L["number"]}'
            attrs = {'congress': L['congress'], 'number': L['number'], 'date': date}
        else:
            label = f'Act of {L["date"]}, {L["chapter"]}'
            attrs = {'date': L['date'], 'chapter': L['chapter'], 'law_kind': 'act (session law, before Public Law numbers)'}
        stats = sorted(L['stats'], key=lambda s: tuple(int(x) for x in re.findall(r'\d+', s)))
        attrs.update({'stat_cites': stats[:10], 'stat_cite': stats[0] if stats else '', 'sections_with_credit': len(L['sections']),
                      'amendment_notes': L['notes'], 'govinfo': 'Source link unavailable', 'source': src})
        rows.append({'jurisdiction': J, 'id': lid, 'kind': 'public_law', 'label': label, 'text': '', 'source_url': '', 'fingerprint': '',
                     'parent': '', 'attrs': jdump(attrs)})
    return rows


def sha256(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--staging', default=str(lib.STAGING_DIR))
    ap.add_argument('--titles', default='', help='comma-separated U.S. Code titles; defaults to every supplied title')
    ap.add_argument('--release', default='', help='release point to read (default RC_USLM_RELEASE, else usc/raw/uslm_xml/release_point.json); '
                                                  'set RC_USLM_RELEASE to the same value, the XML walker reads it when imported')
    a = ap.parse_args()
    rel = json.load(open(required_path('USLM_XML_DIR') / 'release_point.json'))
    rp = a.release or os.environ.get('RC_USLM_RELEASE') or rel['release_point']
    rdate = U.RELEASE_DATE or (rel['release_date'] if rel['release_point'] == rp else '')
    if U.RELEASE_POINT != rp:
        raise SystemExit(f'usc_uslm reads release {U.RELEASE_POINT}, this run names {rp}: set RC_USLM_RELEASE={rp}')
    src = f'uslm {rp} ({LOADER})'
    titles = sorted(int(m.group(1)) for p in required_path('RC_USLM_PARSED').glob(f'title*.uslm{rp}.v4.json') if (m := re.fullmatch(rf'title(\d+)\.uslm{rp}\.v4\.json', p.name)))
    if a.titles:
        titles = [t for t in titles if str(t) in a.titles.split(',')]
    out = Path(a.staging) / 'usc_tree'
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    stats, laws = collections.Counter(), Laws()
    checks = {'no_xml': [], 'flat_differs': [], 'join_fails': [], 'in_xml_not_in_parse': [], 'footnote_heading_differs': [],
              'footnotes_left_in_range_text': [], 'footnote_restore_fails': [], 'footnote_marker_left': []}
    N, UN, AD, RF, HI, NO, SRC = [], [], [], [], [], [], []
    for t in titles:
        n, u, ad, rf, hi, no = load_title(str(t), rp, rdate, src, stats, laws, checks)
        N += n; UN += u; AD += ad; RF += rf; HI += hi; NO += no
        x = Path(U.xml_path(t, rp))
        a_, b_ = rp.split('-')
        SRC.append({'jurisdiction': J, 'id': f'us:source:uslm:{rp}:title{t}', 'kind': 'uscode_title', 'label': f'Title {t} U.S. Code, OLRC USLM release point {rp}',
                    'url': f'https://uscode.house.gov/download/releasepoints/us/pl/{a_}/{b_}/xml_usc{t:02d}@{rp}.zip', 'date': rdate, 'sha256': sha256(x),
                    'attrs': {'read_by': LOADER, 'file': str(x.relative_to(lib.ROOT)) if str(x).startswith(str(lib.ROOT)) else str(x)}})
        print(f'  title {t}: {len(n)} sections, {len(u)} units, {time.time() - t0:.0f}s', flush=True)

    have = {r['id'] for r in N}
    for r in N:
        target = r['attrs'].pop('_now_at', None)
        if target:
            if target in have:
                r['attrs']['now_at'] = target
                stats['status pointer resolved'] += 1
            else:
                stats['status pointer not a section of the release'] += 1
    dup = len(N) - len(have)
    if dup:
        raise SystemExit(f'{dup} statute ids made twice')
    for r in N + UN:
        if any(x in (r['text'] or '') + r['label'] + json.dumps(r['attrs'], default=str) for x in ('\ue000', '\\ue000')):
            checks['footnote_marker_left'].append(r['id'])
    if checks['footnote_marker_left']:
        raise SystemExit(f"footnote markers left in {len(checks['footnote_marker_left'])} nodes: {checks['footnote_marker_left'][:5]}")
    counts = {'sections': write_table(N, 'nodes', out / 'nodes__sections.parquet'),
              'units': write_table(UN, 'nodes', out / 'nodes__units.parquet'),
              'address': write_table(AD, 'facts', out / 'facts__address.parquet'),
              'refers_to': write_table(RF, 'edges', out / 'edges__refers_to.parquet'),
              'public_laws': write_table(law_rows(laws, src), 'nodes', out / 'nodes__public_laws.parquet'),
              'history': write_table(HI, 'edges', out / 'edges__history.parquet'),
              'legislative_notes': write_table(NO, 'facts', out / 'facts__legislative_notes.parquet'),
              'sources': write_table(SRC, 'sources', out / 'sources__uslm_release.parquet')}

    import duckdb
    con = connect()
    con.execute("create table c (old_id varchar, new_id varchar, kind varchar, why varchar)")
    con.executemany("insert into c values (?, ?, 'usc_paragraph', 'the en dash of a paragraph designation is spelled as a hyphen in the id')",
                    sorted(set(DASH_CHANGES)))
    with atomic_path(out / 'id_changes.parquet') as _t:
        con.execute(f"copy (select * from c order by 1) to '{_t}' (format parquet)")
    counts['id_changes'] = len(set(DASH_CHANGES))
    summary = {'release_point': rp, 'release_date': rdate, 'titles': len(titles), 'rows': counts, 'stats': dict(stats),
               'checks': {k: len(v) for k, v in checks.items()}, 'check_rows': {k: v[:50] for k, v in checks.items()},
               'seconds': round(time.time() - t0, 1)}
    json.dump(summary, atomic_open(out / 'build_info.json', 'w'), indent=1, default=str)
    print(json.dumps({k: v for k, v in summary.items() if k != 'check_rows'}, indent=1, default=str))


if __name__ == '__main__':
    main()
