"""Read CFR removals and their Federal Register notices. Write the excerpts and questions for the model."""


from us.build.resources import connect, required_path
import collections
import concurrent.futures as cf
import gzip
import hashlib
import html
import json
import os
import random
import re
import subprocess
import sys

import duckdb
import pandas as pd

INPUTS = required_path('RC_REMOVAL_INPUTS')
OUT = f'{INPUTS}/out/cfr_section_successors.parquet'
ENF = required_path('RC_ENFORCEMENT_DB')
RULES = required_path('RC_RULES_DB')
W = f'{INPUTS}/work/reads'
MODEL, EFFORT = 'claude-sonnet-5-5', 'medium'
BUDGET = 24000
STATUSES = ('no successor found', 'successor described, not mapped')
MOVE = re.compile(r'(?i)\b(remov|redesignat|transfer|recodif|reloca|mov(e|ed|ing)\b|consolidat|supersed|replac|now (found|located|codified)|'
                  r'formerly|derivation|distribution|reserved|rescind|revis|eliminat|combin|merg|incorporat|cross.?reference|new (section|part)|'
                  r'redesignation|vacat|withdraw|through)')


def manifest():
    m = {}
    for line in open(f'{INPUTS}/raw/fr_text_manifest.jsonl'):
        x = json.loads(line)
        if x.get('status') == 200 and x.get('file'):
            m.setdefault(x['document_number'], x)
    return m


def doc_text(path):
    t = gzip.open(os.path.join(INPUTS, path)).read().decode('utf-8', 'replace')
    t = re.sub(r'<[^>]+>', '', t)
    t = html.unescape(t).replace('\r', '')
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', ' ', t)


def sec_parts(old_id):
    _, _, t, s = old_id.split(':', 3)
    return t, s, s.split('.')[0]


def sec_re(s):
    return re.compile(r'(?<![\w.])' + re.escape(s) + r'(?!\d|-\d|[A-Za-z]\b|\.\d)')


PARTW = re.compile(r'(?i)\bparts?\s+([\w\-,;\s]{1,90})')


class part_re:

    def __init__(self, p):
        self.p = p

    def search(self, s):
        if self.p not in s:
            return False
        return any(self.p in re.findall(r'[\w\-]+', m.group(1))[:10] for m in PARTW.finditer(s))


def sibling_re(p):
    return re.compile(r'(?<![\w.])' + re.escape(p) + r'\.\d')


RANGE = re.compile(r'(?<![\w.])(\d+[A-Za-z]?)\.(\d+)([\w\-]*)\s*(?:through|to|thru|-|--)\s*(?:Sec\.\s*|\u00a7\s*)?(?:(\d+[A-Za-z]?)\.)?(\d+)([\w\-]*)')


def in_range(body, s):

    p, _, rest = s.partition('.')
    m0 = re.match(r'(\d+)(.*)', rest)
    if not m0:
        return False
    n = int(m0.group(1))
    for m in RANGE.finditer(body):
        if m.group(1) != p or (m.group(4) and m.group(4) != p):
            continue
        a, b = int(m.group(2)), int(m.group(5))
        if len(m.group(2)) == len(m.group(5)) == len(m0.group(1)) and a <= n <= b and a < b:
            return True
    return False


STRONG = re.compile(r'(?i)\b(replace[sd]?|supersede[sd]?|consolidat\w*|relocat\w*|recodif\w*|reissu\w*|transferr?\w*|moved?\b|moving|'
                    r'now (found|located|codified|appear)|integrat\w*|incorporat\w* into|redistribut\w*|renumber\w*|redesignat\w*)')
PLACE = re.compile(r'(?i)(\bCFR\b|\bparts?\s+\d|\bsubchapter\s+[A-Z]\b|\bsubpart\s+[A-Z]|\bchapter\s+[IVXL]+\b|\bRegulation\s+[A-Z]{1,2}\b|Sec\.\s*\d)')


def summary(text):
    m = re.search(r'(?im)^\s*SUMMARY:(.{0,2500}?)(\n\s*\n|DATES:)', text, re.S)
    return ('SUMMARY:' + m.group(1)).strip() if m else None


