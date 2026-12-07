"""Read eCFR XML and write the hierarchy, sections and text of the Code of Federal Regulations."""


try:
    from us.build.atomic import atomic_open, atomic_write_text, atomic_write_bytes
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_open, atomic_write_text, atomic_write_bytes
import argparse
from us.build.resources import connect, required_path
import collections
import csv
import datetime
import glob
import hashlib
import html
import json
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import Pool
from pathlib import Path

from us.build import lib
from us.build.lib import cfr_id, fingerprint, jdump, write_table

LOADER = 'us.build.loaders.cfr_tree'
STAGE = 'cfr_tree'
J = 'us'
RENDERER = 'https://www.ecfr.gov/api/renderer/v1/content/enhanced'
USER_AGENT = 'regulations-structure-check/1.0'


def source_of(date):
    return f'ecfr {date} ({LOADER})'


def page_source_of(date):
    return f'ecfr page {date} ({LOADER})'


def release_point():

    return os.environ.get('RC_USLM_RELEASE') or json.load(open(required_path('USLM_XML_DIR') / 'release_point.json'))['release_point']


def ordinal(n):
    s = 'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')
    return f'{n}{s}'


def unique_addresses(nodes):


    order = sorted(nodes, key=lambda i: (nodes[i]['section'], nodes[i]['order'], i))
    groups = collections.defaultdict(list)
    for i in order:
        groups[nodes[i]['addr']].append(i)
    shared = {a: ids for a, ids in groups.items() if len(ids) > 1}
    new, ordinal_of = {}, {}
    taken = collections.defaultdict(set)
    holders = collections.Counter()
    for nid in order:
        n = nodes[nid]
        cand = n['addr']
        pn = nodes.get(n['parent'])
        if pn is not None and new.get(n['parent'], pn['addr']) != pn['addr'] and cand.startswith(pn['addr']):
            cand = new[n['parent']] + cand[len(pn['addr']):]
        final = cand
        if final in taken[n['section']]:
            k = holders[(n['section'], cand)] + 1
            while f'{cand} ({ordinal(k)})' in taken[n['section']]:
                k += 1
            final = f'{cand} ({ordinal(k)})'
            ordinal_of[nid] = k
        holders[(n['section'], cand)] += 1
        taken[n['section']].add(final)
        new[nid] = final
    add = {}
    for a, ids in shared.items():
        add.setdefault(ids[0], {})['address_shared'] = len(ids)
    first_of = {a: ids[0] for a, ids in shared.items()}
    for i in order:
        if new[i] == nodes[i]['addr']:
            continue
        a = add.setdefault(i, {})
        a['address_printed'] = nodes[i]['addr']
        fo = first_of.get(nodes[i]['addr'])
        if fo and fo != i:
            a['address_duplicate_of'] = fo
        if i in ordinal_of:
            a['address_ordinal'] = ordinal_of[i]
        else:
            a['address_inherited_from_parent'] = True
    return new, add


MARK_RE = re.compile(r'^(?:\s*\(\s*[A-Za-z0-9]{1,12}\s*\))+\s*')
P_RE = re.compile(r'<p\b([^>]*)>(.*?)</p>', re.S)
SEG = re.compile(r'“[^”]*”|\([^)]*\)')


def page_dir(date):
    return required_path('RC_CFR_PAGES') / date


def page_file(date, t, n):
    return page_dir(date) / f"title-{t}_section-{re.sub(r'[^0-9A-Za-z.()-]', '_', n)}.html"


TITLES_JSON = 'https://www.ecfr.gov/api/versioner/v1/titles.json'
_PAGE_INFO = {}


def page_info(snapshot):


    if snapshot not in _PAGE_INFO:
        d = page_dir(snapshot)
        titles = {}
        if (d / 'titles.json').exists():
            for x in json.load(open(d / 'titles.json'))['titles']:
                if x.get('up_to_date_as_of'):
                    titles[str(x['number'])] = x['up_to_date_as_of']
        man, fps, files = {}, {}, {}
        if (d / 'manifest.csv').exists():
            for r in csv.DictReader(open(d / 'manifest.csv', encoding='utf-8')):
                m = re.search(r'/enhanced/(\d{4}-\d\d-\d\d)/', r['url'])
                man[r['section']] = r.get('page_date') or (m.group(1) if m else snapshot)
                files[r['section']] = r['file']
                if r.get('section_fingerprint'):
                    fps[r['section']] = r['section_fingerprint']
        _PAGE_INFO[snapshot] = {'titles': titles, 'manifest': man, 'fingerprint': fps, 'file': files}
    return _PAGE_INFO[snapshot]


def earlier_page(snapshot, sid, fp):


    if not required_path('RC_CFR_PAGES').exists():
        return None
    for d in sorted((x.name for x in required_path('RC_CFR_PAGES').iterdir() if x.is_dir() and re.fullmatch(r'\d{4}-\d\d-\d\d', x.name) and x.name < snapshot),
                    reverse=True):
        info = page_info(d)
        if info['fingerprint'].get(sid) == fp and info['file'].get(sid) and (page_dir(d) / info['file'][sid]).exists():
            return page_dir(d) / info['file'][sid], info['manifest'][sid]
    return None


def record_fingerprints(entries):


    by = collections.defaultdict(dict)
    for d, sid, fp in entries:
        by[d][sid] = fp
    for d, fps in by.items():
        man = page_dir(d) / 'manifest.csv'
        if not man.exists():
            continue
        rows = list(csv.DictReader(open(man, encoding='utf-8')))
        for r in rows:
            if not r.get('section_fingerprint') and r['section'] in fps:
                r['section_fingerprint'] = fps[r['section']]
        tmp = man.with_name(man.name + '.part')
        with atomic_open(tmp, 'w', newline='', encoding='utf-8') as fh:
            w = csv.DictWriter(fh, fieldnames=MANIFEST_COLS)
            w.writeheader()
            w.writerows({k: r.get(k, '') for k in MANIFEST_COLS} for r in rows)
        os.replace(tmp, man)
        _PAGE_INFO.pop(d, None)


