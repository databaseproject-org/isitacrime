"""Load links among government organizations in the agency reference records."""


try:
    from us.build.atomic import atomic_open, atomic_path
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_open, atomic_path
import json
from us.build.resources import connect, required_path
import os
import re
import sys
from pathlib import Path

from lxml import etree

from us.build import lib
from us.sources.incremental import paragraphs as PG

ROOT = lib.ROOT
OUT = lib.STAGING_DIR / 'hierarchy'
J = 'us'
CFR_LEVEL = {'TITLE': 'cfr_title', 'SUBTITLE': 'cfr_subtitle', 'CHAPTER': 'cfr_chapter', 'SUBCHAP': 'cfr_subchapter',
             'PART': 'cfr_part', 'SUBPART': 'cfr_subpart'}
CFR_WORD = {'cfr_subtitle': 'subtitle', 'cfr_chapter': 'chapter', 'cfr_subchapter': 'subchapter', 'cfr_part': 'part',
            'cfr_subpart': 'subpart'}
USC_LEVEL = {'title': 'usc_title', 'subtitle': 'usc_subtitle', 'part': 'usc_part', 'subpart': 'usc_subpart',
             'division': 'usc_division', 'subdivision': 'usc_subdivision', 'chapter': 'usc_chapter', 'subchapter': 'usc_subchapter'}
ID_PREFIX = {'subtitle': 'st', 'part': 'pt', 'subpart': 'spt', 'division': 'd', 'subdivision': 'sd', 'chapter': 'ch', 'subchapter': 'sch'}
USC_KEY = {'usc_subtitle': 'subtitle', 'usc_part': 'part', 'usc_subpart': 'subpart', 'usc_division': 'division',
           'usc_subdivision': 'subdivision', 'usc_chapter': 'ch', 'usc_subchapter': 'subch'}
NS = '{http://xml.house.gov/schemas/uslm/1.0}'


def clean(s):
    return re.sub(r'\s+', ' ', s or '').strip()


def designation(s):

    s = clean(s)
    return re.sub(r'\s*\[RESERVED\]$', '', s, flags=re.I), bool(re.search(r'\[RESERVED\]$', s, re.I))


def cfr_title(path, nodes, parents, changes):
    t = None
    stack = []
    sections = 0
    for ev, el in etree.iterparse(str(path), events=('start', 'end'), tag=[f'DIV{i}' for i in range(1, 10)]):
        typ = el.get('TYPE')
        if ev == 'start':
            kind = CFR_LEVEL.get(typ)
            if kind == 'cfr_title':
                t = el.get('N')
                stack.append((kind, f'{J}:cfr:{t}'))
                nodes[f'{J}:cfr:{t}'] = {'kind': kind, 'label': f'{t} CFR', 'parent': None, 'attrs': {'title': t}}
            elif kind:
                n, reserved = designation(el.get('N'))
                up = [s for s in stack if s[0] != 'cfr_subjgrp']
                parent = up[-1][1] if up else f'{J}:cfr:{t}'
                if kind == 'cfr_subtitle':
                    nid, lab = f'{J}:cfr:{t}:subtitle:{n}', f'{t} CFR subtitle {n}'
                elif kind == 'cfr_chapter':
                    nid, lab = f'{J}:cfr:{t}:ch:{n}', f'{t} CFR chapter {n}'
                elif kind == 'cfr_subchapter':

                    ch = next((s[1] for s in reversed(stack) if s[0] == 'cfr_chapter'), None)
                    nid, lab = (f'{ch}:subch:{n}', f'{nodes[ch]["label"]}, subchapter {n}') if ch else (f'{parent}:subch:{n}', f'{t} CFR subchapter {n}')
                    if not ch:
                        changes.append((f'{J}:cfr:{t}:ch::subch:{n}', nid, 'cfr_subchapter', 'subchapter with no chapter above it: id built from the levels that exist'))
                elif kind == 'cfr_part':
                    nid, lab = f'{J}:cfr:{t}:{n}', f'{t} CFR part {n}'
                else:
                    pt = next((s[1] for s in reversed(stack) if s[0] == 'cfr_part'), None)
                    nid, lab = (f'{pt}:subpart:{n}', f'{t} CFR part {pt.split(":", 3)[3]}, subpart {n}') if pt else (f'{parent}:subpart:{n}', f'{t} CFR subpart {n}')
                    if not pt:
                        changes.append((f'{J}:cfr:{t}::subpart:{n}', nid, 'cfr_subpart', 'subpart with no part above it: id built from the levels that exist'))
                attrs = {'title': t, CFR_WORD[kind]: n, **({'reserved': True} if reserved else {})}
                if nid in nodes:
                    attrs = nodes[nid]['attrs']
                else:
                    nodes[nid] = {'kind': kind, 'label': lab, 'parent': parent, 'attrs': attrs}
                stack.append((kind, nid))
            elif typ == 'SECTION':
                up = [s for s in stack]
                parents.append((f'{J}:cfr:{t}:{clean(el.get("N"))}', up[-1][1]))
                sections += 1
        else:
            kind = CFR_LEVEL.get(typ)
            if kind:
                head = el.find('HEAD')
                nid = stack[-1][1]
                if head is not None and 'heading' not in nodes[nid]['attrs']:
                    nodes[nid]['attrs']['heading'] = clean(''.join(head.itertext()))
                if kind in ('cfr_part', 'cfr_subpart') and 'text' not in nodes[nid]:


                    blocks = PG.container_blocks(el)
                    if blocks:
                        nodes[nid]['text'] = '\n'.join(p['text'] for _, p in blocks)
                        nodes[nid]['attrs']['text_is'] = ('rule text printed under the ' + kind.split('_')[1] + ' outside any section '
                                                          '(paragraphs joined by newlines; editorial notes left out)')
                stack.pop()
            if typ in ('SECTION', 'APPENDIX') or kind:
                el.clear(keep_tail=True)
    return t, sections


