"""Read government rule documents and signature blocks. Write the excerpts and questions for the model."""


import json, os, re, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor

CODEX = 'codex'
MODEL = 'gpt-6.2-sol'
EFFORT = 'low'
PROMPT = open(os.environ.get('PROMPT_FILE', os.path.join(os.path.dirname(__file__), 'prompt.txt')), encoding='utf-8').read()
docs_f, ids_arg, OUT = sys.argv[1:4]
OUT = os.path.abspath(OUT)
BATCH = int(sys.argv[4]) if len(sys.argv) > 4 else 10
THREADS = int(sys.argv[5]) if len(sys.argv) > 5 else 6
os.makedirs(os.path.join(OUT, 'raw'), exist_ok=True)
STOP = os.path.join(OUT, 'STOP')
lock = threading.Lock()


def call(pack_id, items):
    prompt = PROMPT + json.dumps(items, ensure_ascii=False)
    last = os.path.join(OUT, 'raw', pack_id + '.last.txt')
    for attempt in range(4):
        if os.path.exists(last):
            os.remove(last)
        try:
            r = subprocess.run([CODEX, 'exec', '-m', MODEL, '-c', f'model_reasoning_effort={EFFORT}', '--sandbox',
                                'read-only', '--skip-git-repo-check', '--ephemeral', '-o', last, '-'], input=prompt,
                               capture_output=True, text=True, timeout=1800, cwd=OUT)
        except subprocess.TimeoutExpired:
            continue
        text = open(last, encoding='utf-8').read() if os.path.exists(last) else ''
        if re.search(r'usage limit|hit your limit|quota', (r.stderr or '')[-2000:], re.I) and not text:
            open(STOP, 'w').write('The model request limit was reached.\n')
            return None
        m = re.search(r'\{.*\}', text, re.S)
        if m:
            try:
                a = json.loads(m.group(0), strict=False)
                tok = re.search(r'tokens used\s*\n\s*([\d,]+)', r.stdout + r.stderr)
                return {'pack': pack_id, 'answer': a, 'tokens_used': int(tok.group(1).replace(',', '')) if tok else None,
                        'attempts': attempt + 1, 'at': time.strftime('%Y-%m-%dT%H:%M:%S%z')}
            except json.JSONDecodeError:
                pass
        time.sleep(10 * (attempt + 1))
    return {'pack': pack_id, 'error': 'no usable reply after 4 tries'}


def main():
    docs = [json.loads(l) for l in open(docs_f)]
    if ids_arg == 'unsettled':
        sel = [d for d in docs if d['script_status'] == 'unsettled']
    else:
        want = [x.strip() for x in open(ids_arg) if x.strip()]
        byid = {d['doc_id']: d for d in docs}
        sel = [byid[i] for i in want]
    packs = []
    for i in range(0, len(sel), BATCH):
        chunk = sel[i:i + BATCH]
        pid = f'p{i // BATCH:04d}'
        packs.append((pid, [{'doc_id': d['doc_id'], 'source': d.get('source', 'park, other files of the unit'), 'window': d['window']} for d in chunk]))
    ans_f = os.path.join(OUT, 'answers.jsonl')
    done = set()
    if os.path.exists(ans_f):
        for l in open(ans_f):
            a = json.loads(l)
            if 'answer' in a:
                done.add(a['pack'])
    todo = [p for p in packs if p[0] not in done]
    print(f'{len(sel)} docs, {len(packs)} packs, {len(todo)} to do', flush=True)

    def work(p):
        if os.path.exists(STOP):
            return
        res = call(*p)
        if res is None:
            return
        with lock:
            with open(ans_f, 'a') as fh:
                fh.write(json.dumps(res, ensure_ascii=False) + '\n')
            print(p[0], 'ok' if 'answer' in res else res.get('error'), flush=True)

    with ThreadPoolExecutor(THREADS) as ex:
        list(ex.map(work, todo))


if __name__ == '__main__':
    main()
