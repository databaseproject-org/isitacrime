"""Load statutory penalty targets and the links that connect them to federal rules."""


try:
    from us.build.atomic import atomic_open
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_open
import argparse
from us.build.resources import connect
import collections
import json
import sys
from pathlib import Path

import duckdb
import pyarrow.parquet as pq

from us.build.lib import LINK_TABLES, ROOT, STAGING_DIR, write_typed

UNIT_CHECK_READ = 'chapter-wide-grant-checks-2026-11-07'
EXPANSION_READ = 'expansion-questions-2026-11-08'
UNIT_CHECK_PROV = ('model read: GPT-6-Astra (medium effort), chapter-wide grant questions of 2026-11-07, answers dated '
                   '2026-11-08; chapter-wide grant checks against CFR parts and their authorizing statutes')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', required=True)
    ap.add_argument('--unit-checks', type=Path)
    ap.add_argument('--staging', default=str(STAGING_DIR))
    ap.add_argument('--out', default=None)
    ap.add_argument('--target-crosswalk', type=Path)
    ap.add_argument('--check-only', action='store_true')
    a = ap.parse_args()
    src, staging = Path(a.src), Path(a.staging)
    out = Path(a.out) if a.out else staging / 'linking'
    rows = {t: pq.read_table(src / f'{t}.parquet').to_pylist()
            for t in ('law_units', 'penalty_scopes', 'penalty_scope_sections', 'penalty_target_corrections')}

    for t, f in (('penalty_scopes', 'expansion_scopes'), ('penalty_scope_sections', 'expansion_scope_sections')):
        if (src / f'{f}.parquet').exists():
            rows[t] += pq.read_table(src / f'{f}.parquet').to_pylist()

    for t in ('penalty_chains', 'reach_subject_terms', 'reach_routes'):
        rows[t] = pq.read_table(src / f'{t}.parquet').to_pylist() if (src / f'{t}.parquet').exists() else []

    if (src / 'reach_fix_routes.parquet').exists():
        rows['reach_routes'] += pq.read_table(src / 'reach_fix_routes.parquet').to_pylist()

    for f in ('reach_chain_routes', 'reach_subsection_routes'):
        if (src / f'{f}.parquet').exists():
            rows['reach_routes'] += pq.read_table(src / f'{f}.parquet').to_pylist()

    for t in ('act_heading_cites', 'act_penalty_names', 'target_agency_limits', 'reach_duty_checks', 'reach_decisions'):
        rows[t] = pq.read_table(src / f'{t}.parquet').to_pylist() if (src / f'{t}.parquet').exists() else []
    uc = a.unit_checks
    rows['grant_unit_checks'] = []
    if uc is not None and uc.exists():
        for r in pq.read_table(uc).to_pylist():
            rows['grant_unit_checks'].append({'target_id': r['target_id'], 'cfr_part': r['cfr_part'], 'answer': r['answer'],
                                              'sections': r.get('sections') or [], 'sections_dropped': r.get('sections_dropped') or [],
                                              'basis': r.get('basis'), 'quote': r.get('quote'), 'model': r.get('model'),
                                              'effort': r.get('effort'), 'date': r.get('date'), 'pack': r.get('pack'),
                                              'provenance_kind': 'model read', 'provenance': UNIT_CHECK_PROV, 'read_id': UNIT_CHECK_READ})
    for s in rows['penalty_scopes']:
        if s.get('rule') == 'model_answer':
            s['read_id'] = EXPANSION_READ

    xw = a.target_crosswalk
    carried = collections.Counter()
    if xw is not None and xw.exists():
        cw = json.load(open(xw, encoding='utf-8'))
        mp, note = cw['map'], f"; target id carried by {xw.name} (the excerpt reread of 2026-11-08 changed it)"
        for s in rows['penalty_scopes']:
            if any(t in mp for t in s['target_ids']):
                new = []
                for t in s['target_ids']:
                    for n in (mp[t] if t in mp else [t]):
                        if n not in new:
                            new.append(n)
                carried['penalty_scopes'] += 1
                s['target_ids'], s['provenance'] = new, (s.get('provenance') or '') + note
        for tname in ('penalty_target_corrections', 'grant_unit_checks'):
            out_rows = []
            for r in rows[tname]:
                if r['target_id'] in mp:
                    carried[tname] += 1
                    out_rows += [dict(r, target_id=n, provenance=(r.get('provenance') or '') + note) for n in mp[r['target_id']]]
                else:
                    out_rows.append(r)
            rows[tname] = out_rows


        sig = lambda s: tuple(s.get(k) for k in ('scope_word', 'rule', 'scope_basis', 'scope_node', 'law_id', 'law_unit'))
        owner = {}
        conflicts = []
        for s in sorted(rows['penalty_scopes'], key=lambda s: s['scope_id']):
            keep_ids = []
            for t_ in s['target_ids']:
                if t_ in owner:
                    first = owner[t_]
                    if sig(first) != sig(s):
                        conflicts.append({'target_id': t_, 'kept': first['scope_id'], 'dropped': s['scope_id']})
                    carried['decisions merged on one new target'] += 1
                    continue
                owner[t_] = s
                keep_ids.append(t_)
            if len(keep_ids) != len(s['target_ids']):
                s['target_ids'] = keep_ids
                s['provenance'] = (s.get('provenance') or '') + '; targets another decision already holds after the carry left out'
        seen_gc, gc = set(), []
        for r in rows['grant_unit_checks']:
            k = (r['target_id'], r['cfr_part'])
            if k not in seen_gc:
                seen_gc.add(k)
                gc.append(r)
        rows['grant_unit_checks'] = gc
        carried['decisions that disagreed (kept the first)'] = len(conflicts)
        if conflicts:
            print(json.dumps({'carry conflicts': conflicts}, indent=1))
    c = connect()
    node_now = dict(c.execute(f"select target_id, target_node from read_parquet('{staging}/usc_penalties/penalty_targets.parquet')").fetchall())
    tgt = set(node_now)

    if (staging / 'usc_civil_penalties' / 'civil_penalty_targets.parquet').exists():
        tgt |= {r[0] for r in c.execute(f"select target_id from read_parquet('{staging}/usc_civil_penalties/civil_penalty_targets.parquet')").fetchall()}
    usc = {r[0] for r in c.execute(f"select id from read_parquet('{staging}/usc_tree/nodes__*.parquet', union_by_name=true)").fetchall()}
    usc |= {r[0] for r in c.execute(f"select id from read_parquet('{staging}/hierarchy/nodes*.parquet', union_by_name=true) where id like 'us:usc:%'").fetchall()} \
        if list((staging / 'hierarchy').glob('nodes*.parquet')) else set()
    parts = {r[0] for r in c.execute(f"select id from read_parquet('{staging}/hierarchy/nodes*.parquet', union_by_name=true) where kind = 'cfr_part'").fetchall()} \
        if list((staging / 'hierarchy').glob('nodes*.parquet')) else set()


    respell = {}
    for f in (staging / 'hierarchy' / 'id_changes.parquet', staging / 'usc_tree' / 'id_changes.parquet'):
        if f.exists():
            respell.update(dict(c.execute(f"select old_id, new_id from read_parquet('{f}') where old_id like 'us:usc:%'").fetchall()))
    carried['ids respelled (en dash)'] = 0
    for t, keys in (('penalty_scopes', ('statute_node', 'scope_node')), ('penalty_scope_sections', ('statute_node',)),
                    ('law_units', ('code_section', 'code_unit')), ('penalty_target_corrections', ('old_value', 'new_value'))):
        for r in rows[t]:
            for k in keys:
                if r.get(k) in respell:
                    r[k] = respell[r[k]]
                    carried['ids respelled (en dash)'] += 1
    tiers = {r[0] for r in c.execute(f"select tier_id from read_parquet('{staging}/usc_penalties/penalty_tiers.parquet')").fetchall()}
    cfr_units = {r[0] for r in c.execute(f"select id from read_parquet('{staging}/hierarchy/nodes*.parquet', union_by_name=true) where id like 'us:cfr:%'").fetchall()} \
        if list((staging / 'hierarchy').glob('nodes*.parquet')) else set()

    if cfr_units and (staging / 'cfr_tree' / 'nodes__sections.parquet').exists():
        cfr_units |= {r[0] for r in c.execute(f"select id from read_parquet('{staging}/cfr_tree/nodes__sections.parquet')").fetchall()}
    seen = collections.Counter(t for s in rows['penalty_scopes'] for t in s['target_ids'])
    problems = {
        'targets in two decisions (phrase scope and grant decision)': sorted(t for t, n in seen.items() if n > 1)[:20],
        'scope ids not unique': sorted(k for k, n in collections.Counter(s['scope_id'] for s in rows['penalty_scopes']).items() if n > 1)[:20],
        'scope sections of no decision': sorted({s['scope_id'] for s in rows['penalty_scope_sections']} - {s['scope_id'] for s in rows['penalty_scopes']})[:20],
        'scope targets not in the penalty map': sorted({t for s in rows['penalty_scopes'] for t in s['target_ids']} - tgt)[:20],
        'scope statutes or units not in the tree': sorted({x for s in rows['penalty_scopes'] for x in (s['statute_node'], s['scope_node']) if x} - usc)[:20],
        'scope sections not in the tree': sorted({s['statute_node'] for s in rows['penalty_scope_sections']} - usc)[:20],
        'law unit sections or units not in the tree': sorted({x for r in rows['law_units'] for x in (r['code_section'], r['code_unit']) if x} - usc)[:20],
        'law ids not public_law nodes': sorted({r['law_id'] for r in rows['law_units']} - usc)[:20],
        'grant answers on a missing target': sorted({r['target_id'] for r in rows['grant_unit_checks']} - tgt)[:20],
        'grant answers on a missing CFR part': sorted({r['cfr_part'] for r in rows['grant_unit_checks']} - parts)[:20] if parts else [],
        'corrections whose old value is not the staged one': [r['target_id'] for r in rows['penalty_target_corrections']
                                                             if r['field'] != 'target_node' or node_now.get(r['target_id'], '?') != r['old_value']][:20],
        'corrections to a node not in the tree': sorted({r['new_value'] for r in rows['penalty_target_corrections']} - usc)[:20],
        'chain sections not in the tree': sorted({x for r in rows['penalty_chains'] for x in (r['statute_node'], r['prohibition_node'], r['penalty_node']) if x} - usc)[:20],
        'chain tiers not in the penalty map': sorted({x for r in rows['penalty_chains'] for x in (r['tier_ids'] or [])} - tiers)[:20],
        'chain targets not in the penalty map': sorted({r['penalty_target_id'] for r in rows['penalty_chains'] if r['penalty_target_id']} - tgt)[:20],
        'chain ids not unique': sorted(k for k, n in collections.Counter(r['chain_id'] for r in rows['penalty_chains']).items() if n > 1)[:20],
        'subject terms on a missing target or grant': sorted({r['owner_id'] for r in rows['reach_subject_terms']
                                                              if r['owner_id'] not in (tgt if r['owner_kind'] == 'target' else usc)})[:20],
        'routes on a missing target or statute': sorted({r['target_id'] for r in rows['reach_routes'] if r['target_id'] not in tgt or r['grant_statute_id'] not in usc})[:20],
        'decisions on a missing target or statute (reach_precision)': sorted({r['target_id'] or r['statute_id'] for r in rows['reach_decisions']
                                                                             if (r['target_id'] and r['target_id'] not in tgt) or r['statute_id'] not in usc})[:20],
        'routes to a CFR place not in the tree': sorted({r['cfr_node_id'] for r in rows['reach_routes'] if r['cfr_node_id']} - cfr_units)[:20] if cfr_units else [],
    }
    problems = {k: v for k, v in problems.items() if v}
    info = {t: len(v) for t, v in rows.items()}
    print(json.dumps({'rows': info, 'carried by the target crosswalk': dict(carried), 'problems': problems}, indent=1))
    if problems:
        sys.exit(1)
    if a.check_only:
        return
    out.mkdir(parents=True, exist_ok=True)
    for t in LINK_TABLES:
        for r in rows[t]:
            for k in list(r):
                if k not in {c_ for c_, _ in LINK_TABLES[t]}:
                    r.pop(k)
        write_typed(rows[t], t, out / f'{t}.parquet')
    json.dump({'rows': info, 'src': str(src), 'unit_checks': str(uc) if uc else None}, atomic_open(out / 'build_info.json', 'w'), indent=1)


if __name__ == '__main__':
    main()
