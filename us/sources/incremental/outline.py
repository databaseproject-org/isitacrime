"""Read CFR section structure and identify titles, headings and paragraphs."""


import re
from functools import lru_cache

ROMAN = re.compile(r'^m{0,3}(cm|cd|d?c{0,3})(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})$')
RVAL = {'i': 1, 'v': 5, 'x': 10, 'l': 50, 'c': 100, 'd': 500, 'm': 1000}
TOKEN = re.compile(r'\(\s*([A-Za-z0-9]{1,12})\s*\)')
RANGE = re.compile(r'\s*(?:-|–|—|through)\s*\(\s*([A-Za-z0-9]{1,12})\s*\)')


PATH_SEP = re.compile(r'\s*(?:introductory text\s+)?(?:-|–|—|through|and|to)\s*(?=\()')


REFERENCE = re.compile(r'(?:\s*,?\s*(?:(?:and|or)\s+)?\(\s*[A-Za-z0-9]{1,12}\s*\))*\s+of\s+this\b')
RANK = {'u': -1, 'a': 0, 'n': 1, 'r': 2, 'A': 3, 'R': 3}
BEAM = 64
EMBED_WINDOW = 400
HEADING_CHARS = 150
EMBED = re.compile(r'(?<=[.:;?\u2014\u2013])\s*\(\s*([A-Za-z0-9]{1,12})\s*\)')
OPEN_QUOTES = '“"\'‘'


def roman_value(s):
    s = s.lower()
    if not s or not ROMAN.match(s):
        return None
    v = 0
    for i, ch in enumerate(s):
        x = RVAL[ch]
        v += -x if i + 1 < len(s) and RVAL[s[i + 1]] > x else x
    return v


@lru_cache(maxsize=None)
def readings(tok):

    out = []
    if tok.isdigit():
        if len(tok) <= 3 and not (len(tok) > 1 and tok[0] == '0'):
            out.append(('n', int(tok)))
        return tuple(out)
    if not tok.isalpha() or not tok.isascii():
        return ()
    low = tok.islower()
    if tok.lower() == tok[0].lower() * len(tok):
        out.append(('a' if low else 'A', 26 * (len(tok) - 1) + ord(tok[0].lower()) - 96))
    if tok.islower() or tok.isupper():
        v = roman_value(tok)
        if v:
            out.append(('r' if low else 'R', v))
    return tuple(out)


def parse_marker(plain, italic_flags=None):

    toks, lead, _ = parse_marker_full(plain, italic_flags)
    return toks, lead


def parse_marker_full(plain, italic_flags=None):


    return _scan(plain, italic_flags)[:3]


def embedded_groups(plain, italic_flags=None):


    return _scan(plain, italic_flags)[3]


def _scan(plain, italic_flags=None):
    n = len(plain)
    flags = italic_flags or [False] * n

    def run(pos):
        toks, first = [], None
        while True:
            while pos < n and plain[pos].isspace():
                pos += 1
            m = TOKEN.match(plain, pos)
            if not m or not readings(m.group(1)):
                break
            if first is None:
                first = m.start()
            end = None
            pos = m.end()
            rm = RANGE.match(plain, pos)
            stop = False
            if rm and readings(rm.group(1)):


                same = any(k == k2 and o2 >= o for k, o in readings(m.group(1)) for k2, o2 in readings(rm.group(1)))
                if same and not TOKEN.match(plain, rm.end()):
                    end, pos = rm.group(1), rm.end()
                else:
                    stop = True
            toks.append((m.group(1), any(flags[m.start(1):m.end(1)]), end))
            if stop:
                break
        return toks, pos, first
    toks, pos, _ = run(0)
    if not toks:
        return [], 0, None, []
    if REFERENCE.match(plain, pos):
        return [], 0, None, []
    path_end = None
    pm = PATH_SEP.match(plain, pos)
    if pm:
        q, ends = pm.end(), []
        while (m := TOKEN.match(plain, q)) and readings(m.group(1)):
            ends.append((m.group(1), any(flags[m.start(1):m.end(1)]), None))
            q = m.end()
        if ends:
            path_end, pos = ends, q
    lead = len(toks)


    groups = []
    while True:
        found = None
        for m in EMBED.finditer(plain, pos, min(n, pos + EMBED_WINDOW)):
            if any(o == 1 for k, o in readings(m.group(1))):
                found = m
                break
        if not found:
            break
        more, q2, first = run(found.start(0))
        if not more:
            break
        between = plain[pos:found.start(0)].strip()
        strong = len(between) <= HEADING_CHARS and not re.search(r'[.?!]\s+\S', between[:-1])
        toks += [(t[0], t[1], t[2], strong) for t in more]
        groups.append((first, len(more)))
        pos = q2
    return toks, lead, path_end, groups


