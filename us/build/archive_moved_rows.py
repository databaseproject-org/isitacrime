"""Copy selected database rows to the archive database supplied by the caller."""


try:
    from us.build.atomic import atomic_write_text
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[2]))
    from us.build.atomic import atomic_write_text
import argparse
from us.build.resources import connect
import hashlib
import json
from pathlib import Path

import duckdb

HANDOFF = {
    'facts_caseload': "select * from facts where field like 'caseload.%' order by node, field",
    'facts_enforcement_coverage': "select * from facts where field in ('enforcement_actions', 'enforcement_charges', 'enforcement_scope') order by node, field",
    'nodes_case': "select * from nodes where kind = 'case' order by id",
    'nodes_meta': "select * from nodes where kind = 'meta' order by id",
    'edges_construes': "select * from edges where kind = 'construes' order by src, dst",
    'facts_rulings': "select * from facts where field like 'rulings\\_%' escape '\\' or field = 'meta_json' order by node, field",
    'facts_history_rulings': "select * from facts_history where field like 'rulings\\_%' escape '\\' or field = 'meta_json' order by node, field",

    'statute_caseload': r"""
        select node as statute_id, split_part(field, '.', 2) as source_id,
               regexp_replace(split_part(field, '.', 3), '\.fy\d{4}$', '') as measure,
               try_cast(nullif(regexp_extract(field, '\.fy(\d{4})$', 1), '') as integer) as fiscal_year,
               try_cast(value as double) as value, value as value_printed, nullif(item, '') as recorded_as,
               evidence as note, try_cast(date as date) as fetched_date, source as source_text
        from facts where field like 'caseload.%' and field not in ('caseload.status', 'caseload.scope_note')
        order by statute_id, source_id, measure, fiscal_year""",
    'statute_caseload_status': """
        select node as statute_id, max(value) filter (where field = 'caseload.status') as caseload_status,
               max(value) filter (where field = 'caseload.scope_note') as scope_note, any_value(source) as source_text,
               try_cast(any_value(date) as date) as set_date
        from facts where field in ('caseload.status', 'caseload.scope_note') group by node order by node""",
}
VERDICT = ('penalty_statute', 'restricts_conduct', 'penalty', 'mens_rea', 'criminal', 'status', 'confidence', 'rule_category',
           'operative_verb', 'criminal_exposure', 'restates_nationwide_rule', 'provision_type', 'penalty_basis', 'class', 'restates_cfr',
           'type_excluded')
ARCHIVE = {
    'place_entry_verdict_facts': f"select * from facts where node like 'us:pentry:%' and field in ({', '.join(repr(f) for f in VERDICT)}) order by node, field",
    'facts_history': "select * from facts_history order by node, field",
    'source_credit_edges': """select * from edges where kind in ('enacted_by', 'amended_by') and route = 'source_credit'
                              and (starts_with(dst, 'us:pl:') or starts_with(dst, 'us:act:')) order by src, dst""",
    'fingerprints_dropped': """select f.* from fingerprints f where
                                 (f.kind in ('cfr_section', 'statute') and exists (select 1 from nodes n where n.id = f.id and n.fingerprint = f.fingerprint))
                                 or (f.kind in ('cfr_section', 'statute', 'cfr_authority') and f.id not in (select id from nodes))
                                 or (f.kind = 'place_entry' and f.id not in (select entry_id from federal_reference.place_rules))
                               order by f.kind, f.id""",
}


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def export(con, queries, out):
    out.mkdir(parents=True, exist_ok=True)
    man = {}
    for name, q in queries.items():
        p = out / f'{name}.parquet'
        tmp = out / f'.{name}.parquet.tmp'
        con.execute(f"copy ({q}) to '{tmp}' (format parquet, compression zstd)")
        tmp.replace(p)
        man[name] = {'rows': con.execute(f"select count(*) from '{p}'").fetchone()[0], 'sha256': sha(p)}
    atomic_write_text(out / 'SHA256SUMS', ''.join(f"{v['sha256']}  {k}.parquet\n" for k, v in sorted(man.items())))
    atomic_write_text(out / 'manifest.json', json.dumps(man, indent=1))
    return man


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--db', required=True, help='read-only copy of the older rules database')
    ap.add_argument('--handoff', required=True)
    ap.add_argument('--archive', required=True)
    ap.add_argument('--reference-db', required=True, help='the reference database built with it (place rules it still holds)')
    a = ap.parse_args()
    from us.build.lib import refuse_live
    con = connect(refuse_live(a.db, 'the rules database'), read_only=True)
    refuse_live(a.reference_db, 'the reference database')
    con.execute(f"attach '{a.reference_db}' as federal_reference (read_only)")
    key = 'place_rule_id' if con.execute("select count(*) from duckdb_columns() where database_name = 'federal_reference' and table_name = 'place_rules' "
                                         "and column_name = 'place_rule_id'").fetchone()[0] else 'entry_id'
    ARCHIVE['fingerprints_dropped'] = ARCHIVE['fingerprints_dropped'].replace('select entry_id from federal_reference.place_rules',
                                                                              f'select {key} from federal_reference.place_rules')
    build = con.execute("select max(build_number) from build_log").fetchone()[0]
    out = {'from_database': a.db, 'rules_build': build,
           'handoff': export(con, HANDOFF, Path(a.handoff)), 'archive': export(con, ARCHIVE, Path(a.archive))}
    print(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
