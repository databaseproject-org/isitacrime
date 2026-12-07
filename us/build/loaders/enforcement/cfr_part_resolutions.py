"""Resolve charges citing only a regulation part using the sections in that part."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import connect_database, require_working_root
from us.build.atomic import atomic_open, own
import json
import os
import sys
import time
import duckdb
from us.build.loaders.enforcement import database as duck
from us.build.loaders.enforcement import paths as paths
from us.build.loaders.enforcement import penalty_links as pl
T0 = time.time()
DB = pl.env_db() or duck.ENFORCEMENT_DB
RULES = duck.RULES_DB

def log(*a):
    print('%5.0fs' % (time.time() - T0), *a, flush=True)

def main():
    con = connect_database(own(DB), config={'threads': int(os.environ.get('RC_THREADS', '4'))})
    con.execute(f"attach '{RULES}' as federal_rules (read_only)")
    have = {r[0] for r in con.execute("select table_name from duckdb_tables() where database_name = 'federal_rules'").fetchall()}
    if 'prohibition_sections' not in have:
        log('the rules database has no prohibition_sections.')
        return
    con.execute("""create or replace temp table _cited as select cfr_part_id, count(*) as n_charges from charges
                   where cfr_method = 'part_only' and cfr_part_id is not null group by 1""")
    con.execute("""create or replace temp table _parts as select * from _cited where cfr_part_id in
                   (select id from federal_rules.nodes where kind = 'cfr_part')""")
    con.execute("""create or replace temp table _secs as
        select p.cfr_part_id, n.id as cfr_section_id, s.cfr_section_id is not null as is_read, coalesce(s.has_conduct, false) as has_duty
        from _parts p join federal_rules.nodes n on n.kind = 'cfr_section' and starts_with(n.id, p.cfr_part_id || '.')
        left join federal_rules.prohibition_sections s on s.cfr_section_id = n.id
        where coalesce(json_extract(n.attrs, '$.stub')::boolean, false) = false
          and (coalesce(trim(n.text), '') <> '' or exists (select 1 from federal_rules.nodes q where q.parent = n.id
               and q.kind = 'paragraph' and coalesce(trim(q.text), '') <> ''))""")
    con.execute("""create or replace table cfr_part_cite_resolutions as
        with a as (select cfr_part_id, count(*) as n_sections, count(*) filter (where is_read) as n_sections_read,
                          count(*) filter (where has_duty) as n_duty_sections,
                          any_value(cfr_section_id) filter (where has_duty) as duty_section
                   from _secs group by 1),
             k as (select p.cfr_part_id, p.n_charges, coalesce(a.n_sections, 0) as n_sections, coalesce(a.n_sections_read, 0) as n_sections_read,
                          coalesce(a.n_duty_sections, 0) as n_duty_sections, a.duty_section,
                          exists (select 1 from federal_rules.nodes n where n.id = p.cfr_part_id and n.kind = 'cfr_part'
                                  and coalesce(json_extract(n.attrs, '$.stub')::boolean, false) = false) as is_part
                   from _parts p left join a using (cfr_part_id))
        select cfr_part_id, n_charges, n_sections, n_sections_read, n_duty_sections,
               case when is_part and n_duty_sections = 1 and n_sections_read = n_sections then duty_section end as cfr_section_id,
               case when not is_part or n_sections = 0 then 'part removed or with no section in force'
                    when n_duty_sections > 1 then 'several duty sections'
                    when n_sections_read < n_sections then 'sections not read'
                    when n_duty_sections = 1 then 'one duty section'
                    else 'no duty section' end as resolution
        from k order by cfr_part_id""")
    stats = {'rules_build': con.execute('select max(build_number) from federal_rules.build_log').fetchone()[0], 'parts cited as a part only': con.execute('select count(*) from _cited').fetchone()[0], 'of them not a part node of the rules database (in cited_ids_not_in_rules; not in the table)': list(con.execute('select count(*), sum(n_charges) from _cited where cfr_part_id not in (select cfr_part_id from _parts)').fetchone()), 'by resolution (parts, charges)': {r[0]: [r[1], r[2]] for r in con.execute('select resolution, count(*), sum(n_charges) from cfr_part_cite_resolutions group by 1 order by 3 desc').fetchall()}}
    con.commit()
    os.makedirs(paths.LOAD_STATS, exist_ok=True)
    json.dump(stats, atomic_open(f'{paths.LOAD_STATS}/part_cites.json', 'w'), indent=1, default=str)
    for k, v in stats.items():
        log(' ', k, v)
    log('done')
if __name__ == '__main__':
    require_working_root()
    main()
