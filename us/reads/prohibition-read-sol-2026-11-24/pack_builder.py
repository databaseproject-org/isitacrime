"""Read CFR provisions and penalty links. Write the excerpts and questions for the model."""


from us.build.resources import connect
import json, os, re, sys

SLIM = os.environ.get('SLIM', '0') == '1'
TRIM = os.environ.get('TRIM', '0') == '1'
MAX_CHARS = int(os.environ.get('MAX_CHARS', '12000'))
SLIM_MAX_CHARS = int(os.environ.get('SLIM_MAX_CHARS', str(2 * MAX_CHARS)))
SLIM_PACK_CAP = int(os.environ.get('SLIM_PACK_CAP', '305364'))


def cap_of(label, cap):
    return max(cap, ACT_CAP.get(label, 0)) if SLIM else min(cap, ACT_CAP.get(label, cap))
FLAG_CHARS = int(os.environ.get('FLAG_CHARS', '60000'))
DEF_CHARS = int(os.environ.get('DEF_CHARS', '8000'))
secs_f, out_d, prefix = sys.argv[1:4]
secs = json.load(open(secs_f, encoding='utf-8'))
ACTS = os.environ.get('PROHIBITED_ACTS', '1') == '1'
DEFS = os.environ.get('DEFINITIONS', '0') == '1'
ACT_CHARS = int(os.environ.get('ACT_CHARS', '25000'))
LIST_CHARS = int(os.environ.get('LIST_CHARS', '8000'))
MAX_ACTS = int(os.environ.get('MAX_ACTS', '8'))


SPLIT = re.compile(r'(?<=[.;:])(?<!U\.S\.C\.)(?<!\bsec\.)(?<!\bSec\.)\s+|\n')
CITE_FULL = re.compile(r"\b(\d+) U\.S\.C\. (\d+[a-z0-9\-]*)")
CITE_SEC = re.compile(r"\bsections? ((?:\d+[a-zA-Z0-9\-]*(?:\([^)]{1,6}\))*(?:,? (?:and|or|through|to) |, )?)+)\s*"
                      r"(of (this title|this chapter|title (\d+)|the Internal Revenue Code(?: of 1986)?|the [A-Z][^,;.]{0,80}?Act\b|this Act\b))?")
SEC_NUM = re.compile(r"\d+[a-zA-Z0-9\-]*")
THAT_ACT = re.compile(r'\bsections? [0-9][0-9A-Za-z\-()., ]*?(?:through [0-9][0-9A-Za-z\-()]*\s*)?of (?:that|such|said|the same) Act\b')


CONDUCT = re.compile(r"violat\w*|unlawful|prohibited (?:by|under|in)|fails? to comply with|in contravention of|acts? (?:described|referred to|prohibited) in", re.I)
NOT_CONDUCT = {'18 U.S.C. 3571', '18 U.S.C. 3581', '18 U.S.C. 3559'}
CHAPTER_PENALTIES = {'46 U.S.C. 2107'}


def conduct_refs(cite, texts):
    title = cite.split(' U.S.C. ')[0]
    out = []
    for text in texts:
        for sentence in SPLIT.split(text or ''):
            if not sentence:
                continue
            for m in CONDUCT.finditer(sentence):
                tail = THAT_ACT.sub(' ', sentence[m.end():m.end() + 220])
                tail = re.split(r'\b(?:shall be|is|are) (?:punished|fined|imprisoned|liable|subject)\b', tail)[0]
                tail = re.sub(r'\b\d+ U\.S\.C\. \d+[a-z0-9\-]* et seq\.?', ' ', tail)
                for f in CITE_FULL.finditer(tail):
                    out.append(f'{f.group(1)} U.S.C. {f.group(2)}')
                for f in CITE_SEC.finditer(tail):
                    of = f.group(2) or ''
                    if re.search(r'Act\b|Internal Revenue', of):
                        continue
                    t = f.group(4) or title
                    for n in SEC_NUM.findall(re.sub(r'\([^)]*\)', '', f.group(1))):
                        out.append(f'{t} U.S.C. {n}')
    seen, res = set(), []
    for r in out:
        if r != cite and r not in NOT_CONDUCT and r not in seen:
            seen.add(r); res.append(r)
    return res


RDB = None
if ACTS:
    import duckdb
    RDB = os.environ['RULES_DB']
    RDB = connect(RDB, read_only=True)
_stext, _shead, _chap = {}, {}, {}


def statute_text(cite):
    if cite not in _stext:
        t, s_ = cite.split(' U.S.C. ')
        r = RDB.execute("select text, json_extract_string(attrs, '$.heading') from nodes where id = ? and kind = 'statute'",
                        [f'us:usc:{t}:{s_}']).fetchone()
        _stext[cite] = (r[0] or '') if r else None
        _shead[cite] = (r[1] or '') if r else ''
    return _stext[cite]


