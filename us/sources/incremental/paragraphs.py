"""Address regulatory paragraphs and return their identifiers and text."""


import json
import os
import re
import sys
import time

from lxml import etree

from us.build.lib import cfr_id, fingerprint, jdump
from . import outline

_US = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(_US, 'fetch') not in sys.path:
    sys.path.insert(0, os.path.join(_US, 'fetch'))
import cfr

SRC = 'pipeline:v8.4'
STAGE = 'v84'
CORE_LABEL = re.compile(r'\s*(\([0-9A-Za-z]+\)(?:\s*\([0-9A-Za-z]+\))*)')


def marked(el):

    chars, flags = [], []

    def walk(e, ital):
        if e.text:
            chars.extend(e.text)
            flags.extend([ital] * len(e.text))
        for c in e:
            if isinstance(c.tag, str):
                walk(c, ital or c.tag == 'I' or (c.tag == 'E' and c.get('T') in ('53', '54')))
            if c.tail:
                chars.extend(c.tail)
                flags.extend([ital] * len(c.tail))
    walk(el, False)
    return ''.join(chars), flags


def sections_of(path, wanted):
    tree = etree.parse(str(path))
    for div8 in tree.iter('DIV8'):
        if div8.get('TYPE') != 'SECTION' or div8.get('N') not in wanted:
            continue
        if any(a.get('TYPE') == 'APPENDIX' for a in div8.iterancestors()):
            continue
        yield div8


def section_rows(t, div8, today):

    n = div8.get('N')
    return block_rows(cfr_id(f'{t} CFR {n}'), f'{t} CFR {n}', [(el, p) for el, p in cfr.section_blocks(div8)], today)


_HEAD_TAG = re.compile(r'^(HD\d|HED1)$')
_HOLDS_HEADING = re.compile(r'^(P|FP.*|CITA|HD\d|HED1)$')


def _heading_block(h, printed_in):
    own = any(isinstance(x.tag, str) and _HEAD_TAG.match(x.tag) for x in h)
    t = re.sub(r'\s+', ' ', h.text or '').strip() if own else cfr._text(h)
    return (None, {'tag': 'HD', 'text': t, 'heading_tag': h.tag, 'printed_in': printed_in}) if t else None


def _container_element(ch):

    if ch.tag == 'FTNT':
        return []
    if ch.tag == 'TEXT':
        out = []
        for x in ch:
            if isinstance(x.tag, str):
                out += _container_element(x)
        return out
    kids = [x for x in ch if isinstance(x.tag, str)]
    if ch.tag == 'EXTRACT' and kids and all(_HEAD_TAG.match(x.tag) for x in kids) and not (ch.text or '').strip():


        return [b for b in (_heading_block(h, 'EXTRACT') for h in kids) if b]
    nested = [h for h in ch if isinstance(h.tag, str) and _HEAD_TAG.match(h.tag)] if _HOLDS_HEADING.match(ch.tag) else []
    if ch.tag == 'HED1' or (_HEAD_TAG.match(ch.tag) and nested):
        out = [_heading_block(ch, 'top')]
        out += [_heading_block(h, ch.tag) for h in nested]
        return [b for b in out if b]
    if not nested:
        return [(e, p) for e, p in cfr.section_blocks([ch]) if p['tag'] not in ('NOTE', 'FTNT')]
    if ch.tag in cfr._SKIP:
        return [b for b in (_heading_block(h, ch.tag) for h in nested) if b]
    import copy
    bare = copy.deepcopy(ch)
    for h in [h for h in bare if isinstance(h.tag, str) and _HEAD_TAG.match(h.tag)]:
        prev = h.getprevious()
        if h.tail:
            if prev is not None:
                prev.tail = (prev.tail or '') + h.tail
            else:
                bare.text = (bare.text or '') + h.tail
        bare.remove(h)
    out = [(e, p) for e, p in cfr.section_blocks([bare]) if p['tag'] not in ('NOTE', 'FTNT')]
    return out + [b for b in (_heading_block(h, ch.tag) for h in nested) if b]


_STATUTORY = re.compile(r'statutory\s+provisions?', re.I)
_OWN_CONTENT = {'P', 'FP', 'P-2', 'GPOTABLE', 'EXTRACT', 'NOTE', 'TABLE', 'MATH', 'GPH', 'img', 'FTNT', 'HD1', 'HD2', 'HD3'}


