"""Classify charge links by their statute and regulation penalty paths."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import connect_database, require_working_root
from us.build.atomic import own
import os
import sys
from pathlib import Path
import duckdb
from us.build.loaders.enforcement import database as duck
from us.build.loaders.enforcement import penalty_links as pl
VIEW = """
with cs as materialized (select charge_id, statute_id, role from charge_statutes),
br as (
  select x.charge_id, 'conduct' k, x.statute_id charged, x.statute_id conduct, p.statute_id penalty, cast(null as varchar) reg
  from cs x left join cs p on p.charge_id = x.charge_id and p.role = 'penalty'
  where x.role = 'conduct'
  union all

  select x.charge_id, x.role, x.statute_id, null, p.statute_id, null
  from cs x left join cs p on p.charge_id = x.charge_id and p.role = 'penalty'
  where x.role = 'wrapper'
  union all
  select charge_id, role, statute_id, null, null, null from cs where role = 'forfeiture'
  union all
  select c.charge_id, 'regulation', null, null, r.statute_id, c.cfr_section_id
  from charges c left join cs r on r.charge_id = c.charge_id and r.role = 'regulation'
  where c.cfr_section_id is not null),
lc as (select charge_id, count(*) n from cs group by 1)
select b.charge_id, row_number() over (partition by b.charge_id order by b.k, b.penalty) as local_order, b.k as branch_kind,
       b.charged as charged_statute_id, b.conduct as conduct_statute_id, b.penalty as penalty_statute_id, b.reg as cfr_section_id,
       coalesce(l.n, 0) as n_links
from br b left join lc l on l.charge_id = b.charge_id"""

def main():
    db = pl.env_db() or duck.ENFORCEMENT_DB
    con = connect_database(own(db))
    for old in ('charge_branch', 'charge_branches'):
        if con.execute("select count(*) from duckdb_tables() where database_name = current_database() and schema_name = 'main' and table_name = ?", [old]).fetchone()[0]:
            con.execute(f'drop table {old}')
    con.execute('drop view if exists charge_branch')
    con.execute('create or replace view charge_branches as ' + VIEW)
    con.commit()
    if os.environ.get('RC_QUIET') != '1':
        print('charge_branches rows by kind:', con.execute('select branch_kind, count(*), count(distinct charge_id), sum(penalty_statute_id is not null) from charge_branches group by 1').fetchall())
    con.close()
if __name__ == '__main__':
    require_working_root()
    main()