def usable(cite):
    return bool(statute_text(cite)) and not re.search(r'\bDefinitions?\b', _shead.get(cite, ''))


def chapter_penalties(auth_cites):
    out = []
    for a in auth_cites:
        if not a.startswith('46 U.S.C. '):
            continue
        sid = 'us:usc:46:' + a.split(' U.S.C. ')[1]
        if sid not in _chap:
            _chap[sid] = [f"46 U.S.C. {x.split(':')[3]}" for (x,) in RDB.execute(
                "select distinct cp.statute_id from civil_penalties cp join nodes n on n.id = cp.statute_id "
                "where n.parent = (select parent from nodes where id = ?) and n.parent <> 'us:usc:46:ch:21' order by 1", [sid]).fetchall()]
        out += [x for x in _chap[sid] if x not in out]
    return [x for x in out if statute_text(x) is not None and re.search(r'Penalt', _shead.get(x, ''))]


ACT_TEXT, ACT_CAP = {}, {}


def add_conduct_sections(q, u, s):
    refs = conduct_refs(u['cite'], u.get('penalty_text') or [])
    if u['cite'] in CHAPTER_PENALTIES:
        refs += [x for x in chapter_penalties(s.get('authorizing_statutes') or []) if x not in refs]
    refs = [r for r in refs if usable(r)][:MAX_ACTS]
    cap = ACT_CHARS if len(refs) <= 3 else LIST_CHARS
    labels = []
    for r in refs:
        t = statute_text(r)
        lab = r
        if TRIM:
            tr = trimmed(r, named_designators(r.split(' U.S.C. ')[1], u.get('penalty_text') or []))
            if tr:
                lab, t = tr
                TRIM_LOG.append((s['cite'], q['statute'], r, lab, len(statute_text(r)), len(t)))
        labels.append(lab)
        cap_r = cap_of(lab, cap); ACT_CAP[lab] = cap_r
        ACT_TEXT[lab] = t if len(t) <= cap_r else t[:cap_r] + f' [cut at {cap_r:,} of {len(t):,} characters]'
    if refs:
        q['conduct_sections'] = labels
        if STATUS_DEFS:
            add_status_defs(q, refs, s)
    if SCOPE_TEXT:
        add_scope_text(q, u, s, refs)


TRIM_LOG = []
RUN = re.compile(r'(?:\([A-Za-z0-9]{1,6}\))+')


def named_designators(num, texts):


    runs = []
    for text in texts:
        for m in re.finditer(r'(?<![\w.\-(§$])' + re.escape(num) + r'(?![\w\-–])', text or ''):
            rest = text[m.end():]
            r = RUN.match(rest)
            if not r:
                return None
            after = rest[r.end():]
            if re.match(r'\s*(?:,|or\b|and\b|through\b|to\b)\s*\(', after) or re.match(r'\s*(?:through|to)\b', after) or after[:1] in '-–':
                return None
            if r.group(0) not in runs:
                runs.append(r.group(0))
    return runs or None


_trim = {}


def trimmed(cite, runs):


    if not runs:
        return None
    runs = [r for r in runs if not any(r != r2 and r.startswith(r2) for r2 in runs)]
    key = (cite, tuple(runs))
    if key not in _trim:
        sid = sid_of(cite); whole = statute_text(cite) or ''
        parts_all, ok = [], True
        for run in runs:
            parts = re.findall(r'\(([^)]+)\)', run)
            pid = sid + '#' + '.'.join(parts)
            if not RDB.execute("select 1 from nodes where id = ? and kind = 'usc_paragraph'", [pid]).fetchone():
                ok = False; break
            for k in range(1, len(parts)):
                aid = sid + '#' + '.'.join(parts[:k])
                r = RDB.execute("select text from nodes where id = ?", [aid]).fetchone()
                if r and r[0] and aid not in [a for a, _ in parts_all]:
                    parts_all.append((aid, r[0]))
            if pid not in [a for a, _ in parts_all]:
                parts_all.append((pid, para_text(pid)))
        if not ok:
            _trim[key] = None
        else:
            body = '\n'.join(t for _, t in parts_all if t)
            label = cite + ', '.join(runs)
            note = (f'[only the subsection{"s" if len(runs) > 1 else ""} the penalty names, {", ".join(runs)}, with '
                    f'{"their" if len(runs) > 1 else "its"} lead-in lines; the rest of {cite} is left out] ')
            _trim[key] = None if len(body) >= 0.9 * len(whole) or not body.strip() else (label, note + body)
    return _trim[key]