def _next_el(el):
    nxt = el.getnext()
    while nxt is not None and not isinstance(nxt.tag, str):
        nxt = nxt.getnext()
    return nxt


def _prev_el(el):
    prv = el.getprevious()
    while prv is not None and not isinstance(prv.tag, str):
        prv = prv.getprevious()
    return prv


def _is_statutory_group(el):
    if el is None or el.tag != 'DIV7' or el.get('TYPE') != 'SUBJGRP':
        return False
    head = el.find('HEAD')
    return head is not None and bool(_STATUTORY.search(''.join(head.itertext())))


def _empty_section(el):
    return el is not None and el.tag == 'DIV8' and el.get('TYPE') == 'SECTION' and \
        not any(isinstance(ch.tag, str) and (ch.tag in _OWN_CONTENT or FLUSH_EL.match(ch.tag)) for ch in el)


def statutory_lead(div8):

    grp = _next_el(div8)
    if not _empty_section(div8) or not _is_statutory_group(grp):
        return []
    lead = []
    for ch in grp:
        if not isinstance(ch.tag, str) or ch.tag == 'HEAD':
            continue
        if ch.tag.startswith('DIV'):
            break
        if ch.tag in ('P', 'FP') or FLUSH_EL.match(ch.tag):
            lead.append(ch)
    return lead


def container_blocks(el):


    out = []
    for ch in el:
        if not isinstance(ch.tag, str) or ch.tag in ('DIV6', 'DIV8', 'DIV9'):
            continue
        src = [x for x in ch if isinstance(x.tag, str)] if (ch.tag == 'DIV7' and ch.get('TYPE') == 'SUBJGRP') else [ch]
        if _is_statutory_group(ch) and _empty_section(_prev_el(ch)):
            taken = {id(x) for x in statutory_lead(_prev_el(ch))}
            src = [x for x in src if id(x) not in taken]
        for x in src:
            if ch.tag == 'DIV7' and ch.get('TYPE') == 'SUBJGRP' and x.tag == 'HEAD':
                continue
            out += _container_element(x)
    return out


FLUSH_EL = re.compile(r'^FP(\d*-[A-Z0-9]+)?$')
TEXT_ELEMENTS = ('P', 'FP')

EXAMPLE_START = re.compile(r'\s*Examples?\b')


_TIME_WORDS = r'(?:calendar|fiscal|business|tax(?:able)?|day|week|month|quarter|year|period|date)s?'
INTRO_WORDS = re.compile(rf'\bas follows\b|\bthe following\b(?!\s+{_TIME_WORDS}\b)', re.I)

FORM_INTRO = re.compile('\\b(?:(?:worded|reads?|read|state|states|appear|appears|printed|be)\\s+(?:substantially\\s+)?as\\s+follows|(?:in|on)\\s+(?:substantially\\s+)?the\\s+following\\s+form|(?:the\\s+)?following\\s+(?:form|format|language|wording|certification|statement|notice|legend|endorsement|clause|declaration|affidavit|text))\\b', re.I)

NOTE_TO = re.compile('^\\s*Notes?\\b[^:]{0,12}?\\bto\\s+(?:§+\\s*(?P<sec>\\d[0-9A-Za-z.\\-]*)\\s*(?P<smk>(?:\\(\\s*[A-Za-z0-9]+\\s*\\))*)|paragraph\\s+(?P<pmk>(?:\\(\\s*[A-Za-z0-9]+\\s*\\))+))(?!\\s*(?:,|and|or|through)\\s*\\()', re.I)


def introduces(text):


    t = (text or '').rstrip()
    if t[-1:] in (':', '—', '–', '-'):
        return True
    last = re.split(r'(?<=[.;?!])\s+(?=\S)', t)[-1]
    return bool(INTRO_WORDS.search(last))