def passages(text, old_id, par=None):


    t, s, p = sec_parts(old_id)
    rs, rp, rsib = sec_re(s), part_re(p), sibling_re(p)
    lines = text.split('\n')
    blocks, cur, start = [], [], 0
    for i, ln in enumerate(lines):
        if ln.strip():
            if not cur:
                start = i
            cur.append(ln)
        elif cur:
            blocks.append((start, cur))
            cur = []
    if cur:
        blocks.append((start, cur))
    cand = []
    for start, bl in blocks:
        body = '\n'.join(bl)
        hit_s, hit_p = bool(rs.search(body)) or in_range(body, s), bool(rp.search(body))
        hit_sib = bool(rsib.search(body)) and bool(MOVE.search(body))
        if not (hit_s or hit_p or hit_sib):
            continue
        tier = 1 if hit_s else 2 if (hit_p and MOVE.search(body)) else 3 if hit_sib else 4
        if len(body) <= 2500:
            cand.append((tier, start, body))
            continue
        keep = set(range(min(3, len(bl))))
        for j, ln in enumerate(bl):
            ctx = ' '.join(bl[max(0, j - 1):j + 2])
            if rs.search(ln) or in_range(ctx, s) or (rp.search(ctx) and MOVE.search(ctx)) or (tier >= 3 and rsib.search(ln) and MOVE.search(ctx)):
                keep |= set(range(max(0, j - 5), min(len(bl), j + 6)))
        if len(keep) <= 3:
            for j, ln in enumerate(bl):
                if rp.search(ln) or rsib.search(ln):
                    keep |= set(range(max(0, j - 3), min(len(bl), j + 4)))
                    if len(keep) > 40:
                        break
        out, last = [], -2
        for j in sorted(keep):
            if j != last + 1 and out:
                out.append('    [...]')
            out.append(bl[j])
            last = j
        cand.append((tier, start, '\n'.join(out)[:6000]))


    seen = {start for _, start, _ in cand}
    for start, bl in blocks:
        if start in seen:
            continue
        body = '\n'.join(bl)
        for m in STRONG.finditer(body):
            win = body[max(0, m.start() - 350):m.end() + 350]
            if PLACE.search(win):
                cand.append((5, start, ('[...] ' if m.start() > 350 else '') + win + (' [...]' if m.end() + 350 < len(body) else '')))
                break

    fn_blocks = {}
    for start, bl in blocks:
        m = re.match(r'\s*\\(\d+)\\', bl[0])
        if m:
            fn_blocks.setdefault(m.group(1), (start, '\n'.join(bl)[:1500]))
    have = {st for _, st, _ in cand}
    for tier, start, body in list(cand):
        for n in dict.fromkeys(re.findall(r'\\(\d+)\\', body)):
            if n in fn_blocks and fn_blocks[n][0] not in have and tier <= 2 or (n in fn_blocks and fn_blocks[n][0] not in have and tier == 5):
                have.add(fn_blocks[n][0])
                cand.append((tier, fn_blocks[n][0], fn_blocks[n][1]))
    chosen, used = [], 0
    for tier, start, body in sorted(cand, key=lambda x: (x[0], x[1])):
        if used + len(body) > BUDGET:
            if tier == 1 and used < BUDGET:
                body = body[:BUDGET - used]
            else:
                continue
        chosen.append((start, tier, body))
        used += len(body)
    chosen.sort()
    return [dict(line=start + 1, tier=tier, text=body) for start, tier, body in chosen], len(cand)


