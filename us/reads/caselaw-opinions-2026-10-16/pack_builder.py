"""Read published court opinions and case citations. Write the excerpts and questions for the model."""


from us.build.atomic import atomic_open
import json, gzip, re, sys, os, collections
W = os.environ['OPINION_INPUTS']
NP = int(sys.argv[1])
sel = json.load(open(os.environ['OPINION_SELECTION']))['selected']
cand = {c['op_id']: c for c in json.load(open(os.environ['OPINION_CANDIDATES']))}
reg = json.load(open(os.environ['PENALTY_REGISTRY']))

want = collections.defaultdict(list)
for p, lst in sel.items():
    for x in lst:
        want[x['op_id']].append(p)

full = {}
try:
    with gzip.open(f'{W}/op_full.jsonl.gz', 'rt') as f:
        for line in f:
            try:
                d = json.loads(line)
            except json.JSONDecodeError:
                continue
            if d['id'] in want:
                full[d['id']] = d['text']
except EOFError:
    print('note: full-text file still being written; partial read', file=sys.stderr)
ctx = {}
for line in open(f'{W}/op_ctx.jsonl'):
    try:
        d = json.loads(line)
    except json.JSONDecodeError:
        continue
    if d['id'] in want:
        ctx[d['id']] = d

KEY = re.compile(r'knowing|willful|wilful|mens rea|intent|scienter|strict liability|public welfare|regulat|'
                 r'delegat|vague|notice|lenity|misdemeanor|felony|petty|infraction|Class [AB]|imprison|'
                 r'responsible corporate|Staples|X-Citement|Rehaif|Ruan|Elonis|Morissette|Grimaud|Liparota|'
                 r'Park\b|Dotterweich|C\.\s?F\.\s?R\.|compendium|superintendent|closure|closed', re.I)

def cite_pats(provs):
    pats = []
    for p in provs:
        t, s = re.match(r'(\d+) U\.S\.C\. (\S+)', p).groups()
        pats.append(re.compile(rf'{t}\s*U\.?\s?S\.?\s?C\.?\s?A?\.?\s*(?:§§?|[Ss]ec(?:tion)?\.?)?\s*{re.escape(s)}(?![\w])'))
    return pats

def passages(text, provs, budget=2300):
    paras = [p.strip() for p in re.split(r'\n\s*\n|(?<=\.)\s{2,}', text) if len(p.strip()) > 40]
    pats = cite_pats(provs)
    scored = []
    for i, p in enumerate(paras):
        s = 6 * sum(1 for pt in pats if pt.search(p)) + len(KEY.findall(p))
        if s:
            scored.append((s, i))
    scored.sort(reverse=True)
    keep, used = set(), 0
    for s, i in scored:
        L = min(len(paras[i]), 900)
        if used + L > budget:
            continue
        keep.add(i); used += L
    return [paras[i][:900] for i in sorted(keep)]

items = []
for op, provs in want.items():
    c = cand[op]
    if op in full:
        ps, src = passages(full[op], provs), 'full text'
    else:
        d = ctx.get(op, {})
        ps, src = (d.get('usc_ctx', []) + d.get('cfr_ctx', []))[:3], 'context windows'
    items.append({
        'op_id': op, 'cluster_id': c['cluster_id'], 'case_name': c['case_name'], 'court': c['court'],
        'level': c['level'], 'date': c['date'], 'reporter_cites': c['cites'][:3], 'status': c['status'],
        'cited_by': c['cited_by'], 'passage_source': src,
        'selected_for': [{'provision': p, 'registry_mens_rea': reg[p]['mens_category'], 'registry_mens_list': reg[p]['mens'],
                          'registry_plain_class': reg[p]['plain_class'], 'registry_plain_days': reg[p]['plain_days'],
                          'registry_fine_only': reg[p]['fine_only'], 'statute_quote': reg[p]['quote_plain'][:350]} for p in provs],
        'cfr_cited': sorted(c['cfr'], key=lambda k: -c['cfr'][k])[:15],
        'passages': ps})
items.sort(key=lambda x: x['op_id'])
out = os.environ['PACK_OUTPUT']
os.makedirs(out, exist_ok=True)
for i in range(NP):
    json.dump(items[i::NP], atomic_open(f'{out}/pack_{i+1}.json', 'w'), indent=1)
print(len(items), 'opinions;', sum(1 for x in items if x['passage_source'] == 'full text'), 'from full text;',
      [os.path.getsize(f'{out}/pack_{i+1}.json') for i in range(NP)])