def _read_items(blocks, flush):


    items = []
    for el, p in blocks:
        if el is not None and (el.tag == 'P' or (flush and FLUSH_EL.match(el.tag))):
            plain, fl = marked(el)
            lp = plain.lstrip()
            fl2 = fl[len(plain) - len(lp):]
            toks, lead, path_end = outline.parse_marker_full(lp, fl2)
            term = None if (toks or el.tag != 'P') else outline.term_of(lp, fl2)
            mm = re.match(r'(?:\s*\(\s*[A-Za-z0-9]+\s*\))+\s*', lp) if toks else None
            heading = False
            if mm and mm.end() < len(fl2) and fl2[mm.end()]:
                e = mm.end()
                while e < len(fl2) and fl2[e]:
                    e += 1
                run_text = lp[mm.end():e].rstrip()
                heading = bool(run_text) and (run_text[-1] in '.:;—–-' or lp[e:e + 1] in ('.', ':', ';', '—', '–', '-'))
            colon = lp.rstrip().endswith(':')
            emb = outline.term_embedded(lp, fl2) if term else []
            items.append((('L', toks, lead, heading, colon, path_end) if toks else ('U', term, emb) if (term and emb) else ('U', term) if term else None,
                          toks, lead, lp, fl2))
        else:
            items.append((None, [], 0, None, None))
    its = [x[0] for x in items]


    first = [k for k, x in enumerate(its) if x]
    if len(first) > 1 and its[first[0]][0] == 'U' and its[first[1]][0] == 'L' and its[first[1]][1][0][0] == 'a' \
            and not re.search(r'\b(means?|includes?|refers? to|is defined|has the meaning)\b', blocks[first[0]][1]['text'][:300]):
        its[first[0]] = None
        items[first[0]] = (None, [], 0, None, None)
    return items, its


def _quoted_form(blocks, its, f):

    pre = outline.resolve(its[:f])
    if not pre['ok']:
        return None
    tried = 0
    for i in range(f - 1, -1, -1):
        if its[i] is None or its[i][0] != 'L' or pre['results'][i] is None:
            continue
        txt = blocks[i][1]['text'] or ''
        if not FORM_INTRO.search(txt):
            continue
        tried += 1
        if tried > 3:
            break
        if i + 1 >= len(its) or its[i + 1] is not None:
            continue

        g = next((j for j in range(i + 1, f + 1) if its[j]), None)
        if g is None or its[g][0] != 'L':
            continue
        open_ = {}
        for kind, tok in pre['results'][i][0]:
            for k, o in outline.readings(tok):
                if k == kind:
                    open_[kind] = o
        rg = outline._readings(its[g][1][0])
        ital = its[g][1][0][1]
        if not any(k in open_ and o <= open_[k] for k, o, o2 in rg) or any(o == 1 and (k not in open_ or ital) for k, o, o2 in rg):
            continue
        for j in [j for j in range(g + 1, len(its)) if its[j]] + [len(its)]:
            if j < len(its) and its[j][0] == 'L':
                rj = outline._readings(its[j][1][0])
                inner = [q for q in range(g, j) if its[q] and its[q][0] == 'L']
                if inner and any(k == k2 and o2 + 1 == o for k, o, _ in rj for k2, _, o2 in outline._readings(its[inner[-1]][1][0])):
                    continue
            m = list(its)
            for q in range(i + 1, j):
                m[q] = None
            r = outline.resolve(m)
            if r['ok']:
                return m, (i, j), r
    return None


def _reading(blocks, flush):
    items, its = _read_items(blocks, flush)
    reason, form = None, None
    res = outline.resolve(its)
    if not res['ok']:
        res2 = outline.resolve(its, tolerant=True)
        ngap = sum(1 for x in res2['results'] if x and x[6]) if res2['ok'] else 0
        if res2['ok'] and (ngap <= 5 or ngap <= 0.1 * sum(1 for x in its if x)):
            res = res2
        else:
            q = _quoted_form(blocks, its, res['reason'][0])
            if q:
                its, form, res = q
            elif res2['ok']:
                res, reason = res2, f'{ngap} skipped labels'
            else:
                res, reason = res2, f"no reading at p{res['reason'][0]} {res['reason'][1]}"
    gaps = sum(1 for x in res['results'] if x and x[6]) if res['ok'] else 0
    return {'items': items, 'its': its, 'res': res, 'reason': reason, 'form': form, 'gaps': gaps}


def _keeps_places(R, R1):


    if R['reason'] is not None:
        return True
    for k, it in enumerate(R['its']):
        if it and R['res']['results'][k] is not None:
            r1 = R1['res']['results'][k] if R1['its'][k] else None
            if r1 is None or outline.render(r1[0]) != outline.render(R['res']['results'][k][0]):
                return False
    return True


