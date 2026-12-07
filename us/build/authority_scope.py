"""Read statutory grants and regulatory citations. Return the provisions reached by each grant."""


import re

MAX_ACT_SECTIONS = 5
ACT_KINDS = ('act_section', 'public_law_section', 'stat_page_section', 'public_law_title')
KEEP_METHODS = ('hnr_code', 'olrc_table1', 'codification')

_SEC = r'\d+[A-Za-z]?\.[0-9A-Za-z]+(?:\([0-9A-Za-z]+\))*(?:-\d+[A-Za-z]*)?'
_LIST_SEP = r'(?:\s*,\s*(?:and\s+)?|\s+and\s+|\s+through\s+|\s+to\s+|\s*(?:-|–)\s*)(?:§+\s*)?'
_TAIL = r'\s*,?\s+(?:is\s+|are\s+)?(?:also\s+)?issued\s+under\b'
HDR_SECTIONS = re.compile(rf'(?:\bSections?|\bSecs?\.|§+)\s*(?P<list>{_SEC}(?:{_LIST_SEP}{_SEC})*){_TAIL}', re.I)
HDR_SUBPARTS = re.compile(rf'\bSubparts?\s+(?P<list>[A-Z]{{1,3}}(?:\s*,\s*(?:and\s+)?[A-Z]{{1,3}}|\s+and\s+[A-Z]{{1,3}}|\s+through\s+[A-Z]{{1,3}})*)'
                          rf'(?:\s+of\s+(?:this\s+)?part\s+\d+)?{_TAIL}')
HDR_OTHER = re.compile(rf'\b(?:Appendix|Appendices|Paragraphs?|Tables?|Subpart\s+\d+\.\d+|Subchapter)\b[^;.]{{0,80}}?{_TAIL}', re.I)
SEC_TOKEN = re.compile(_SEC)


def _natural(s):
    return [int(x) if x.isdigit() else x for x in re.split(r'(\d+)', s)]


def segments(line):


    hdrs = []
    for rx, kind in ((HDR_SECTIONS, 'sections'), (HDR_SUBPARTS, 'subparts'), (HDR_OTHER, 'unknown')):
        for m in rx.finditer(line or ''):
            if any(m.start() < e and s < m.end() for s, e, _, _ in hdrs):
                continue
            hdrs.append((m.start(), m.end(), kind, m.group('list') if kind != 'unknown' else m.group(0)))
    hdrs.sort()
    out = [(0, hdrs[0][0] if hdrs else len(line or ''), None)]
    for i, (s, e, kind, lst) in enumerate(hdrs):
        end = hdrs[i + 1][0] if i + 1 < len(hdrs) else len(line)
        if kind == 'sections':
            items, toks = [], [(m.group(0), m.start(), m.end()) for m in SEC_TOKEN.finditer(lst)]
            for j, (t, ts, te) in enumerate(toks):
                if j and re.fullmatch(r'\s+(?:through|to)\s+|\s*(?:-|–)\s*', lst[toks[j - 1][2]:ts]):
                    items[-1] = (items[-1] if isinstance(items[-1], tuple) else items[-1], t)
                else:
                    items.append(t)
            scope = ('sections', items)
        elif kind == 'subparts':
            scope = ('subparts', re.findall(r'\b[A-Z]{1,3}\b', lst))
        else:
            scope = ('unknown', lst)
        out.append((s, end, scope))
    return out


def cite_positions(line, cite):


    line, cite = line or '', cite or ''
    pos = {m.start() for m in re.finditer(r'(?<![0-9A-Za-z])' + re.escape(cite) + r'(?![0-9A-Za-z])', line)} if cite else set()
    m = re.fullmatch(r'(\d+)\s+U\.S\.C\.\s+(.+)', cite.strip())
    if m:
        title, tail = m.groups()
        for t in re.finditer(r'(?<![0-9A-Za-z.(\-])' + re.escape(tail) + r'(?![0-9A-Za-z])', line):
            prev = list(re.finditer(r'(\d+)\s+U\.S\.C\.?', line[:t.start()]))
            if prev and prev[-1].group(1) == title and ';' not in line[prev[-1].end():t.start()] \
                    and not re.search(r'\b(?:Sections?|Secs?\.|Subparts?|issued under)\b', line[prev[-1].end():t.start()]):
                pos.add(t.start())
    return sorted(pos)


def allowed_sections(line, cite, sections, title, subpart_of=None):


    segs = segments(line)
    pos = cite_positions(line, cite)
    if not pos or len(segs) == 1:
        return None
    named = set()
    secs = list(sections or [])
    for p in pos:
        scope = next((sc for s, e, sc in segs if s <= p < e), None)
        if scope is None:
            return None
        kind, items = scope
        if kind == 'sections':
            for it in items:
                if isinstance(it, tuple):
                    lo, hi = _natural(it[0]), _natural(it[1])
                    named |= {s for s in secs if lo <= _natural(s.rsplit(':', 1)[-1]) <= hi}
                else:
                    named.add(f'us:cfr:{title}:{it}')
        elif kind == 'subparts' and subpart_of:
            want = set(items)
            named |= {s for s in secs if (subpart_of.get(s) or '').rsplit(':', 1)[-1] in want}
    return named & set(secs)


def chapter_of_number(title, number, sections_parent):


    key = _natural(number)
    lo = hi = None
    for sid, ch in sections_parent.items():
        p = sid.split(':')
        if len(p) != 4 or p[2] != str(title) or not ch:
            continue
        k = _natural(p[3])
        if k < key and (lo is None or k > lo[0]):
            lo = (k, ch)
        elif k > key and (hi is None or k < hi[0]):
            hi = (k, ch)
    return lo[1] if lo and hi and lo[1] == hi[1] else None


def renumber_held(method, old_title, old_app, old_section, statute_id, sections_parent):


    if not method or 'amendment_renumbered' not in method or any(k in method for k in KEEP_METHODS) or old_app:
        return False
    p = statute_id.split(':')
    if len(p) != 4 or str(old_title) != p[2]:
        return False
    old_ch = chapter_of_number(old_title, old_section, {k: v for k, v in sections_parent.items() if k != statute_id})
    new_ch = sections_parent.get(statute_id)
    return bool(old_ch and new_ch and old_ch != new_ch)


def chapter_unit(parent_chain):

    for pid in parent_chain:
        m = re.match(r'(us:usc:[^:]+:ch:[^:]+)', pid or '')
        if m:
            return m.group(1)
    return None