DASH_OLD = {}


def usc_title(path, nodes, sections, changes, seen_empty):
    stack = []
    skip = 0
    t = None
    for ev, el in etree.iterparse(str(path), events=('start', 'end')):
        tag = el.tag.replace(NS, '') if isinstance(el.tag, str) else ''
        if tag in ('quotedContent', 'note', 'notes'):
            skip += 1 if ev == 'start' else -1
            if ev == 'end':
                el.clear(keep_tail=True)
            continue
        if skip:
            continue
        kind = USC_LEVEL.get(tag)
        if ev == 'start':
            ident = el.get('identifier') or ''
            if kind == 'usc_title':
                t = ident.rsplit('/t', 1)[-1] if '/t' in ident else None
                nid = f'{J}:usc:{t}'
                nodes[nid] = {'kind': kind, 'label': f'{t} U.S.C.', 'parent': None, 'attrs': {'title': t}}
                stack.append((kind, nid, ''))
            elif kind and t:
                num = el.find(f'{NS}num')


                n = (num.get('value') if num is not None else None) or re.sub(rf'^{ID_PREFIX.get(tag, "")}', '', ident.rsplit('/', 1)[-1])
                n = clean(n)
                span = None
                if not n and num is not None and num.get('startValue') and num.get('endValue'):

                    span = (clean(num.get('startValue')), clean(num.get('endValue')))
                    n = f'{span[0]}-{span[1]}'
                parent = stack[-1][1]

                if kind in ('usc_chapter', 'usc_subtitle', 'usc_division') or stack[-1][0] == 'usc_title':
                    base = f'{J}:usc:{t}'
                else:
                    base = parent


                nk = n.replace('–', '-').replace('—', '-')
                nid = f'{base}:{USC_KEY[kind]}:{nk}'
                qualified = nid in nodes and nodes[nid]['parent'] != parent
                if qualified:
                    nid = f'{parent}:{USC_KEY[kind]}:{nk}'
                old_nid = f'{DASH_OLD.get(parent if qualified else base, parent if qualified else base)}:{USC_KEY[kind]}:{n}'
                if old_nid != nid:
                    DASH_OLD[nid] = old_nid
                    changes.append((old_nid, nid, kind, 'the en dash of a unit number is spelled as a hyphen in the id'))
                word = kind.split('_', 1)[1]
                lab = f'{nodes[parent]["label"]}, {word} {n}' if kind in ('usc_subchapter', 'usc_subpart', 'usc_subdivision') \
                    else f'{t} U.S.C. {word} {n}'
                if span:
                    lab = f'{t} U.S.C. {word}s {span[0]} through {span[1]}' if kind not in ('usc_subchapter', 'usc_subpart', 'usc_subdivision') \
                        else f'{nodes[parent]["label"]}, {word}s {span[0]} through {span[1]}'

                    old = f'{base}:{USC_KEY[kind]}:'
                    if old in seen_empty and seen_empty[old] != parent:
                        old = f'{parent}:{USC_KEY[kind]}:'
                    if old not in seen_empty:
                        seen_empty[old] = parent
                        changes.append((old, nid, kind, 'reserved range with no number: keyed by the range'))
                if nid not in nodes:
                    nodes[nid] = {'kind': kind, 'label': lab, 'parent': parent,
                                  'attrs': {'title': t, word: n, **({'range': list(span), 'reserved': True} if span else {})}}
                stack.append((kind, nid, ''))
            elif tag == 'section' and stack and stack[-1][0] in ('section', 'inner_section'):


                stack.append(('inner_section', ident, ''))
            elif tag == 'section' and t and ident.startswith(f'/us/usc/t{t}/s'):
                stack.append(('section', ident, ''))
        else:
            if kind and t and stack and stack[-1][0] == kind:
                h = el.find(f'{NS}heading')
                nid = stack[-1][1]
                if h is not None and 'heading' not in nodes[nid]['attrs']:
                    nodes[nid]['attrs']['heading'] = clean(''.join(h.itertext()))
                stack.pop()
                el.clear(keep_tail=True)
            elif tag == 'section' and stack and stack[-1][0] == 'inner_section':
                stack.pop()
            elif tag == 'section' and stack and stack[-1][0] == 'section':
                ident = stack.pop()[1]


                sec = ',_'.join(x.split('/s', 1)[1].replace('...', '_to_') if '/s' in x else '' for x in ident.split())
                sec = sec.replace('–', '-').replace('—', '-')
                h = el.find(f'{NS}heading')
                parent = stack[-1][1] if stack else f'{J}:usc:{t}'
                sections.append({'section': f'{J}:usc:{t}:{sec}', 'parent': parent, 'status': el.get('status') or '',
                                 'heading': clean(''.join(h.itertext())) if h is not None else ''})
                el.clear(keep_tail=True)
    return t


