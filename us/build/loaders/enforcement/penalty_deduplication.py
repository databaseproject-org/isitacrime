"""Separate duplicate penalty amounts using election and environmental enforcement identifiers."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import require_working_root
from us.build.atomic import atomic_open
import json
import os
import sys
from us.build.loaders.enforcement import derived as D
from us.build.loaders.enforcement import paths as paths
NATIONAL = "regexp_matches(upper(a.respondent_org), '[(]\\s*(NATIONAL CASE|NC)\\s*[)]')"

def fec(con, st):
    cols = [r[0] for r in con.execute("select column_name from duckdb_columns() where database_name = current_database() and table_name = 'fec_mur_respondents'").fetchall()]
    if 'is_penalty_counted' not in cols:
        con.execute('alter table fec_mur_respondents add column is_penalty_counted boolean')
    con.execute("""update fec_mur_respondents r set is_penalty_counted = x.v from (
        select rowid rid, case when coalesce(penalty_usd, 0) <= 0 then null
                               when disposition like 'Conc%' and row_number() over (partition by action_id, penalty_usd, disposition like 'Conc%'
                                    order by respondent_name, rowid) = 1 then true else false end v
        from fec_mur_respondents) x where r.rowid = x.rid""")
    n_pen, n_same, differ = con.execute("""with s as (select action_id, sum(penalty_usd) filter (where is_penalty_counted) counted,
                                                   count(*) filter (where penalty_usd > 0) n_pen from fec_mur_respondents group by 1)
        select count(*) filter (where s.n_pen > 0), count(*) filter (where s.n_pen > 0 and s.counted is not distinct from a.penalty_assessed_usd),
               list(a.action_id || ': counted rows ' || coalesce(cast(s.counted as varchar), '-') || ', matter ' || coalesce(cast(a.penalty_assessed_usd as varchar), '-'))
                 filter (where s.n_pen > 0 and s.counted is distinct from a.penalty_assessed_usd)
        from s join agency_actions a using (action_id)""").fetchone()
    tot = con.execute("""select sum(penalty_usd), sum(penalty_usd) filter (where is_penalty_counted), count(*) filter (where is_penalty_counted),
                         count(*) filter (where not is_penalty_counted) from fec_mur_respondents""").fetchone()
    D.method_def(con, 'fec_mur_respondents.is_penalty_counted', [('definition', "TRUE on the one conciliated respondent row per distinct amount of a matter (the API repeats the agreement's amount on every conciliated respondent), FALSE on the other rows with a penalty, NULL where the row has none; the sum of the TRUE rows of a matter is its agency_actions.penalty_assessed_usd (penalty_deduplication.py)")])
    st['fec'] = dict(matters_with_a_respondent_penalty=n_pen, matters_where_counted_rows_sum_to_the_matter_penalty=n_same, matters_that_differ=differ or [], respondent_penalty_usd_all_rows=tot[0], respondent_penalty_usd_counted_rows=tot[1], rows_counted=tot[2], rows_repeating=tot[3])
    D.log('fec', {k: v for k, v in st['fec'].items() if k != 'matters_that_differ'}, 'differ', len(differ or []))
    if differ:
        raise SystemExit(f'fec_mur_respondents: {len(differ)} matters whose counted rows do not sum to the matter penalty: {differ[:5]}')

def epa(con, st):
    groups = con.execute(f"with e as (select e.case_number, e.federal_penalty_usd p, e.concluded_date d, a.respondent_org n, {NATIONAL} nat\n                                        from epa_case_details e join agency_actions a using (action_id) where e.federal_penalty_usd > 0)\n        select p, d, count(*) k, round(p * count(*), 2) rows_total, bool_and(nat) all_national, p <> round(p) fractional_cents,\n               list(case_number || ' | ' || coalesce(n, '') order by case_number) rows_\n        from e group by p, d having count(*) > 1 and bool_or(nat) order by p desc").fetchall()
    st['epa'] = dict(reading='national cases split one penalty into equal regional shares; a sum of the rows gives it once; no row flagged', groups=len(groups), groups_all_national=sum((1 for g in groups if g[4])), groups_with_fractional_cents=sum((1 for g in groups if g[5])), listed=[dict(penalty_usd=g[0], concluded_date=g[1], n_rows=g[2], rows_total_usd=g[3], all_national=g[4], fractional_cents=g[5], rows=g[6]) for g in groups])
    D.log('epa', {k: v for k, v in st['epa'].items() if k != 'listed'})

def main():
    con = D.connect()
    st = {}
    con.execute('begin transaction')
    fec(con, st)
    epa(con, st)
    con.execute('commit')
    con.execute('checkpoint')
    os.makedirs(paths.LOAD_STATS, exist_ok=True)
    json.dump(st, atomic_open(f'{paths.LOAD_STATS}/penalties_counted_once.json', 'w'), indent=1, default=str)
    con.close()
    D.log('done')
if __name__ == '__main__':
    require_working_root()
    main()