def _text_pos(lp, text, start):


    want = sum(1 for ch in lp[:start] if not ch.isspace())
    i = c = 0
    n = len(text)
    while i < n and c < want:
        if not text[i].isspace():
            c += 1
        i += 1
    while i < n and text[i].isspace():
        i += 1
    a = ''.join(ch for ch in lp[start:start + 40] if not ch.isspace())
    b = ''.join(ch for ch in text[i:i + 80] if not ch.isspace())[:len(a)]
    return i if a and a == b else None


def _run_in_pieces(text, item, lp, fl2, embedded):

    if item[0] == 'U':
        st = outline.term_embedded_start(lp, fl2)
        groups = [(st, len(item[2]))] if st is not None else []
    else:
        groups = outline.embedded_groups(lp, fl2)
    K = len(embedded)
    out, c = [], 0
    for start, n in groups:
        if c >= K:
            break
        upto = min(c + n, K)
        pos = _text_pos(lp, text, start)
        if pos is None:
            return None
        out.append((pos, upto, upto - c - 1))
        c += n
    if c < K or not out:
        return None
    bounds = [x[0] for x in out] + [len(text)]
    if not text[:bounds[0]].strip() or any(not text[bounds[q]:bounds[q + 1]].strip() for q in range(len(out))):
        return None
    if any(b <= a for a, b in zip(bounds, bounds[1:-1])):
        return None
    return out


def _chain_key(chain):
    return tuple((kind == 'u', t) for kind, t in chain)