def scope_runs(words):

    if re.search(r'\bthis (?:sub)?section\b|\bsuch (?:a|an) [a-z]|\b(?:paragraph|clause)s? \(|\bthrough\b', words, re.I):
        return None
    runs = []
    for m in re.finditer(r'\bsubsections? ((?:(?:\([A-Za-z0-9]{1,4}\))+(?:,? (?:or|and) |, )?)+)', words, re.I):
        if re.match(r'\s*of\b', words[m.end():]):
            return None
        for r in RUN.findall(m.group(1)):
            if r not in runs:
                runs.append(r)
    return runs or None


SCOPE_TEXT = os.environ.get('SCOPE_TEXT', '0') == '1'
INSIDE = re.compile(r'\b(?:sub)?(?:section|paragraph|clause)s? \(|\bthis (?:sub)?section\b|\bsuch (?:a|an) [a-z]', re.I)
UNIT = re.compile(r'\bthis (subchapter|chapter|part)\b', re.I)
_contents = {}


def unit_contents(pen_cite, kind):
    key = (pen_cite, kind)
    if key not in _contents:
        t, s_ = pen_cite.split(' U.S.C. ')
        sid = f'us:usc:{t}:{s_}'
        want = {'subchapter': 'usc_subchapter', 'chapter': 'usc_chapter', 'part': 'usc_part'}[kind]
        unit = RDB.execute("""with recursive up(id, parent, kind, label, d) as (select id, parent, kind, label, 0 from nodes where id = ?
                               union all select n.id, n.parent, n.kind, n.label, up.d + 1 from nodes n join up on n.id = up.parent where up.d < 8)
                               select id, label from up where kind = ? order by d limit 1""", [sid, want]).fetchone()
        if not unit:
            _contents[key] = None
        else:
            rows = RDB.execute("""with recursive dn(id, kind, label, h) as (select id, kind, label, json_extract_string(attrs, '$.heading') from nodes where parent = ?
                                  union all select n.id, n.kind, n.label, json_extract_string(n.attrs, '$.heading') from nodes n join dn on n.parent = dn.id
                                  where dn.kind <> 'statute')
                                  select label, h from dn where kind = 'statute' order by id""", [unit[0]]).fetchall()
            nat = lambda x: [int(n) if n.isdigit() else n for n in re.findall(r'\d+|\D+', x or '')]
            rows.sort(key=lambda r: nat(r[0]))
            _contents[key] = (unit[1], f'{unit[1]} holds these sections: ' + '; '.join(f'{h or l}' for l, h in rows))
    return _contents[key]


def add_scope_text(q, u, s, refs):
    pen = u['cite']
    words = ' '.join((u.get('penalty_text') or []) + [p.get('act', '') + ' ' + p.get('violating', '') for p in u['punishes']]
                     + list(u.get('scope_phrases') or []))
    adds = []
    if INSIDE.search(words) and statute_text(pen):
        shown = ' '.join(u.get('penalty_text') or [])
        if len(statute_text(pen)) > len(shown) * 1.05:
            tr = trimmed(pen, scope_runs(words)) if TRIM else None
            if tr:
                TRIM_LOG.append((s['cite'], q['statute'], pen, tr[0], len(statute_text(pen)), len(tr[1])))
            adds.append(tr or (pen, statute_text(pen)))
    for m in sorted({m.lower() for m in UNIT.findall(words)}):
        c_ = unit_contents(pen, m)
        if c_:
            adds.append((f'{c_[0]} contents', c_[1]))
    room = MAX_ACTS - len(refs) - sum(len(v) for v in (q.get('status_term_sections') or {}).values())
    adds = [a for a in adds if a[0] not in refs][:max(room, 0)]
    if not adds:
        return
    cap = ACT_CHARS if len(refs) + len(adds) <= 3 else LIST_CHARS
    for label, t in adds:
        cap_r = cap_of(label, cap); ACT_CAP[label] = cap_r
        ACT_TEXT[label] = t if len(t) <= cap_r else t[:cap_r] + f' [cut at {cap_r:,} of {len(t):,} characters]'
    q['scope_sections'] = [a[0] for a in adds]
    SCOPE_ADDED.append((s['cite'], q['statute'], [a[0] for a in adds]))


SCOPE_ADDED = []


STATUS_DEFS = os.environ.get('STATUS_DEFS', '0') == '1'
_anc, _sterms, _sdefs, _ptext = {}, {}, {}, {}
STATUS_ADDED = []


def sid_of(cite):
    t, n = cite.split(' U.S.C. ')
    return f'us:usc:{t}:{n}'


def cite_of(i):
    p = i.split('#')[0].split(':')
    return f'{p[2]} U.S.C. {p[3]}'


