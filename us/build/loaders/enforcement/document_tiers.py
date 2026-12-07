"""Classify court documents by enforcement type."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import connect_database, require_working_root
from us.build.atomic import atomic_open, own
import importlib.util
import json
import os
import sys
import time
import duckdb
HERE = os.path.dirname(os.path.abspath(__file__))
from us.build.loaders.enforcement import database as duck
from us.build.loaders.enforcement import paths as paths
from us.build.loaders.enforcement import penalty_links as pl
T0 = time.time()
DB = pl.env_db() or duck.ENFORCEMENT_DB
from us.build.loaders.enforcement.table_shapes import DOC_TIERS

def log(*a):
    print('%5.0fs' % (time.time() - T0), *a, flush=True)

def main():
    con = connect_database(own(DB))
    added = []
    for kind, stage, tier, why in DOC_TIERS:
        have = con.execute("""select count(*) from enforcement_tier_rules where record_table = 'documents' and record_type = ?
                              and record_stage is not distinct from ?""", [kind, stage]).fetchone()[0]
        if have:
            continue
        rule = {'criminal': 'R1', 'civil_judicial': 'R2'}.get(tier, 'R8')
        con.execute("""insert into enforcement_tier_rules (record_table, source_id, dataset, record_type, record_stage, enforcement_tier,
                       enforcement_tier_with_penalty, penalty_test, tier_rule, tier_basis, tier_reason, instrument_key, is_tier_settled)
                       select 'documents', (select source_id from document_kinds where document_kind = ?), null, ?, ?, ?, ?, null, ?, 'house rule', ?,
                              null, true""", [kind, kind, stage, tier, tier, rule, why])
        added.append([kind, stage, tier, rule])
    miss = con.execute("""select distinct d.document_kind, d.stage from documents d where not exists (select 1 from enforcement_tier_rules r
                          where r.record_table = 'documents' and r.record_type = d.document_kind and r.record_stage is not distinct from d.stage)""").fetchall()
    if miss:
        raise SystemExit(f'document kinds and stages with no tier rule (add them to 96_table_shapes.DOC_TIERS): {miss}')
    con.commit()
    stats = {'rules added': added, 'documents by tier': dict(con.execute("""select coalesce(r.enforcement_tier, '(none)'), count(*) from documents d
                 left join enforcement_tier_rules r on r.record_table = 'documents' and r.record_type = d.document_kind
                 and r.record_stage is not distinct from d.stage group by 1 order by 2 desc""").fetchall())}
    os.makedirs(paths.LOAD_STATS, exist_ok=True)
    json.dump(stats, atomic_open(f'{paths.LOAD_STATS}/document_tiers.json', 'w'), indent=1, default=str)
    for k, v in stats.items():
        log(' ', k, v)
    log('done')
if __name__ == '__main__':
    require_working_root()
    main()
