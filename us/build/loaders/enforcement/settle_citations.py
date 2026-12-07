"""Resolve existing charges again against the supplied federal rules database."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import connect_database, require_working_root
from us.build.atomic import atomic_open, own
import collections
import json
import os
import sys
import time
import duckdb
os.environ.setdefault('RC_ENF_SCRIPTS', os.path.dirname(os.path.abspath(__file__)))
from us.build.loaders.enforcement import cite_recheck as RR
from us.build.loaders.enforcement import database as duck
from us.build.loaders.enforcement import paths as paths
from us.build.loaders.enforcement import penalty_links as pl
T0 = time.time()
KEY = [
    'source_id',
    'statute_printed',
    'statute_id',
    'statute_sub',
    'statute_method',
    'cfr_printed',
    'cfr_part_id',
    'cfr_section_id',
    'cfr_paragraph',
    'cfr_method',
    'epa_part',
]

def log(*a):
    print('%5.0fs' % (time.time() - T0), *a, flush=True)

def part_printed(part_id):
    if not part_id:
        return None
    _, _, t, p = part_id.split(':', 3)
    return f'{t} CFR Part {p}'

def main():
    db = pl.env_db() or duck.ENFORCEMENT_DB
    con = connect_database(own(db), config={'threads': int(os.environ.get('RC_THREADS', '4'))})
    epa = "case when source_id = 'epa_icis_fec' then regexp_extract(source_record_id, '#[0-9.]+$') end"
    rows = con.execute(f'select {', '.join(KEY[:-1])}, {epa} epa_part, count(*) n from charges group by all').fetchall()
    log('distinct stored cites', len(rows))
    ref = RR.load_ref()
    upd, stats = ([], collections.Counter())
    by_source = collections.Counter()
    for r in rows:
        k = dict(zip(KEY, r[:-1]))
        stored = dict(statute_raw=k['statute_printed'], statute_id=k['statute_id'], statute_sub=k['statute_sub'], statute_method=k['statute_method'], cfr_raw=k['cfr_printed'], cfr_part=part_printed(k['cfr_part_id']), rule_node_id=k['cfr_section_id'], cfr_paragraph=k['cfr_paragraph'], cfr_method=k['cfr_method'], source_record_id='x' + k['epa_part'] if k['epa_part'] else None)
        today = RR.reresolve(ref, k['source_id'], stored)
        diff = RR.differs(stored, today)
        if not diff:
            continue
        new_part = RR.cfr_part_id(today['cfr_part']) if today.get('cfr_part') else None
        if today.get('cfr_part') and (not new_part):
            new_part = k['cfr_part_id']
        upd.append(tuple(r[:-1]) + (today['statute_id'], today['statute_sub'], today['statute_method'], today['rule_node_id'], new_part, today['cfr_paragraph'], today['cfr_method']))
        for f in diff:
            stats[f] += r[-1]
        by_source[k['source_id']] += r[-1]
    log('cites that change', len(upd), '| rows by field', dict(stats))
    cols = ', '.join((f'k_{c} varchar' for c in KEY)) + ', statute_id varchar, statute_sub varchar, statute_method varchar, cfr_section_id varchar, cfr_part_id varchar, cfr_paragraph varchar, cfr_method varchar'
    con.execute(f'create or replace temp table _settle ({cols})')
    if upd:
        con.executemany(f'insert into _settle values ({', '.join('?' * (len(KEY) + 7))})', upd)
    match = ' and '.join((f'c.{c} is not distinct from s.k_{c}' for c in KEY[:-1])) + f' and ({epa.replace('source_id', 'c.source_id').replace('source_record_id', 'c.source_record_id')}) is not distinct from s.k_epa_part'
    con.execute(f'create or replace temp table _changed as select c.charge_id from charges c join _settle s on {match}\n                    where c.statute_id is distinct from s.statute_id or c.statute_sub is distinct from s.statute_sub\n                       or c.cfr_section_id is distinct from s.cfr_section_id or c.cfr_paragraph is distinct from s.cfr_paragraph')
    n_para = con.execute('delete from charge_paragraphs where charge_id in (select charge_id from _changed)').fetchone()[0]
    n = con.execute(f'update charges c set statute_id = s.statute_id, statute_sub = s.statute_sub, statute_method = s.statute_method,\n                           cfr_section_id = s.cfr_section_id, cfr_part_id = s.cfr_part_id, cfr_paragraph = s.cfr_paragraph, cfr_method = s.cfr_method,\n                           link_level = null, link_basis = null,\n                           rule_version_id = case when c.cfr_section_id is distinct from s.cfr_section_id then null else c.rule_version_id end\n                    from _settle s where {match}').fetchone()[0]
    con.execute('checkpoint')
    out = {'distinct_cites': len(rows), 'cites_changed': len(upd), 'rows_changed': n, 'charge_paragraphs_removed': n_para, 'rows_by_field': dict(stats), 'rows_by_source': dict(by_source.most_common())}
    os.makedirs(paths.LOAD_STATS, exist_ok=True)
    json.dump(out, atomic_open(f'{paths.LOAD_STATS}/settle_cites.json', 'w'), indent=1)
    log('rows changed', n)
    con.close()
if __name__ == '__main__':
    require_working_root()
    main()
