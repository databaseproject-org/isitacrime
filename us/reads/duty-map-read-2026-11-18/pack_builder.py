"""Read CFR provisions and duty language. Write the excerpts and questions for the model."""


from us.build.resources import connect
import json
import os
import sys
import duckdb

src, run = sys.argv[1], sys.argv[2]
MAX = int(os.environ.get('MAX', '300'))
parts_only = None
if os.environ.get('PARTS'):
    parts_only = {l.strip() for l in open(os.environ['PARTS']) if l.strip()}
c = connect()

where = ''
if os.environ.get('SECTIONS'):
    ids = [l.strip() for l in open(os.environ['SECTIONS']) if l.strip()]
    c.execute('create table want as select unnest(?) as id', [ids])
    where = 'where id in (select id from want)'
rows = c.execute(f"""select id, coalesce(part_id, 'us:cfr:' || title || ':' || coalesce(part_n, '?')) as part_id, heading, part_head,
                            chapter_head, group_head, subpart_head, has_text
                     from read_parquet('{src}') {where} order by part_id, ord, id""").fetchall()
parts = {}
COMPACT = os.environ.get('COMPACT') == '1'
for r in rows:
    if COMPACT and not r[7]:
        continue
    if parts_only is not None and r[1] not in parts_only:
        continue
    parts.setdefault(r[1], []).append(r)
os.makedirs(os.path.join(run, 'packs'), exist_ok=True)
packs, cur, n = [], [], 0


def flush():
    global cur, n
    if cur:
        packs.append(cur)
    cur, n = [], 0


for pid, secs in parts.items():
    slices = [secs[i:i + MAX] for i in range(0, len(secs), MAX)]
    for k, sl in enumerate(slices):
        if n + len(sl) > MAX:
            flush()
        cur.append((pid, k, len(slices), sl))
        n += len(sl)
flush()
index = {}
for i, p in enumerate(packs):
    pid = f'duty_{i:05d}'
    body = {'statute': pid, 'parts': []}
    ids = []
    for part_id, k, nk, sl in p:
        part = {'part': part_id, 'agency': sl[0][4], 'part_heading': sl[0][3]}
        if nk > 1:
            part['slice'] = f'{k + 1} of {nk}'
        part['groups'] = []
        for (sid, _, h, _, _, g, sp, has) in sl:
            gh = ' / '.join(x for x in (sp, g) if x)
            if not part['groups'] or part['groups'][-1]['subpart'] != gh:
                part['groups'].append({'subpart': gh, 'sections': []})
            if COMPACT:
                ids.append(sid)
                part['groups'][-1]['sections'].append([len(ids), h or ''])
                continue
            s = {'id': sid, 'heading': h or ''}
            if not has:
                s['text'] = False
            part['groups'][-1]['sections'].append(s)
        body['parts'].append(part)
    index[pid] = ids if COMPACT else [s['id'] for pt in body['parts'] for gr in pt['groups'] for s in gr['sections']]
    json.dump(body, open(os.path.join(run, 'packs', pid + '.json'), 'w'), ensure_ascii=False, separators=(',', ':') if COMPACT else None)
json.dump(index, open(os.path.join(run, 'pack_sections.json'), 'w'))
chars = sum(os.path.getsize(os.path.join(run, 'packs', p + '.json')) for p in index)
print(f'packs {len(index)} sections {sum(map(len, index.values()))} parts {len(parts)} chars {chars}')
