"""Count enforcement records and court cases by the regulations and statutes they cite."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import connect_database, require_working_root
from us.build.atomic import atomic_open, own
import collections
import json
import os
import sys
import time
from us.build.loaders.enforcement import database as duck
from us.build.loaders.enforcement import paths as paths
from us.build.loaders.enforcement import penalty_links as pl
import duckdb
DB = pl.env_db() or duck.ENFORCEMENT_DB
STATS_OUT = os.environ.get('COUNTS_STATS_JSON') or f'{paths.LOAD_STATS}/counts_stats.json'
SG = """case when source_id = 'fjc_criminal' then 'fjc' when source_id = 'doj_press_releases' then 'release'
  when source_id in ('courtlistener_recap', 'pacer_wy') then 'court_filing' else 'opinion' end"""
KEYS = "(case_id is not null and subject_kind <> 'agency_action' and coalesce(statute_id, cfr_section_id) is not null)"
t0 = time.time()

def log(msg):
    print(f'[{time.time() - t0:7.1f}s] {msg}', flush=True)

def main():
    db = connect_database(own(DB), config={'threads': int(os.environ.get('RC_THREADS', '4'))})
    db.execute('begin transaction')
    db.execute("""create or replace temp table _doc1 as select document_id, min(case_id) case_id from document_cases
      where case_id is not null group by document_id having count(distinct case_id) = 1""")
    db.execute("""create or replace temp table _docn as select document_id, count(distinct case_id) n_cases from document_cases
      where case_id is not null group by document_id having count(distinct case_id) > 1""")
    n1, multi = db.execute("""select count(*) filter (where c.case_id is null and d1.document_id is not null),
        count(*) filter (where c.case_id is null and d1.document_id is null and dn.document_id is not null)
      from charges c left join _doc1 d1 on d1.document_id = c.document_id left join _docn dn on dn.document_id = c.document_id""").fetchone()
    log(f'documents: {n1} charges to stamp from single-case documents, {multi} left unassigned (several cases)')
    cols = [r[0] for r in db.execute("select column_name from duckdb_columns() where database_name = current_database() and table_name = 'charges' order by column_index").fetchall()]
    linked = {'case_id', 'case_link_method', 'count_group_id', 'offense_group_id'}
    expr = {c: f'c.{c}' for c in cols}
    expr['case_id'] = 'coalesce(c.case_id, d1.case_id)'
    expr['case_link_method'] = """case when c.case_id is not null and c.case_link_method = 'document_single_case' then c.case_link_method
        when c.case_id is not null then 'source' when d1.case_id is not null then 'document_single_case'
        when dn.document_id is not null and c.source_id = 'doj_press_releases' and dn.n_cases = 2 then 'release_names_two_dockets'
        when dn.document_id is not null and c.source_id = 'doj_press_releases' then 'release_names_several_dockets'
        when dn.document_id is not null then 'document_several_cases'
        when c.case_id is null and c.subject_kind = 'document' and c.source_id <> 'eousa_lions' and dr.document_id is not null then dr.reason
        when c.case_id is null and c.subject_kind = 'document' and c.source_id <> 'eousa_lions' then 'document_names_no_case'
        else c.case_link_method end"""
    db.execute("""create or replace temp table _docr as select document_id,
      arg_min(method, case method when 'ambiguous_office' then 1 when 'docket_not_in_index' then 2 when 'no_court_identified' then 3
                                  when 'unparsed' then 4 when 'docket_before_index' then 5 else 9 end) reason
      from document_cases where case_id is null and document_id not in (select document_id from document_cases where case_id is not null)
      group by 1""")
    log('document link reasons collected')
    db.execute(f'create or replace temp table _linked as\n      select c.charge_id, {expr['case_id']} case_id, {expr['case_link_method']} case_link_method\n      from charges c left join _doc1 d1 on d1.document_id = c.document_id left join _docn dn on dn.document_id = c.document_id\n      left join _docr dr on dr.document_id = c.document_id')
    log('charge case links assigned')
    db.execute("""create or replace temp table _group_keys as
      select distinct l.case_id, coalesce(c.party_key, '') party_key,
             coalesce(c.statute_id, '') statute_id, coalesce(c.cfr_section_id, '') cfr_section_id
      from charges c join _linked l using (charge_id)
      where l.case_id is not null and c.subject_kind <> 'agency_action'
        and coalesce(c.statute_id, c.cfr_section_id) is not null""")
    db.execute("""create or replace temp table _group_ranks as
      select *,
         row_number() over (order by case_id, party_key, statute_id, cfr_section_id) count_group_id,
         dense_rank() over (order by case_id, statute_id, cfr_section_id) offense_group_id
      from _group_keys""")
    db.execute('drop table _group_keys')
    log('count and offense ranks computed')
    db.execute("""create or replace temp table _charge_ranks as
      select c.charge_id, g.count_group_id, g.offense_group_id
      from charges c join _linked l using (charge_id) join _group_ranks g
        on g.case_id = l.case_id and g.party_key = coalesce(c.party_key, '')
        and g.statute_id = coalesce(c.statute_id, '') and g.cfr_section_id = coalesce(c.cfr_section_id, '')
      where c.subject_kind <> 'agency_action' and coalesce(c.statute_id, c.cfr_section_id) is not null""")
    db.execute('drop table _group_ranks')
    log('charge ranks assigned')
    db.execute('create or replace table charges_rebuilt as select * from charges limit 0')
    first, last = db.execute('select min(charge_id), max(charge_id) from charges').fetchone()
    projection = ', '.join(('l.' + c if c in {'case_id', 'case_link_method'} else 'g.' + c if c in {'count_group_id', 'offense_group_id'} else 'c.' + c for c in cols))
    if first is not None:
        for lower in range(first, last + 1, 500000):
            upper = lower + 500000
            db.execute(f'insert into charges_rebuilt\n              select {projection} from charges c join _linked l using (charge_id)\n              left join (select * from _charge_ranks where charge_id >= ? and charge_id < ?) g using (charge_id)\n              where c.charge_id >= ? and c.charge_id < ? and l.charge_id >= ? and l.charge_id < ?\n              order by c.charge_id', [lower, upper, lower, upper, lower, upper])
    db.execute('drop table _charge_ranks')
    db.execute('drop table _linked')
    n_old, n_new = db.execute('select (select count(*) from charges), (select count(*) from charges_rebuilt)').fetchone()
    other = [c for c in cols if c not in linked]
    h_old, h_new = db.execute(f'select (select sum(hash({', '.join(other)}))::hugeint from charges), (select sum(hash({', '.join(other)}))::hugeint from charges_rebuilt)').fetchone()
    if n_old != n_new or h_old != h_new:
        db.execute('rollback')
        raise SystemExit(f'charges rebuild: rows {n_old} -> {n_new}, other columns equal {h_old == h_new}: nothing changed')
    db.execute('drop table charges')
    db.execute('alter table charges_rebuilt rename to charges')
    log(f'charges rebuilt ({n_new} rows; columns other than the four linkage columns hash equal)')

    def group_view(name, key, extra):
        db.execute(f'drop view if exists {name[:-1]}')
        db.execute(f'create or replace view {name} as\n    with g as (select {key}, {SG} sg, min(charge_id) first_id from charges where {key} is not null group by 1, 2),\n    s as (select {key}, list(sg order by first_id) source_groups, count(*) n_source_groups from g group by 1),\n    a as (select {key}, {extra}, count(*) n_charge_rows from charges where {key} is not null group by {key})\n    select a.* exclude (n_charge_rows), s.source_groups, s.n_source_groups, a.n_charge_rows from a join s using ({key})')
    group_view('count_groups', 'count_group_id', """min(offense_group_id) offense_group_id, min(case_id) case_id, min(party_key) party_key,
      min(statute_id) statute_id, min(cfr_section_id) cfr_section_id""")
    group_view('offense_groups', 'offense_group_id', """min(case_id) case_id, min(statute_id) statute_id, min(cfr_section_id) cfr_section_id,
      count(distinct count_group_id) n_counts""")
    db.execute('commit')
    log('count_groups and offense_groups views made; committed')
    stats = {'document_charges_stamped_single_case': n1, 'document_charges_several_cases_left_unassigned': multi}
    stats['counts'] = db.execute('select count(*) from count_groups').fetchone()[0]
    stats['counts_by_source_groups'] = dict(db.execute("select array_to_string(source_groups, ','), count(*) from count_groups group by 1 order by 2 desc, 1").fetchall())
    stats['offenses'] = db.execute('select count(*) from offense_groups').fetchone()[0]
    stats['offenses_by_source_groups'] = dict(db.execute("select array_to_string(source_groups, ','), count(*) from offense_groups group by 1 order by 2 desc, 1").fetchall())
    per = collections.defaultdict(lambda: collections.defaultdict(set))
    for cu, ok, sg in db.execute(f'select case_id, offense_group_id, {SG} from charges where offense_group_id is not null and case_id in\n        (select case_id from offense_groups where n_source_groups > 1\n         union select case_id from offense_groups group by case_id having count(distinct source_groups) > 1)').fetchall():
        per[cu][sg].add(ok)
    pairs, agree = (collections.Counter(), collections.Counter())
    for cu, d in per.items():
        gs = sorted(d)
        for i in range(len(gs)):
            for j in range(i + 1, len(gs)):
                key = f'{gs[i]} vs {gs[j]}'
                pairs[key] += 1
                agree[key] += 1 if d[gs[i]] & d[gs[j]] else 0
    stats['cases_with_two_or_more_source_groups'] = len(per)
    stats['pairwise_cases_sharing_at_least_one_offense'] = {k: f'{agree[k]} of {pairs[k]}' for k in sorted(pairs)}
    stats['charges_by_case_link_method'] = dict(db.execute("select coalesce(case_link_method, 'none'), count(*) from charges where subject_kind <> 'agency_action' group by 1 order by 2 desc, 1").fetchall())
    os.makedirs(os.path.dirname(STATS_OUT), exist_ok=True)
    json.dump(stats, atomic_open(STATS_OUT, 'w'), indent=1)
    print(json.dumps(stats, indent=1))
    log('done')
if __name__ == '__main__':
    require_working_root()
    main()
