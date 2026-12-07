"""Load Occupational Safety and Health Administration violations from agency bulk records."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
from us.build.atomic import atomic_open
import os as _os
_RC_ROOT = str(working_root())
import os as _os
import sys as _sys
from us.build.loaders.enforcement import database as duck
import os
import re
import sys
import gzip
import json
import glob
import collections
from us.build.loaders.enforcement import common as lib
from us.build.loaders.enforcement import cites as C
from us.build.loaders.enforcement import osha_cites as osha_std
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/'
SCR = _RC_ROOT + '/scratch/dol_osha_staging.duckdb'
AS_OF = '2026-10-26'
TYPES = {'S': 'serious', 'W': 'willful', 'R': 'repeat', 'O': 'other-than-serious', 'U': 'unclassified', 'F': 'failure to abate', 'I': 'imminent danger'}
INS = lib.INSERT_CHARGES

def stage():
    if os.path.exists(SCR):
        os.remove(SCR)
    s = duck.connect(SCR)
    s.execute('pragma journal_mode=off')
    s.execute('pragma synchronous=off')
    s.execute('create table v(activity_nr integer, citation_id text, delete_flag text, standard text, viol_type text, issuance text, cur real, ini real)')
    s.execute('create table i(activity_nr integer primary key, name text, st text, naics text, itype text, scope text, opened text, closed text)')
    n = 0
    for f in sorted(glob.glob(ROOT + 'raw/dol/osha_violation_recent/p*.json.gz')):
        rows = json.loads(gzip.open(f).read())['data']
        s.executemany('insert into v values (?,?,?,?,?,?,?,?)', [(r['activity_nr'], r['citation_id'], r.get('delete_flag'), r.get('standard'), r.get('viol_type'), (r.get('issuance_date') or '')[:10] or None, r.get('current_penalty'), r.get('initial_penalty')) for r in rows])
        n += len(rows)
    s.commit()
    cut = s.execute('select min(issuance) from v').fetchone()[0]
    s.execute('delete from v where issuance <= ?', (cut,))
    s.commit()
    print('violations kept: issued after', cut, flush=True)
    m = 0
    for f in sorted(glob.glob(ROOT + 'raw/dol/osha_inspection/p*.json.gz')):
        rows = json.loads(gzip.open(f).read())['data']
        s.executemany('insert or replace into i values (?,?,?,?,?,?,?,?)', [(r['activity_nr'], r.get('estab_name'), r.get('site_state'), r.get('naics_code'), r.get('insp_type'), r.get('insp_scope'), (r.get('open_date') or '')[:10] or None, (r.get('close_case_date') or '')[:10] or None) for r in rows])
        m += len(rows)
    s.commit()
    s.execute('create index iv on v(activity_nr)')
    s.commit()
    print('staged violation rows', n, 'inspection rows', m, flush=True)
    return s

def main():
    s = stage() if '--no-stage' not in sys.argv else duck.connect(SCR)
    if '--stage-only' in sys.argv:
        return
    con = lib.found()
    con.execute('pragma synchronous=off')
    ref = lib.Ref()
    st = collections.Counter()
    st['deleted_rows_skipped'] = s.execute("select count(*) from v where delete_flag='X'").fetchone()[0]
    con.execute("delete from charge where source='agency:osha'")
    con.execute("delete from agency_action where action_id like 'dol:osha:%'")
    proh, cache = ({}, {})
    acts_q = s.execute("""select v.activity_nr, any_value(i.name), any_value(i.st), any_value(i.opened), any_value(i.closed), any_value(i.itype), any_value(i.scope),
                                 sum(v.ini), sum(v.cur), count(*), min(v.issuance), any_value(i.activity_nr) is null
                          from v left join i using(activity_nr) where coalesce(v.delete_flag,'') <> 'X' group by v.activity_nr""").fetchall()
    batch_a, batch_k, batch_c = ([], [], [])

    def flush():
        con.executemany(lib.INSERT_ACTIONS, batch_a)
        lib.set_action_kinds(con, batch_k)
        con.executemany(INS, batch_c)
        con.commit()
        batch_a.clear()
        batch_k.clear()
        batch_c.clear()
    for act, name, stt, opened, closed, itype, scope, ini, cur, n, first, noinsp in acts_q:
        aid = f'dol:osha:{act}'
        ind = lib.respondent_is_individual(name)
        st['actions'] += 1
        st['actions_without_inspection_row'] += 1 if noinsp else 0
        st['respondent_is_individual_' + ind] += 1
        batch_a.append((aid, 'DOL OSHA', 'inspections with citations', str(act), f'OSHA inspection (type {itype}, scope {scope})' if itype else 'OSHA inspection', {'no': 'organization', 'yes': 'individual', 'unknown': 'unknown'}[ind], name, stt, None, None, None, None, opened, closed, ini, cur, None, f'https://www.osha.gov/ords/imis/establishment.inspection_detail?id={act}', AS_OF, ind))
        batch_k.append((aid, 'administrative', 'osha'))
        seq = 0
        for cid, std, vt, iss, cu, ini2 in s.execute("select citation_id, standard, viol_type, issuance, cur, ini from v where activity_nr=? and coalesce(delete_flag,'') <> 'X' order by citation_id", (act,)):
            seq += 1
            st['charge_rows'] += 1
            p = cache.get(std)
            if p is None:
                p = cache[std] = osha_std.parse(std)
            sid = ssub = sm = craw = cpart = rid = cpar = cmeth = pid = pm = sraw = None
            if p['kind'] == 'cfr':
                rid, cmeth = ref.cfr('29', p['section'])
                craw, cpart, cpar = (p['raw'], f'29 CFR Part {p['part']}', p['para'])
                if cmeth in C.LINKED_CFR:
                    k = (rid, cpar)
                    if k not in proh:
                        proh[k] = ref.prohibition(rid, cpar)[:2]
                    pid, pm = proh[k]
                st['cfr_' + cmeth] += 1
            elif p['kind'] == 'act':
                sid, ssub, sm = ref.statute('29', '654' + (p['para'] or ''))
                sraw = p['raw']
                st['act_' + sm] += 1
            else:
                sraw, sm = (std, 'state_plan_or_other_standard')
                st['unparsed'] += 1
            batch_c.append(('agency_action', None, aid, None, None, 'agency:osha', f'{act}:{cid}', 'cited', seq, sraw, sid, ssub, sm, craw, cpart, rid, cpar, cmeth, TYPES.get(vt, vt), None, None, None, None, None, cu, f'initial {ini2}; current {cu}', iss, 'citation_issued'))
        if len(batch_a) >= 20000:
            flush()
    flush()
    q = lambda sql: con.execute(sql).fetchone()[0]
    st = dict(st)
    st['charge_rows_linked_to_cfr_section_with_text'] = q("select count(*) from charge where source='agency:osha' and cfr_method in ('exact','suffix_trimmed','letter_trimmed')")
    st['charge_rows_linked_to_statute_in_store'] = q("select count(*) from charge where source='agency:osha' and statute_method in ('exact','paragraph_only_in_store','prefix_subsection')")
    st['actions_with_any_link'] = q("select count(distinct action_id) from charge where source='agency:osha' and (cfr_method in ('exact','suffix_trimmed','letter_trimmed') or statute_method in ('exact','paragraph_only_in_store','prefix_subsection'))")
    json.dump(st, atomic_open(ROOT + 'work/load_stats/osha_load.json', 'w'), indent=1)
    print(json.dumps(st, indent=1))
if __name__ == '__main__':
    require_working_root()
    main()