def block_rows(sid, cite, blocks, today, extra=None, split=True):

    facts = [{'jurisdiction': 'us', 'node': sid, 'field': 'address', 'value': cite, 'source': SRC, 'source_kind': 'pipeline',
              'date': today, 'stage': STAGE, 'chosen': True, 'role': 'value'}]
    if not blocks:
        return [], facts, 'empty'
    R = _reading(blocks, False)
    if any(el is not None and FLUSH_EL.match(el.tag) and outline.TOKEN.match(p['text'] or '') for el, p in blocks):
        R1 = _reading(blocks, True)
        if R1['reason'] is None and (R['reason'] is not None or R1['gaps'] <= R['gaps']) and _keeps_places(R, R1):
            R = R1
    items, its, res, reason = R['items'], R['its'], R['res'], R['reason']
    masked = set(range(R['form'][0] + 1, R['form'][1])) if R['form'] else set()
    settled = reason is None
    specs = []
    outer_of, pieces_of = {}, {}
    last_struct = None
    for k, (el, p) in enumerate(blocks):
        text = p['text']
        a = {'tag': p['tag'], '_has_text_key': True, 'section': sid, **(extra or {}),
             **{x: v for x, v in p.items() if x not in ('tag', 'text') and v is not None}}
        item0, toks, lead, lp, fl2 = items[k]
        item = its[k]
        if lp is not None and k not in masked:
            label = outline.label_of(toks, lead) if toks else ''
        elif lp is not None:
            label = ''
        else:
            m = CORE_LABEL.match(text)
            label = m.group(1).replace(' ', '') if m else ''
        if item and item[0] == 'U':
            label = f'“{item[1]}”'
        sp = {'k': k, 'text': text, 'label': label or None, 'attrs': a, 'parent': None, 'chain': None}
        if item:
            if settled:
                chain, par, depth, ital, implicit, embedded, gap = res['results'][k]
                a.update({'role': 'structural', 'depth': depth, 'chain': outline.render(chain), 'italic': ital})
                if item[0] == 'U':
                    a['term'] = item[1]
                if implicit:
                    a['implicit'] = implicit
                if gap:
                    a['label_gap'] = True
                sp.update({'chain': list(chain), 'par_block': par, 'depth': depth})
                pieces = _run_in_pieces(text, item, lp, fl2, embedded) if (split and embedded and lp is not None) else None
                if embedded and not pieces:
                    a['embedded'] = embedded
                outer_of[k] = len(specs)
                pieces_of[k] = [len(specs)]
                if pieces:
                    sp['text'] = text[:pieces[0][0]].rstrip()
                    a['run_in_heading'] = True
                specs.append(sp)
                for q, (pos, upto, nimp) in enumerate(pieces or []):
                    end = pieces[q + 1][0] if q + 1 < len(pieces) else len(text)
                    pchain = list(chain) + [('e', d.strip('()')) for d in embedded[:upto]]
                    pa = {'tag': p['tag'], '_has_text_key': True, 'section': sid, **(extra or {}), 'role': 'structural',
                          'depth': depth + upto, 'chain': outline.render(pchain), 'italic': bool(toks[lead + upto - 1][1])
                          if item[0] == 'L' and lead + upto - 1 < len(toks) else False, 'run_in': True}
                    if nimp:
                        pa['implicit'] = embedded[upto - 1 - nimp:upto - 1]
                    pieces_of[k].append(len(specs))
                    specs.append({'k': k, 'text': text[pos:end].strip(), 'label': embedded[upto - 1], 'attrs': pa,
                                  'parent': pieces_of[k][-2], 'chain': pchain, 'depth': depth + upto, 'piece': True})
            else:
                a.update({'role': 'structural', 'chain': label, 'structure': 'flat', 'flat_reason': reason})
                outer_of[k] = len(specs)
                pieces_of[k] = [len(specs)]
                specs.append(sp)
            last_struct = k
        else:
            if not settled:
                a.update({'role': 'continuation' if last_struct is not None else 'lead', 'structure': 'flat', 'flat_reason': reason})
                if last_struct is not None:
                    sp['parent'] = outer_of[last_struct]
            specs.append(sp)
    if settled:
        _settle_parents(specs, outer_of, pieces_of)
        _attach_continuations(sid, cite, blocks, its, specs, outer_of, pieces_of, masked)
    ids = [f'{sid}#p{j}' for j in range(len(specs))]
    rows = []
    for j, sp in enumerate(specs):
        a = sp['attrs']
        a['order'] = j
        par = sp['parent']
        parent = ids[par] if isinstance(par, int) else sid
        if settled and a.get('role') == 'continuation' and isinstance(par, int):
            a['continues'] = ids[par]
        rows.append({'jurisdiction': 'us', 'id': ids[j], 'kind': 'paragraph', 'label': sp['label'] or None, 'text': sp['text'],
                     'source_url': None, 'fingerprint': fingerprint(sp['text']), 'parent': parent, 'attrs': jdump(a)})
        if settled and a.get('role') == 'structural':
            facts.append({'jurisdiction': 'us', 'node': ids[j], 'field': 'address', 'value': outline.address(cite, sp['chain']),
                          'source': SRC, 'source_kind': 'pipeline', 'date': today, 'stage': STAGE, 'chosen': True, 'role': 'value'})
    return rows, facts, 'settled' if settled else 'flat'


def _settle_parents(specs, outer_of, pieces_of):


    for sp in specs:
        if sp.get('chain') is None or sp.get('piece'):
            continue
        pb = sp.get('par_block')
        if pb is None:
            sp['parent'] = None
            continue
        best = outer_of[pb]
        own = _chain_key(sp['chain'])
        for s in pieces_of[pb][1:]:
            pk = _chain_key(specs[s]['chain'])
            if len(pk) < len(own) and own[:len(pk)] == pk:
                best = s
        sp['parent'] = best
        if best != outer_of[pb]:
            imp = [f'({t})' for kind, t in sp['chain'][len(specs[best]['chain']):-1] if kind != 'u']
            if imp:
                sp['attrs']['implicit'] = imp
            else:
                sp['attrs'].pop('implicit', None)


def _opener(specs, L, N):


    lc = specs[L]['chain']
    if N is None:
        if lc and lc[-1][0] == 'u':
            return L
        par = specs[L]['parent']
        if par is None:
            return L
        return par if len(specs[par]['chain']) == len(lc) - 1 else L
    nc = specs[N]['chain']
    if len(lc) < len(nc):
        return L
    a = L
    while a is not None and len(specs[a]['chain']) > len(nc):
        a = specs[a]['parent']
    if a is None:
        return L
    if len(specs[a]['chain']) != len(nc) or _chain_key(specs[a]['chain'][:-1]) != _chain_key(nc[:-1]):
        return L
    return a