def _term_span(plain, italic_flags):

    s = 1 if plain[:1] and plain[0] in OPEN_QUOTES else 0
    n = len(plain)
    parts, pos, e = [], s, s
    while pos < n and italic_flags[pos]:
        e = pos
        while e < n and italic_flags[e]:
            e += 1
        parts.append(re.sub(r'\s+', ' ', plain[pos:e]).strip())
        if plain[e:e + 4] == ' or ' and e + 4 < n and italic_flags[e + 4]:
            pos = e + 4
            continue
        break
    if not parts:
        return None, 0
    term = ' or '.join(parts).rstrip(',.:;').strip('\u201c\u201d"')
    if not term or len(term) > 500:
        return None, 0
    return term, e


def term_of(plain, italic_flags):


    return _term_span(plain, italic_flags)[0]


def term_embedded(plain, italic_flags):


    term, end = _term_span(plain, italic_flags)
    if not term:
        return []
    n = len(plain)
    pos = end
    while pos < n and (plain[pos].isspace() or plain[pos] in '.:;\u2014\u2013-'):
        pos += 1
    toks = []
    while True:
        while pos < n and plain[pos].isspace():
            pos += 1
        m = TOKEN.match(plain, pos)
        if not m or not readings(m.group(1)):
            break
        toks.append((m.group(1), any(italic_flags[m.start(1):m.end(1)]), None, True))
        pos = m.end()
    if not toks or not any(o == 1 for k, o in readings(toks[0][0])):
        return []
    return toks


def term_embedded_start(plain, italic_flags):


    if not term_embedded(plain, italic_flags):
        return None
    term, end = _term_span(plain, italic_flags)
    pos, n = end, len(plain)
    while pos < n and (plain[pos].isspace() or plain[pos] in '.:;—–-'):
        pos += 1
    while pos < n and plain[pos].isspace():
        pos += 1
    return pos if TOKEN.match(plain, pos) else None


def label_of(toks, lead=None):
    return ''.join(f'({t[0]})' for t in (toks if lead is None else toks[:lead]))


def _readings(tok):

    text, end = tok[0], tok[2]
    out = []
    for kind, o in readings(text):
        if end is None:
            out.append((kind, o, o))
        else:
            for k2, o2 in readings(end):
                if k2 == kind and o2 >= o:
                    out.append((kind, o, o2))
    return out


def _kinds_since_term(st):
    kinds = set()
    for e in reversed(st):
        if e[0] == 'u':
            break
        kinds.add(e[0])
    return kinds


