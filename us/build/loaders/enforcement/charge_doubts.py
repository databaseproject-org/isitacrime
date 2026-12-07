"""Flag uncertain charge citations using enforcement records and regulation text."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import connect_database, require_working_root
from us.build.atomic import atomic_open, own
import json
import os
import re
import sys
import time
import duckdb
from us.build.loaders.enforcement import database as duck
from us.build.loaders.enforcement import paths as paths
from us.build.loaders.enforcement import penalty_links as pl
T0 = time.time()
DB = pl.env_db() or duck.ENFORCEMENT_DB
RULES = duck.RULES_DB
KINDS = {'presidio_place_unverified': 'LIONS matter in N.D. Cal. charged under a Presidio Trust rule (36 CFR 1001 to 1005): the rules can apply there, but the matter is tied to no case by a printed number and no charging document was reached, so the place is unverified; a Presidio count reads "up to".', 'presidio_code_recoded': "Presidio Trust code charged outside N.D. Cal., where the Trust's rules cannot apply (36 CFR 1001.2(a)), read as the Park Service section it copies (cfr_method presidio_code_recoded_to_park_service; cfr_printed keeps the code); doubtful until a charging document confirms.", 'presidio_code_outside_district': 'Presidio Trust code charged outside N.D. Cal. whose section has no Park Service twin: the section is left empty, so the row is in no Presidio or Park Service count.', 'msha_part_vs_mine_type:year_mostly_this_part': "MSHA citation on 30 CFR 56 at a mine MSHA types as underground, or on 57 at a surface mine or facility, the other part holding the same rule; the mine's other citations that year are mostly on the cited part, so the mine type (MSHA's file gives the type today) likely did not hold on the date.", 'msha_part_vs_mine_type:year_mixed_or_few': "MSHA citation on the part the mine type does not point to, the other part holding the same rule; the mine's citations that year are mixed or few.", 'occ_cites_frb_rule_of_practice': "OCC record citing the Federal Reserve's rule of practice 12 CFR 263.19, where OCC's own 12 CFR 19.19 is the rule."}

def log(*a):
    print('%5.0fs' % (time.time() - T0), *a, flush=True)

def shingles(text, k=5):
    w = re.findall('[a-z]+', (text or '').lower())
    return {' '.join(w[i:i + k]) for i in range(max(1, len(w) - k + 1))}

def main():
    con = connect_database(own(DB), config={'threads': int(os.environ.get('RC_THREADS', '4'))})
    con.execute(f"attach '{RULES}' as federal_rules (read_only)")
    txt = dict(con.execute("""select id, text from federal_rules.nodes where kind = 'cfr_section'
                              and regexp_matches(id, '^us:cfr:30:5[67]\\.') and length(text) >= 200
                              and not coalesce(json_extract(attrs, '$.stub')::boolean, false)""").fetchall())
    twins = []
    for sid, t in txt.items():
        if not sid.startswith('us:cfr:30:56.'):
            continue
        o = 'us:cfr:30:57.' + sid.split('.', 1)[1]
        if o in txt:
            a, b = (shingles(t), shingles(txt[o]))
            if a and b and (len(a & b) / len(a | b) >= 0.5):
                twins += [(sid, o), (o, sid)]
    con.execute('create or replace temp table _mtwin (cfr_section_id varchar, twin_id varchar)')
    if twins:
        con.executemany('insert into _mtwin values (?, ?)', twins)
    con.execute("""create or replace temp table _msha as
        select c.charge_id, m.mine_id, m.mine_type, year(c.charge_date) yr, regexp_extract(c.cfr_printed, '^(5[67])\\.', 1) part,
               'us:cfr:30:' || regexp_extract(c.cfr_printed, '^(5[67]\\.[0-9]+)', 1) printed_section_id
        from charges c join msha_details m on m.action_id = c.action_id
        where c.source_id = 'msha' and regexp_matches(c.cfr_section_id, '^us:cfr:30:5[67]\\.') and regexp_matches(c.cfr_printed, '^5[67]\\.[0-9]')""")
    con.execute('create or replace temp table _mix as select mine_id, yr, part, count(*) n from _msha group by all')
    con.execute("""create or replace temp table _mclass as
        select x.charge_id, t.twin_id,
               case when coalesce(s.n, 0) - 1 >= 4 * coalesce(o.n, 0) and coalesce(s.n, 0) > 1 then 'year_mostly_this_part'
                    when coalesce(o.n, 0) >= 4 * greatest(coalesce(s.n, 0) - 1, 0) and coalesce(o.n, 0) > 0 then 'year_mostly_other_part'
                    else 'year_mixed_or_few' end cls
        from _msha x join _mtwin t on t.cfr_section_id = x.printed_section_id
        left join _mix s on s.mine_id = x.mine_id and s.yr = x.yr and s.part = x.part
        left join _mix o on o.mine_id = x.mine_id and o.yr = x.yr and o.part <> x.part
        where (x.part = '56' and x.mine_type = 'Underground') or (x.part = '57' and x.mine_type in ('Surface', 'Facility'))""")
    con.execute("""update charges c set cfr_section_id = m.twin_id, cfr_part_id = regexp_extract(m.twin_id, '^(us:cfr:30:5[67])', 1),
                       cfr_method = 'msha_part_recoded_to_twin', rule_version_id = null
                   from _mclass m where m.charge_id = c.charge_id and m.cls = 'year_mostly_other_part'
                     and (c.cfr_section_id is distinct from m.twin_id or c.cfr_method is distinct from 'msha_part_recoded_to_twin')""")
    n_recoded = con.execute("select count(*) from charges where cfr_method = 'msha_part_recoded_to_twin'").fetchone()[0]
    con.execute("""create or replace table charge_doubts as
        select charge_id, doubt_kind from (
          select charge_id, 'presidio_place_unverified' doubt_kind from charges
           where source_id = 'eousa_lions' and document_id like 'lions:cand:%' and regexp_matches(cfr_section_id, '^us:cfr:36:100[1-5]\\.')
          union all select charge_id, 'presidio_code_recoded' from charges where cfr_method = 'presidio_code_recoded_to_park_service'
          union all select charge_id, 'presidio_code_outside_district' from charges where cfr_method = 'presidio_code_outside_district'
          union all select charge_id, 'msha_part_vs_mine_type:' || cls from _mclass where cls <> 'year_mostly_other_part'
          union all select charge_id, 'occ_cites_frb_rule_of_practice' from charges where source_id = 'occ' and cfr_section_id = 'us:cfr:12:263.19')
        order by charge_id, doubt_kind""")
    con.execute("delete from method_definitions where table_name = 'charge_doubts'")
    cols = [r[0] for r in con.execute("select column_name from duckdb_columns() where database_name = current_database() and table_name = 'method_definitions' order by column_index").fetchall()]
    con.executemany(f'insert into method_definitions ({', '.join(cols[:3])}) values (?, ?, ?)', [('charge_doubts', k, v) for k, v in KINDS.items()])
    by = dict(con.execute('select doubt_kind, count(*) from charge_doubts group by 1 order by 1').fetchall())
    unknown = sorted(set(by) - set(KINDS))
    if unknown:
        raise SystemExit(f'charge_doubts holds kinds with no definition: {unknown}')
    stats = {'rules_build': con.execute('select max(build_number) from federal_rules.build_log').fetchone()[0], 'rows by kind': by, 'charges marked': con.execute('select count(distinct charge_id) from charge_doubts').fetchone()[0], 'msha twin sections': len(twins) // 2, 'msha rows recoded to the twin': n_recoded}
    con.commit()
    os.makedirs(paths.LOAD_STATS, exist_ok=True)
    json.dump(stats, atomic_open(f'{paths.LOAD_STATS}/charge_doubts.json', 'w'), indent=1, default=str)
    for k, v in stats.items():
        log(' ', k, v)
    log('done')
if __name__ == '__main__':
    require_working_root()
    main()