def _footnote_refs(el):


    strict, loose = set(), set()
    for su in el.iter('SU'):
        if any(x.tag == 'FTNT' for x in su.iterancestors()):
            continue
        t = (su.text or '').strip()
        if not t:
            continue
        loose.add(t)
        nx = su.getnext()
        if nx is not None and nx.tag == 'FTREF':
            strict.add(t)
    return strict or loose


def _attach_continuations(sid, cite, blocks, its, specs, outer_of, pieces_of, masked):


    by_chain = {}
    for s, sp in enumerate(specs):
        if sp.get('chain') is not None:
            by_chain.setdefault(outline.render(sp['chain']), s)
    refs = {}
    if any(p['tag'] == 'FTNT' for _, p in blocks):
        refs = {k: _footnote_refs(blocks[k][0]) for k in outer_of if blocks[k][0] is not None}
    own_sec = cite.split(' CFR ', 1)[-1]
    row_of = {}
    for s, sp in enumerate(specs):
        if sp.get('chain') is None:
            row_of[sp['k']] = s
    n = len(blocks)
    k = 0
    struct = sorted(outer_of)
    while k < n:
        if its[k]:
            k += 1
            continue
        k0 = k
        while k < n and not its[k]:
            k += 1
        run = range(k0, k)
        before = [b for b in struct if b < k0]
        if not before:
            for q in run:
                specs[row_of[q]]['attrs']['role'] = 'lead'
            continue
        L = pieces_of[before[-1]][-1]
        N = outer_of[k] if k < n else None
        Y = _opener(specs, L, N)
        stop = any(blocks[q][1]['tag'] == 'EXAMPLE' or EXAMPLE_START.match(blocks[q][1]['text'] or '') for q in run) \
            or introduces(specs[L]['text'])


        head = next((q for q in run if blocks[q][1]['tag'] not in ('NOTE', 'FTNT')), None)
        if head is None or blocks[head][0] is None or blocks[head][0].tag not in TEXT_ELEMENTS:
            stop = True
        moving = False
        for q in run:
            sp = specs[row_of[q]]
            a = sp['attrs']
            a['role'] = 'continuation'
            tag = blocks[q][1]['tag']
            target = L
            if q in masked:
                a['quoted_form'] = True
            elif tag == 'NOTE' and (m := NOTE_TO.match(blocks[q][1]['text'] or '')):
                if m.group('sec') is not None:
                    mk = re.sub(r'\s+', '', m.group('smk') or '')
                    hit = (('section' if not mk else by_chain.get(mk)) if m.group('sec').rstrip('.-') == own_sec else None)
                else:
                    mk = re.sub(r'\s+', '', m.group('pmk'))
                    hit = by_chain.get(mk)
                if hit is not None:
                    target = hit
                    a['note_to'] = 'section' if hit == 'section' else mk
                elif moving:
                    target = Y
            elif tag == 'FTNT':
                num = blocks[q][1].get('footnote')
                hit = None
                for b in reversed([b for b in before if b in refs]):
                    if num and num in refs[b]:
                        rows_b = pieces_of[b]
                        hit = next((s for s in reversed(rows_b)
                                    if re.search(rf'(?<![\w.]){re.escape(num)}(?![\w.])', specs[s]['text'] or '')), rows_b[-1])
                        break
                target = hit if hit is not None else (Y if moving else L)
            else:
                if not moving and Y != L and q == head and not stop:
                    moving = True
                if moving:
                    target = Y
                    a['after_list'] = True
            sp['parent'] = None if target == 'section' else target


ACCT_HEAD = re.compile(r'^(\d+(?:[.-]\d+)*[A-Za-z]?)\.?\s+(?=\S)')
NUM_ITEM = re.compile(r'^(\d+(?:-\d+)?)(?:\.\s+|\s+(?=[A-Z“"]))')
LETTER = re.compile(r'^([A-Z])\.\s+')
_SMALL = {'and', 'or', 'of', 'for', 'to', 'the', 'in', 'on', 'a', 'an', 'by'}


def _group_name(t):
    t = re.sub(r'\s+', ' ', t).strip().rstrip('.:').strip()
    if t.isupper():
        t = ' '.join(w.lower() if (i and w.lower() in _SMALL) else w.capitalize() for i, w in enumerate(t.split()))
    return t


