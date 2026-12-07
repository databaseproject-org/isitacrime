"""Compare counts from federal court records with published source totals."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import connect_database, require_working_root
import json
import os
import re
import sys
import duckdb
from us.build.loaders.enforcement import database as duck
from us.build.loaders.enforcement import paths as paths
from us.build.atomic import atomic_open, own
COURT = "subject_kind in ('case', 'document')"
ALLOWED_VIEWS = {'count_groups', 'offense_groups'}
PAIRS = [('fjc_criminal', 'eousa_lions'), ('eousa_lions', 'doj_press_releases'), ('eousa_lions', 'courtlistener_recap')]

def main():
    con = connect_database(own(duck.ENFORCEMENT_DB))
    srcs = {r[0] for r in con.execute('select distinct source_id from charges where case_id is not null').fetchall()}
    con.execute('begin transaction')
    con.execute("""create or replace table source_discrepancies (case_id varchar, field varchar, source_a varchar, source_b varchar,
                   statute_id varchar, n_defendants_a bigint, n_defendants_b bigint, kind varchar)""")
    for a, b in PAIRS:
        if a not in srcs or b not in srcs:
            continue
        con.execute(f"create or replace temp table both_cases as\n          select case_id from charges where source_id = '{a}' and case_id is not null intersect\n          select case_id from charges where source_id = '{b}' and case_id is not null")
        for x, y in ((a, b), (b, a)):
            con.execute(f"insert into source_discrepancies\n              select distinct c.case_id, 'statute_id', '{a}', '{b}', c.statute_id, null, null, 'charged_in_{('a' if x == a else 'b')}_only'\n              from charges c semi join both_cases using (case_id)\n              where c.source_id = '{x}' and c.statute_id is not null\n                and c.statute_id not in (select cited_id from cited_ids_not_in_rules)\n                and not exists (select 1 from charges o where o.case_id = c.case_id and o.source_id = '{y}' and o.statute_id = c.statute_id)")
        con.execute(f"insert into source_discrepancies\n          with d as (select case_id, source_id, count(distinct party_key) n from charges semi join both_cases using (case_id)\n                     where source_id in ('{a}', '{b}') and party_key is not null group by all)\n          select x.case_id, 'n_defendants', '{a}', '{b}', null, x.n, y.n, 'differs'\n          from d x join d y on y.case_id = x.case_id and x.source_id = '{a}' and y.source_id = '{b}' where x.n <> y.n")
    con.execute("""create or replace view provision_case_counts as
      with p as (select 'statute' provision_kind, statute_id provision_id, case_id, offense_group_id, source_id, document_id from charges
                 where statute_id is not null and subject_kind in ('case', 'document')
                 union all
                 select 'cfr_section', cfr_section_id, case_id, offense_group_id, source_id, document_id from charges
                 where cfr_section_id is not null and subject_kind in ('case', 'document'))
      select provision_kind, provision_id, count(distinct case_id) n_cases, count(distinct offense_group_id) n_offenses,
             count(distinct document_id) filter (where case_id is null and source_id = 'eousa_lions') n_lions_matters_not_tied,
             count(distinct document_id) filter (where case_id is null and source_id = 'doj_press_releases') n_releases_not_tied,
             count(distinct document_id) filter (where case_id is null and source_id not in ('eousa_lions', 'doj_press_releases')) n_other_documents_not_tied
      from p group by all""")
    con.execute('commit')
    fails = {}
    fails['untied_charges_in_groups'] = con.execute('select count(*) from charges where case_id is null and (count_group_id is not null or offense_group_id is not null)').fetchone()[0]
    fails['groups_with_several_cases'] = con.execute("""select (select count(*) from (select offense_group_id from charges where offense_group_id is not null
        group by 1 having count(distinct case_id) > 1)) + (select count(*) from (select count_group_id from charges where count_group_id is not null
        group by 1 having count(distinct case_id) > 1))""").fetchone()[0]
    fails['untied_court_charges_without_reason'] = con.execute("select count(*) from charges where case_id is null and subject_kind in ('case', 'document') and case_link_method is null").fetchone()[0]
    bad_views = []
    for name, sql in con.execute('select view_name, sql from duckdb_views() where database_name = current_database() and not internal').fetchall():
        s = re.sub('\\s+', ' ', sql.lower())
        if name in ALLOWED_VIEWS or not re.search('\\bfrom charges\\b|\\bjoin charges\\b', s):
            continue
        counts_rows = re.search('count\\(\\*\\)|count\\(charge_id\\)|count\\(\\w+\\.charge_id\\)|sum\\(', s)
        if counts_rows and 'source_id' not in s.split('group by')[-1] and ('count(distinct' not in s):
            bad_views.append(name)
    fails['views_counting_charge_rows_across_sources'] = bad_views
    fails['provision_counts_off'] = con.execute("""select count(*) from provision_case_counts v join (
        select 'statute' k, statute_id i, count(distinct case_id) n from charges where statute_id is not null and subject_kind in ('case', 'document') group by all
        union all select 'cfr_section', cfr_section_id, count(distinct case_id) from charges where cfr_section_id is not null and subject_kind in ('case', 'document') group by all) r
        on r.k = v.provision_kind and r.i = v.provision_id where r.n <> v.n_cases""").fetchone()[0]
    stats = {'checks': fails, 'discrepancies_by_pair_and_kind': [list(r) for r in con.execute('select source_a, source_b, field, kind, count(*), count(distinct case_id) from source_discrepancies group by all order by all').fetchall()], 'charges_not_tied_by_source': dict(con.execute(f'select source_id, count(*) from charges where case_id is null and {COURT} group by 1 order by 2 desc').fetchall())}
    os.makedirs(paths.LOAD_STATS, exist_ok=True)
    json.dump(stats, atomic_open(os.path.join(paths.LOAD_STATS, 'case_counts.json'), 'w'), indent=1)
    print(json.dumps(stats, indent=1))
    if any((v for v in fails.values())):
        raise SystemExit(f'case count checks failed: {fails}')
if __name__ == '__main__':
    require_working_root()
    main()