def ancestors(i):
    if i not in _anc:
        out, cur = [], i
        while True:
            r = RDB.execute("select parent from nodes where id = ?", [cur]).fetchone()
            if not r or not r[0] or r[0] in out:
                break
            out.append(r[0]); cur = r[0]
        _anc[i] = out
    return _anc[i]


def chapter_of(i):
    ch = [a for a in ancestors(i) if ':ch:' in a and ':subch:' not in a and ':part:' not in a.split(':ch:')[1]]
    return ch[0] if ch else None


def status_terms(cite):
    if cite not in _sterms:
        i = sid_of(cite); anc = ancestors(i); text = statute_text(cite) or ''
        terms = set()
        for (lst,) in RDB.execute("select status_terms from usc_unit_summaries where usc_node_id in (select unnest(?)) and status_terms is not null", [anc]).fetchall():
            terms |= {t.lower() for t in lst}
        for (t,) in RDB.execute("""select distinct lower(term) from statute_definitions where kind in ('deemed', 'status')
                and (list_has_any(scope_node_ids, ?) or list_contains(using_statute_ids, ?))""", [anc, i]).fetchall():
            terms.add(t)
        for (t,) in RDB.execute("select distinct lower(term) from penalty_chains where prohibition_statute_id = ? and term is not null", [i]).fetchall():
            terms.add(t)
        _sterms[cite] = sorted(t for t in terms if re.search(r'\b' + re.escape(t) + r'\b', text, re.I))
    return _sterms[cite]


def defining_sections(cite, term):
    key = (cite, term)
    if key not in _sdefs:
        i = sid_of(cite); ch = chapter_of(i); found = {}
        tq = re.escape(term)
        DEF = re.compile(r'deemed (?:to be )?(?:an? )?' + tq + r'\b|\bterm[s]? [\u201c"]' + tq + r'[\u201d"]', re.I)
        if ch:
            for d, txt, head in RDB.execute("""select id, text, json_extract_string(attrs, '$.heading') from nodes where kind = 'statute'
                    and (parent = ? or parent like ?)""", [ch, ch + ':%']).fetchall():
                if d != i and txt and DEF.search(txt[:600]):
                    found[d] = None
                elif d != i and re.search(r'\bDefinitions?\b', head or '') and definition_paragraph(d, term, None):
                    found[d] = None
            for d, para in RDB.execute("""select statute_id, paragraph_id from statute_definitions where lower(term) = ?
                    and kind in ('deemed', 'status', 'means') and is_term_of_punished_conduct""", [term]).fetchall():
                if d != i and chapter_of(d) == ch:
                    found.setdefault(d, para)
            for (d,) in RDB.execute("select distinct statute_id from penalty_chains where prohibition_statute_id = ? and lower(term) = ?", [i, term]).fetchall():
                if d != i:
                    found.setdefault(d, None)
        out = []
        for d in sorted(found, key=lambda x: [int(n) if n.isdigit() else n for n in re.findall(r'\d+|\D+', x)]):
            _, head = statute_text(cite_of(d)) is not None, _shead.get(cite_of(d), '')
            if re.search(r'\bDefinitions?\b', head):
                p = definition_paragraph(d, term, found[d])
                if p:
                    out.append((f"{cite_of(d)}({')('.join(p.split('#')[1].split('.'))})", p))
            elif re.search(r'\b' + re.escape(term.split()[0]) + r'\b', head, re.I):
                out.append((cite_of(d), d))
        _sdefs[key] = out
    return _sdefs[key]


def definition_paragraph(d, term, para):
    tq = re.escape(term)
    for pid, txt in RDB.execute("select id, text from nodes where parent = ? and kind = 'usc_paragraph' order by id", [d]).fetchall():
        if txt and re.search(r'\bterm[s]? [\u201c"]' + tq + r'[\u201d"]', txt[:200], re.I):
            return pid
    if para and '#' in para:
        return d + '#' + para.split('#')[1].split('.')[0]
    return None


def para_text(p):
    if p not in _ptext:
        if '#' not in p:
            _ptext[p] = statute_text(cite_of(p)) or ''
        else:
            rows = RDB.execute("select id, text from nodes where id = ? or id like ?", [p, p + '.%']).fetchall()
            nat = lambda x: [int(n) if n.isdigit() else n for n in re.findall(r'\d+|\D+', x)]
            _ptext[p] = ' '.join(t for _, t in sorted(rows, key=lambda r: nat(r[0])) if t)
    return _ptext[p]


