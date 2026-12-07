"""Record models, dates and the evidence used to produce classifications."""


import argparse
import collections
import json
import sys
from pathlib import Path

from us.build.lib import REGISTRY_TABLES, ROOT, STAGING_DIR, TYPED_TABLES, write_typed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', required=True)
    ap.add_argument('--staging', default=str(STAGING_DIR))
    a = ap.parse_args()
    src, out = Path(a.src), Path(a.staging) / 'read_registry'
    reads = json.load(open(src / 'reads.json', encoding='utf-8'))
    cols = json.load(open(src / 'column_sources.json', encoding='utf-8'))
    ids = collections.Counter(r['read_id'] for r in reads)
    have = {(c['table_name'], c['column_name']) for c in cols}
    problems = {
        'read ids not unique': [k for k, n in ids.items() if n > 1],
        'column_sources names a read that is not in reads': sorted({c['read_id'] for c in cols if c.get('read_id')} - set(ids)),
        'columns with no source row': sorted(f'{t}.{c}' for t, cs in TYPED_TABLES.items() for c, _ in cs if (t, c) not in have),
        'source rows for columns that do not exist': sorted(f'{t}.{c}' for t, c in have
                                                             if c not in {x for x, _ in TYPED_TABLES.get(t, [])}),
    }
    problems = {k: v for k, v in problems.items() if v}
    print(json.dumps({'rows': {'reads': len(reads), 'column_sources': len(cols)}, 'problems': problems}, indent=1))
    if problems:
        sys.exit(1)
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in (('reads', reads), ('column_sources', cols)):
        names = {c for c, _ in REGISTRY_TABLES[name]}
        write_typed([{k: v for k, v in r.items() if k in names} for r in rows], name, out / f'{name}.parquet')


if __name__ == '__main__':
    main()
