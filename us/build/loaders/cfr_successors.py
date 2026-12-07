"""Load links between superseded and successor CFR sections."""


import argparse
from us.build.resources import connect
import json
import re
from pathlib import Path

import duckdb

from us.build.lib import CHAIN_OUTCOMES, SUCCESSOR_LOAD_STATUSES, SUCCESSOR_PROVENANCE, SUCCESSOR_STATUSES, SUCCESSOR_TABLES, write_typed

CFR_ID = re.compile(r'^us:cfr:\d+:[0-9A-Za-z][0-9A-Za-z.\-()]*$')


def check(rows, cur):
    bad = []
    for r in rows:
        st = r['successor_status']
        if st not in SUCCESSOR_STATUSES:
            bad.append(('successor_status', r['cfr_successor_id'], st))
        pk = r.get('provenance_kind', 'official source + script')
        if pk not in SUCCESSOR_PROVENANCE or (pk == 'model read') != bool(r.get('read_id')):
            bad.append(('provenance_kind with read_id only on model read rows', r['cfr_successor_id'], pk))
        if (st == 'named') != bool(r['new_cfr_section_id']):
            bad.append(('successor named only on named rows', r['cfr_successor_id'], st))
        for k in ('old_cfr_section_id', 'new_cfr_section_id'):
            if r[k] and not CFR_ID.match(r[k]):
                bad.append((k, r['cfr_successor_id'], r[k]))
    ids = {r['cfr_successor_id'] for r in rows}
    if len(ids) != len(rows):
        bad.append(('cfr_successor_id not unique', None, None))
    for r in cur:
        if r['chain_outcome'] not in CHAIN_OUTCOMES:
            bad.append(('chain_outcome', r['cfr_successor_id'], r['chain_outcome']))
        if (r['chain_outcome'] == 'current successor') != bool(r['current_cfr_section_id']):
            bad.append(('current id only on a current successor', r['cfr_successor_id'], r['chain_outcome']))
        if r['cfr_successor_id'] not in ids:
            bad.append(('cfr_successor_id not a row', r['cfr_successor_id'], None))
        if r['current_cfr_section_id'] and not CFR_ID.match(r['current_cfr_section_id']):
            bad.append(('current_cfr_section_id', r['cfr_successor_id'], r['current_cfr_section_id']))
    started = {r['cfr_successor_id'] for r in cur}
    if cur and ids - started:
        bad.append(('rows that start no chain', len(ids - started), min(ids - started)))
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--component', required=True, help='the published amendment sources (reads out/*.parquet)')
    ap.add_argument('--staging', required=True)
    ap.add_argument('--statuses', default=','.join(SUCCESSOR_LOAD_STATUSES),
                    help="successor_status values to load, comma separated, or 'all' (default: the named rows)")
    a = ap.parse_args()
    keep = set(SUCCESSOR_STATUSES) if a.statuses == 'all' else {x.strip() for x in a.statuses.split(',')}
    if keep - set(SUCCESSOR_STATUSES):
        raise SystemExit(f'--statuses: {sorted(keep - set(SUCCESSOR_STATUSES))} are no successor_status')
    out_dir = Path(a.component) / 'out'
    con = connect()
    loaded = {}
    for table in SUCCESSOR_TABLES:
        f = out_dir / f'{table}.parquet'
        cols = [c for c, _ in SUCCESSOR_TABLES[table]]
        have = [r[0] for r in con.execute(f"describe select * from read_parquet('{f}')").fetchall()]
        if sorted(have) != sorted(cols):
            raise SystemExit(f'{f.name}: columns {sorted(set(have) ^ set(cols))} differ from us.build/lib.py SUCCESSOR_TABLES')
        df = con.execute(f"select {', '.join(cols)} from read_parquet('{f}')").fetchdf()
        loaded[table] = [{k: (None if (v is None or (isinstance(v, float) and v != v)) else v) for k, v in r.items()}
                         for r in df.to_dict('records')]
        for r in loaded[table]:
            for k in ('evidence_kinds', 'chain_cfr_section_ids'):
                if k in r and r[k] is not None:
                    r[k] = list(r[k])
    bad = check(loaded['cfr_section_successors'], loaded['cfr_section_current_successors'])
    if bad:
        raise SystemExit(f'{len(bad)} rows fail the checks, e.g. {bad[:5]}')

    in_component = {k: len(v) for k, v in loaded.items()}
    loaded['cfr_section_successors'] = [r for r in loaded['cfr_section_successors'] if r['successor_status'] in keep]
    ids = {r['cfr_successor_id'] for r in loaded['cfr_section_successors']}
    loaded['cfr_section_current_successors'] = [r for r in loaded['cfr_section_current_successors'] if r['cfr_successor_id'] in ids]
    bad = check(loaded['cfr_section_successors'], loaded['cfr_section_current_successors'])
    if bad:
        raise SystemExit(f'{len(bad)} loaded rows fail the checks, e.g. {bad[:5]}')
    part = Path(a.staging) / 'cfr_successors'
    part.mkdir(parents=True, exist_ok=True)
    rep = {}
    for table, rows in loaded.items():
        rep[table] = write_typed(rows, table, part / f'{table}.parquet')
    s = loaded['cfr_section_successors']
    rep['statuses loaded'] = sorted(keep)
    rep['rows in the component'] = in_component
    rep['by provenance_kind'] = {k: sum(r.get('provenance_kind') == k for r in s) for k in SUCCESSOR_PROVENANCE}
    rep['by successor_status'] = {k: sum(r['successor_status'] == k for r in s) for k in SUCCESSOR_STATUSES}
    rep['by chain_outcome'] = {k: sum(r['chain_outcome'] == k for r in loaded['cfr_section_current_successors']) for k in CHAIN_OUTCOMES}
    (part / 'load_report.json').write_text(json.dumps(rep, indent=1), encoding='utf-8')
    print(json.dumps(rep))


if __name__ == '__main__':
    main()
