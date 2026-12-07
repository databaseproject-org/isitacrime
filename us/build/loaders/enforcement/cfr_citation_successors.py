"""Match older regulation citations to successor sections using the federal rules database."""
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
TRIAL_DIR = os.environ.get('RC_CFR_SUCCESSORS_DIR')
CHARGE_DATE = 'coalesce(c.charge_date, case when ci.docket_year is not null then make_date(cast(ci.docket_year as integer), 1, 1) end)'

def log(*a):
    print('%5.0fs' % (time.time() - T0), *a, flush=True)

def main():
    con = connect_database(own(DB), config={'threads': int(os.environ.get('RC_THREADS', '4'))})
    con.execute(f"attach '{RULES}' as federal_rules (read_only)")
    if TRIAL_DIR:
        con.execute(f"create or replace temp view _succ as select * from read_parquet('{TRIAL_DIR}/cfr_section_successors.parquet')")
        con.execute(f"create or replace temp view _cur as select * from read_parquet('{TRIAL_DIR}/cfr_section_current_successors.parquet')")
    else:
        have = {r[0] for r in con.execute("select table_name from information_schema.tables where table_catalog = 'federal_rules'").fetchall()}
        if not {'cfr_section_successors', 'cfr_section_current_successors'} <= have:
            log('the rules database has no successor tables.')
            return
        con.execute('create or replace temp view _succ as select * from federal_rules.cfr_section_successors')
        con.execute('create or replace temp view _cur as select * from federal_rules.cfr_section_current_successors')
    stats = {'rules_build': con.execute('select max(build_number) from federal_rules.build_log').fetchone()[0], 'trial_dir': TRIAL_DIR}
    con.execute("""create or replace temp table _live as select n.id from federal_rules.nodes n where n.kind = 'cfr_section'
                   and (coalesce(trim(n.text), '') <> '' or exists (select 1 from federal_rules.nodes p where p.parent = n.id
                        and p.kind = 'paragraph' and coalesce(trim(p.text), '') <> ''))""")
    con.execute("""create or replace temp table _cited as select distinct cfr_section_id from charges
                   where cfr_section_id like 'us:cfr:%' and cfr_section_id not in (select id from _live)""")
    con.execute("""create or replace temp table _chg as
        select s.old_cfr_section_id as cfr_section_id, coalesce(s.change_document_number, 'row:' || s.cfr_successor_id) as change_key,
               min(s.change_date) as change_date
        from _succ s where s.old_cfr_section_id in (select cfr_section_id from _cited) group by 1, 2""")
    con.execute("""create or replace temp table _win as
        select *, lag(change_date) over w as applies_after_date,
               row_number() over (partition by cfr_section_id order by change_date desc nulls last, change_key desc) = 1 as is_last_change
        from _chg window w as (partition by cfr_section_id order by change_date nulls first, change_key)""")
    con.execute("""create or replace table cfr_cite_successors as
        select w.cfr_section_id, s.cfr_successor_id, s.old_paragraph, s.change_kind, s.successor_status, s.new_cfr_section_id,
               c.current_cfr_section_id, c.chain_outcome, s.change_date, s.change_document_number, s.change_fr_document_id,
               w.applies_after_date, case when w.is_last_change then null else w.change_date end as applies_through_date, w.is_last_change
        from _win w join _succ s on s.old_cfr_section_id = w.cfr_section_id
             and coalesce(s.change_document_number, 'row:' || s.cfr_successor_id) = w.change_key
        join _cur c using (cfr_successor_id)
        order by 1, s.change_date nulls first, 2, c.current_cfr_section_id""")
    stats['cfr_cite_successors'] = con.execute('select count(*) from cfr_cite_successors').fetchone()[0]
    con.execute(f'create or replace temp table _cc as\n        select c.charge_id, c.cfr_section_id, {CHARGE_DATE} as d from charges c left join cases ci using (case_id)\n        where c.cfr_section_id in (select cfr_section_id from _cited)')
    con.execute("""create or replace temp table _hit as
        select cc.charge_id, cc.cfr_section_id, t.chain_outcome, t.current_cfr_section_id
        from _cc cc join cfr_cite_successors t on t.cfr_section_id = cc.cfr_section_id
          and ((cc.d is null and t.is_last_change)
               or (cc.d is not null and (t.applies_after_date is null or cc.d > t.applies_after_date)
                   and (t.applies_through_date is null or cc.d <= t.applies_through_date)))""")
    before = {r[0] for r in con.execute("""select cited_id from cited_ids_not_in_rules where id_kind = 'cfr_section' and successor_ids is not null
                                           and len(successor_ids) > 0""").fetchall()}
    stats['charge rows on sections not in force'] = con.execute('select count(*) from _cc').fetchone()[0]
    stats['cited sections not in force'] = con.execute('select count(*) from _cited').fetchone()[0]
    stats['charge rows with a current successor'] = con.execute('select count(distinct charge_id) from _hit where current_cfr_section_id is not null').fetchone()[0]
    con.execute('create or replace temp table _before(cfr_section_id varchar)')
    if before:
        con.executemany('insert into _before values (?)', [(x,) for x in before])
    stats['charge rows that had a successor before (cited_ids_not_in_rules)'] = con.execute('select count(*) from _cc where cfr_section_id in (select cfr_section_id from _before)').fetchone()[0]
    stats['charge rows that gain a current successor'] = con.execute("""select count(distinct charge_id) from _hit where current_cfr_section_id is not null
           and cfr_section_id not in (select cfr_section_id from _before)""").fetchone()[0]
    stats['cited sections that gain a current successor'] = con.execute("""select count(distinct cfr_section_id) from _hit where current_cfr_section_id is not null
           and cfr_section_id not in (select cfr_section_id from _before)""").fetchone()[0]
    stats['charge rows by outcome of the change that applies'] = dict(con.execute("""select o, count(*) from (
             select cc.charge_id, case when bool_or(h.chain_outcome = 'current successor') then 'current successor'
                                       when bool_or(h.chain_outcome = 'no successor found') then 'no successor found'
                                       when bool_or(h.chain_outcome = 'not stated') then 'not stated' else 'no row' end o
             from _cc cc left join _hit h using (charge_id) group by 1) group by 1 order by 2 desc""").fetchall())
    con.execute("""create or replace temp table _fill as
        select cfr_section_id, list(distinct current_cfr_section_id order by current_cfr_section_id) ids from cfr_cite_successors
        where is_last_change and current_cfr_section_id is not null group by 1""")
    stats['successor_ids disagreeing with 07a (official chain kept)'] = [list(r) for r in con.execute("""select n.cited_id, n.successor_ids, f.ids from cited_ids_not_in_rules n join _fill f on f.cfr_section_id = n.cited_id
           where n.successor_ids is not null and len(n.successor_ids) > 0 and n.rule not like '%+same_heading'
             and list_sort(n.successor_ids) <> f.ids""").fetchall()]
    n = con.execute("""update cited_ids_not_in_rules set successor_ids = f.ids from _fill f
                       where cited_ids_not_in_rules.cited_id = f.cfr_section_id and cited_ids_not_in_rules.id_kind = 'cfr_section'
                         and (successor_ids is null or len(successor_ids) = 0 or rule like '%+same_heading')""").fetchone()[0]
    stats['cited_ids_not_in_rules rows given successor_ids'] = n
    con.commit()
    os.makedirs(paths.LOAD_STATS, exist_ok=True)
    json.dump(stats, atomic_open(f'{paths.LOAD_STATS}/cfr_successors.json', 'w'), indent=1, default=str)
    for k, v in stats.items():
        log(' ', k, v if not isinstance(v, list) else f'{len(v)} rows')
    log('done')
if __name__ == '__main__':
    require_working_root()
    main()