def ensure_titles_json(snapshot):

    f = page_dir(snapshot) / 'titles.json'
    if f.exists():
        return False
    f.parent.mkdir(parents=True, exist_ok=True)
    _wait()
    req = urllib.request.Request(TITLES_JSON, headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'})
    with _OPENER.open(req, timeout=90) as r:
        body = r.read()
    json.loads(body)
    tmp = f.with_name(f.name + '.part')
    atomic_write_bytes(tmp, body)
    os.replace(tmp, f)
    _PAGE_INFO.pop(snapshot, None)
    return True


def page_url(date, t, chapter, part, n):
    return f'{RENDERER}/{date}/title-{t}?' + (f'chapter={chapter}&' if chapter else '') + (f'part={part}&' if part else '') + f'section={n}'


def norm_key(s, n=30):
    t = html.unescape(s)
    rest = MARK_RE.sub('', t)
    return re.sub(r'[^a-z0-9]', '', (rest or t).lower())[:n]


def unescape_all(s):

    for _ in range(3):
        t = html.unescape(s)
        if t == s:
            break
        s = t
    return s


def ecfr_paras(body):
    out = []
    for m in P_RE.finditer(body):
        attrs, inner = m.group(1), m.group(2)
        dt = re.search(r'data-title="([^"]*)"', attrs)


        pid = None if dt else re.search(r'\bid="p-([^"]*\))"', attrs)
        text = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', '', inner))).strip()
        title = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', unescape_all(dt.group(1)))).strip() if dt else \
            unescape_all(pid.group(1)).strip() if pid else None
        out.append({'title': title, 'text': text, '_key': norm_key(text, 400), 'from_id': bool(pid)})
    return out


def align(ours_texts, ec):

    ptr, res = 0, []
    for text in ours_texts:
        key = norm_key(text, 400)
        hit = None
        for j in range(ptr, len(ec)):
            k2 = ec[j]['_key']
            if key and len(k2) >= 4 and key.startswith(k2[:400]):
                hit = j
                break
        if hit is not None:
            ptr = hit + 1
        res.append(hit)
    return res


def segs_of(address, cite):

    rest = address[len(cite):] if address.startswith(cite) else address
    return tuple(SEG.findall(rest))


def chain_of(segs):
    out, prev_u = '', False
    for s in segs:
        u = s.startswith('“')
        out += (' ' if (u or prev_u) else '') + s
        prev_u = u
    return out


LABEL_TOK = re.compile(r'\(\s*([A-Za-z0-9]{1,12})\s*\)')
SPACED_TOK = re.compile(r' ?\(\s*([A-Za-z0-9]{1,12})\s*\)')
S_LABEL = re.compile(r'(S\d+(?:\.\d+)*)\.?(?=[\s(]|$)')
QA_LABEL = re.compile(r'((?:Q&A|Q|A)-[A-Z]?\d+[A-Za-z]?)(?:\s*[:.]|\s)')
QA_TOK = re.compile(r'(?:Q&A|Q|A)-[A-Z]?\d+[A-Za-z]?$')
ADDR_TOK = re.compile(r'(?:Q&A|Q|A)-[A-Z]?\d+[A-Za-z]?[:.]?|S\d+(?:\.\d+)*|“[^”]*”|\(\s*[^()]*?\s*\)')
REFERENCE = re.compile(r'(?:\s*,?\s*(?:(?:and|or)\s+)?\(\s*[A-Za-z0-9]{1,12}\s*\))*\s+of\s+this\b')
ROMAN_LOWER = re.compile(r'^(?=[ivxlc]+$)c{0,3}(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})$')
_RV = {'i': 1, 'v': 5, 'x': 10, 'l': 50, 'c': 100}


def leading_labels(text):


    t = (text or '').lstrip()
    m = S_LABEL.match(t) or QA_LABEL.match(t)
    if m:
        first, pos = [m.group(1)], m.end()
    else:
        m = LABEL_TOK.match(t)
        if not m:
            return [], []
        first, pos = [m.group(1)], m.end()
    strict, p = list(first), pos
    while (m := LABEL_TOK.match(t, p)):
        strict.append(m.group(1))
        p = m.end()
    if REFERENCE.match(t, p):
        return [], []
    spaced, p = list(first), pos
    while (m := SPACED_TOK.match(t, p)):
        spaced.append(m.group(1))
        p = m.end()
    return strict, spaced


def addr_spans(address, cite):

    off = len(cite) if address.startswith(cite) else 0
    out = []
    for m in ADDR_TOK.finditer(address[off:]):
        x = m.group(0)
        tok = x if x.startswith('“') else x.strip('()').strip() if x.startswith('(') else x.rstrip(':.')
        out.append((tok, off + m.start(), off + m.end()))
    return out


def addr_tokens(address, cite):


    return [t for t, _, _ in addr_spans(address, cite)]


def _new_run(tok):
    return tok.startswith('“') or bool(S_LABEL.fullmatch(tok)) or bool(QA_TOK.match(tok))


def _roman(tok):
    v = [_RV[ch] for ch in tok]
    return sum(-x if i + 1 < len(v) and x < v[i + 1] else x for i, x in enumerate(v))


def _levels(tok):


    if tok.isdigit():
        return {1, 4, 7, 10, 13}
    if tok.isalpha() and tok.isupper():
        return {3, 6, 9, 12}
    if tok.isalpha() and tok.islower():
        out = {2, 5, 8, 11, 14} if ROMAN_LOWER.match(tok) else set()
        if len(set(tok)) == 1:
            out.add(0)
        return out
    return set()


def well_formed(toks, letter_then_roman=False):


    runs, after_s = [[]], [False]
    for s in toks:
        if _new_run(s):
            runs.append([])
            after_s.append(bool(S_LABEL.fullmatch(s)))
        else:
            runs[-1].append(s)
    for r, s_run in zip(runs, after_s):
        if not r:
            continue
        skip = letter_then_roman or s_run
        states = _levels(r[0])
        for tok in r[1:]:
            lv = _levels(tok)
            states = {l for l in lv if l - 1 in states} | ({2} if skip and 2 in lv and 0 in states else set())
            if not states:
                return False
        if not states:
            return False
    return True


def _predecessors(tok):

    if _new_run(tok):
        return None
    if tok.isdigit():
        return None if int(tok) <= 1 else [str(int(tok) - 1)]
    out = []
    if tok.isalpha() and len(set(tok)) == 1:
        ch, n = tok[0], len(tok)
        if ch in 'aA' and n == 1:
            return None
        out.append(chr(ord(ch) - 1) * n if ch not in 'aA' else ('z' if ch == 'a' else 'Z') * (n - 1))
    if ROMAN_LOWER.match(tok.lower()):
        v = _roman(tok.lower())
        if v == 1:
            return None
        prev = [k for k in ROMAN_TABLE if ROMAN_TABLE[k] == v - 1]
        out += [p.upper() if tok.isupper() else p for p in prev]
    return out or None


ROMAN_TABLE = {}
for _n in range(1, 400):
    _s, _x = '', _n
    for _v, _r in ((100, 'c'), (90, 'xc'), (50, 'l'), (40, 'xl'), (10, 'x'), (9, 'ix'), (5, 'v'), (4, 'iv'), (1, 'i')):
        while _x >= _v:
            _s += _r
            _x -= _v
    ROMAN_TABLE[_s] = _n


def page_consistent(toks, page_paths):


    for k in range(len(toks)):
        pre = _predecessors(toks[k])
        if pre is None:
            continue
        if not any(tuple(toks[:k]) + (p,) in page_paths for p in pre):
            return False
    return True


def supplement_numbering(cite):

    m = re.match(r'48 CFR (\d+)\.', cite)
    return bool(m) and int(m.group(1)) >= 200


def _alnum(s):
    return re.sub(r'[^a-z0-9]', '', (s or '').lower())


def _complete(page_addr, spans, label):


    toks = [t for t, _, _ in spans]
    for k in range(min(len(toks), len(label)), 0, -1):
        tail = toks[-k:]
        if tail[0] != label[0] or any(_new_run(x) for x in tail):
            continue
        it = iter(label)
        if all(x in it for x in tail):
            start = spans[-k][1]
            return page_addr[:start] + ''.join(f'({x})' for x in label)
    return None


def _successor(page_addr, spans, label, sup):


    if len(label) != 1 or _new_run(label[0]):
        return None
    want = _predecessors(label[0])
    if not want:
        return None
    for k in range(len(spans) - 1, -1, -1):
        tok, start, _ = spans[k]
        if tok in want and _levels(tok) & _levels(label[0]):
            done = page_addr[:start] + f'({label[0]})'
            toks = [t for t, _, _ in spans[:k]] + [label[0]]
            return done if well_formed(toks, sup) else None
    return None


def check_page_address(r, page_addr, cite, mode, page_paths=frozenset(), prev_toks=None):

    strict, spaced = leading_labels(r['text'])
    spans = addr_spans(page_addr, cite)
    page = [t for t, _, _ in spans]
    ours = addr_tokens(r['address'], cite) if r['address'] else None
    sup = supplement_numbering(cite)

    def formed(tk):
        return well_formed(tk, sup) or page_consistent(tk, page_paths)
    if strict:
        if not any(lab and page[-len(lab):] == lab for lab in (strict, spaced)):
            done = _complete(page_addr, spans, strict) if len(strict) > 1 else None
            if done and well_formed(addr_tokens(done, cite), sup):
                return True, done

            if page and not _new_run(page[-1]) and not _new_run(strict[0]) and well_formed(page + strict, sup)                     and (well_formed(page, sup) or page_consistent(page, page_paths)):
                return True, page_addr + ''.join(f'({x})' for x in strict)
            if len(strict) > 1 and page and page[-1] == strict[0]:
                if formed(page):
                    return True, page_addr
                return False, 'the page drops a combined label printed at the start of the text'

            if page and page[-1].startswith('“') and re.match(r'“\(\s*' + re.escape(strict[0]) + r'\s*\)', page[-1]) \
                    and well_formed(page[:-1] + strict, sup):
                return True, page_addr[:spans[-1][1]].rstrip() + ''.join(f'({x})' for x in strict)
            done = _successor(page_addr, spans, strict, sup)
            if done and (ours is None or not well_formed(ours, sup) or mode == 'flat'):
                return True, done
            return False, 'the page address does not end with the label printed on the paragraph'
        if not formed(page):
            if ours is not None and not formed(ours):
                return False, 'neither our address nor the page address is well-formed'
            return False, 'the page address is not well-formed'
        alts = [x for x in (ours or []) if x.startswith('“Alternate')]
        if alts and not all(x in page for x in alts):
            return False, 'the page drops the alternate the paragraph sits under'
        return True, page_addr

    if not page or not page[-1].startswith('“'):


        term = (r.get('attrs') or {}).get('term')
        named = re.match(r'(?:Instructions?|Notes?)\s+to\s+paragraphs?\s+((?:\([A-Za-z0-9]+\))+)', (r['text'] or '').lstrip())
        if term and named and page and page_addr.endswith(named.group(1)) and formed(page):
            return True, page_addr + f' “{term}”'
        return False, 'unlabeled paragraph: the page places it under a label'
    pterm = page[-1].strip('“”')
    printed = _alnum(r['text']).startswith(_alnum(pterm)[:40])
    if mode == 'gap' and not ours and r.get('host_address') and printed and EXAMPLE.match(r['text'] or '') \
            and pterm.lower().startswith('example'):
        return True, f"{r['host_address']} “{pterm}”"
    if not formed(page):
        return False, 'the page address is not well-formed'
    if mode == 'gap':
        if not ours or not ours[-1].startswith('“'):
            return False, 'unlabeled paragraph: our address has no term to extend'
        oterm = ours[-1].strip('“”')
        if not (pterm.startswith(oterm) or _alnum(pterm).startswith(_alnum(oterm))):
            return False, 'unlabeled paragraph: the page term does not extend ours'
        alternate = pterm.startswith('Alternate')
        if not alternate and page[:-1] != ours[:-1]:
            return True, page_addr


        if not alternate and page[:-1] != ours[:-1] and prev_toks is not None and list(prev_toks[:len(page) - 1]) == page[:-1] \
                and (printed or pterm != oterm):
            return True, page_addr
        if pterm == oterm:
            return False, 'unlabeled paragraph: the page term does not extend ours'
        k = r['address'].rfind('“')
        return True, r['address'][:k] + f'“{pterm}”'
    if not printed:
        return False, 'unlabeled paragraph: the page term is not printed at its start'
    return True, page_addr


EXAMPLE = re.compile(r'\s*Examples?\s*(?:\d+[A-Za-z]?|\([0-9A-Za-z]+\))?\s*[.:—-]')


def term_trigger(rows):


    lead = False
    for r in rows:
        a = r['attrs']
        if a.get('role') != 'structural':
            continue
        term = a.get('term')
        if term and re.match(r'(Q&A|Q|A)-[A-Z]?\d', term):
            return 'the outline reads question-and-answer labels as terms'
        if term and str(a.get('depth')) == '0' and lead:
            return 'a definition sits at section level after a labeled paragraph'
        if not term and str(a.get('depth')) == '0' and LABEL_TOK.match((r['text'] or '').lstrip()):
            lead = True


    if any(r['attrs'].get('role') == 'continuation' and r['attrs'].get('tag') in ('P', 'EXAMPLE') and EXAMPLE.match(r['text'] or '')
           for r in rows):
        from us.sources.incremental import outline as OL
        if any(r['attrs'].get('role') == 'structural' and OL.parse_marker_full((r['text'] or '').lstrip())[2] for r in rows):
            return 'an example the outline leaves as continuation text in a section with a range of whole paths'
    return None


def adopt_section(sid, rows, ec, mode, date, stats):


    t = sid.split(':')[2]
    cite = f"{t} CFR {sid.split(':', 3)[3]}"
    only_examples = mode == 'examples'
    if only_examples:
        mode = 'gap'


    id_count = collections.Counter(e['title'] for e in ec if e.get('from_id') and e['title'])
    ec = [({**e, 'title': None, 'id_refused': 'the page gives the same id to more than one paragraph' if id_count[e['title']] > 1
            else 'the page marks it only with an id, read in flat sections only'}
           if e.get('from_id') and e['title'] and (mode != 'flat' or id_count[e['title']] > 1) else e) for e in ec]


    texts = []
    for i, r in enumerate(rows):
        a = r['attrs']
        if a.get('run_in') or a.get('tag') == 'FTNT' or a.get('quoted_form'):
            texts.append('')
            continue
        t_ = r['text'] or ''
        if a.get('run_in_heading'):
            j = i + 1
            while j < len(rows) and rows[j]['attrs'].get('run_in'):
                t_ += ' ' + (rows[j]['text'] or '')
                j += 1
        texts.append(t_)
    hits = align(texts, ec)
    page_paths = {tuple(addr_tokens(f"{t} CFR {e['title']}", cite)) for e in ec if e['title']}
    adopt_info, left, n_struct, checks = {}, [], 0, {}
    from_id = set()


    addr_of = {r['id']: r['address'] + ''.join(r['attrs'].get('embedded') or []) for r in rows if r['address']}
    prev_toks = None
    for i, r in enumerate(rows):
        if i > 0:
            pa = adopt_info[i - 1][0] if (i - 1) in adopt_info else rows[i - 1]['address']
            if pa:
                prev_toks = addr_tokens(pa, cite)
        a = r['attrs']
        h = hits[i]
        theirs = ec[h]['title'] if h is not None else None
        cand = True if mode == 'flat' else ((a.get('role') == 'structural' and bool(r['address']))
                                             or bool(leading_labels(r['text'])[0])
                                             or (a.get('role') == 'continuation' and a.get('tag') in ('P', 'EXAMPLE')
                                                 and bool(EXAMPLE.match(r['text'] or ''))))
        if only_examples:
            cand = a.get('role') == 'continuation' and a.get('tag') in ('P', 'EXAMPLE') and bool(EXAMPLE.match(r['text'] or ''))
        if a.get('quoted_form') or a.get('run_in') or a.get('tag') == 'FTNT':
            cand = False

        if a.get('role') == 'structural':
            n_struct += 1
        if not cand:
            continue
        why = 'no match on the page' if h is None else (ec[h].get('id_refused') or 'the page gives no address') if not theirs else \
              'the page gives an empty term' if '“”' in theirs else None
        if why:
            if a.get('role') == 'structural':
                left.append((r['id'], why))
                stats[f'{mode}: {why}'] += 1
            continue
        new_addr = f'{t} CFR {theirs}'
        if mode == 'gap' and r['address'] == new_addr:
            stats['gap: page agrees'] += 1
            continue
        if mode == 'gap' and not r['address'] and a.get('continues'):
            r = {**r, 'host_address': addr_of.get(a['continues'])}
        ok, segs = check_page_address(r, new_addr, cite, mode, page_paths, prev_toks)
        if not ok:
            stats[f"{mode}: {'kept ours' if mode == 'gap' else 'stays flat'} ({segs})"] += 1
            if a.get('role') == 'structural' or mode == 'gap':
                left.append((r['id'], segs))
                checks[r['id']] = (segs, theirs)
            continue
        stats[f'{mode}: page address taken'] += 1
        if ec[h].get('from_id'):
            stats[f'{mode}: page address taken from a page id'] += 1
            from_id.add(i)
        adopt_info[i] = (segs, theirs)
    if not adopt_info:
        return [], {}, None, left, checks
    latest, updated, facts, host = {}, [], {}, None
    head = None
    for i, r in enumerate(rows):
        a = dict(r['attrs'])
        role = a.get('role')
        if a.get('run_in_heading'):
            head = i
        elif not a.get('run_in'):
            head = None
        if a.get('run_in') and head is not None and head in adopt_info and r['address'] and rows[head]['address'] \
                and r['address'].startswith(rows[head]['address']):

            new_addr = adopt_info[head][0] + r['address'][len(rows[head]['address']):]
            segs = segs_of(new_addr, cite)
            a.update({'depth': len(segs) - 1, 'chain': chain_of(segs), 'address_source': f'ecfr page {date}',
                      'address_by_outline_rules': r['address']})
            updated.append({**r, 'attrs': a})
            facts[r['id']] = new_addr
            latest[segs] = i
            stats[f'{mode}: run-in pieces moved with their paragraph'] += 1
            continue
        if i in adopt_info:
            new_addr, theirs = adopt_info[i]
            segs = segs_of(new_addr, cite)
            par = sid
            for n in range(len(segs) - 1, 0, -1):
                if segs[:n] in latest:
                    par = rows[latest[segs[:n]]]['id']
                    break
            implicit = [''.join(segs[:n]) for n in range(1, len(segs)) if segs[:n] not in latest and not segs[n - 1].startswith('“')]
            old_label = r['label'] or ''
            last = segs[-1] if segs else ''
            label = old_label if (old_label and not last.startswith('“') and old_label.endswith(last)) else last
            if mode == 'gap':
                a['address_by_outline_rules'] = r['address']
            a.update({'role': 'structural', 'depth': len(segs) - 1, 'chain': chain_of(segs), 'address_source': f'ecfr page {date}',
                      'ecfr_title': theirs})
            if i in from_id:
                a['page_address_from'] = 'id'
            for k in ('structure', 'flat_reason', 'continues', 'implicit'):
                a.pop(k, None)
            if implicit:
                a['implicit'] = implicit
            if last.startswith('“'):
                a['term'] = last.strip('“”')
            updated.append({**r, 'label': label, 'parent': par, 'attrs': a})
            facts[r['id']] = new_addr
            latest[segs] = i
            host = i
            stats[f'{mode}: paragraphs adopted'] += 1
            continue
        if r['address']:
            latest[segs_of(r['address'], cite)] = i
        if mode == 'flat' and a.get('structure') == 'flat':
            if role == 'continuation':
                own = next((j for j in range(i - 1, -1, -1) if rows[j]['attrs'].get('role') == 'structural'), None)
                if own is not None and own in adopt_info:
                    for k in ('structure', 'flat_reason'):
                        a.pop(k, None)
                    a['continues'] = rows[own]['id']
                    updated.append({**r, 'parent': rows[own]['id'], 'attrs': a})
                    stats['flat: continuations hung'] += 1
                else:
                    stats['flat: continuations left flat'] += 1
            elif role == 'lead':
                for k in ('structure', 'flat_reason'):
                    a.pop(k, None)
                updated.append({**r, 'attrs': a})
    done = sum(1 for i, r in enumerate(rows) if r['attrs'].get('role') == 'structural' and (i in adopt_info or (mode == 'gap' and r['address'])))
    patch = {'address_source': f'ecfr page {date}', 'ecfr_adopted': 'all' if done >= n_struct else 'partial'}
    return updated, facts, patch, left, checks


EXAMPLE_LABEL = re.compile(r'\s*(Examples?)\s*(\d+[A-Za-z]?|\(\s*\d+[A-Za-z]?\s*\))?\s*([.:—–-])\s*')
EXAMPLE_TERM = re.compile(r'^(Examples?(?:\s*(?:\d+[A-Za-z]?|\(\d+[A-Za-z]?\)))?)\s*[.:—–-]\s*(\S.*)$')


def example_term(text):


    m = EXAMPLE_LABEL.match(text or '')
    if not m:
        return None
    return m.group(1) + (' ' + re.sub(r'\s+', '', m.group(2)) if m.group(2) else '')


def example_addresses(sid, cite, rows, addr, stats):


    new, rehang, cur = {}, {}, None
    by_id = {r['id']: r for r in rows}
    for r in rows:
        a = r['attrs']
        role = a.get('role')
        got = example_term(r['text']) if a.get('tag') in ('EXAMPLE', 'P', 'HD', 'EXTRACT', 'P-2') and not a.get('quoted_form') else None
        if r['id'] in addr and a.get('address_source') and a.get('term'):
            m = EXAMPLE_TERM.match(a['term'])
            if m and EXAMPLE_LABEL.match(a['term']):
                old = addr[r['id']]['value']
                k = old.rfind('“')
                term = re.sub(r'\s+(?=\()', ' ', m.group(1))
                new[r['id']] = old[:k] + f'“{term}”'
                a.update({'term': term, 'example_caption': m.group(2).rstrip('.').strip(), 'chain': a.get('chain', '')[:a.get('chain', '').rfind('“')] + f'“{term}”'})
                r['label'] = f'“{term}”'
                stats['examples: page terms cut to the label'] += 1
        if got and role in ('continuation', 'lead') and r['id'] not in addr and a.get('structure') != 'flat':
            term = got
            if role == 'lead':
                host, base, depth, chain = None, cite, 0, ''
            else:
                host = a.get('continues')
                h = by_id.get(host)
                if not h or host not in addr or h['attrs'].get('structure') == 'flat':
                    stats['examples: left, the paragraph before has no address'] += 1
                    continue
                emb = ''.join(h['attrs'].get('embedded') or [])
                base = addr[host]['value'] + emb
                depth = int(h['attrs'].get('depth') or 0) + 1
                chain = (h['attrs'].get('chain') or '') + emb
            new[r['id']] = f'{base} “{term}”'
            a.pop('continues', None)
            a.update({'role': 'structural', 'depth': depth, 'chain': (chain + f' “{term}”').strip(), 'term': term,
                      'address_rule': 'example'})
            r['label'] = f'“{term}”'
            r['parent'] = host or sid
            cur = (r['id'], host)
            stats['examples: addressed'] += 1
            continue
        if role == 'structural':
            cur = None
        elif role == 'continuation' and cur and a.get('continues') == cur[1] and cur[1] is not None:
            a['continues'] = cur[0]
            r['parent'] = cur[0]
            stats['examples: continuations now under the example'] += 1
    return new


DES = r'\([A-Za-z0-9]{1,6}\)'
CH = rf'(?:{DES}\s?)+'
LIST = rf'{CH}(?:(?:\s*,\s*(?:and\s+|or\s+)?|\s+(?:and|or|through|and/or)\s+|\s*,?\s*(?:and|or)\s+){CH})*'
CFR_REF = re.compile(rf'\b(paragraphs?|subparagraphs?)\s+({LIST})\s*of\s+this\s+section\b', re.I)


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


def refers_to(rows_by_sec, src):
    edges = []
    for sec, rows in rows_by_sec.items():
        target = collections.defaultdict(list)
        for r, a in rows:
            if a.get('role') == 'structural' and a.get('chain') and a.get('structure') != 'flat' and '“' not in a['chain']:
                target[a['chain']].append((r['id'], False, a['order']))
                acc = a['chain']
                for e in a.get('embedded') or []:
                    acc += e
                    target[acc].append((r['id'], True, a['order']))
        if not target:
            continue
        pairs = {}
        for r, a in rows:
            t = _norm(r['text'])
            if 'of this section' not in t:
                continue
            for m in CFR_REF.finditer(t):
                for ch in chains_of(m.group(2)):
                    cands = target.get(ch)
                    if not cands:
                        continue
                    dst, emb, _ = min(cands, key=lambda c: (abs(c[2] - a['order']), c[2])) if len(cands) > 1 else cands[0]
                    if dst == r['id']:
                        continue
                    e = pairs.setdefault((r['id'], dst), {'phrases': [], 'designation': ch, 'embedded': emb, 'cands': len(cands)})
                    e['phrases'].append(m.group(0))
        for (s_, d), e in pairs.items():
            at = {'designation': e['designation'], 'embedded': e['embedded'], 'phrases': e['phrases']}
            if e['cands'] > 1:
                at.update({'target_candidates': e['cands'], 'target_pick': 'nearest_in_document_order'})
            edges.append({'jurisdiction': J, 'src': s_, 'dst': d, 'kind': 'refers_to', 'route': 'cfr_this_section', 'evidence': e['phrases'][0],
                          'source': src, 'attrs': jdump(at)})
    return edges


def load_title(args):

    t, work, containers = args
    from us.sources.incremental import authority as AU
    from us.sources.incremental import paragraphs as PG
    t0 = time.time()
    d = json.load(open(required_path('RC_CFR_PARSE') / f'cfr_title{t}.json', encoding='utf-8'))
    meta = d['meta']
    date = meta['ecfr_date']
    src = source_of(date)
    rp = release_point()
    xml = Path(meta['xml_path'])
    xml = xml if xml.is_absolute() else required_path('RC_CFR_RAW') / 'ecfr' / xml.name
    secs, auth, text_of, sec_of = [], [], {}, {}
    for i, s in enumerate(d['sections']):
        sid = cfr_id(f"{t} CFR {s['n']}")
        if sid in text_of:
            raise SystemExit(f'{sid} appears more than once in title {t}')
        paras = s.get('paras') or []
        text = '\n'.join(p.get('text', '') for p in paras)
        text_of[sid] = text
        sec_of[sid] = s
        attrs = {k: v for k, v in s.items() if k != 'paras'}
        attrs.update({'_title': str(t), '_ord': i, '_has_paras_key': 'paras' in s, 'source': src})
        secs.append({'jurisdiction': J, 'id': sid, 'kind': 'cfr_section', 'label': f"{t} CFR {s['n']}", 'text': text,
                     'source_url': f"https://www.ecfr.gov/current/title-{t}/section-{s['n']}", 'fingerprint': fingerprint(text),
                     'parent': None, 'attrs': attrs})
        for e in AU.edges_for(sid, s, rp):
            e['source'] = src
            auth.append(e)
    P, F, status = PG.title_rows(t, xml, [s['n'] for s in d['sections']])
    n_container = {}
    if containers:

        from us.build.loaders.hierarchy import designation

        def id_of(el):
            n = designation(el.get('N'))[0]
            if el.tag == 'DIV5':
                return containers['parts'].get(n)
            part = next((x for x in el.iterancestors('DIV5')), None)
            pid = containers['part_ids'].get(designation(part.get('N'))[0]) if part is not None else None
            return containers['subparts'].get(f'{pid}|{n}')
        P2, F2, st2 = PG.container_title_rows(t, xml, id_of)
        P += P2
        F += F2
        n_container = {'with_text': len(st2), 'paragraphs': len(P2), 'paragraph_addresses': len(F2),
                       **{f'outline {k}': v for k, v in collections.Counter(st2.values()).items()}}


    took = collections.defaultdict(list)
    for r in P:
        a = json.loads(r['attrs']) if isinstance(r['attrs'], str) else r['attrs']
        if a.get('text_from') == 'statutory_provision_group':
            took[a.get('section') or r['id'].split('#', 1)[0]].append(r['text'] or '')
    for s_ in secs:
        if s_['id'] in took and not (s_['text'] or '').strip():
            s_['text'] = '\n'.join(took[s_['id']])
            s_['fingerprint'] = fingerprint(s_['text'])
            s_['attrs']['text_from'] = 'statutory_provision_group'
            text_of[s_['id']] = s_['text']

    empty = {cfr_id(f'{t} CFR {n}') for n, st in status.items() if st == 'empty'}
    F = [f for f in F if f['node'] not in empty]
    for r in P:
        r['attrs'] = json.loads(r['attrs'])
    addr = {f['node']: f for f in F}
    by_sec = collections.defaultdict(list)
    for r in P:
        by_sec[r['attrs']['section']].append(r)

    stats = collections.Counter()
    need, missing, left_all = {}, [], []
    for sid, rows in by_sec.items():
        if sid not in sec_of:
            continue
        if any(r['attrs'].get('structure') == 'flat' for r in rows):
            need[sid] = 'flat'
        elif any(r['attrs'].get('label_gap') for r in rows):
            need[sid] = 'gap'
        elif (why := term_trigger(rows)):


            need[sid] = 'examples' if why.startswith('an example') else 'gap'
            stats[f'gap: sections checked because {why}'] += 1
    sec_patch, checks_all = {}, {}
    pinfo = page_info(date)
    fp_new = []
    for sid, mode in need.items():
        s = sec_of[sid]
        f = page_file(date, t, s['n'])
        pdate = pinfo['manifest'].get(sid) or min(date, pinfo['titles'].get(str(t), date))
        sfp = fingerprint(text_of[sid])
        if not f.exists():
            old = earlier_page(date, sid, sfp)
            if old:
                f, pdate = old
                stats[f'{mode}: page reused from an earlier snapshot (section text unchanged)'] += 1
        elif sid in pinfo['manifest'] and not pinfo['fingerprint'].get(sid):
            fp_new.append((date, sid, sfp))
        psrc_s = page_source_of(pdate)
        if not f.exists():
            missing.append({'section': sid, 'title': str(t), 'n': s['n'], 'url': page_url(pdate, t, s.get('chapter'), s.get('part'), s['n']),
                            'file': str(f), 'mode': mode, 'page_date': pdate, 'fingerprint': sfp})
            stats[f'{mode}: page not on disk'] += 1
            continue
        ec = ecfr_paras(f.read_text(encoding='utf-8'))
        rows = [{**r, 'address': addr[r['id']]['value'] if r['id'] in addr else None} for r in by_sec[sid]]
        upd, facts, patch, left, checks = adopt_section(sid, rows, ec, mode, pdate, stats)
        left_all += [(sid, mode, x, y) for x, y in left]
        checks_all.update(checks)
        stats[f'{mode}: sections'] += 1
        if not patch:
            continue
        stats[f'{mode}: sections adopted ({patch["ecfr_adopted"]})'] += 1
        sec_patch[sid] = patch
        new_rows = {u['id']: u for u in upd}
        for r in P:
            u = new_rows.get(r['id'])
            if u:
                r.update({'label': u['label'], 'parent': u['parent'], 'attrs': u['attrs']})
        for node, value in facts.items():
            if node in addr:
                addr[node].update({'value': value, 'source': psrc_s})
            else:
                fr = {'jurisdiction': J, 'node': node, 'field': 'address', 'value': value, 'source': psrc_s, 'source_kind': 'pipeline',
                      'date': date, 'stage': STAGE, 'chosen': True, 'role': 'value'}
                F.append(fr)
                addr[node] = fr
    for r in P:
        if r['id'] in checks_all and not r['attrs'].get('address_source'):
            r['attrs']['address_check'], r['attrs']['page_address_not_taken'] = checks_all[r['id']]

    for sid, rows in by_sec.items():
        if sid not in sec_of or not any(EXAMPLE_LABEL.match(r['text'] or '') for r in rows):
            continue
        for node, value in example_addresses(sid, f"{t} CFR {sec_of[sid]['n']}", rows, addr, stats).items():
            if node in addr:
                addr[node]['value'] = value
            else:
                fr = {'jurisdiction': J, 'node': node, 'field': 'address', 'value': value, 'source': src, 'source_kind': 'pipeline',
                      'date': date, 'stage': STAGE, 'chosen': True, 'role': 'value'}
                F.append(fr)
                addr[node] = fr
    for s_ in secs:
        if s_['id'] in sec_patch:
            s_['attrs'].update(sec_patch[s_['id']])
        s_['attrs'] = jdump(s_['attrs'])

    info = {r['id']: r for r in P}
    addressed = {n: {'section': info[n]['attrs']['section'], 'parent': info[n]['parent'], 'order': info[n]['attrs']['order'], 'addr': f['value']}
                 for n, f in addr.items() if '#' in n}
    new, add = unique_addresses(addressed)
    for f in F:
        f.update({'date': date, 'stage': STAGE})
        f.setdefault('source', src)
        if f['source'].startswith('pipeline:'):
            f['source'] = src
        if f['node'] in new:
            f['value'] = new[f['node']]
    for r in P:
        r['attrs'].update(add.get(r['id'], {}))
        a_src = r['attrs'].get('address_source')
        r['attrs']['source'] = f'{a_src} ({LOADER})' if a_src else src

    refs = refers_to({sid: [(r, r['attrs']) for r in rows] for sid, rows in by_sec.items()}, src)
    for r in P:
        r['attrs'] = jdump(r['attrs'])

    joined = collections.defaultdict(list)
    for r in P:
        joined[r['id'].split('#', 1)[0]].append(r['text'])


    text_mismatch = [sid for sid, txt in text_of.items() if ''.join(''.join(joined.get(sid, [])).split()) != ''.join(txt.split())]
    w = Path(work)
    write_table(secs, 'nodes', w / f'sections__t{t}.parquet')
    write_table(P, 'nodes', w / f'paragraphs__t{t}.parquet')
    write_table(F, 'facts', w / f'address__t{t}.parquet')
    write_table(refs, 'edges', w / f'refers_to__t{t}.parquet')
    write_table(auth, 'edges', w / f'authorizes__t{t}.parquet')
    src_row = {'jurisdiction': J, 'id': f"us:ecfr:title-{t}:{date}", 'kind': 'ecfr_title_xml', 'label': f"eCFR title {t}, {date}",
               'url': meta['source_url'], 'date': date, 'sha256': meta['xml_sha256'],
               'attrs': {'meta': meta, 'title': str(t), 'read_by': LOADER}}
    flat_after = sorted({r_['id'].split('#', 1)[0] for r_ in P if '"structure":"flat"' in r_['attrs']})
    return {'title': t, 'source': src_row, 'sections': len(secs), 'paragraphs': len(P), 'addresses': len(F), 'refers_to': len(refs),
            'authorizes': len(auth), 'outline': dict(collections.Counter(status.values())),
            'addresses_made_unique': sum(1 for k in new if new[k] != addressed[k]['addr']), 'supplement': dict(stats),
            'missing_pages': missing, 'not_adopted': left_all, 'flat_after': flat_after,
            'text_mismatch': text_mismatch[:20], 'text_mismatch_n': len(text_mismatch),
            'empty_sections': len(empty), 'containers_with_text': n_container, 'fingerprints_to_record': fp_new,
            'title_date': date, 'title_up_to_date_as_of': pinfo['titles'].get(str(t)), 'seconds': round(time.time() - t0, 1)}


_last = [0.0]
_lock = threading.Lock()
MIN_INTERVAL = 1.0


def _wait():

    with _lock:
        time.sleep(max(0.0, MIN_INTERVAL - (time.time() - _last[0])))
        _last[0] = time.time()


class _SlowRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        _wait()
        return super().redirect_request(*a, **k)


_OPENER = urllib.request.build_opener(_SlowRedirect)
PAGES_README = """# eCFR rendered section pages

These snapshots contain dates and paragraph addresses published by the eCFR. If the XML doesn't give enough information to identify a paragraph, the loader uses the address in the corresponding page’s `data-title` attribute.

The loader saves each page in the folder for the snapshot date. If the title has an earlier update date, the loader requests the page for that date. The manifest records the section, requested and final addresses, source date, fetch time in UTC, response status, file size and checksum.

The loader keeps existing copies and saves new source pages as received.
"""


MANIFEST_COLS = ['section', 'url', 'final_url', 'file', 'fetched_at_utc', 'http_status', 'bytes', 'sha256', 'page_date',
                 'section_fingerprint']


def fetch_pages(missing, log=print):

    by_dir = collections.defaultdict(list)
    for m in missing:
        by_dir[Path(m['file']).parent].append(m)
    required_path('RC_CFR_PAGES').mkdir(parents=True, exist_ok=True)
    if not (required_path('RC_CFR_PAGES') / 'README.md').exists():
        atomic_write_text(required_path('RC_CFR_PAGES') / 'README.md', PAGES_README)
    done, failed = [0], []
    cols = MANIFEST_COLS
    for d, items in by_dir.items():
        d.mkdir(parents=True, exist_ok=True)
        man = d / 'manifest.csv'
        rows = list(csv.DictReader(open(man, encoding='utf-8'))) if man.exists() else []
        for r_ in rows:
            if not r_.get('page_date'):
                m_ = re.search(r'/enhanced/(\d{4}-\d\d-\d\d)/', r_['url'])
                r_['page_date'] = m_.group(1) if m_ else ''
        lock = threading.Lock()

        def one(m):
            f = Path(m['file'])
            if f.exists():
                return
            err = ''
            for attempt in range(5):
                _wait()
                try:
                    req = urllib.request.Request(m['url'], headers={'User-Agent': USER_AGENT, 'Accept': 'text/html'})
                    with _OPENER.open(req, timeout=90) as r:
                        body, final, code = r.read(), r.geturl(), r.status
                    tmp = f.with_name(f.name + '.part')
                    atomic_write_bytes(tmp, body)
                    os.replace(tmp, f)
                    with lock:
                        rows.append({'section': m['section'], 'url': m['url'], 'final_url': final, 'file': f.name,
                                     'fetched_at_utc': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                                     'http_status': code, 'bytes': len(body), 'sha256': hashlib.sha256(body).hexdigest(),
                                     'page_date': m.get('page_date', ''), 'section_fingerprint': m.get('fingerprint', '')})
                        done[0] += 1
                        if done[0] % 100 == 0:
                            log(f'  pages fetched: {done[0]} of {len(missing)}')
                    return
                except urllib.error.HTTPError as e:
                    err = f'HTTP {e.code}'
                    if e.code in (400, 404, 410):
                        break
                except Exception as e:
                    err = str(e)[:200]
                time.sleep(2 ** (attempt + 1))
            with lock:
                failed.append((m['section'], m['url'], err))


        with ThreadPoolExecutor(max_workers=3) as ex:
            list(ex.map(one, items))
        tmp = man.with_name(man.name + '.part')
        with atomic_open(tmp, 'w', newline='', encoding='utf-8') as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            w.writerows({k: r_.get(k, '') for k in cols} for r_ in rows)
        os.replace(tmp, man)
    return done[0], failed


def merge(work, out, name, table):

    import duckdb
    files = sorted(Path(work).glob(f'{name}__t*.parquet'), key=lambda p: int(re.search(r'__t(\d+)', p.name).group(1)))
    dest = Path(out) / f'{table}__{name}.parquet'
    tmp = dest.with_name(dest.name + '.part')
    con = connect()
    con.execute(f"SET temp_directory='{lib.TMP}'")
    con.execute('SET preserve_insertion_order=true')
    lst = ', '.join(f"'{f}'" for f in files)
    con.execute(f"copy (select * from read_parquet([{lst}])) to '{tmp}' (format parquet, compression zstd)")
    os.replace(tmp, dest)
    return con.execute(f"select count(*) from '{dest}'").fetchone()[0]


def container_lookup(staging):


    import duckdb
    f = Path(staging) / 'hierarchy' / 'nodes__cfr_structure.parquet'
    if not f.exists():
        return {}
    out = {}
    con = connect()
    for nid, kind, label, parent, attrs, has_text in con.execute(f"""select id, kind, label, parent, attrs, coalesce(text, '') <> ''
                                                                  from '{f}' where kind in ('cfr_part', 'cfr_subpart')""").fetchall():
        a = json.loads(attrs)
        o = out.setdefault(a['title'], {'parts': {}, 'part_ids': {}, 'subparts': {}})
        if kind == 'cfr_part':
            o['part_ids'][a.get('part')] = nid
            if has_text:
                o['parts'][a.get('part')] = (nid, label)
        elif has_text:
            o['subparts'][f"{parent}|{a.get('subpart')}"] = (nid, label)
    return {t: o for t, o in out.items() if o['parts'] or o['subparts']}


def run_titles(titles, work, workers, containers=None):
    out = []
    with Pool(workers) as pool:
        for r in pool.imap_unordered(load_title, [(t, str(work), (containers or {}).get(str(t))) for t in sorted(titles, key=lambda x: -os.path.getsize(required_path('RC_CFR_PARSE') / f'cfr_title{x}.json'))]):
            print(f"  title {r['title']}: {r['sections']} sections, {r['paragraphs']} paragraphs, {r['seconds']}s", flush=True)
            out.append(r)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--staging', default=str(lib.STAGING_DIR))
    ap.add_argument('--titles', default='', help='comma-separated CFR titles; defaults to every supplied title')
    ap.add_argument('--workers', type=int, default=5, help='titles read at once (each holds one title XML and the Code parse)')
    ap.add_argument('--fetch-pages', action='store_true', help='download the eCFR pages the supplement needs and does not have yet')
    a = ap.parse_args()
    parses = required_path('RC_CFR_PARSE')
    out = Path(a.staging) / 'cfr_tree'
    work = out / 'work'
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    titles = sorted(int(m.group(1)) for p in glob.glob(str(parses / 'cfr_title*.json')) if (m := re.fullmatch(r'cfr_title(\d+)\.json', Path(p).name)))
    if a.titles:
        titles = [t for t in titles if str(t) in a.titles.split(',')]
    lib.TMP.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    if a.fetch_pages:
        snaps = set()
        for t in titles:
            with open(required_path('RC_CFR_PARSE') / f'cfr_title{t}.json', encoding='utf-8') as fh:
                m = re.search(r'"ecfr_date":\s*"([^"]+)"', fh.read(4000))
            if m:
                snaps.add(m.group(1))
        for sd in sorted(snaps):
            if ensure_titles_json(sd):
                print(f'read titles.json into {page_dir(sd)}', flush=True)
    containers = container_lookup(a.staging)
    res = {r['title']: r for r in run_titles(titles, work, a.workers, containers)}
    missing = [m for r in res.values() for m in r['missing_pages']]
    fetched, failed = 0, []
    if missing and a.fetch_pages:
        print(f'fetching {len(missing)} eCFR pages', flush=True)
        fetched, failed = fetch_pages(missing)
        redo = sorted({int(m['title']) for m in missing})
        res.update({r['title']: r for r in run_titles(redo, work, a.workers, containers)})
    res = [res[t] for t in sorted(res)]
    if a.fetch_pages:
        record_fingerprints([x for r in res for x in r['fingerprints_to_record']])
    counts = {name: merge(work, out, name, table) for name, table in (('sections', 'nodes'), ('paragraphs', 'nodes'), ('address', 'facts'),
                                                                       ('refers_to', 'edges'), ('authorizes', 'edges'))}
    counts['sources'] = write_table([r['source'] for r in res], 'sources', out / 'sources__ecfr.parquet')
    shutil.rmtree(work)
    summary = {'titles': len(res), 'rows': counts, 'seconds': round(time.time() - t0, 1),
               'outline': dict(sum((collections.Counter(r['outline']) for r in res), collections.Counter())),
               'supplement': dict(sum((collections.Counter(r['supplement']) for r in res), collections.Counter())),
               'pages_fetched': fetched, 'pages_failed': failed,
               'pages_missing': [m['section'] for r in res for m in r['missing_pages']],
               'sections_flat_after_supplement': [s for r in res for s in r['flat_after']],
               'paragraphs_not_adopted': [list(x) for r in res for x in r['not_adopted']],
               'addresses_made_unique': sum(r['addresses_made_unique'] for r in res),
               'empty_sections': sum(r['empty_sections'] for r in res),
               'containers': dict(sum((collections.Counter(r['containers_with_text']) for r in res), collections.Counter())),
               'text_mismatch': {r['title']: r['text_mismatch'] for r in res if r['text_mismatch_n']},
               'text_mismatch_n': sum(r['text_mismatch_n'] for r in res),
               'title_dates': {r['title']: {'snapshot': r['title_date'], 'up_to_date_as_of': r['title_up_to_date_as_of']} for r in res},
               'per_title': {r['title']: {k: r[k] for k in ('sections', 'paragraphs', 'addresses', 'refers_to', 'authorizes', 'seconds')} for r in res}}
    json.dump(summary, atomic_open(out / 'build_info.json', 'w'), indent=1)
    print(json.dumps({k: (v if not isinstance(v, list) else len(v)) for k, v in summary.items() if k != 'per_title'}, indent=1))


if __name__ == '__main__':
    main()
