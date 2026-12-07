"""Apply corrections to federal place records and their rule citations."""


try:
    from us.build.atomic import atomic_call
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_call
import argparse
from us.build.resources import connect
import json
import os
from pathlib import Path

import duckdb

from us.build.lib import STAGING_DIR

OLD = 'fws-headquarters-lake-adjacent-to-the-kenai-refuge-headquarters-area-is-closed-to-bo'
NEW = 'fws-kenai-national-wildlife-refuge'
ID_COLS = ('id', 'node', 'src', 'dst', 'parent')


def place_type(name):
    if 'National Fish Hatchery' in name:
        return 'National Fish Hatchery'
    if 'Fish Technology Center' in name:
        return 'Fish Technology Center'
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--staging', default=str(STAGING_DIR))
    S = Path(ap.parse_args().staging)
    c = connect()
    out = {}
    nf = S / 'places' / 'nodes__places.parquet'
    rows = c.execute(f"select * from '{nf}'").fetchall()
    cols = [d[0] for d in c.description]
    new, typed, dropped = [], 0, 0
    for r in rows:
        d = dict(zip(cols, r))
        if d['id'] == f'us:place:{OLD}':
            dropped += 1
            continue
        t = place_type(d.get('label') or '')
        if t:
            a = json.loads(d['attrs'] or '{}')
            if a.get('place_type') != t:
                a['place_type'] = t
                d['attrs'] = json.dumps(a, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
                typed += 1
        new.append(d)
    if typed or dropped:
        import pyarrow as pa
        import pyarrow.parquet as pq
        tbl = pa.Table.from_pylist(new, schema=pq.read_schema(nf))
        tmp = nf.with_name(nf.name + '.part')
        atomic_call(pq.write_table, tbl, tmp, compression='zstd')
        os.replace(tmp, nf)
    out['place_types_set'], out['place_nodes_dropped'] = typed, dropped
    for f in sorted(list((S / 'places').glob('*.parquet')) + list((S / 'change_tracking').glob('*.parquet'))):
        fc = [r[0] for r in c.execute(f"describe select * from '{f}'").fetchall()]
        keys = [k for k in ID_COLS if k in fc]
        if not keys:
            continue
        cond = ' or '.join(f"contains(coalesce(\"{k}\", ''), '{OLD}')" for k in keys)
        n = c.execute(f"select count(*) from '{f}' where {cond}").fetchone()[0]
        if not n:
            continue
        sel = ', '.join(f"replace(\"{k}\", '{OLD}', '{NEW}') as \"{k}\"" if k in keys else f'"{k}"' for k in fc)
        tmp = f.with_name(f.name + '.part')
        c.execute(f"copy (select {sel} from '{f}') to '{tmp}' (format parquet, compression zstd)")
        os.replace(tmp, f)
        out[f'{f.parent.name}/{f.name}'] = n
    print(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
