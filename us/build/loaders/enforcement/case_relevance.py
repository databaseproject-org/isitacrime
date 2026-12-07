"""Classify federal court cases using filed charges and the legal provisions they cite."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, connect_database, require_working_root
from us.build.atomic import atomic_open, own
import collections
import json
import os
import sys
import duckdb
import pyarrow as pa
ROOT = str(working_root())
from us.build.loaders.enforcement import database as duck
from us.build.loaders.enforcement import paths as paths
from us.build.loaders.enforcement import penalty_links as pl
DB = pl.env_db() or duck.ENFORCEMENT_DB
RULES = os.environ.get('RC_RULES_DB') or duck.RULES_DB
STATS = os.environ.get('RC_LOAD_STATS') or paths.LOAD_STATS
ORDER = ['reg_clause', 'all_reach', 'ambiguous', 'not_reg_clause']
CLASS = {'reg_clause': 'A1 regulation clause', 'all_reach': 'A1 regulation clause', 'ambiguous': 'A2 ambiguous clause', 'not_reg_clause': 'A0 charged clause does not reach regulations'}

def main():
    con = connect_database(own(DB), config={'threads': int(os.environ.get('RC_THREADS', '4'))})
    con.execute(f"attach '{RULES}' as rules (read_only)")
    rb = con.execute('select max(build_number) from rules.build_log').fetchone()[0]
    kind = dict(con.execute('select statute_id, kind from rules.penalty_sections').fetchall())
    tiers, by_sec, by_off = pl.load_tier_paths(con, 'rules')
    regt = pl.regulation_reaching_tiers(con, 'rules')
    reach = collections.defaultdict(list)
    for cs, csub, olev, oid in con.execute("""select s.conduct_statute_id, s.conduct_subsection, o.owner_level, s.owner_id
                                               from statute_punishing_sections s join penalty_owners o using (owner_id)""").fetchall():
        reach[cs].append((pl.labels(csub) if csub else [], by_off.get(oid, []) if olev == 'offense' else by_sec.get(oid, [])))
    decided = {}

    def decide(s, sub):
        cpath = pl.charge_path(sub)
        if kind.get(s) == 'penalty section':
            linked = by_sec.get(s, [])
            under = [t for t in linked if tiers[t][2] and cpath and any((pl.path_compatible(cpath, p) for p in tiers[t][2]))]
            if cpath and (not under) and all((tiers[t][2] for t in linked)):
                return None
        else:
            linked, under = ([], [])
            for tpath, ts in reach.get(s, []):
                if cpath and tpath and (not pl.path_compatible(cpath, tpath)):
                    continue
                linked += ts
                if cpath and tpath:
                    under += ts
        linked = set(linked)
        if not any((t in regt for t in linked)):
            return None
        if under:
            return 'reg_clause' if any((t in regt for t in under)) else 'not_reg_clause'
        return 'all_reach' if all((t in regt for t in linked)) else 'ambiguous'
    res, per_case, by_stat = (collections.Counter(), collections.defaultdict(dict), collections.defaultdict(collections.Counter))
    q = """select c.case_id, m.statute_id, coalesce(c.statute_sub, '') from charges c join statute_id_respellings m on m.printed_statute_id = c.statute_id
           where c.source_id = 'fjc_criminal' and c.stage = 'filing' and c.case_id is not null"""
    for cu, s, sub in con.execute(q).fetchall():
        k = (s, sub)
        if k not in decided:
            decided[k] = decide(s, sub)
        r = decided[k]
        if r is None:
            continue
        res[r] += 1
        by_stat[s][r] += 1
        prev = per_case[cu]
        prev[s] = min(prev.get(s, r), r, key=ORDER.index)
    rows = []
    for cu, ss in per_case.items():
        best = min(ss.values(), key=ORDER.index)
        rows.append((cu, best, sorted((s for s, r in ss.items() if r == best))))
    con.execute('drop table if exists case_relevance')
    con.execute('create or replace table case_relevances(case_id varchar primary key, reason varchar, statute_ids varchar[])')
    tbl = pa.table({'case_id': [r[0] for r in rows], 'reason': [r[1] for r in rows], 'statute_ids': [r[2] for r in rows]})
    con.execute('insert into case_relevances select * from tbl order by case_id')
    con.execute('create or replace table case_relevance_reasons(reason varchar primary key, class varchar)')
    con.executemany('insert into case_relevance_reasons values (?, ?)', sorted(CLASS.items()))
    con.commit()
    out = {'rules_build': rb, 'charges': dict(res), 'cases': dict(collections.Counter((r[1] for r in rows))), 'cases_by_type': {t: dict(collections.Counter((r[1] for r in rows if r[0].split(':')[3] == t))) for t in ('cr', 'mj')}, 'top_statutes': {s: dict(v) for s, v in sorted(by_stat.items(), key=lambda kv: -sum(kv[1].values()))[:20]}}
    os.makedirs(STATS, exist_ok=True)
    json.dump(out, atomic_open(os.path.join(STATS, 'clause_filter.json'), 'w'), indent=1)
    print(json.dumps(out, indent=1))
    con.close()
if __name__ == '__main__':
    require_working_root()
    main()
