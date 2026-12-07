"""Provide database, table and file helpers for building federal agency records."""

try:
    from us.build.atomic import atomic_open
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_open
import csv
from us.build.resources import connect
import json
import os
from pathlib import Path

import duckdb

from us.build.lib import ROOT, fingerprint, usc_section_id, write_table


def con_():
    c = connect()
    t = os.environ.get('TMPDIR') or str(ROOT / 'scratch')
    Path(t).mkdir(parents=True, exist_ok=True)
    c.execute(f"SET temp_directory='{t}'")
    c.execute('SET enable_progress_bar=false')
    return c


def read_rows(path):

    c = con_()
    cur = c.execute(f"select * from read_parquet('{path}')")
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def usc_key(node_id):

    if not node_id or not node_id.startswith('us:usc:'):
        return None
    parts = node_id.split(':', 3)
    if len(parts) < 4:
        return None
    try:
        return usc_section_id(f'{parts[2]} U.S.C. {parts[3]}')
    except ValueError:
        return None


def jload(s):
    return json.loads(s) if s else {}


def jdump(o):
    return json.dumps(o, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def write_csv(path, header, rows):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with atomic_open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return len(rows)