def cmd_cands():
    os.makedirs(W, exist_ok=True)
    m = manifest()
    c = connect()
    c.execute(f"attach '{ENF}' as e (read_only)")
    c.execute(f"attach '{RULES}' as r (read_only)")
    c.execute("""create temp table live as select n.id from r.nodes n where n.kind = 'cfr_section' and (coalesce(trim(n.text), '') <> ''
                 or exists (select 1 from r.nodes p where p.parent = n.id and p.kind = 'paragraph' and coalesce(trim(p.text), '') <> ''))""")
    c.execute("create temp table cited as select cfr_section_id, count(*) n_charges from e.charges where cfr_section_id like 'us:cfr:%' group by 1")
    df = c.execute(f"""select s.*, ci.n_charges, s.old_cfr_section_id in (select id from live) as old_in_force
                       from read_parquet('{OUT}') s join cited ci on ci.cfr_section_id = s.old_cfr_section_id
                       where s.successor_status in {STATUSES}""").fetchdf()
    rep = {'cited rows labelled no successor found or described': len(df)}
    df['has_text'] = df.change_document_number.map(lambda d: d in m)
    df['year'] = pd.to_datetime(df.change_date).dt.year
    rep['of which no document number'] = int(df.change_document_number.isna().sum())
    rep['of which before 1994 (no Federal Register text online)'] = int(((df.year < 1994) & ~df.has_text).sum())
    rep['of which 1994 on, text not fetched'] = int(((df.year >= 1994) & ~df.has_text & df.change_document_number.notna()).sum())
    sel = df[df.has_text].copy()
    sel['file'] = sel.change_document_number.map(lambda d: m[d]['file'])
    sel['text_sha256'] = sel.change_document_number.map(lambda d: m[d]['sha256'])
    rep['to read (1994 on, text fetched)'] = len(sel)
    rep['to read, by status'] = sel.groupby('successor_status').size().to_dict()
    rep['to read, old section not in force today'] = int((~sel.old_in_force).sum())
    rep['to read, sections'] = int(sel.old_cfr_section_id.nunique())
    rep['to read, documents'] = int(sel.change_document_number.nunique())
    rep['to read, charge rows on their sections (not in force)'] = int(sel[~sel.old_in_force].drop_duplicates('old_cfr_section_id').n_charges.sum())
    sel = sel.drop(columns=['year'])
    sel.to_parquet(f'{W}/candidates.parquet')
    json.dump(rep, open(f'{W}/candidates_report.json', 'w'), indent=1, default=int)
    print(json.dumps(rep, indent=1, default=int))


def cands():
    df = pd.read_parquet(f'{W}/candidates.parquet')
    for c in ('old_paragraph', 'change_fr_citation'):
        df[c] = df[c].astype(object).where(df[c].notna(), None)
    return df


def label(r):
    t, s, _ = sec_parts(r['old_cfr_section_id'])
    return f"{t} CFR {s}" + (r['old_paragraph'] if r.get('old_paragraph') else '')


def cmd_sample(n, seed):
    df = cands()
    rnd = random.Random(seed)
    rows = df.to_dict('records')
    rnd.shuffle(rows)
    want = {st: round(n * (df.successor_status == st).sum() / len(df)) for st in STATUSES}
    want[STATUSES[0]] = n - want[STATUSES[1]]
    per_doc, got = {}, []
    for r in rows:
        if want[r['successor_status']] and per_doc.get(r['change_document_number'], 0) < 2:
            got.append(r)
            want[r['successor_status']] -= 1
            per_doc[r['change_document_number']] = per_doc.get(r['change_document_number'], 0) + 1
    T = f'{INPUTS}/test'
    os.makedirs(f'{T}/docs', exist_ok=True)
    items = []
    for i, r in enumerate(got, 1):
        dn = r['change_document_number']
        p = f'{T}/docs/{dn}.txt'
        if not os.path.exists(p):
            open(p, 'w').write(doc_text(r['file']))
        items.append(dict(item=i, cfr_successor_id=int(r['cfr_successor_id']), section=label(r), old_cfr_section_id=r['old_cfr_section_id'],
                          old_paragraph=r['old_paragraph'], document=dn, citation=r['change_fr_citation'], date=str(r['change_date'])[:10],
                          successor_status=r['successor_status'], old_in_force=bool(r['old_in_force'])))
    json.dump(items, open(f'{T}/sample.json', 'w'), indent=1)
    with open(f'{T}/items.md', 'w') as f:
        f.write('| item | CFR section | Federal Register document (file in docs/) | citation | date |\n|---|---|---|---|---|\n')
        for x in items:
            f.write(f"| {x['item']} | {x['section']} | {x['document']} (docs/{x['document']}.txt) | {x['citation']} | {x['date']} |\n")
    print(len(items), 'items;', len({x['document'] for x in items}), 'documents;',
          {st: sum(x['successor_status'] == st for x in items) for st in STATUSES})


