"""Read federal land rules and activity definitions. Write the excerpts and questions for the model."""

from place_types_common import *
pool = json.load(open(W + 'pool.json'))
dev = {g['id'] for g in json.load(open(V2 + 'labels/gold_dev.json'))['entries']}
E = {e['id']: e for e in jl(V2 + 'entries.jsonl')}
ids = sorted(i for i in pool if i not in dev)
n = 8
size = -(-len(ids) // n)
for k in range(n):
    rows = []
    for i in ids[k * size:(k + 1) * size]:
        e = E[i]
        row = dict(id=i, ag=e['agency'], unit=e['unit'], cite=e['cite'], text=e['text'])
        if e.get('place'): row['place'] = e['place']
        if e.get('cfr_text'): row['cfr'] = e['cfr_text']
        rows.append(row)
    wjl(W + f'reads/place-rule-types-2026-10-17/packs/r{k}.jsonl', rows)
    print(f'r{k}', len(rows))