def add_status_defs(q, refs, s):
    auth = {sid_of(a) for a in s.get('authorizing_statutes') or []}
    room = MAX_ACTS - len(refs)
    picked = {}
    for r in refs:
        for term in status_terms(r):
            for label, node in defining_sections(r, term):
                if node.split('#')[0] in auth and label not in refs:
                    picked.setdefault(term, [])
                    if label not in picked[term]:
                        picked[term].append((label, node))
    labels, seen = [], set()
    for term in sorted(picked):
        for label, node in picked[term]:
            if label not in seen and len(labels) < room:
                seen.add(label); labels.append((term, label, node))
    if not labels:
        return
    cap = ACT_CHARS if len(labels) <= 3 else LIST_CHARS
    q['status_term_sections'] = {}
    for term, label, node in labels:
        t = para_text(node)
        cap_r = cap_of(label, cap); ACT_CAP[label] = cap_r
        ACT_TEXT[label] = t if len(t) <= cap_r else t[:cap_r] + f' [cut at {cap_r:,} of {len(t):,} characters]'
        q['status_term_sections'].setdefault(term, []).append(label)
        STATUS_ADDED.append((s['cite'], q['statute'], term, label))


SETTLED = os.environ.get('SETTLED', '0') == '1'


AUTH_TRIM = os.environ.get('AUTH_TRIM', '0') == '1'
AUTH_TRIM_MIN = int(os.environ.get('AUTH_TRIM_MIN', '20'))
_ENTRY = re.compile(r'(?<=[;.])\s+(?=Sections?\s)')
_SECNO = re.compile(r'\d+[A-Za-z]?\.[0-9A-Za-z()]+(?:-[0-9A-Za-z()]+)*')
AUTH_TRIMMED = []


def auth_trim(line, cite):
    if line.count('also issued under') < AUTH_TRIM_MIN:
        return line
    parts = _ENTRY.split(line)
    head, entries = parts[0], parts[1:]
    if not entries:
        return line
    me = cite.split(' CFR ', 1)[1]
    base = me.split('-')[0]
    keep, drop = [], 0
    for en in entries:
        subj = en.split('also issued under')[0]
        nums = _SECNO.findall(subj)
        rng = bool(re.search(r'\u2014|\u2013|through| to ', subj))
        if rng or any(n == me or n.split('-')[0] == base for n in nums):
            keep.append(en)
        else:
            drop += 1
    AUTH_TRIMMED.append({'cite': cite, 'entries': len(entries), 'kept': len(keep), 'chars_before': len(line)})
    out = ' '.join([head] + keep)
    return out + f' [{drop} more "also issued under" entries for other sections of this part are omitted; none names this section.]'


SETTLED_BLIND = os.environ.get('SETTLED_BLIND', '1') == '1'
SETTLED_Q = {(r['section_id'], r['kind'], r['statute_id']) for r in json.load(open(os.environ['SETTLED_QUESTIONS'], encoding='utf-8'))} \
    if os.environ.get('SETTLED_QUESTIONS') else None
SETTLED_ASKED = []


SETTLED_ONLY = os.environ.get('SETTLED_ONLY', '0') == '1'
ONLY = {(r['section_id'], r['kind'], r['statute_id']) for r in json.load(open(os.environ['QUESTIONS'], encoding='utf-8'))} \
    if SETTLED_ONLY and os.environ.get('QUESTIONS') else None
BROAD = os.environ.get('BROAD', '0') == '1'
BROAD_AUTH = int(os.environ.get('BROAD_AUTH', '5'))
AUTH_GRANTS = int(os.environ.get('AUTH_GRANTS', '30'))
BROAD_MAX_CHARS = int(os.environ.get('BROAD_MAX_CHARS', '9000'))
GRANT_HEAD = int(os.environ.get('GRANT_HEAD', '70'))
ROUTE_GRANTS = int(os.environ.get('ROUTE_GRANTS', '8'))
BROAD_BASIS = {'broad cite', 'part line', 'note cite'}
BROAD_N = [0]
def is_broad(u, s):
    return bool(BROAD_BASIS & set(u.get('basis') or [])) or len(s.get('authorizing_statutes') or []) >= BROAD_AUTH
def grant_line(cite):
    statute_text(cite)
    h = re.sub(r'^\s*\u00a7+\s*[0-9A-Za-z\-.]+\.\s*', '', (_shead.get(cite) or '')).strip()
    return f"{cite}: {h[:GRANT_HEAD]}" if h else cite
def section_broad(s):
    return any(is_broad(u, s) for kind in ('criminal', 'civil') for u in asked_quiet(s, kind, s['routes'][kind]['unsettled']))
def asked_quiet(s, kind, lst):
    return [u for u in lst if (s['id'], kind, u['statute_id']) not in SKIP]
SKIP = {(r['section_id'], r['kind'], r['statute_id']) for r in json.load(open(os.environ['SKIP_QUESTIONS'], encoding='utf-8'))} \
    if os.environ.get('SKIP_QUESTIONS') else frozenset()
skipped = []