def _transitions(stack, toks, lead, tol=False):


    out = []
    cand = [_readings(t) for t in toks]
    m = len(toks)

    def chain(start_stack, first_from, penalty, gap):

        st = list(start_stack)
        pen = penalty
        for i in range(first_from, m):
            ital = toks[i][1]
            ok = None
            for kind, o, o2 in cand[i]:
                if o != 1 and not tol:
                    continue
                if kind in _kinds_since_term(st) and not ital:
                    continue
                ok = (kind, o2, o != 1, o)
                break
            if ok is None:
                return None
            if ok[2]:
                pen += 0.5 + 0.05 * min(ok[3] - 1, 30)
                gap = True
            if st and RANK[ok[0]] <= RANK[st[-1][0]]:
                pen += 1
            st.append((ok[0], ok[1], toks[i][0], None))
        return st, pen, gap


    for L in range(len(stack) - 1, -1, -1):
        kind, o = stack[L][0], stack[L][1]
        for k2, o1, o2 in cand[0]:
            if k2 == kind and (o1 == o + 1 or (tol and o1 > o + 1)):
                jump = o1 - o - 1
                st = stack[:L] + [(k2, o2, toks[0][0], None)]
                r = chain(st, 1, 0.5 + 0.05 * min(jump, 10) if jump else 0, bool(jump))
                if r:
                    out.append((r[0], r[1], 'seq', r[2]))

    if m >= 2 and lead == m:
        for L in range(m - 1, len(stack)):
            ok = True
            for i in range(m - 1):
                e = stack[L - (m - 1) + i]
                if not any(k2 == e[0] and o1 == e[1] for k2, o1, o2 in cand[i]):
                    ok = False
                    break
            if not ok:
                continue
            kind, o = stack[L][0], stack[L][1]
            hit = next(((k2, o2, o1) for k2, o1, o2 in cand[m - 1] if k2 == kind and (o1 == o + 1 or (tol and o1 > o + 1))), None)
            if hit:
                jump = hit[2] - o - 1
                out.append((stack[:L] + [(hit[0], hit[1], toks[m - 1][0], None)], 0.5 + 0.05 * min(jump, 10) if jump else 0, 'seq', bool(jump)))


    for q in range(1, m):
        if lead < q + 1:
            break
        for s0 in range(0, len(stack) - q):
            if not all(any(k2 == stack[s0 + i][0] and o1 == stack[s0 + i][1] for k2, o1, o2 in cand[i]) for i in range(q)):
                continue
            kind, o = stack[s0 + q][0], stack[s0 + q][1]
            hit = next(((k2, o2, o1) for k2, o1, o2 in cand[q] if k2 == kind and (o1 == o + 1 or (tol and o1 > o + 1))), None)
            if not hit:
                continue
            jump = hit[2] - o - 1
            r = chain(stack[:s0 + q] + [(hit[0], hit[1], toks[q][0], None)], q + 1, 0.5 + 0.05 * min(jump, 10) if jump else 0, bool(jump))
            if r:
                out.append((r[0], r[1], 'seq', r[2]))

        s0 = len(stack) - q
        if s0 >= 0 and all(any(k2 == stack[s0 + i][0] and o1 == stack[s0 + i][1] for k2, o1, o2 in cand[i]) for i in range(q)):
            r = chain(list(stack), q, 0, False)
            if r:
                out.append((r[0], r[1] + 0.01, 'child', r[2]))

    ital0 = toks[0][1]
    for kind, o, o2 in cand[0]:
        if (o != 1 and not tol) or (kind in _kinds_since_term(stack) and not ital0):
            continue
        pen = 1 if stack and RANK[kind] <= RANK[stack[-1][0]] else 0
        gap = o != 1


        gap_pen = (0.5 + 0.05 * min(o - 1, 30) + (0.5 if stack else 0)) if gap else 0
        r = chain(list(stack) + [(kind, o2, toks[0][0], None)], 1, pen + gap_pen, gap)
        if r:
            out.append((r[0], r[1] + 0.01, 'child', r[2]))
    return out