def ecfr_files():

    best = {}
    for p in (required_path('RC_CFR_RAW') / 'ecfr').glob('title-*-*.xml'):
        m = re.match(r'title-(\d+)-(\d{4}-\d\d-\d\d)\.xml$', p.name)
        if m and (int(m.group(1)) not in best or m.group(2) > best[int(m.group(1))][0]):
            best[int(m.group(1))] = (m.group(2), p)
    return [p for _, (_, p) in sorted(best.items())]


def expand_ranges(usecs, rp):


    import os
    from us.build.loaders.usc_ranges import is_range, range_members
    parsed = required_path('RC_USLM_PARSED')
    maps, out, n = {}, [], {'expanded': 0, 'members': 0, 'kept': 0}
    have = {r['section'] for r in usecs}
    for r in usecs:
        t, key = r['section'].split(':')[2], r['section'].split(':', 3)[3]
        if not is_range(key):
            out.append(r)
            continue
        if t not in maps:
            p = parsed / f'title{t}.uslm{rp}.v4.json'
            d = json.load(open(p, encoding='utf-8')) if p.exists() else {'sections': {}, 'order': []}
            maps[t] = range_members(d['sections'], d['order'])
        hit = maps[t].get(key)
        if not hit:
            out.append(r)
            n['kept'] += 1
            continue
        n['expanded'] += 1
        for m in hit[0]:
            mid = f'{J}:usc:{t}:{m}'
            if mid not in have:
                out.append({**r, 'section': mid})
                n['members'] += 1
    return out, n