def _prefix(group, text=''):


    g = (group or '').lower()
    if 'definition' in g:
        return 'Definition'
    if 'instruction' in g:
        pre = re.split(r'\binstructions?\b', group, flags=re.I)[0].strip()
        return f'{pre} Instruction' if pre else 'Instruction'
    if 'account' in g:
        return 'Account'
    if group:
        return group
    return 'Definition' if re.search(r'\b(means|refers to)\b', text[:300]) else 'Item'


def is_accounts(blocks):


    heads = [p['text'] for e, p in blocks if p['tag'] == 'HD']
    return any(ACCT_HEAD.match(h) for h in heads) or sum(1 for h in heads if re.search(r'instructions|accounts|definitions', h, re.I)) >= 2


def _run_rows(sid, unit_id, unit_cite, run, blocks, ids, today, head=None):


    sub = [blocks[k] for k in run]
    tries = [(None, sub)]
    if head is not None and blocks[head][0] is not None:
        t = blocks[head][1]['text']
        m = outline.EMBED.search(t, 0, min(len(t), outline.EMBED_WINDOW))
        if m:
            synth = etree.Element('P')
            synth.text = t[m.start():].lstrip()
            tries.append((synth, [(synth, {'tag': 'P', 'text': synth.text})] + sub))
    best = None
    for synth, bl in tries:
        rows, facts, st = block_rows('TMP', unit_cite, bl, today, split=False)
        gaps = sum(1 for r in rows if '"label_gap"' in r['attrs'])
        key = (st != 'settled', gaps)
        if best is None or key < best[0]:
            best = (key, synth, rows, facts, st)
    _, synth, rows, facts, st = best
    off = 1 if synth is not None else 0
    tmp = {f'TMP#p{i}': ids[k] for i, k in enumerate(run, off)}
    if synth is not None:
        tmp['TMP#p0'] = ids[head]
    tmp['TMP'] = unit_id or sid
    emb = None
    out_rows = []
    for r in rows:
        a = json.loads(r['attrs'])
        if synth is not None and r['id'] == 'TMP#p0':
            emb = a.get('chain')
            continue
        i = int(r['id'].rsplit('#p', 1)[1])
        a['section'] = sid
        a['order'] = run[i - off]
        if a.get('continues'):
            a['continues'] = tmp.get(a['continues'], a['continues'])
        if a.get('role') == 'lead' and unit_id:
            a['role'] = 'continuation'
            a['continues'] = unit_id
        if a.get('role') == 'continuation' and not a.get('continues') and unit_id and not a.get('structure'):
            a['continues'] = unit_id
        out_rows.append({**r, 'id': tmp[r['id']], 'parent': tmp.get(r['parent'], r['parent']), 'attrs': a})
    out_facts = [{**f, 'node': tmp[f['node']]} for f in facts if f['node'] != 'TMP' and not (synth is not None and f['node'] == 'TMP#p0')]
    return out_rows, out_facts, st, emb


