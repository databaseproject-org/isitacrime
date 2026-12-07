"""Read federal land records and rule text. Write the excerpts and questions for the model."""


import csv, glob, json, os, collections
from us.build.resources import required_path

DESTINATION = required_path('LAND_RULE_PACK_OUTPUT')
SELECTION = required_path('LAND_RULE_SELECTION')
with SELECTION.open(encoding='utf-8', newline='') as source:
    uni = {row['entry_id']: row['src'] for row in csv.DictReader(source)}
SOURCES = [str(required_path(name)) for name in (
    'FOREST_REFUGE_PACKS', 'LAND_AND_WATER_PACKS', 'REFUGE_PACKS', 'ADDITIONAL_REFUGE_PACKS'
)]
stats = collections.Counter()
seen = collections.Counter()
for d in SOURCES:
    for f in sorted(glob.glob(d + '/*.json')):
        p = json.load(open(f, encoding='utf-8'))
        keep = [e for e in p['entries'] if e['id'] in uni]
        stats['dropped entries not in universe'] += len(p['entries']) - len(keep)
        if not keep:
            stats['dropped packs'] += 1
            continue
        srcs = {uni[e['id']] for e in keep}
        assert len(srcs) == 1, (f, srcs)
        src = srcs.pop()

        if len(keep) != len(p['entries']):
            prev_head, out, last_printed = None, [], None
            for e in p['entries']:
                if 'head' in e:
                    prev_head = e['head']
                if e['id'] in uni:
                    e = dict(e)
                    if 'head' not in e and prev_head is not None and prev_head != last_printed:
                        e = {'id': e['id'], **({'cite': e['cite']} if 'cite' in e else {}), 'head': prev_head,
                             **{k: v for k, v in e.items() if k not in ('id', 'cite', 'head')}}
                    if 'head' in e:
                        last_printed = e['head']
                    out.append(e)
            keep = out
        p['entries'] = keep
        p['read_id'] = 'local-reread-sol-2026-11'
        os.makedirs(f'{DESTINATION}/{src}', exist_ok=True)
        name = os.path.basename(f)
        if seen[name]:
            name = name[:-5] + '_b.json'
        seen[name] += 1
        p['pack'] = name
        json.dump(p, open(f'{DESTINATION}/{src}/{name}', 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
        stats[src + ' packs'] += 1
        stats[src + ' entries'] += len(keep)
print(dict(stats))
