"""Parse regulation and statute citations and look them up in the rules database."""
from pathlib import Path
from us.build.resources import configured_path, required_path
import re
import os
import sys
import collections
CFR_HEAD = re.compile('(\\d{1,2})\\s*(?:C\\.?\\s?F\\.?\\s?R\\.?|Code of Federal Regulations)\\s*(?:(?:Parts?|Pts?\\.?)\\s*|(?:§+|Sections?|Secs?\\.?)\\s*)?', re.I)
CFR_TOK = re.compile('\\s*(?:(?:,|;|&|and|or|through|to)\\s*)*(?:§+\\s*|Sections?\\s+|Parts?\\s+)?(\\d{1,4}(?:[A-Za-z])?(?:\\.\\d+(?:(?!(?:and|or|by|of|to|the|in|on|at|as|for|from|with|under|nor)(?![A-Za-z]))[A-Za-z]+)?\\d*(?:-\\d+)?(?:\\((?:\\d{1,3}|[A-Za-z]{1,2})\\)-\\d+)?)?|\\.\\d+[A-Za-z]?)(?!\\d)(?!\\s*(?:U\\.?\\s?S\\.?\\s?C|C\\.?\\s?F\\.?\\s?R|Code of))((?:\\s?\\((?:[0-9]{1,3}|[A-Za-z]{1,4})\\))*)')
USC_HEAD = re.compile('(\\d{1,2})\\s*U\\.?\\s?S\\.?\\s?C\\.?\\s?(?:A\\.?)?\\s*(?:§+\\s*|Sections?\\s+|Secs?\\.?\\s*)?', re.I)
USC_TOK = re.compile('\\s*(?:(?:,|;|&|and|or|through|to)\\s*)*(?:§+\\s*|Sections?\\s+)?(\\d{1,5}(?:(?:aaa?|bbb?|ccc?|ddd?|eee?|fff?|ggg?|hhh?|iii?|jjj?|kkk?|lll?|mmm?|nnn?|ooo?|ppp?|qqq?|rrr?|sss?|ttt?|uuu?|vvv?|www?|xxx?|yyy?|zzz?)(?:(?![A-Za-z])|(?=(?:and|or)(?![A-Za-z])))|[A-Za-z])?(?:-\\d+[a-z]?)?)(?!\\d)(?!\\s*(?:U\\.?\\s?S\\.?\\s?C|C\\.?\\s?F\\.?\\s?R|Code of))((?:\\s?\\((?:[0-9]{1,3}|[A-Za-z]{1,4})\\))*)')
LINKED_CFR = ('exact', 'suffix_trimmed', 'letter_trimmed')
OLD_MARKER = re.compile('\\((?:old)\\)$', re.I)

def old_marker(para):
    if not para:
        return para
    return OLD_MARKER.sub('', para) or None

def cites_former_text(printed):
    return bool(re.search('\\((?:old)\\)\\s*$', printed or '', re.I))
LINKED_USC = ('exact', 'paragraph_only_in_store', 'prefix_subsection')