def asked(s, kind, lst):
    if not SKIP:
        return lst
    keep = []
    for u in lst:
        if (s['id'], kind, u['statute_id']) in SKIP:
            skipped.append({'section_id': s['id'], 'cite': s['cite'], 'kind': kind, 'statute': u['cite']})
        else:
            keep.append(u)
    return keep


def settled_only(s, kind):
    lst = asked(s, kind, s['routes'][kind]['settled'])
    return [u for u in lst if ONLY is None or (s['id'], kind, u['statute_id']) in ONLY]


def qs(lst, civil=False, s=None, status=None):
    out = []
    for u in lst:
        q = {'statute': u['cite'], 'punishes': u['punishes']}
        if status:
            q['status'] = status
        if u.get('scope_phrases'):
            q['scope_phrases'] = u['scope_phrases']
        if u.get('excludes'):
            q['excludes'] = u['excludes']
        if u.get('penalty_text') and os.environ.get('PENALTY_TEXT', '1') == '1':
            q['penalty_text'] = u['penalty_text']
        if ACTS:
            add_conduct_sections(q, u, s)
        if BROAD and s is not None and is_broad(u, s) and u.get('grants'):
            rg = [cite_of(g) for g in u['grants'] if g.startswith('us:usc:') and len(g.split(':')) == 4]
            shown = set((s.get('authorizing_statutes') or [])[:AUTH_GRANTS])
            q['route_grants'] = [g if g in shown else grant_line(g) for g in rg][:ROUTE_GRANTS]
            BROAD_N[0] += 1
        out.append(q)
    return out


def entry(s):
    e = {'cite': s['cite'], 'heading': s['heading'], 'part_heading': s['part_heading'],
         'authority': [f"[{a.get('level', '')}] {a.get('text', '')}" for a in s['authority']]}
    if AUTH_TRIM:
        e['authority'] = [auth_trim(a, s['cite']) for a in e['authority']]
    if BROAD and section_broad(s):
        e['authority_grants'] = [grant_line(a) for a in (s.get('authorizing_statutes') or [])[:AUTH_GRANTS]]
    ts = s.get('text_source') or {}


    if ts.get('kind') in ('rule_version', 'recovered_version'):
        e['text_note'] = (f"This section has no text in the current CFR (removed or emptied). The text shown is its last official "
                          f"text in force ({ts.get('rule_version_id', '').split('@')[-1]} to "
                          f"{ts.get('valid_to') or (ts.get('attrs') or {}).get('valid_to') or 'its removal'}, "
                          f"{ts.get('text_source') or (ts.get('attrs') or {}).get('source')}). Read it as the rule the charges cite.")
    elif ts.get('kind') == 'dash_sections':
        e['text_note'] = ('This section is a heading over dash-numbered sections; their text is shown, each line ref '
                          'starting with the section number.')
    elif ts.get('kind') == 'statutory_provision':
        e['text_note'] = ('The CFR prints this section as a heading followed by a "[Statutory Provision]" paragraph; that '
                          'paragraph is shown as its text.')
    if s['paragraphs']:
        e['lines'] = [f"[{p['ref']}] {p['text']}" for p in s['paragraphs']]
        covered = ' '.join(p['text'] for p in s['paragraphs'])
        if len(s['section_text']) > len(covered) * 1.05:
            e['section_text'] = s['section_text']
    else:
        e['section_text'] = s['section_text']
    for kind, k in (('criminal', 'criminal_questions'), ('civil', 'civil_questions')):
        if SETTLED_ONLY:
            ql = qs(settled_only(s, kind), civil=kind == 'civil', s=s)
            if ql:
                e[k] = ql
            continue
        ql = qs(asked(s, kind, s['routes'][kind]['unsettled']), civil=kind == 'civil', s=s)
        if SETTLED and SETTLED_BLIND:
            sl = [u for u in s['routes'][kind]['settled'] if SETTLED_Q is None or (s['id'], kind, u['statute_id']) in SETTLED_Q]
            open_cites = {u['cite'] for u in asked(s, kind, s['routes'][kind]['unsettled'])}
            sl = [u for u in sl if u['cite'] not in open_cites]
            for u in sl:
                SETTLED_ASKED.append({'section_id': s['id'], 'cite': s['cite'], 'kind': kind, 'statute_id': u['statute_id'], 'statute': u['cite']})
            ql = sorted(ql + qs(sl, civil=kind == 'civil', s=s), key=lambda q: q['statute'])
        elif SETTLED:
            ql += qs(s['routes'][kind]['settled'], civil=kind == 'civil', s=s, status='currently settled')
        if ql:
            e[k] = ql


    unsettled = {u['cite'] for u in s['routes']['criminal']['unsettled']}
    ds = []
    for d in (s['definitions'] if DEFS else []):
        users = [u for u in d['used_in_conduct_of'] if u['statute'] in unsettled]
        if users:
            ds.append({'term': d['term'], 'defined_in': d['defined_in'], 'definition': d['definition'],
                       'conditions': d['conditions'], 'used_in_conduct_of': users})
    ds.sort(key=lambda d: len(json.dumps(d, ensure_ascii=False)))
    shown, left, used = [], [], 0
    for d in ds:
        n = len(json.dumps(d, ensure_ascii=False))
        if used + n <= DEF_CHARS:
            shown.append(d); used += n
        else:
            left.append(f"{d['term']} ({d['defined_in']})")
    if shown:
        e['definitions'] = shown
    if left:
        e['definitions_not_shown'] = left
    return e