def accounts_rows(sid, cite, blocks, today, extra=None):


    n = len(blocks)
    ids = [f'{sid}#p{k}' for k in range(n)]
    units = {}
    group = gaddr = None
    item = letter = None
    for k, (el, p) in enumerate(blocks):
        t = (p['text'] or '').strip()
        if p['tag'] == 'HD':
            if re.fullmatch(r'items?', t, re.I) or t[:1].islower():
                continue
            m = ACCT_HEAD.match(t)
            if m:
                d = 1 if group else 0
                units[k] = ('account', f'{cite} Account {m.group(1)}', m.group(1), d, ids[gaddr[0]] if group else sid, None)
                item, letter = (k, units[k][1], d), None
            else:
                group = _group_name(t)
                gaddr = (k, f'{cite} {group}')
                units[k] = ('group', gaddr[1], group, 0, sid, None)
                item = letter = None
            continue
        if el is None or el.tag != 'P':
            continue
        m = NUM_ITEM.match(t)
        if m and _prefix(group) != 'Account':
            d = 1 if group else 0
            rest = t[m.end():]
            lm = LETTER.match(rest)
            units[k] = ('item', f'{cite} {_prefix(group, t)} {m.group(1)}', m.group(1), d, ids[gaddr[0]] if group else sid,
                        f'({lm.group(1)})' if lm else None)
            item, letter = (k, units[k][1], d), None
            continue
        lm = LETTER.match(t)
        if lm:
            up = item or ((gaddr[0], gaddr[1], 0) if group else None)
            base = up[1] if up else cite
            d = up[2] + 1 if up else 0
            units[k] = ('letter', f'{base}({lm.group(1)})', f'{lm.group(1)}.', d, ids[up[0]] if up else sid, None)
            letter = (k, units[k][1], d)
    facts = []
    rows = [None] * n
    order = sorted(units)
    starts = [0] + [k + 1 for k in order]
    ends = order + [n]
    owners = [None] + order
    flat_runs = 0
    for owner, a0, a1 in zip(owners, starts, ends):
        run = list(range(a0, a1))
        if owner is not None:
            lvl, addr, label, depth, parent, emb = units[owner]
            el, p = blocks[owner]
            a = {'tag': p['tag'], '_has_text_key': True, 'section': sid, 'order': owner, **(extra or {}),
                 **{x: v for x, v in p.items() if x not in ('tag', 'text') and v is not None},
                 'role': 'structural', 'depth': depth, 'chain': addr[len(cite):].strip(), 'accounts_level': lvl}
            if emb:
                a['embedded'] = [emb]
            rows[owner] = {'jurisdiction': 'us', 'id': ids[owner], 'kind': 'paragraph', 'label': label, 'text': p['text'],
                           'source_url': None, 'fingerprint': fingerprint(p['text']), 'parent': parent, 'attrs': a}
            facts.append({'jurisdiction': 'us', 'node': ids[owner], 'field': 'address', 'value': addr, 'source': SRC,
                          'source_kind': 'pipeline', 'date': today, 'stage': STAGE, 'chosen': True, 'role': 'value'})
        if not run:
            continue
        if owner is None:
            rr, ff, st, e2 = _run_rows(sid, None, cite, run, blocks, ids, today)
        else:
            ucite = addr + (emb or '')
            rr, ff, st, e2 = _run_rows(sid, ids[owner], ucite, run, blocks, ids, today, head=owner if not emb else None)
            if e2:
                rows[owner]['attrs']['embedded'] = [e2]
        flat_runs += st != 'settled'
        for r in rr:
            a = r['attrs']
            if owner is not None and 'depth' in a:
                a['depth'] = int(a['depth']) + units[owner][3] + 1
            a.update({x: v for x, v in (extra or {}).items()})
            rows[int(r['id'].rsplit('#p', 1)[1])] = r
        facts += ff
    for r in rows:
        r['attrs'] = jdump(r['attrs'])
    return rows, facts, 'settled' if not flat_runs else 'flat'


def title_rows(t, xml_path, wanted):

    today = time.strftime('%Y-%m-%d')
    P, F, status = [], [], {}
    for div8 in sections_of(xml_path, set(wanted)):
        rows, facts, st = section_rows(str(t), div8, today)
        lead = statutory_lead(div8) if st == 'empty' else []
        if lead:
            n = div8.get('N')
            rows, facts, st = block_rows(cfr_id(f'{t} CFR {n}'), f'{t} CFR {n}', list(cfr.section_blocks(lead)), today,
                                         extra={'text_from': 'statutory_provision_group'})
        P += rows
        F += facts
        status[div8.get('N')] = st
    return P, F, status


def container_title_rows(t, xml_path, id_of):


    today = time.strftime('%Y-%m-%d')
    P, F, status = [], [], {}
    tree = etree.parse(str(xml_path))
    for el in tree.iter('DIV5', 'DIV6'):
        if el.get('TYPE') not in ('PART', 'SUBPART') or any(a.get('TYPE') == 'APPENDIX' for a in el.iterancestors()):
            continue
        blocks = container_blocks(el)
        if not blocks:
            continue
        got = id_of(el)
        if not got:
            continue
        nid, cite = got
        ex = {'cite': cite, 'container': el.get('TYPE').lower()}
        rows, facts, st = block_rows(nid, cite, blocks, today, extra=ex)
        if st == 'flat' and is_accounts(blocks):
            rows, facts, st = accounts_rows(nid, cite, blocks, today, extra=ex)
            st = 'accounts ' + st
        P += rows
        F += [f for f in facts if f['node'] != nid]
        status[nid] = st
    return P, F, status