def cmd_packs():
    os.makedirs(f'{W}/packs', exist_ok=True)
    stats = []
    cache = {}
    for r in cands().sort_values('change_document_number').to_dict('records'):
        dn = r['change_document_number']
        if dn not in cache:
            cache.clear()
            cache[dn] = doc_text(r['file'])
        text = cache[dn]
        ps, ncand = passages(text, r['old_cfr_section_id'], r['old_paragraph'])
        head = re.search(r'\[FR Doc No: [^\]]+\]', text)
        pk = dict(cfr_successor_id=int(r['cfr_successor_id']), section=label(r), old_cfr_section_id=r['old_cfr_section_id'],
                  old_paragraph=r['old_paragraph'], document=dn, citation=r['change_fr_citation'], date=str(r['change_date'])[:10],
                  text_sha256=r['text_sha256'], summary=summary(text), passages=ps)
        json.dump(pk, open(f"{W}/packs/{pk['cfr_successor_id']}.json", 'w'), indent=0)
        stats.append(dict(id=pk['cfr_successor_id'], n=len(ps), chars=sum(len(p['text']) for p in ps), tier1=sum(p['tier'] == 1 for p in ps),
                          candidates=ncand))
    s = pd.DataFrame(stats)
    rep = {'packs': len(s), 'no passage': int((s.n == 0).sum()), 'no passage naming the section': int((s.tier1 == 0).sum()),
           'chars mean': int(s.chars.mean()), 'chars max': int(s.chars.max()), 'cut by the budget': int((s.candidates > s.n).sum())}
    json.dump(rep, open(f'{W}/packs_report.json', 'w'), indent=1)
    print(rep)


def build_prompt(tmpl, pk):
    t, s, p = sec_parts(pk['old_cfr_section_id'])
    body = []
    if pk['summary']:
        body.append('--- the document\'s summary ---\n' + pk['summary'])
    for x in pk['passages']:
        body.append(f"--- passage at line {x['line']} ---\n{x['text']}")
    if not pk['passages']:
        body.append('--- no passage of the document mentions the section or its part ---')
    return (tmpl.replace('{SECTION}', pk['section']).replace('{TITLE}', t).replace('{PART}', p).replace('{DOC}', pk['document'])
            .replace('{CITATION}', pk['citation'] or 'citation not recorded').replace('{DATE}', pk['date']) + '\n\n' + '\n\n'.join(body))


