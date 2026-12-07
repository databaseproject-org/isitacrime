"""Read statutory grants and individual CFR provisions. Write the excerpts and questions for the model."""


from us.build.resources import connect, required_path
from us.build.atomic import atomic_open, atomic_write_text
import csv
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

import duckdb

DB = required_path('GL_DB')
OUT = required_path('GL_INPUTS')
PK = required_path('GL_PACKS')
BATCH, STAT_CAP, HEADS = 20, 12000, 40
PK.mkdir(parents=True, exist_ok=True)
if any(PK.iterdir()):
    raise SystemExit('GL_PACKS must be an empty directory.')
con = connect()
con.execute(f"attach '{DB}' as r (read_only)")
pairs = con.execute(f"select * from read_parquet('{OUT}/narrow_grant_pairs.parquet') order by grant_statute, cfr_part").fetchall()
cols = [d[0] for d in con.description]
pairs = [dict(zip(cols, p)) for p in pairs]
parts = sorted({p['cfr_part'] for p in pairs})
grants = sorted({p['grant_statute'] for p in pairs})
pinfo = {i: (l, json.loads(a or '{}')) for i, l, a in con.execute(
    "select id, label, attrs from r.nodes where id in (select unnest(?))", [parts]).fetchall()}
chap = {}
for i, a in con.execute("select id, attrs from r.nodes where kind = 'cfr_chapter'").fetchall():
    d = json.loads(a or '{}')
    chap[i] = d.get('agency_heading') or d.get('heading', '')
parent = dict(con.execute("select id, parent from r.nodes where kind like 'cfr_%'").fetchall())


def chapter_of(pid):
    seen, x = set(), parent.get(pid)
    while x and x not in seen:
        if ':ch:' in x and x.rsplit(':', 2)[-2] == 'ch':
            return chap.get(x, '')
        seen.add(x)
        x = parent.get(x)
    return ''


heads, lines = defaultdict(list), defaultdict(list)
for sid, attrs in con.execute("""select id, attrs from r.nodes where kind = 'cfr_section'
                                 and split_part(id, ':', 3) in (select distinct split_part(unnest(?), ':', 3))""", [parts]).fetchall():
    a = json.loads(attrs or '{}')
    p = sid
    seen = set()
    while p and p not in pinfo and p not in seen:
        seen.add(p)
        p = parent.get(p)
    if p not in pinfo:
        continue
    if len(heads[p]) < HEADS:
        heads[p].append(a.get('heading', '')[:140])
    for x in a.get('authority') or []:
        if x['level'] in ('part', 'subpart') and x['text'] not in lines[p] and len(lines[p]) < 4:
            lines[p].append(x['text'][:700])
stat = {i: (l, json.loads(a or '{}').get('heading', ''), t or '') for i, l, t, a in con.execute(
    "select id, label, text, attrs from r.nodes where id in (select unnest(?))", [grants]).fetchall()}
by_grant = defaultdict(list)
for p in pairs:
    by_grant[p['grant_statute']].append(p)
index, n, mini = [], 0, None
for g in grants:
    rows = by_grant[g]
    label, heading, text = stat.get(g, (g, '', ''))
    for i in range(0, len(rows), BATCH):
        chunk = rows[i:i + BATCH]
        n += 1
        name = f'{n:03d}_{g.replace(":", "_")}'
        pack = {'pack': name,
                'grant': {'id': g, 'cite': label, 'heading': heading,
                          'text': text[:STAT_CAP] + (' [text cut at 12,000 characters]' if len(text) > STAT_CAP else '')},
                'parts': [{'id': r['cfr_part'], 'cite': pinfo[r['cfr_part']][0], 'heading': r['part_heading'],
                           'agency': chapter_of(r['cfr_part']), 'authority_lines': lines.get(r['cfr_part'], []),
                           'section_headings': heads.get(r['cfr_part'], [])} for r in chunk]}
        json.dump(pack, atomic_open(PK / f'{name}.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        classes = {r['subject_class'] for r in chunk}
        index.append({'pack': name, 'grant': g, 'grant_cite': label, 'parts': len(chunk), 'chars': len(json.dumps(pack)),
                      'subject_classes': ' '.join(sorted(classes)), 'penalty_tiers': ' '.join(sorted({t for r in chunk for t in r['tiers'].split(';')}))[:300]})
        if mini is None and 8 <= len(chunk) <= 20 and len(classes) >= 2:
            mini = name
with atomic_open(PK / 'index.csv', 'w', newline='', encoding='utf-8') as f:
    w = csv.DictWriter(f, fieldnames=list(index[0]))
    w.writeheader()
    w.writerows(index)
atomic_write_text(PK / 'MINI_TEST.txt', mini + '\n', encoding='utf-8')
print(json.dumps({'packs': len(index), 'pairs': len(pairs), 'grants': len(grants), 'mini_test_pack': mini,
                  'mini_test_parts': next(r['parts'] for r in index if r['pack'] == mini),
                  'total_chars': sum(r['chars'] for r in index)}, indent=1))
