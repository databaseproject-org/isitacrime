"""Read Federal Judicial Center court data and write counts grouped by offense and sentence."""


try:
    from us.build.atomic import atomic_call
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[4]))
    from us.build.atomic import atomic_call
import os
from us.build.resources import connect
import sys
from pathlib import Path
import duckdb

ROOT = Path(os.environ.get('RC_ROOT', Path.cwd()))

input_path = os.environ.get('RC_FJC_DEFENDANTS')
if not input_path:
    raise SystemExit('Set RC_FJC_DEFENDANTS to the defendant extract')
P = str(Path(input_path).resolve()).replace("'", "''")
out = sys.argv[1]
c = connect()
c.sql(f"""
create view d as select *,
 case
  when prison_total_code in ('life','death') or (prison_total_code in ('months','lt_1_month') and coalesce(prison_months_total,0) >= 0.5) then 'prison'
  when prison_total_code='sealed' then 'sealed'
  when prison_total_code='guilty_no_sentence' then 'no_sentence'
  when coalesce(probation_months_total,0) > 0 then 'probation_only'
  when coalesce(fine_total,0) > 0 then 'fine_only'
  else 'unknown' end as kind
from '{P}'""")
c.sql("""
create table fil as select unnest(string_split(matched_provisions,';')) p, typereg, kind, fiscalyr_filed from d where matched_provisions is not null and matched_provisions<>'';
create table con as select unnest(string_split(convicted_provisions,';')) p, typereg, kind, (prison_total_code='lt_1_month') lt1 from d where convicted_on_matched_provision and convicted_provisions<>'';
""")
rows = c.sql("""
select f.p usc_cite, f.n filed_defendants, f.cr filed_cr, f.mj filed_mj,
 coalesce(k.n,0) convicted, coalesce(k.pr,0) conv_prison, coalesce(k.lt1,0) conv_prison_lt1month, coalesce(k.pb,0) conv_probation_only,
 coalesce(k.fi,0) conv_fine_only, coalesce(k.ns,0) conv_no_sentence, coalesce(k.se,0) conv_sealed, coalesce(k.un,0) conv_unknown,
 coalesce(k.mj,0) conv_mj
from (select p, count(*) n, sum((typereg='CR')::int) cr, sum((typereg='MJ')::int) mj from fil group by 1) f
left join (select p, count(*) n, sum((kind='prison')::int) pr, sum(lt1::int) lt1, sum((kind='probation_only')::int) pb,
 sum((kind='fine_only')::int) fi, sum((kind='no_sentence')::int) ns, sum((kind='sealed')::int) se, sum((kind='unknown')::int) un,
 sum((typereg='MJ')::int) mj from con group by 1) k on k.p=f.p order by f.n desc""").df()
atomic_call(rows.to_csv, out, index=False)
print(len(rows), int(rows.filed_defendants.sum()), int(rows.convicted.sum()))