def read_one(prompt, cwd):
    cenv = dict(os.environ, CLAUDE_CODE_DISABLE_CLAUDE_MDS='1', CLAUDE_CODE_DISABLE_AUTO_MEMORY='1')
    r = subprocess.run(['claude', '-p', '--model', MODEL, '--output-format', 'json', '--effort', EFFORT, '--tools', '', '--strict-mcp-config',
                        '--no-session-persistence', '--disable-slash-commands'], input=prompt, capture_output=True, text=True,
                       encoding='utf-8', timeout=900, env=cenv, cwd=cwd)
    env = json.loads(r.stdout)
    if env.get('is_error'):
        raise RuntimeError('The model could not complete the request. ' + str(env.get('result', ''))[:400])
    u = env.get('usage', {}) or {}
    usage = {k: u.get(k) for k in ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens', 'output_tokens')}
    text = env.get('result', '')

    ans = json.JSONDecoder(strict=False).raw_decode(text[text.index('{'):])[0]
    return ans, text, usage


def cmd_run(tag, prompt_file, ids):
    tmpl = open(prompt_file).read()
    R = f'{INPUTS}/runs/{tag}'
    os.makedirs(f'{R}/raw', exist_ok=True)
    if ids == 'sample':
        want = [x['cfr_successor_id'] for x in json.load(open(f'{INPUTS}/test/sample.json'))]
    elif ids == 'all':
        want = [int(x) for x in cands().cfr_successor_id]
    else:
        want = [int(x) for x in open(ids).read().split()]
    done = {}
    af = f'{R}/answers.jsonl'
    if os.path.exists(af):
        for line in open(af):
            x = json.loads(line)
            done[x['cfr_successor_id']] = x
    todo = [i for i in want if i not in done]
    meta = dict(model=MODEL, effort=EFFORT, prompt_file=os.path.relpath(prompt_file, INPUTS),
                prompt_sha256=hashlib.sha256(open(prompt_file, 'rb').read()).hexdigest())
    json.dump(meta, open(f'{R}/meta.json', 'w'), indent=1)
    print(tag, len(want), 'wanted,', len(todo), 'to read', flush=True)
    out = open(af, 'a')

    def one(i):
        pk = json.load(open(f'{W}/packs/{i}.json'))
        prompt = build_prompt(tmpl, pk)
        err = None
        for attempt in range(2):
            try:
                ans, text, usage = read_one(prompt, R)
                open(f'{R}/raw/{i}.txt', 'w').write(text)
                return dict(cfr_successor_id=i, answer=ans, usage=usage, attempts=attempt + 1, first_error=err)
            except Exception as e:
                err = str(e)[:300]
                if re.search(r'usage limit|rate limit|limit reached|hit your limit|quota|429', err, re.I):
                    return None
        return dict(cfr_successor_id=i, answer=None, error=err)

    n = 0
    with cf.ThreadPoolExecutor(4) as ex:
        for res in ex.map(one, todo):
            if res is None:
                continue
            out.write(json.dumps(res) + '\n')
            out.flush()
            n += 1
            if n % 25 == 0:
                print(n, 'read', flush=True)
    out.close()
    print('done', n, flush=True)


DEST = re.compile(r'(?i)(?:(\d+)\s*C\.?\s*F\.?\s*R\.?\s*)?(?:(?:§+|sec(?:tions?|s?\.)\s*(?:sec\.\s*)?)\s*)?(part\s+)?([0-9][0-9A-Za-z]*(?:[.\-][0-9A-Za-z]+)*)')


def norm_dest(d, title):


    d = (d or '').strip()
    if len(d) > 1 and d[0] in '[(' and d[-1] in '])':
        d = d[1:-1].strip()
    m = DEST.search(d)
    if not m:
        return None
    t = m.group(1) or title
    num = re.sub(r'\(.*$', '', m.group(3)).rstrip('.')
    if m.group(2) or '.' not in num:
        return ('part', f'us:cfr:{t}:part:{num.split(".")[0]}')
    return ('section', f'us:cfr:{t}:{num}')


def dests(ans, title):
    out = set()
    for d in (ans or {}).get('to') or []:
        x = norm_dest(str(d), title)
        if x:
            out.add(x)
    return out


def verdict(ans):
    a = str((ans or {}).get('answer') or '').strip().lower().replace("'", '').replace(' ', '_')
    return {'removed': 'removed', 'moved': 'moved', 'cant_tell': 'cant_tell', 'cannot_tell': 'cant_tell'}.get(a, 'cant_tell')


def wsnorm(s):
    s = re.sub(r'[`\'"‘’“”\\]', '', s or '')
    s = re.sub(r'\.{2,}', ' ', s)
    s = re.sub(r'\s*([()])\s*', r'\1', s)
    return re.sub(r'\s+', ' ', s).strip().lower()


def quote_found(quote, pk):


    q = wsnorm(quote)
    if not q:
        return False
    hay = wsnorm(' '.join([pk.get('summary') or ''] + [p['text'] for p in pk['passages']]).replace('[...]', ' '))
    if q in hay:
        return True
    raw = re.split(r'\[\.\.\.\]|\.\.\.|…|\|', quote or '')
    parts = [wsnorm(x) for x in raw if len(wsnorm(x)) >= 12]
    return bool(parts) and all(x in hay for x in parts)


def cmd_score(tag, keyfile='key.json'):
    key = {x['cfr_successor_id']: x for x in json.load(open(f'{INPUTS}/test/{keyfile}'))}
    ans = {}
    for line in open(f'{INPUTS}/runs/{tag}/answers.jsonl'):
        x = json.loads(line)
        ans[x['cfr_successor_id']] = x
    rows, right = [], 0
    for i, k in key.items():
        t = k['old_cfr_section_id'].split(':')[2]
        a = ans.get(i, {}).get('answer')
        pk = json.load(open(f'{W}/packs/{i}.json'))
        v, kd = verdict(a), {tuple(d) for d in k['key_to']}
        ad = dests(a, t)
        ok = v == k['key_answer'] and (v != 'moved' or {d for d in ad if d[0] == 'section'} == {d for d in kd if d[0] == 'section'})
        right += ok
        rows.append(dict(item=k['item'], cfr_successor_id=i, section=k['section'], key=k['key_answer'], key_to=sorted(d[1] for d in kd),
                         read=v, read_to=sorted(d[1] for d in ad), right=ok, quote_found=quote_found((a or {}).get('quote'), pk),
                         quote=(a or {}).get('quote'), reason=(a or {}).get('reason')))
    rep = dict(tag=tag, right=right, of=len(key), wrong=[r for r in rows if not r['right']],
               quotes_not_found=sum(not r['quote_found'] for r in rows))
    json.dump(dict(rep, rows=rows), open(f"{INPUTS}/runs/{tag}/score{'' if keyfile == 'key.json' else '_' + keyfile.split('.')[0]}.json", 'w'), indent=1)
    print(json.dumps({k: v for k, v in rep.items() if k != 'wrong'}))
    for r in rep['wrong']:
        print(f" item {r['item']} {r['section']}: key {r['key']} {r['key_to']} | read {r['read']} {r['read_to']} | {str(r['reason'])[:160]}")


READ_ID = 'cited-removals-read-2026-11-20'


def cmd_apply(tag):


    c = cands().set_index('cfr_successor_id')
    rows, n = [], collections.Counter()
    for line in open(f'{INPUTS}/runs/{tag}/answers.jsonl'):
        x = json.loads(line)
        i = x['cfr_successor_id']
        r = c.loc[i]
        pk = json.load(open(f'{W}/packs/{i}.json'))
        a = x.get('answer')
        t = r['old_cfr_section_id'].split(':')[2]
        v = verdict(a) if a else 'cant_tell'
        to = []
        for d in (a or {}).get('to') or []:
            nd = norm_dest(str(d), t)
            if nd:
                par = re.search(r'(\([^)]*\)(?:\([^)]*\))*)\s*$', str(d))
                to.append(dict(kind=nd[0], id=nd[1], paragraph=par.group(1) if par and nd[0] == 'section' else None, as_written=str(d)))
        if v == 'moved' and not to:
            v = 'cant_tell'
        qf = quote_found((a or {}).get('quote'), pk)
        n[(v, qf)] += 1
        rows.append(dict(cfr_successor_id_before=int(i), old_cfr_section_id=r['old_cfr_section_id'], old_paragraph=r['old_paragraph'],
                         change_document_number=r['change_document_number'], status_before=r['successor_status'], answer=v, to=to,
                         quote=(a or {}).get('quote'), quote_found=qf, reason=(a or {}).get('reason'), text_sha256=r['text_sha256'],
                         error=x.get('error')))
    D = f'{INPUTS}/reads/{READ_ID}'
    os.makedirs(D, exist_ok=True)
    json.dump(dict(read_id=READ_ID, run=tag, rows=rows), open(f'{D}/read_results.json', 'w'), indent=1)
    print({f'{k[0]}, quote found' if k[1] else f'{k[0]}, quote NOT found': v for k, v in sorted(n.items())})


if __name__ == '__main__':
    a = sys.argv[1:]
    {'cands': lambda: cmd_cands(), 'sample': lambda: cmd_sample(int(a[1]), int(a[2])), 'packs': lambda: cmd_packs(),
     'run': lambda: cmd_run(a[1], a[2], a[3]), 'score': lambda: cmd_score(*a[1:3]), 'apply': lambda: cmd_apply(a[1])}[a[0]]()
