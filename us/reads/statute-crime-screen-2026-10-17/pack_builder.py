"""Read U.S. Code sections and offense text. Write the excerpts and questions for the model."""


import json, re, sys, os
cands, outdir, prefix = sys.argv[1], sys.argv[2], sys.argv[3]
cap = int(sys.argv[4]) if len(sys.argv) > 4 else 45000
only = set(open(sys.argv[5]).read().split()) if len(sys.argv) > 5 else None
KEY = re.compile(r'whoever|shall be fined|fined|imprison|unlawful|prohibit|knowing|willful|intent|violat|guilty|punish|offense|shall not|may not|no person', re.I)
SEC_CAP = 10000
os.makedirs(outdir, exist_ok=True)
def render(r):
    paras, pp = r['paras'], r['ppath']
    full = '\n'.join(paras)
    if len(full) <= SEC_CAP:
        body, trunc = full, False
    else:
        keep = set([0])
        for i, p in enumerate(paras):
            if KEY.search(p):
                keep.add(i)
                lab = pp[i] if i < len(pp) else ''
                for j, q in enumerate(pp[:i]):
                    if lab.startswith(q) and q != lab:
                        keep.add(j)
        out, used, last = [], 0, -1
        for i in sorted(keep):
            if used + len(paras[i]) > SEC_CAP:
                out.append('[... further paragraphs omitted for length ...]'); break
            if i != last + 1:
                out.append('[... paragraphs omitted ...]')
            out.append(paras[i]); used += len(paras[i]); last = i
        body, trunc = '\n'.join(out), True
    sid = f"{r['title']}:{r['section']}"
    return sid, f"### SECTION {sid}  ({r['title']} U.S.C. {r['section']})\nHeading: {r['heading']}\n{'(Long section: only paragraphs with offense or penalty words are shown.)' if trunc else ''}\n{body}\n### END {sid}\n"
packs, cur, size = [], [], 0
for l in open(cands):
    r = json.loads(l)
    sid, txt = render(r)
    if only is not None and sid not in only:
        continue
    if cur and size + len(txt) > cap:
        packs.append(cur); cur, size = [], 0
    cur.append((sid, txt)); size += len(txt)
if cur: packs.append(cur)
index = {}
for k, p in enumerate(packs, 1):
    name = f'{prefix}_{k:03d}'
    open(f'{outdir}/{name}.md', 'w').write(f'# Pack {name}: {len(p)} sections\n\n' + '\n'.join(t for _, t in p))
    index[name] = [s for s, _ in p]
json.dump(index, open(f'{outdir}/{prefix}_index.json', 'w'), indent=0)
print(len(packs), 'packs', sum(len(v) for v in index.values()), 'sections')