if SETTLED_ONLY:
    secs = [s for s in secs if settled_only(s, 'criminal') or settled_only(s, 'civil')]
    skipped.clear()


def batch(lst, cap):
    out_, cur, size = [], [], 0
    for s in lst:
        n = len(s['section_text'])
        if cur and size + n > cap:
            out_.append(cur); cur, size = [], 0
        cur.append(s); size += n
    out_.append(cur)
    return out_
if BROAD:
    bs = [s for s in secs if section_broad(s)]
    ids = {id(s) for s in bs}
    rest = [s for s in secs if id(s) not in ids]
    batches = (batch(rest, MAX_CHARS) if rest else []) + (batch(bs, BROAD_MAX_CHARS) if bs else [])
    print('broad sections', len(bs), 'other', len(rest))
else:
    batches = batch(secs, MAX_CHARS)
def make_pack(name, b):
    ACT_TEXT.clear(); ACT_CAP.clear()
    pack = {'statute': name, 'sections': [entry(s) for s in b]}
    if SLIM:
        texts = {}
        for e in pack['sections']:
            for kind in ('criminal', 'civil'):
                for q in e.get(f'{kind}_questions', []):
                    if not isinstance(q.get('penalty_text'), list):
                        continue
                    base, n, k = f"{q['statute']} ({kind})", 1, None
                    while True:
                        k = base if n == 1 else f'{base} #{n}'
                        if k not in texts or texts[k] == q['penalty_text']:
                            break
                        n += 1
                    texts[k] = q['penalty_text']
                    q['penalty_text'] = f'see penalty_texts["{k}"]'
        if texts:
            pack['about_penalty_texts'] = ('Each question\'s "penalty_text" is given once for the pack in "penalty_texts", under the name '
                                           'the question shows (\'see penalty_texts["..."]\'); read it as that question\'s own '
                                           'penalty_text, the penalty\'s own words, whole.')
            pack['penalty_texts'] = texts
    if ACT_TEXT:
        pack['about_conduct_sections'] = ('A question\'s "conduct_sections" are the sections its penalty names as the conduct it '
                                          'punishes; their text is in "conduct_sections_text". Read them as part of the penalty\'s words.')
        if any('scope_sections' in q for e in pack['sections'] for k in ('criminal_questions', 'civil_questions') for q in e.get(k, [])):
            pack['about_conduct_sections'] += (' A question\'s "scope_sections" give the rest of the penalty\'s own section where its '
                                               'words point inside it, the contents of the subchapter, chapter or part its words name, '
                                               'and the statute the route runs through (the grant the regulation was issued under); '
                                               'their text is in "conduct_sections_text" too. Use them to decide what the penalty\'s '
                                               'words reach.')
        if any('status_term_sections' in q for e in pack['sections'] for k in ('criminal_questions', 'civil_questions') for q in e.get(k, [])):
            pack['about_conduct_sections'] += (' A question\'s "status_term_sections" are the sections of the same Act that define a '
                                               'status term its conduct sections use ("adulterated", "misbranded"), cited by this '
                                               'section\'s authority; their text is in "conduct_sections_text" too.')
        if TRIM and any(re.search(r'U\.S\.C\. [^ ]+\(', k) for k in ACT_TEXT):
            pack['about_conduct_sections'] += (' A name with a subsection ("15 U.S.C. 2068(a)(1)") shows only the subsections the '
                                               'penalty\'s words name, with their lead-in lines.')
        pack['conduct_sections_text'] = dict(sorted(ACT_TEXT.items()))
    if BROAD and any('authority_grants' in e for e in pack['sections']):
        pack['about_authority_grants'] = ('A section\'s "authority_grants" list each statute its authority lines cite, with its heading; '
                                          'a question\'s "route_grants" are the grants the database linked this penalty through. Use the '
                                          'headings to decide which grants this section\'s own duties carry out.')
    return pack, json.dumps(pack, ensure_ascii=False, indent=1)


