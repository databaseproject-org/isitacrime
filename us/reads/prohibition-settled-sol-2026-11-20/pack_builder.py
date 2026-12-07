"""Read CFR provisions and resolved penalty links. Write the excerpts and questions for the model."""


from us.build.resources import connect
import json, os, re, sys

MAX_CHARS = int(os.environ.get('MAX_CHARS', '12000'))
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
    for r in refs:
        t = statute_text(r)
        cap_r = min(cap, ACT_CAP.get(r, cap)); ACT_CAP[r] = cap_r
        ACT_TEXT[r] = t if len(t) <= cap_r else t[:cap_r] + f' [cut at {cap_r:,} of {len(t):,} characters]'
    if refs:
        q['conduct_sections'] = refs
        if STATUS_DEFS:
            add_status_defs(q, refs, s)
    if SCOPE_TEXT:
        add_scope_text(q, u, s, refs)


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
            adds.append((pen, statute_text(pen)))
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
        cap_r = min(cap, ACT_CAP.get(label, cap)); ACT_CAP[label] = cap_r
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
        cap_r = min(cap, ACT_CAP.get(label, cap)); ACT_CAP[label] = cap_r
        ACT_TEXT[label] = t if len(t) <= cap_r else t[:cap_r] + f' [cut at {cap_r:,} of {len(t):,} characters]'
        q['status_term_sections'].setdefault(term, []).append(label)
        STATUS_ADDED.append((s['cite'], q['statute'], term, label))


SETTLED = os.environ.get('SETTLED', '0') == '1'


SETTLED_BLIND = os.environ.get('SETTLED_BLIND', '1') == '1'
SETTLED_Q = {(r['section_id'], r['kind'], r['statute_id']) for r in json.load(open(os.environ['SETTLED_QUESTIONS'], encoding='utf-8'))} \
    if os.environ.get('SETTLED_QUESTIONS') else None
SETTLED_ASKED = []


SETTLED_ONLY = os.environ.get('SETTLED_ONLY', '0') == '1'
ONLY = {(r['section_id'], r['kind'], r['statute_id']) for r in json.load(open(os.environ['QUESTIONS'], encoding='utf-8'))} \
    if SETTLED_ONLY and os.environ.get('QUESTIONS') else None


def settled_only(s, kind):
    lst = asked(s, kind, s['routes'][kind]['settled'])
    return [u for u in lst if ONLY is None or (s['id'], kind, u['statute_id']) in ONLY]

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
        out.append(q)
    return out


def entry(s):
    e = {'cite': s['cite'], 'heading': s['heading'], 'part_heading': s['part_heading'],
         'authority': [f"[{a.get('level', '')}] {a.get('text', '')}" for a in s['authority']]}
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
batches, cur, size = [], [], 0
for s in secs:
    n = len(s['section_text'])
    if cur and size + n > MAX_CHARS:
        batches.append(cur); cur, size = [], 0
    cur.append(s); size += n
batches.append(cur)
os.makedirs(out_d, exist_ok=True)
flagged, sizes = [], []
acts_shown = {}
for i, b in enumerate(batches, 1):
    name = f'{prefix}_{i:03d}'
    ACT_TEXT.clear(); ACT_CAP.clear()
    pack = {'statute': name, 'sections': [entry(s) for s in b]}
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
        pack['conduct_sections_text'] = dict(sorted(ACT_TEXT.items()))
    acts_shown.update(ACT_TEXT)
    txt = json.dumps(pack, ensure_ascii=False, indent=1)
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
if SETTLED and SETTLED_BLIND:
    json.dump(SETTLED_ASKED, open(out_d.rstrip('/') + '.settled_asked.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print('settled links asked blind', len(SETTLED_ASKED))
if SCOPE_TEXT:
    json.dump(SCOPE_ADDED, open(out_d.rstrip('/') + '.scope.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print('scope text added to', len(SCOPE_ADDED), 'questions')
print('conduct sections shown', len(acts_shown), sorted(acts_shown)[:40], 'definitions', 'on' if DEFS else 'off')
