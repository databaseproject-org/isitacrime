"""Read statutory sections and offense text. Write the excerpts and questions for the model."""


import glob, hashlib, json, os, re, subprocess, sys, time

SRC, CH, OUT = sys.argv[1:4]
NEW = ['15:45g', '16:410llll', '16:410llll-1', '16:430h-15', '29:570']
KEY = re.compile(r'whoever|shall be fined|fined|imprison|unlawful|prohibit|knowing|willful|intent|violat|guilty|punish|offense|shall not|may not|no person', re.I)
SEC_CAP = 10000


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


want = json.load(open(CH))['text_changed'] + NEW
recs = []
for sid in want:
    t, sec = sid.split(':', 1)
    d = json.load(open(glob.glob(f'{SRC}/title{t}.uslm119-142.v4.json')[0]))
    s = d['sections'][sec]
    recs.append({'title': t, 'section': sec, 'heading': s.get('heading', ''), 'paras': s.get('paras', []), 'ppath': s.get('ppath', [])})
os.makedirs(OUT, exist_ok=True)
pack = f'# Pack reread_001: {len(recs)} sections\n\n' + '\n'.join(render(r)[1] for r in recs)
tmpl = open(f'{OUT}/prompt_template.md').read()
acts = open(f'{OUT}/activity_list.txt').read()
prompt = f"{tmpl}\n\n## The pack\n\n{pack}\n\n## Activity list\n\n{acts}\n"
open(f'{OUT}/pack.md', 'w').write(pack)
open(f'{OUT}/prompt.md', 'w').write(prompt)
t0 = time.time()
p = subprocess.run(['codex', 'exec', '-m', 'gpt-6.2-sol', '-c', 'model_reasoning_effort=low', '--sandbox', 'read-only',
                    '--skip-git-repo-check', '-'], input=prompt, capture_output=True, text=True, timeout=1800, cwd=OUT)
raw = p.stdout
open(f'{OUT}/raw_reply.txt', 'w').write(raw + '\n---stderr---\n' + p.stderr[-4000:])
ans = []
for line in raw.splitlines():
    line = line.strip()
    if line.startswith('{') and '"creates_crime"' in line:
        ans.append(json.loads(line))
with open(f'{OUT}/answers.jsonl', 'w') as f:
    for a in ans:
        f.write(json.dumps(a, ensure_ascii=False) + '\n')
tok = re.findall(r'tokens used\s*\n?\s*([\d,]+)', p.stderr + raw)
sha = lambda x: hashlib.sha256(open(x, 'rb').read()).hexdigest()
run = {'sections': [r['title'] + ':' + r['section'] for r in recs], 'answered': [a['id'] for a in ans], 'seconds': round(time.time() - t0, 1),
       'tokens_used': int(tok[-1].replace(',', '')) if tok else None, 'rc': p.returncode,
       'prompt_template_sha256': sha(f'{OUT}/prompt_template.md'), 'prompt_sha256': sha(f'{OUT}/prompt.md'), 'answers_sha256': sha(f'{OUT}/answers.jsonl'),
       'model': 'gpt-6.2-sol, reasoning effort low'}
json.dump(run, open(f'{OUT}/run.json', 'w'), indent=1)
print(json.dumps(run))