def release_point():

    import os
    if os.environ.get('RC_USLM_RELEASE'):
        return os.environ['RC_USLM_RELEASE']
    rps = {}
    for p in required_path('USLM_XML_DIR').glob('usc*@*.xml'):
        m = re.match(r'usc(\d\d)@(\d+-\d+)\.xml$', p.name)
        if m:
            rps.setdefault(m.group(2), set()).add(int(m.group(1)))
    full = [rp for rp, ts in rps.items() if len(ts) >= 53]
    return max(full, key=lambda r: tuple(int(x) for x in r.split('-'))) if full else '119-120'


def usc_files(rp):

    dated = sorted(required_path('USLM_XML_DIR').glob(f'usc[0-9][0-9]@{rp}.xml'))
    return dated if dated else sorted(required_path('USLM_XML_DIR').glob('usc[0-9][0-9].xml'))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    cnodes, parents, changes, seen_empty = {}, [], [], {}
    for p in ecfr_files():
        t, n = cfr_title(p, cnodes, parents, changes)
        print(f'CFR title {t}: {n} sections', file=sys.stderr)


    secs = {s for s, _ in parents}
    clash = {k: k.rsplit(':', 1)[0] + ':part:' + k.rsplit(':', 1)[1] for k, v in cnodes.items() if v['kind'] == 'cfr_part' and k in secs}
    def fix(i):
        if i is None:
            return i
        for old, new in clash.items():
            if i == old or i.startswith(old + ':subpart:'):
                return new + i[len(old):]
        return i
    cnodes = {fix(k): {**v, 'parent': fix(v['parent'])} for k, v in cnodes.items()}
    parents = [(s, fix(p)) for s, p in parents]
    print(f'{len(clash)} part ids qualified with part: (a section has the same number)', file=sys.stderr)
    unodes, usecs = {}, []
    rp = release_point()
    for p in usc_files(rp):
        t = usc_title(p, unodes, usecs, changes, seen_empty)
        print(f'U.S. Code title {t}: {sum(1 for s in usecs if s["section"].split(":")[2] == t)} sections', file=sys.stderr)
    usecs, res_ranges = expand_ranges(usecs, rp)
    print(f'range placeholders: {json.dumps(res_ranges)}', file=sys.stderr)
    import duckdb
    res = {}
    for name, nodes, src in (('cfr_structure', cnodes, 'ecfr_title_xml'), ('usc_structure', unodes, f'uslm_{rp}')):
        rows = [{'jurisdiction': J, 'id': k, 'kind': v['kind'], 'label': v['label'], 'parent': v['parent'], 'text': v.get('text'),
                 'fingerprint': lib.fingerprint(v['text']) if v.get('text') else None, 'attrs': {**v['attrs'], 'source': src}}
                for k, v in nodes.items()]
        res[name] = lib.write_table(rows, 'nodes', OUT / f'nodes__{name}.parquet')
    con = connect()
    con.execute("create table p (section varchar, parent varchar)")
    con.executemany("insert into p values (?, ?)", parents)
    with atomic_path(OUT / 'cfr_section_parents.parquet') as _t:
        con.execute(f"copy (select distinct * from p order by 1) to '{_t}' (format parquet)")
    con.execute("create table s (section varchar, parent varchar, status varchar, heading varchar)")
    con.executemany("insert into s values (?, ?, ?, ?)", [(r['section'], r['parent'], r['status'], r['heading']) for r in usecs])
    with atomic_path(OUT / 'usc_sections.parquet') as _t:
        con.execute(f"copy (select * from s order by 1) to '{_t}' (format parquet)")

    empty = [k for k in list(cnodes) + list(unodes) if '::' in k or k.endswith(':')]
    if empty:
        raise SystemExit(f'ids with an empty segment: {empty[:10]}')
    changes = [c for c in dict.fromkeys(changes) if c[0] != c[1]]
    con.execute("create table c (old_id varchar, new_id varchar, kind varchar, why varchar)")
    con.executemany("insert into c values (?, ?, ?, ?)", changes)
    with atomic_path(OUT / 'id_changes.parquet') as _t:
        con.execute(f"copy (select distinct * from c order by 1) to '{_t}' (format parquet)")
    res['id_changes'] = len(changes)
    res['cfr_section_parents'] = len(parents)
    res['usc_sections'] = len(usecs)
    json.dump(res, atomic_open(OUT / 'build_stats.json', 'w'), indent=1)
    print(json.dumps(res))


if __name__ == '__main__':
    main()
