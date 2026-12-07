"""Read penalty provisions and their possible targets. Write the excerpts and questions for the model."""


from us.build.resources import connect
import collections, duckdb, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tierlines import tier_text
out, secs_p, fpacks = sys.argv[1:4]
scan = json.load(open(sys.argv[4])) if len(sys.argv) > 4 else {'sections': {}}


KEEP_TERMS = {'specified unlawful activity', 'unlawful activity', 'crime of violence', 'drug trafficking crime', 'racketeering activity',
              'Federal crime of terrorism', 'Federal health care offense', 'serious drug offense', 'violent felony', 'felony drug offense',
              'serious violent felony', 'sex offense', 'specified offense against a minor', 'criminally derived property',
              'aggravated felony', 'Federal sex offense', 'serious drug felony', 'illegal gambling business', 'felony under this unit'}
GENERIC = re.compile(r"\bfelony (?:punishable )?under (?:any provision of )?this (?:subchapter|chapter|title|Act|part)\b", re.I)
ST = os.environ['STATUTE_TEXT_INPUTS']
H = json.load(open(f'{ST}/usc_headings.json'))
NOTES = collections.defaultdict(list)
for n in json.load(open(f'{ST}/reference_notes.json')):
    NOTES[n['section']].append(n['text'][:600])
secs = json.load(open(secs_p))
R = connect(os.environ['RULES_DB'], read_only=True)
cur = collections.defaultdict(list)
for tid, sid, cite, par, aq in R.execute("select tier_id, statute_id, cite, paragraphs, act_quote from flat_penalty_tiers order by statute_id, position").fetchall():
    cur[sid].append({'tier_id': tid, 'id': cite, 'paragraphs': ', '.join(par) if isinstance(par, list) else (par or ''), 'act_quote': aq or ''})
R.close()
CITE_FULL = re.compile(r"\b(\d+) U\.S\.C\. (\d+[a-z0-9\-]*)")
CITE_SEC = re.compile(r"\bsections? ((?:\d+[a-zA-Z0-9\-]*(?:\([^)]{1,6}\))*(?:,? (?:and|or|through|to) |, )?)+)\s*"
                      r"(?:\([^)]{1,80}\)\s*)?"
                      r"(of (this title|title (\d+)|the Internal Revenue Code(?: of 1986)?|the [A-Z][^,;.]{0,80}?Act\b|this Act\b))?")
DASHES = str.maketrans({"–": "-", "—": "-", "‑": "-", "‐": "-"})
os.makedirs(os.path.join(out, 'packs'), exist_ok=True)
allt, cnt = [], collections.Counter()
for cite, spec in sorted(secs.items()):
    sid = 'us:usc:' + cite.replace(' U.S.C. ', ':')
    stem = cite.replace(' U.S.C. ', '_USC_').replace('/', '-').replace(' ', '_')
    fp = json.load(open(os.path.join(fpacks, stem + '.json'), encoding='utf-8'))
    text = fp['section_text']
    tiers = spec.get('tiers') or [dict(t) for t in cur.get(sid, [])]
    terms = [t for t in scan['sections'].get(sid, []) if t in KEEP_TERMS]
    seen = collections.Counter()
    for t in tiers:
        seen[t['id']] += 1
        if seen[t['id']] > 1:
            t['id'] = f"{t['id']} (tier {seen[t['id']]})"
        t['_text'] = tier_text(text, t['paragraphs'])
        t['_terms'] = [x for x in terms if (GENERIC.search(t['_text']) if x == 'felony under this unit'
                                            else re.search(r'\b' + re.escape(x) + r'\b', t['_text'], re.I))]
    if spec['mode'] == 'flagged':
        tiers = [t for t in tiers if t['_terms']]
    if not tiers:
        cnt['sections with no tier to map'] += 1
        continue
    title = cite.split(' U.S.C. ')[0]
    t2 = text.translate(DASHES)
    cites = [f'us:usc:{m.group(1)}:{m.group(2)}' for m in CITE_FULL.finditer(t2)]
    for m in CITE_SEC.finditer(t2):
        tail = m.group(2) or ''
        if re.search(r'Act\b', tail):
            continue
        tt = m.group(4) or ('26' if 'Internal Revenue' in tail else title)
        cites += [f'us:usc:{tt}:{n}' for n in re.findall(r'\d+[a-zA-Z0-9\-]*', re.sub(r'\([^)]*\)', '', m.group(1)))]
    cited, sn = [], set()
    for c in cites:
        if c != sid and c not in sn:
            sn.add(c)
            cited.append({'cite': c.split('us:usc:')[1].replace(':', ' U.S.C. ', 1), 'heading': H.get(c, '(not in the local Code)')})
    used = [d for d in fp.get('definitions', []) if re.search(r'\b' + re.escape(d['term']) + r'\b', text, re.I)]
    defs, size = [], 0
    for d in used:
        body = d['text'][:1500]
        if size + len(body) > 9000:
            break
        defs.append({'provision': d['cite'], 'term': d['term'], 'text': body})
        size += len(body)
    pack = {'statute': cite, 'section_heading': H.get(sid, fp.get('heading', '')), 'section_text': text,
            'tiers': [{'id': t['id'], 'paragraphs': t['paragraphs'], 'act_quote': t['act_quote']} for t in tiers],
            'notes': NOTES.get(sid, []) if re.search(r'\bAct\b', text) else [], 'cited_section_headings': cited[:60],
            'definitions': defs}
    json.dump(pack, open(os.path.join(out, 'packs', stem + '.json'), 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    for t in tiers:
        allt.append({'statute': cite, 'mode': spec['mode'], 'tier_id': t.get('tier_id'), 'id': t['id'], 'paragraphs': t['paragraphs'],
                     'act_quote': t['act_quote'], 'terms': t['_terms'], 'text': t['_text'], 'definitions_text': ' '.join(d['text'] for d in defs)})
    cnt['packs'] += 1
    cnt['tiers'] += len(tiers)
    cnt[f'tiers ({spec["mode"]})'] += len(tiers)
json.dump(allt, open(os.path.join(out, 'tiers.json'), 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
print(dict(cnt))
