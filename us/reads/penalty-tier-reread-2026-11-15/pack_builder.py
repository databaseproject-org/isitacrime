"""Read penalty provisions and their sentencing terms. Write the excerpts and questions for the model."""


from us.build.resources import required_path
from us.build.atomic import atomic_open
import json, os, re, sys, collections

UNIVERSE = required_path('STATUTE_UNIVERSE')
APPLIES_BUILDER = required_path('APPLIES_BUILDER')
STATUTE_PACK_BUILDER = required_path('STATUTE_PACK_BUILDER')
OUT = sys.argv[1]
cites = sys.argv[2:]
if len(cites) == 1 and cites[0].startswith('@'):
    cites = [c.strip() for c in open(cites[0][1:], encoding='utf-8') if c.strip()]
REF_WHOLE = int(os.environ.get('REF_WHOLE', 30000))
REFS_TOTAL = int(os.environ.get('REFS_TOTAL', 90000))
os.makedirs(os.path.join(OUT, 'packs'), exist_ok=True)
saved_argv = sys.argv


src = open(STATUTE_PACK_BUILDER, encoding='utf-8').read().split('\nreport = collections.Counter()')[0]
sys.argv = ['statute_write_packs.py', str(UNIVERSE), os.path.join(OUT, '_unused')]
P = {'__name__': 'statute_write_packs'}
exec(compile(src, 'statute_write_packs.py', 'exec'), P)

asrc = open(APPLIES_BUILDER, encoding='utf-8').read()
asrc = asrc.split('# ---------------------------------------------------------------- tiers')[0]
idsf = os.path.join(OUT, '_unused', 'ids.json')
os.makedirs(os.path.dirname(idsf), exist_ok=True)
json.dump([], atomic_open(idsf, 'w'))
sys.argv = ['applies_packs_v2.py', os.path.join(OUT, '_unused'), idsf]
A = {'__name__': 'applies_packs_v2'}
exec(compile(asrc, 'applies_packs_v2.py', 'exec'), A)
sys.argv = saved_argv

node, labeled_units, merge_section_text, references, KEY = P['node'], P['labeled_units'], P['merge_section_text'], P['references'], P['KEY']
NEAR0 = P['NEAR']
CITE_FULL, CITE_SEC, SEC_NUM, CLASS = P['CITE_FULL'], P['CITE_SEC'], P['SEC_NUM'], P['CLASS']
SPLIT = re.compile(r'(?<=[.;:])(?<!U\.S\.C\.)(?<!\bsec\.)(?<!\bSec\.)\s+|\n')
THAT_ACT = re.compile(r'\bsections? [0-9][0-9A-Za-z\-()., ]*?(?:through [0-9][0-9A-Za-z\-()]*\s*)?of (?:that|such|said|the same) Act\b')
LIST_TAIL = re.compile(r'\b(\d+) U\.S\.C\. (\d+[a-z0-9\-]*)((?:\([^)]{1,6}\))*(?:(?:,|,? and|,? or|,? through| to|[-–])\s*\d+[a-z0-9\-]*(?:\([^)]{1,6}\))*)+)')
SECS_BY_TITLE = {}


def _range(title, a, b):

    if title not in SECS_BY_TITLE:
        SECS_BY_TITLE[title] = [r[0].split(':')[-1] for r in P['R'].execute(
            "select id from nodes where kind='statute' and id like ?", [f'us:usc:{title}:%']).fetchall()]
    try:
        lo, hi = int(a), int(b)
    except ValueError:
        return [a, b]
    return sorted({s_ for s_ in SECS_BY_TITLE[title] if re.fullmatch(r'\d+', s_) and lo <= int(s_) <= hi} | {a, b}, key=int)


def references(cite, text):


    title, sec = cite.split(' U.S.C. ')
    refs = []
    for sentence in SPLIT.split(text):
        if not sentence or not P['NEAR'].search(sentence):
            continue
        for m in CITE_FULL.finditer(sentence):
            refs.append(f'{m.group(1)} U.S.C. {m.group(2)}')
        for m in LIST_TAIL.finditer(sentence):
            t, first, tail = m.group(1), m.group(2), re.sub(r'\([^)]*\)', '', m.group(3))
            nums = [first] + re.findall(r'\d+[a-z0-9\-]*', tail)
            for x, y in re.findall(r'(\d+[a-z0-9\-]*)\s*(?:through|to|[-–])\s*(\d+[a-z0-9\-]*)', first + tail):
                nums += _range(t, x, y)
            refs += [f'{t} U.S.C. {n}' for n in nums]
        bare = THAT_ACT.sub(' ', sentence)
        for m in CITE_SEC.finditer(bare):
            tail = m.group(2) or ''
            if re.search(r'Act\b', tail):
                continue
            t = m.group(4) or ('26' if 'Internal Revenue' in tail else title)
            for n in SEC_NUM.findall(re.sub(r'\([^)]*\)', '', m.group(1))):
                refs.append(f'{t} U.S.C. {n}')
    if CLASS.search(text):
        refs += ['18 U.S.C. 3581', '18 U.S.C. 3571']
    seen, outl = set(), []
    for r in refs:
        if r != cite and r not in seen:
            seen.add(r); outl.append(r)
    return outl


def punishment_refs(cite, text):

    pen = ' '.join(x for x in SPLIT.split(text) if x and re.search(r'same as|as provided|prescribed|punish|penalt|imprison|in accordance with|sentenced|\bfined\b', x, re.I))
    return [x for x in references(cite, pen)] if pen else []