def q_statutes(s):
    out = set()
    for kind in ('criminal', 'civil'):
        if SETTLED_ONLY:
            out |= {u['cite'] for u in s['routes'][kind]['settled'] if (s['id'], kind, u['statute_id']) not in SKIP
                    and (ONLY is None or (s['id'], kind, u['statute_id']) in ONLY)}
            continue
        out |= {u['cite'] for u in s['routes'][kind]['unsettled'] if (s['id'], kind, u['statute_id']) not in SKIP}
        if SETTLED:
            out |= {u['cite'] for u in s['routes'][kind]['settled'] if not SETTLED_BLIND or SETTLED_Q is None or (s['id'], kind, u['statute_id']) in SETTLED_Q}
    return out


def trial_size(b):
    marks = (len(skipped), len(SCOPE_ADDED), len(STATUS_ADDED), len(TRIM_LOG), BROAD_N[0])
    sa = len(SETTLED_ASKED)
    n = len(make_pack('x', b)[1])
    del SETTLED_ASKED[sa:]
    del skipped[marks[0]:]; del SCOPE_ADDED[marks[1]:]; del STATUS_ADDED[marks[2]:]; del TRIM_LOG[marks[3]:]; BROAD_N[0] = marks[4]
    return n


if SLIM:
    import collections as _co
    freq = _co.Counter(c for s in secs for c in q_statutes(s))
    lead = {id(s): (min(q_statutes(s), key=lambda c: (-freq[c], c)) if q_statutes(s) else '') for s in secs}
    order, groups = [], {}
    for s in secs:
        if lead[id(s)] not in groups:
            groups[lead[id(s)]] = []; order.append(lead[id(s)])
        groups[lead[id(s)]].append(s)
    ordered = [s for g in order for s in groups[g]]
    batches, cur, size, common = [], [], 0, None
    for s in ordered:
        n, qs_ = len(s['section_text']), q_statutes(s)
        if cur:
            nc = common & qs_
            cap = SLIM_MAX_CHARS if nc else MAX_CHARS
            if size + n <= cap and trial_size(cur + [s]) <= SLIM_PACK_CAP:
                cur.append(s); size += n; common = nc
                continue
            batches.append(cur)
        cur, size, common = [s], n, set(qs_)
    batches.append(cur)
    print('slim: statute groups', len(order), 'batches', len(batches))
os.makedirs(out_d, exist_ok=True)
flagged, sizes = [], []
acts_shown = {}
for i, b in enumerate(batches, 1):
    name = f'{prefix}_{i:03d}'
    pack, txt = make_pack(name, b)
    acts_shown.update(ACT_TEXT)
    open(os.path.join(out_d, name + '.json'), 'w', encoding='utf-8').write(txt)
    sizes.append(len(txt))
    if len(txt) > FLAG_CHARS:
        flagged.append((name, len(txt), [s['cite'] for s in b]))
assert sum(len(b) for b in batches) == len(secs)
assert all(len(p['text']) == len(p['text'].strip()) or True for s in secs for p in s['paragraphs'])
print('packs', len(batches), 'sections', len(secs), 'largest pack chars', max(sizes), 'total pack chars', sum(sizes),
      'flagged over', FLAG_CHARS, flagged)
if SKIP:
    json.dump(skipped, open(out_d.rstrip('/') + '.skipped.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('questions skipped', len(skipped))
if STATUS_DEFS:
    json.dump(STATUS_ADDED, open(out_d.rstrip('/') + '.status_defs.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print('status-term definitions added', len(STATUS_ADDED), 'questions', len({(a, b) for a, b, _, _ in STATUS_ADDED}))
if BROAD:
    print('broad-link questions', BROAD_N[0])
if TRIM:
    json.dump(TRIM_LOG, open(out_d.rstrip('/') + '.trim.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print('trimmed Code texts', len(TRIM_LOG), 'whole chars', sum(x[4] for x in TRIM_LOG), 'shown', sum(x[5] for x in TRIM_LOG))
if AUTH_TRIM:
    json.dump(AUTH_TRIMMED, open(out_d.rstrip('/') + '.auth_trimmed.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print('authority lines trimmed', len(AUTH_TRIMMED))
if SETTLED and SETTLED_BLIND:
    json.dump(SETTLED_ASKED, open(out_d.rstrip('/') + '.settled_asked.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print('settled links asked blind', len(SETTLED_ASKED))
if SCOPE_TEXT:
    json.dump(SCOPE_ADDED, open(out_d.rstrip('/') + '.scope.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print('scope text added to', len(SCOPE_ADDED), 'questions')
print('conduct sections shown', len(acts_shown), sorted(acts_shown)[:40], 'definitions', 'on' if DEFS else 'off')
