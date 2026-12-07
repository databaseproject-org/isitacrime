"""Read statutory grants and CFR chapter headings. Write the excerpts and questions for the model."""


from us.build.resources import connect, required_path
from us.build.atomic import atomic_open
import csv
import json
import os
import sys
import re
from collections import defaultdict
from pathlib import Path

import duckdb

DB = required_path('GL_DB')
OUT = required_path('GL_INPUTS')
PK = required_path('GL_PACKS')
BATCH, HEADS, UNIT_LIST = 20, 40, 80
PK.mkdir(parents=True, exist_ok=True)
if any(PK.iterdir()):
    raise SystemExit('GL_PACKS must be an empty directory.')
con = connect()
con.execute(f"attach '{DB}' as r (read_only)")
qs = con.execute(f"select * from read_parquet('{OUT}/unit_grant_questions.parquet') order by target_id, cfr_part").fetchall()
cols = [d[0] for d in con.description]
qs = [dict(zip(cols, q)) for q in qs]
tids = sorted({q['target_id'] for q in qs})
tgt = {t: (s, iu, rule, words) for t, s, iu, rule, words in con.execute(
    """select target_id, statute_node, issued_under, issued_under_rule, coalesce(subject_words, quote, '')
       from r.penalty_targets where target_id in (select unnest(?))""", [tids]).fetchall()}
parts = sorted({q['cfr_part'] for q in qs})
grants = sorted({g for t in tgt.values() for g in (t[1] or [])} | {t[0] for t in tgt.values()})
sinfo = {i: (l, json.loads(a or '{}').get('heading', '')) for i, l, a in con.execute(
    "select id, label, attrs from r.nodes where id in (select unnest(?))", [grants]).fetchall()}
pinfo = {i: (l, json.loads(a or '{}')) for i, l, a in con.execute(
    "select id, label, attrs from r.nodes where id in (select unnest(?))", [parts]).fetchall()}
chap = {i: (json.loads(a or '{}').get('agency_heading') or json.loads(a or '{}').get('heading', ''))
        for i, a in con.execute("select id, attrs from r.nodes where kind = 'cfr_chapter'").fetchall()}
parent = dict(con.execute("select id, parent from r.nodes where kind like 'cfr_%'").fetchall())


def chapter_of(pid):
    seen, x = set(), parent.get(pid)
    while x and x not in seen:
        if re.search(r':ch:[^:]+$', x):
            return chap.get(x, '')
        seen.add(x)
        x = parent.get(x)
    return ''


heads, lines = defaultdict(list), defaultdict(list)
for sid, attrs in con.execute("""select id, attrs from r.nodes where kind = 'cfr_section'
                                 and split_part(id, ':', 3) in (select distinct split_part(unnest(?), ':', 3))""", [parts]).fetchall():
    a = json.loads(attrs or '{}')
    p, seen = sid, set()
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
linked = defaultdict(set)
for src, part in con.execute(f"""select distinct src, cfr_part from read_parquet('{OUT}/authority_links_ranked.parquet')
                                  where cfr_part in (select unnest(?))""", [parts]).fetchall():
    linked[part].add(src)
by_t = defaultdict(list)
for q in qs:
    by_t[q['target_id']].append(q)
index, n = [], 0
for t in tids:
    stat_node, iu, rule, words = tgt[t]
    iu = iu or []
    rows = by_t[t]
    for i in range(0, len(rows), BATCH):
        chunk = rows[i:i + BATCH]
        n += 1
        name = f'{n:03d}_{t.replace(":", "_").replace("!", "_").replace("#", "_")}'
        pack = {'pack': name,
                'unit': {'target_id': t, 'penalty_statute': sinfo.get(stat_node, (stat_node, ''))[0],
                         'penalty_heading': sinfo.get(stat_node, ('', ''))[1], 'words': words, 'scope_rule': rule,
                         'sections_in_unit': len(iu),
                         'sections': [{'id': g, 'cite': sinfo.get(g, (g, ''))[0], 'heading': sinfo.get(g, ('', ''))[1]}
                                      for g in iu[:UNIT_LIST]]},
                'parts': [{'id': q['cfr_part'], 'cite': pinfo[q['cfr_part']][0], 'heading': q['part_heading'],
                           'agency': chapter_of(q['cfr_part']), 'authority_lines': lines.get(q['cfr_part'], []),
                           'section_headings': heads.get(q['cfr_part'], []),
                           'unit_sections_its_line_reaches': sorted(linked[q['cfr_part']] & set(iu))[:30]} for q in chunk]}
        json.dump(pack, atomic_open(PK / f'{name}.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        index.append({'pack': name, 'target_id': t, 'penalty_statute': stat_node, 'parts': len(chunk),
                      'sections_in_unit': len(iu), 'chars': len(json.dumps(pack))})
with atomic_open(PK / 'index.csv', 'w', newline='', encoding='utf-8') as f:
    w = csv.DictWriter(f, fieldnames=list(index[0]))
    w.writeheader()
    w.writerows(index)
print(json.dumps({'packs': len(index), 'questions': len(qs), 'targets': len(tids), 'total_chars': sum(r['chars'] for r in index)}, indent=1))