PEN = re.compile(r'imprison|\bfined\b|punish|penalt|felony|misdemeanor|shall apply|in the same manner', re.I)


def lines_of(nid, plain):
    u = labeled_units(nid)
    return merge_section_text(u, plain) if u else [('', ln) for ln in plain.split('\n') if ln.strip()]


def named_subsections(cite_ref, text):

    sec = cite_ref.split(' U.S.C. ')[1]
    return {m.group(1) for m in re.finditer(r'\b' + re.escape(sec) + r'\(([a-z]{1,2})\)', text)}


def ref_text(cite_ref, citing_text, room):
    t, s = cite_ref.split(' U.S.C. ')
    nid = f'us:usc:{t}:{s}'
    rtext, rattrs = node(nid)
    if not rtext or rattrs.get('text_is', '').startswith('the penalty text quoted'):
        return None
    lines = lines_of(nid, rtext)
    whole = '\n'.join(ln for _, ln in lines)
    cap = min(REF_WHOLE, room)
    if len(whole) <= cap:
        return {'statute': cite_ref, 'heading': rattrs.get('heading', ''), 'text': whole, 'text_shown': 'whole section, labeled'}
    want = named_subsections(cite_ref, citing_text)
    first = lines[0][0] if lines else ''
    keep_tops = want | {first} | {top for top, ln in lines if KEY.search(ln)}
    body = '\n'.join(ln for top, ln in lines if top in keep_tops)
    left = sorted({top for top, _ in lines if top and top not in keep_tops})
    note = ('excerpt: the subsections this section names' + (f' ({", ".join("(" + w + ")" for w in sorted(want))})' if want else '') +
            ', the first subsection and every subsection with penalty words, whole; left out: ' +
            (', '.join(f'({x})' for x in left) if left else 'nothing else'))
    if len(body) > cap:
        named = '\n'.join(ln for top, ln in lines if top in want)
        rest = '\n'.join(ln for top, ln in lines if top in keep_tops and top not in want)
        body = (named + '\n' + rest)[:cap]
        note += f'; cut at {cap} characters'
    return {'statute': cite_ref, 'heading': rattrs.get('heading', ''), 'text': body, 'text_shown': note}


report = collections.Counter()
for cite in cites:
    t, s = cite.split(' U.S.C. ')
    nid = f'us:usc:{t}:{s}'
    text, attrs = node(nid)
    if not text:
        print('no text', cite)
        continue
    lines = lines_of(nid, text)
    body = '\n'.join(ln for _, ln in lines)
    refs, missing, not_shown, total = [], [], [], 0


    ref_src = re.sub(r'(\b\d+[a-zA-Z0-9\-]*)\s\d{1,2}(?=\s+of\s+title\s+\d)', r'\1', text)


    refs_all = references(cite, ref_src)
    P['NEAR'] = re.compile(NEAR0.pattern + r'|shall apply|shall be applicable|applies with respect|apply with respect', re.I)
    refs_all += [x for x in references(cite, ref_src) if x not in refs_all]
    P['NEAR'] = NEAR0
    pen_sent = ' '.join(s for s in SPLIT.split(ref_src) if s and PEN.search(s))
    first = [x for x in refs_all if re.search(r"\b" + re.escape(x.split(" U.S.C. ")[1]) + r"\b", pen_sent)]

    hop2, via = [], {}
    for rc in first:
        rt, rs = rc.split(' U.S.C. ')
        rtext_, _ = node(f'us:usc:{rt}:{rs}')
        for x in punishment_refs(rc, rtext_ or ''):
            if x != cite and x not in refs_all and x not in hop2 and x not in ('18 U.S.C. 3581', '18 U.S.C. 3571'):
                hop2.append(x); via[x] = rc
    first = [y for x in first for y in [x] + [h for h in hop2 if via[h] == x]]
    refs_all = refs_all + hop2
    for rc in first + [x for x in refs_all if x not in first]:
        if total >= REFS_TOTAL:
            not_shown.append(rc)
            continue
        r = ref_text(rc, text, REFS_TOTAL - total)
        if r is None:
            missing.append(rc)
            continue
        if rc in via:
            r['text_shown'] += f'; second hop via {via[rc]}'
        refs.append(r)
        total += len(r['text'])
    try:
        defs = A['definitions_for'](nid, text, text)
    except Exception as e:
        defs = []
        report['definitions errors'] += 1
        print('definitions error', cite, repr(e)[:200])
    pack = {'statute': cite, 'heading': attrs.get('heading', ''), 'release_point': attrs.get('release_point'),
            'section_text': body, 'text_shown': 'whole section, labeled' if labeled_units(nid) else 'whole section',
            'referenced_text': refs, 'referenced_missing': missing, 'referenced_not_shown': not_shown,
            'definitions': [{'cite': d['cite'], 'term': d['term'], 'text': d['text']} for d in defs]}
    stem = cite.replace(' U.S.C. ', '_USC_').replace('/', '-').replace(' ', '_')
    json.dump(pack, atomic_open(os.path.join(OUT, 'packs', stem + '.json'), 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    size = len(json.dumps(pack, ensure_ascii=False))
    report['packs'] += 1
    report['chars'] += size
    print(cite, 'section', len(body), '| refs', [(r['statute'], len(r['text']), r['text_shown'][:7]) for r in refs],
          '| missing', missing, '| not shown', not_shown, '| defs', len(defs), '| pack chars', size)
print(dict(report))