def _term_transitions(stack, term, qualifies):


    out = []
    has_u = False
    for L in range(len(stack) - 1, -1, -1):
        if stack[L][0] == 'u':
            out.append((stack[:L] + [('u', stack[L][1], term, None)], 0, 'seq', False))
            has_u = True
            break
    j = len(stack) - 1
    while j >= 0 and stack[j][0] != 'u' and stack[j][3] is None:
        j -= 1
    term_on_top = j >= 0 and stack[j][0] == 'u'
    if not stack or not term_on_top:
        anchor = -1
        if stack:
            host = next((e for e in reversed(stack) if e[3] is not None), None)
            if host is not None and qualifies(host):
                anchor = len(stack) - 1
        out.append((list(stack) + [('u', anchor, term, None)], 0.3 if has_u else 0, 'child', False))
    return out


def _embed_entries(stack, toks, tol):


    st = list(stack)
    pen, gap = 0.0, False
    for tok in toks:
        cand = _readings(tok)
        pick = next(((k, o, o2) for k, o, o2 in cand if o == 1), None)
        if pick is None:
            if not tol or not cand:
                return None
            pick = cand[0]
            pen += 0.5 + 0.05 * min(pick[1] - 1, 30)
            gap = True
        st.append((pick[0], pick[2], tok[0], None))
    return st, pen, gap


def _lineage(st, pos):


    res = [pos]
    i = pos
    while True:
        e = st[i]
        nxt = e[1] if e[0] == 'u' else i - 1
        if nxt < 0:
            break
        res.append(nxt)
        i = nxt
    return res[::-1]


def _apply_range(stack, pos, n, end):


    start = pos - n + 1
    if start < 0:
        return stack
    S = stack[start:pos + 1]
    offsets = range(n - len(end), -1, -1) if len(end) <= n else [0]
    for a in offsets:
        new, ok, ahead = list(stack[:start + a]), True, False
        for i, tok in enumerate(end):
            j = a + i
            if j < n:
                ent = S[j]
                rd = [o for k, o in readings(tok[0]) if k == ent[0]]
                if not rd or (not ahead and rd[0] < ent[1]):
                    ok = False
                    break
                ahead = ahead or rd[0] > ent[1]
                new.append((ent[0], rd[0], tok[0], None))
            else:
                rds = readings(tok[0])
                used = _kinds_since_term(new)
                pick = next(((k, o) for k, o in rds if k not in used), rds[0] if rds else None)
                if pick is None:
                    ok = False
                    break
                new.append((pick[0], pick[1], tok[0], None))
        if ok:
            return new
    return stack


