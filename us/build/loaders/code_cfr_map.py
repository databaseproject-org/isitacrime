"""Load subject links between U.S. Code sections and the Code of Federal Regulations."""


import argparse
import collections
import json
import re
import sys
from pathlib import Path

from us.build.lib import MAP_TABLES, ROOT, STAGING_DIR, write_typed

READ_ID = 'code-cfr-map-2026-11-12'

DUTIES = {'private', 'internal', 'mixed', 'unclear'}
RULE_KINDS = {'safety or technical standard', 'licensing or approval', 'reporting or records', 'conduct on federal property',
              'program or grant rules', 'procedure or hearings', 'agency organization or internal', 'fees', 'other'}
ID_SHAPE = {
    'usc_title_summaries': ('usc_node_id', r'us:usc:\d+[A-Za-z]?'),
    'usc_unit_summaries': ('usc_node_id', r'us:usc:\d+[A-Za-z]?:ch:[^\s:#@!]+'),
    'cfr_unit_summaries': ('cfr_node_id', r'us:cfr:\d+(:ch:[^\s:#@!]+)?'),

    'cfr_part_duty_labels': ('cfr_part_id', r'us:cfr:\d+:(part:)?[0-9A-Za-z]([^\t\n#@!]*[0-9A-Za-z])?'),
}


def clean(v):

    if isinstance(v, list):
        v = [x.strip() for x in v if isinstance(x, str) and x.strip()]
        return v or None
    if isinstance(v, str):
        v = v.strip()
    return v or None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', required=True)
    ap.add_argument('--staging', default=str(STAGING_DIR))
    a = ap.parse_args()
    src = json.load(open(a.src, encoding='utf-8'))
    out = Path(a.staging) / 'code_cfr_map'
    if src.get('read_id') != READ_ID:
        sys.exit(f"{a.src}: read_id {src.get('read_id')!r}, expected {READ_ID!r}")
    problems = collections.defaultdict(list)
    tables = {}
    for t, cols in MAP_TABLES.items():
        names = [c for c, _ in cols]
        rows = [{c: clean(r.get(c)) for c in names} for r in src['tables'][t]]
        key, shape = ID_SHAPE[t]
        ids = collections.Counter(r[key] for r in rows)
        problems[f'{t}: {key} repeated'] += [k for k, n in ids.items() if n > 1]
        problems[f'{t}: {key} not of the id shape'] += [k for k in ids if not k or not re.fullmatch(shape, k)]
        extra = {k for r in src['tables'][t] for k in r} - set(names)
        problems[f'{t}: fields that are not columns'] += sorted(extra)
        if t == 'cfr_part_duty_labels':
            problems[f'{t}: duties outside the vocabulary'] += sorted({r['duties'] for r in rows} - DUTIES)
            problems[f'{t}: rule_kind outside the vocabulary'] += sorted({r['rule_kind'] for r in rows} - RULE_KINDS)
        tables[t] = rows
    problems = {k: v[:20] for k, v in problems.items() if v}
    counts = {t: len(r) for t, r in tables.items()}
    print(json.dumps({'rows': counts, 'expected': src.get('counts'), 'problems': problems}, indent=1, ensure_ascii=False))
    if problems or (src.get('counts') and counts != src['counts']):
        sys.exit(1)
    out.mkdir(parents=True, exist_ok=True)
    for t, rows in tables.items():
        write_typed(rows, t, out / f'{t}.parquet')


if __name__ == '__main__':
    main()
