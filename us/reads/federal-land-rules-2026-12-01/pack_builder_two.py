"""Read federal land records and rule text. Write the excerpts and questions for the model."""


import argparse
import csv
import json
import os
import re
import sys
from collections import OrderedDict, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cfr_check

PACK_CAP = int(os.environ.get('PACK_CAP', '305364'))
MAX_ENTRIES = int(os.environ.get('MAX_ENTRIES', '0'))
CFR_TEXT = os.environ.get('CFR_TEXT', '1') == '1'
SECTION_CHARS = int(os.environ.get('SECTION_CHARS', '25000'))
READ_ID = os.environ.get('READ_ID', 'local-reread-sol-2026-11')


def pack_entry(e):
    lines = []
    for i, l in enumerate(e['lines'], 1):
        lines.append('  ' * min(int(l.get('depth', 0)), 6) + f'[L{i}] ' + l['text'])
    d = OrderedDict([('id', e['entry_id']), ('cite', e['cite_printed']), ('head', ' > '.join(e['heading_path'])),
                     ('lines', lines)])
    if e.get('justification'):
        d['why'] = e['justification']
    return d


def cfr_context(con, cites):


    secs, paras = OrderedDict(), OrderedDict()
    for c in sorted(set(x for x in cites if x)):
        r = cfr_check.check(con, c)
        p = cfr_check.parse(c)
        if not p:
            paras[c] = '[cite not read: ' + r['status'] + ']'
            continue
        t, sec, labs = p
        key = f'{t} CFR {sec}'
        if key not in secs:
            sid = f'us:cfr:{t}:{sec}'
            row = con.execute("select json_extract_string(attrs, '$.head') from nodes where id = ?", [sid]).fetchone()
            st = cfr_check.check(con, key)['status']
            d = {'heading': row[0] if row else '', 'check': st}
            if CFR_TEXT and row and not re.search(r'definition', row[0] or '', re.I):
                txt = section_text(con, sid)
                d['text'] = txt if len(txt) <= SECTION_CHARS else txt[:SECTION_CHARS] + f' [cut at {SECTION_CHARS:,} of {len(txt):,} characters]'
            secs[key] = d
        if labs:
            if r['paragraph_id']:
                pt = con.execute("select text from nodes where id = ?", [r['paragraph_id']]).fetchone()
                paras[c] = (pt[0] or '') if pt else ''
            else:
                paras[c] = '[' + r['status'] + ']'
    return secs, paras


def section_text(con, sid):

    rows = con.execute("""select text, try_cast(json_extract_string(attrs, '$.order') as integer) o, id from nodes
        where kind = 'paragraph' and id like ? and id not like '%@%' order by o, id""", [sid + '#%']).fetchall()
    if rows:
        return '\n'.join(t for t, _, _ in rows if t)
    r = con.execute("select text from nodes where id = ?", [sid]).fetchone()
    return (r[0] or '') if r else ''


_HEADS = {}


def cfr_headings(con, cites):

    parts = {('36', p) for p in ('1', '2', '3', '4', '5', '6', '7', '13')}
    for c in cites:
        p = cfr_check.parse(c)
        if p:
            parts.add((p[0], p[1].split('.')[0]))
    out = []
    for t, part in sorted(parts, key=lambda x: (int(x[0]), int(x[1]) if x[1].isdigit() else 0)):
        if (t, part) not in _HEADS:
            _HEADS[(t, part)] = [h for (h,) in con.execute("""select json_extract_string(attrs, '$.head') from nodes
                where kind = 'cfr_section' and id like ? and id not like '%@%' and coalesce(json_extract_string(attrs, '$.stub'), 'false') <> 'true'
                order by try_cast(json_extract_string(attrs, '$._ord') as integer)""", [f'us:cfr:{t}:{part}.%']).fetchall() if h]
        out.append(f'{t} CFR part {part}: ' + ' | '.join(_HEADS[(t, part)]))
    return out


def size(obj):
    return len(json.dumps(obj, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('entries'); ap.add_argument('documents'); ap.add_argument('db'); ap.add_argument('out')
    ap.add_argument('--units', default='')
    a = ap.parse_args()
    con = cfr_check.connect(a.db)
    want = set(a.units.split(',')) if a.units else None
    by_unit = defaultdict(list)
    for line in open(a.entries):
        e = json.loads(line)
        if want and e['unit'] not in want:
            continue
        by_unit[e['unit']].append(e)
    docs = defaultdict(list)
    for r in csv.DictReader(open(a.documents)):
        if r['use'] in ('primary', 'second compendium', 'incorporated'):
            docs[r['unit']].append({'url': r['url'], 'kind': r['use'], 'format': r['fmt'], 'fetched_date': r['fetched_date']})
    os.makedirs(a.out, exist_ok=True)
    for f in os.listdir(a.out):
        if f.endswith('.json'):
            os.remove(os.path.join(a.out, f))
    index = {'read_id': READ_ID, 'pack_cap': PACK_CAP, 'max_entries': MAX_ENTRIES, 'packs': []}
    for unit in sorted(by_unit):
        ents = by_unit[unit]
        pe = [pack_entry(e) for e in ents]


        groups = []
        for e, p in zip(ents, pe):
            key = (e['doc_sha256'], e['heading_path'][0] if e['heading_path'] else '')
            if groups and groups[-1][0] == key:
                groups[-1][1].append((e, p))
            else:
                groups.append((key, [(e, p)]))

        def make(chunk):
            cites = [e['cite_printed'] for e, _ in chunk]
            out_e, prev = [], None
            for _, p in chunk:
                q = OrderedDict(p)
                if q['head'] == prev:
                    del q['head']
                prev = p['head']
                out_e.append(q)
            secs, paras = cfr_context(con, cites)
            return OrderedDict([('read_id', READ_ID), ('unit', unit), ('documents', docs.get(unit, [])),
                                ('cfr', secs), ('cfr_paragraphs', paras), ('cfr_headings', cfr_headings(con, cites)),
                                ('entries', out_e)])
        packs = []
        cur = []

        def fits(chunk):
            return size(make(chunk)) <= PACK_CAP and (not MAX_ENTRIES or len(chunk) <= MAX_ENTRIES)
        for key, g in groups:
            if fits(cur + g):
                cur += g
                continue
            if cur:
                packs.append(cur)
                cur = []
            if fits(g):
                cur = list(g)
                continue
            for item in g:
                if cur and not fits(cur + [item]):
                    packs.append(cur)
                    cur = []
                cur.append(item)
        if cur:
            packs.append(cur)
        for i, chunk in enumerate(packs, 1):
            obj = make(chunk)
            name = f'{unit}.json' if len(packs) == 1 else f'{unit}_p{i:02d}.json'
            obj['pack'] = name
            s = json.dumps(obj, ensure_ascii=False, indent=0)
            with open(os.path.join(a.out, name), 'w') as fh:
                fh.write(s)
            index['packs'].append({'pack': name, 'unit': unit, 'entries': len(chunk), 'chars': len(s),
                                   'over_cap': len(s) > PACK_CAP})
    index['n_packs'] = len(index['packs'])
    index['n_entries'] = sum(p['entries'] for p in index['packs'])
    index['chars'] = sum(p['chars'] for p in index['packs'])
    index['planned_calls'] = index['n_packs']

    out_index = os.path.join(os.path.dirname(os.path.abspath(a.out.rstrip('/'))), os.path.basename(a.out.rstrip('/')) + '_index.json')
    json.dump(index, open(out_index, 'w'), indent=1)
    print(json.dumps({k: v for k, v in index.items() if k != 'packs'}))


if __name__ == '__main__':
    main()