def find(text):
    s = re.sub('\\s+', ' ', (text or '').replace('\xa0', ' ').replace('–', '-').replace('‑', '-'))
    out = []
    pos = 0
    for m in CFR_HEAD.finditer(s):
        if m.start() < pos:
            continue
        title, i, part, first = (m.group(1), m.end(), None, True)
        while True:
            t = CFR_TOK.match(s, i)
            if not t:
                break
            tok, para = (t.group(1), re.sub('\\s', '', t.group(2) or '') or None)
            para_read = old_marker(para)
            if tok.startswith('.'):
                if not part:
                    break
                tok = part + tok
            elif '.' not in tok and (not first) and (not para) and (len(tok) > 4):
                break
            sec = tok
            if '.' in tok:
                part = tok.split('.')[0]
                out.append({'kind': 'cfr', 'raw': f'{title} CFR {tok}{para or ''}', 'title': title, 'section': tok, 'para': para_read, 'part': part})
            else:
                part = tok
                out.append({'kind': 'cfr_part', 'raw': f'{title} CFR Part {tok}', 'title': title, 'section': None, 'para': None, 'part': tok})
            i, first = (t.end(), False)
        pos = i
    pos = 0
    for m in USC_HEAD.finditer(s):
        if m.start() < pos:
            continue
        title, i = (m.group(1), m.end())
        while True:
            t = USC_TOK.match(s, i)
            if not t:
                break
            out.append({'kind': 'usc', 'raw': f'{title} U.S.C. {t.group(1)}{re.sub(chr(32), '', t.group(2) or '')}', 'title': title, 'section': t.group(1), 'para': re.sub('\\s', '', t.group(2) or '') or None, 'part': None})
            i = t.end()
            if re.match('\\s*(?:,|;|&|and|or)?\\s*\\d+\\s*(?:U\\.?\\s?S\\.?\\s?C|C\\.?\\s?F\\s?\\.?\\s?R)', s[i:], re.I):
                break
        pos = i
    return out

def resolve(c, ref):
    if c['kind'] == 'cfr':
        rid, meth = ref.cfr(c['title'], c['section'])
        c['id'], c['method'], c['sub'] = (rid, meth, c['para'])
        if meth in getattr(ref, 'PART_MOVING', ()) and rid and (rid.count(':') == 3):
            c['part'] = rid.split(':')[3].split('.')[0] or c['part']
    elif c['kind'] == 'usc':
        sid, sub, meth = ref.statute(c['title'], c['section'] + (c['para'] or ''), printed=True)
        if meth in ('prefix_subsection', 'prefix_subsection_stub') and re.search('[0-9][A-Za-z]+$', c['section']):
            sid, sub, meth = (None, None, 'lettered_section_not_in_store')
        c['id'], c['sub'], c['method'] = (sid, sub, meth)
    else:
        c['id'], c['sub'], c['method'] = (None, None, 'part_only')
    return c
FMCSA_USC = re.compile('^\\s*(?:49\\s*)?(u\\.?\\s?s\\.?\\s?c\\.?\\s*#?\\s*)?(\\d{3,5}[A-Za-z]?)\\s*((?:\\(\\s*[0-9A-Za-z]{1,4}\\s*\\))*)\\s*$', re.I)

def fmcsa_usc(text, ref):
    m = FMCSA_USC.match(text or '')
    if not m:
        return None
    f = find(f'49 U.S.C. {m.group(2)}{re.sub('[ ]', '', m.group(3) or '')}')
    if len(f) != 1 or f[0]['kind'] != 'usc':
        return None
    c = resolve(f[0], ref)
    if not m.group(1) and (c['id'] is None or c['method'] in ('constructed_not_in_store', 'lettered_section_not_in_store')):
        return None
    return c

def linked(c):
    return c['kind'] == 'cfr' and c['method'] in LINKED_CFR or (c['kind'] == 'usc' and c['method'] in LINKED_USC)

def rate(cells, ref, n_max=1000):
    st = collections.Counter()
    for k, cell in enumerate(cells):
        if k >= n_max:
            break
        st['cells'] += 1
        cs = [resolve(c, ref) for c in find(cell)]
        if cs:
            st['cells_with_cite'] += 1
        if any((linked(c) for c in cs)):
            st['cells_with_link'] += 1
        for c in cs:
            st['cites'] += 1
            st['cites_' + c['kind']] += 1
            if linked(c):
                st['linked'] += 1
                st['linked_' + c['kind']] += 1
            st['m_' + c['kind'] + '_' + c['method']] += 1
    st = dict(st)
    st['link_rate_over_cites'] = round(st.get('linked', 0) / st['cites'], 3) if st.get('cites') else None
    st['link_rate_over_cells'] = round(st.get('cells_with_link', 0) / st['cells'], 3) if st.get('cells') else None
    return st