def resolve(items, tolerant=False):


    states = {(): (0.0, None, 0)}
    stacks = {(): []}
    last_struct = -1
    info = {i: (it[3], it[4]) for i, it in enumerate(items) if it and it[0] == 'L' and len(it) > 4}
    memo = {}

    def next_sibling_follows(idx, kind, ordn):


        key = (idx, kind, ordn)
        if key not in memo:
            res = False
            for j in range(idx + 1, len(items)):
                it2 = items[j]
                if it2 and it2[0] == 'L':
                    ords = [o for k, o, o2 in _readings(it2[1][0]) if k == kind]
                    if any(o == ordn + 1 for o in ords):
                        res = True
                        break
                    if ords and min(ords) <= ordn:
                        break
            memo[key] = res
        return memo[key]

    for idx, it in enumerate(items):
        if it is None:
            continue
        nxt, nstacks = {}, {}
        path_end = it[5] if it[0] == 'L' and len(it) > 5 else None
        if it[0] == 'L':
            toks, lead = it[1], it[2]
            variants = []
            for k in range(lead, len(toks) + 1):
                cost = sum(0.02 for t in toks[lead:k] if not t[3]) + sum(0.05 for t in toks[k:] if t[3])
                variants.append((toks[:k], lead, cost))
        else:
            emb = it[2] if len(it) > 2 else []
            toks, lead = [(it[1], False, None)], 1
            variants = [(toks + emb[:k], 1, sum(0.02 for t in emb[:k] if not t[3]) + sum(0.05 for t in emb[k:] if t[3])) for k in range(len(emb) + 1)]
        def qualifies(host, idx=idx):
            heading, colon = info.get(host[3], (False, False))
            return bool(heading or (colon and next_sibling_follows(idx, host[0], host[1])))
        for key, (pen, path, ties) in states.items():
            st = stacks[key]
            for vt, vl, vcost in variants:
                if it[0] == 'U':
                    trans = []
                    for new_st, p0, kind0, gap0 in _term_transitions(st, it[1], qualifies):
                        ext = _embed_entries(new_st, vt[1:], tolerant)
                        if ext is not None:
                            trans.append((ext[0], p0 + ext[1], kind0, gap0 or ext[2]))
                else:
                    trans = _transitions(st, vt, vl, tolerant)
                has_seq = any(t[2] == 'seq' for t in trans)
                for new, p, kind, gap in trans:


                    pos = len(new) - 1 - (len(vt) - vl)
                    if pos < 0:
                        continue
                    new = list(new)
                    e = new[pos]
                    new[pos] = (e[0], e[1], e[2], idx)
                    cont = _apply_range(new, pos, vl, path_end) if path_end else new
                    nk = tuple(cont)
                    np_ = pen + p + vcost
                    tie = ties + (1 if kind == 'child' and has_seq else 0)
                    if nk not in nxt or np_ < nxt[nk][0]:
                        nxt[nk] = (np_, (tuple(new), path, idx, gap), tie)
                        nstacks[nk] = cont
        if not nxt:
            lab = label_of(toks, lead) if it[0] == 'L' else f'term {it[1]}'
            return {'ok': False, 'results': [], 'reason': (idx, lab), 'tie_broken': False,
                    'stacks': [[(e[0], e[1]) for e in stacks[k]] for k in list(states)[:6]], 'toks': toks}
        if len(nxt) > BEAM:
            keep = sorted(nxt, key=lambda k: nxt[k][0])[:BEAM]
            nxt = {k: nxt[k] for k in keep}
            nstacks = {k: nstacks[k] for k in keep}
        states, stacks = nxt, nstacks
        last_struct = idx
    if last_struct < 0:
        return {'ok': True, 'results': [None] * len(items), 'reason': None, 'tie_broken': False}
    best_key = min(states, key=lambda k: states[k][0])
    best = states[best_key]
    tie_broken = best[2] > 0 and len([k for k in states if states[k][0] - best[0] < 1]) > 1
    snaps, gaps = {}, {}
    path = best[1]
    while path is not None:
        snaps[path[2]] = path[0]
        gaps[path[2]] = path[3]
        path = path[1]
    results = []
    for idx, it in enumerate(items):
        if it is None:
            results.append(None)
            continue
        st = snaps[idx]
        pos = next(j for j in range(len(st) - 1, -1, -1) if st[j][3] == idx)
        line = _lineage(st, pos)
        parent = None
        for j in reversed(line[:-1]):
            if st[j][3] is not None:
                parent = st[j][3]
                break
        implicit = [f'({st[j][2]})' for j in line[:-1] if st[j][3] is None and st[j][0] != 'u']
        if it[0] == 'L':
            embedded = [f'({e[2]})' for e in st[pos + 1:]]
            ital = it[1][it[2] - 1][1]
        else:
            embedded, ital = [f'({e[2]})' for e in st[pos + 1:]], False
        results.append(([(st[j][0], st[j][2]) for j in line], parent, len(line) - 1, ital, implicit, embedded, gaps[idx]))
    return {'ok': True, 'results': results, 'reason': None, 'tie_broken': tie_broken}


def render(chain):


    out, prev_u = '', False
    for kind, text in chain:
        if kind == 'u':
            out += f' “{text}”'
            prev_u = True
        else:
            out += (' ' if prev_u else '') + f'({text})'
            prev_u = False
    return out


def address(cite, chain):

    return cite + render(chain)
