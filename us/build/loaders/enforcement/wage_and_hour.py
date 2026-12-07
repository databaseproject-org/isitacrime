"""Load Wage and Hour Division enforcement cases from Labor Department bulk records."""
from pathlib import Path
from us.build.loaders.enforcement import paths
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
from us.build.atomic import atomic_open
import os as _os
_RC_ROOT = str(working_root())
import os
import sys
import json
import gzip
import glob
import csv
import collections
import datetime
from us.build.loaders.enforcement import common as lib
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/'
AS_OF = '2026-10-26'
ACTS = [
    ('flsa', 'Fair Labor Standards Act', 'flsa_bw_atp_amt', '29', '216', 'FLSA penalties and enforcement, 29 U.S.C. 216'),
    ('flsa_cl', 'FLSA child labor provisions', None, '29', '216(e)', 'FLSA civil money penalties for child labor, 29 U.S.C. 216(e)'),
    ('fmla', 'Family and Medical Leave Act', 'fmla_bw_atp_amt', '29', '2617', 'FMLA enforcement, 29 U.S.C. 2617'),
    ('sca', "McNamara-O'Hara Service Contract Act", 'sca_bw_atp_amt', '41', '6706', 'SCA enforcement, 41 U.S.C. 6706'),
    ('mspa', 'Migrant and Seasonal Agricultural Worker Protection Act', 'mspa_bw_atp_amt', '29', '1853', 'MSPA civil money penalties, 29 U.S.C. 1853'),
    ('h1b', 'H-1B (INA specialty occupation attestations)', 'h1b_bw_atp_amt', '8', '1182', 'INA 212(n)(2) enforcement, 8 U.S.C. 1182(n)(2)'),
    ('h2a', 'H-2A (INA temporary agricultural workers)', 'h2a_bw_atp_amt', '8', '1188', 'INA 218(g)(2) enforcement, 8 U.S.C. 1188(g)(2)'),
    ('h2b', 'H-2B (INA temporary non-agricultural workers)', 'h2b_bw_atp_amt', '8', '1184', 'INA 214(c)(14) enforcement, 8 U.S.C. 1184(c)(14)'),
    ('dbra', 'Davis-Bacon and Related Acts', 'dbra_bw_atp_amt', '40', '3142', 'Davis-Bacon Act, 40 U.S.C. 3142'),
    ('cwhssa', 'Contract Work Hours and Safety Standards Act', 'cwhssa_bw_amt', '40', '3702', 'CWHSSA overtime and liquidated damages, 40 U.S.C. 3702 and 3704'),
    ('eppa', 'Employee Polygraph Protection Act', 'eppa_bw_atp_amt', '29', '2005', 'EPPA enforcement, 29 U.S.C. 2005'),
    ('ccpa', 'Consumer Credit Protection Act, Title III (wage garnishment)', 'ccpa_bw_atp_amt', '15', '1676', 'CCPA Title III enforcement, 15 U.S.C. 1676'),
    ('pca', 'Public Contracts Act (Walsh-Healey), column code pca', 'pca_bw_atp_amt', '41', '6508', 'Walsh-Healey Public Contracts Act, 41 U.S.C. 6508 (column meaning from general knowledge)'),
    ('osha', 'OSHA column (meaning not confirmed)', 'osha_bw_atp_amt', None, None, None),
    ('h1a', 'H-1A column (meaning not confirmed)', 'h1a_bw_atp_amt', None, None, None),
    ('crew', 'CREW column (meaning not confirmed)', 'crew_bw_atp_amt', None, None, None),
    ('ca', 'CA column (meaning not confirmed)', 'ca_bw_atp_amt', None, None, None),
    ('sraw', 'SRAW column (meaning not confirmed)', 'sraw_bw_atp_amt', None, None, None),
    ('eev', 'EEV column (meaning not confirmed)', None, None, None, None),
]
INS = lib.INSERT_CHARGES

def d10(x):
    return x[:10] if x else None

def main():
    ref = lib.Ref()
    con = lib.found()
    con.execute('pragma synchronous=off')
    tag = 'agency:dol_whd'
    con.execute('delete from charge where source=?', (tag,))
    con.execute("delete from agency_action where action_id like 'dol:whd:%'")
    res = {a[0]: ref.statute(a[3], a[4]) if a[3] else (None, None, 'no_statute') for a in ACTS}
    st = collections.Counter()
    act_rows = collections.Counter()
    act_bw = collections.Counter()
    years = collections.Counter()
    seen = set()
    acts, kinds, rows = ([], [], [])

    def flush():
        nonlocal acts, kinds, rows
        con.executemany(lib.INSERT_ACTIONS, acts)
        lib.set_action_kinds(con, kinds)
        con.executemany(INS, rows)
        acts, kinds, rows = ([], [], [])
    for f in sorted(glob.glob(ROOT + 'raw/dol/whd_enforcement/p*.json.gz')):
        for d in json.loads(gzip.open(f).read())['data']:
            cid = str(d['case_id'])
            if cid in seen:
                st['duplicate_case'] += 1
                continue
            seen.add(cid)
            name = (d.get('trade_nm') or d.get('legal_name') or '').strip() or None
            ind = lib.respondent_is_individual(name)
            date = d10(d.get('findings_end_date')) or d10(d.get('findings_start_date'))
            if date:
                years[date[:4]] += 1
            aid = 'dol:whd:' + cid
            acts.append((aid, 'DOL WHD', 'Wage and Hour compliance actions (DOL data set 10362)', cid, 'Wage and Hour compliance action (concluded case)', {'no': 'organization', 'yes': 'individual', 'unknown': 'unknown'}[ind], name, d.get('st_cd'), None, None, None, None, date, None, None, d.get('cmp_assd'), None, 'https://enforcedata.dol.gov/views/search/whd.php', AS_OF, ind))
            kinds.append((aid, 'administrative', 'dol_whd'))
            st['actions'] += 1
            items = []
            for p, nm, bwc, t, s, basis in ACTS:
                n = d.get(p + '_violtn_cnt') or 0
                if n and n > 0:
                    items.append((p, nm, n, d.get(bwc) if bwc else None, t, s, basis))
            if not items:
                items = [None]
                st['no_act'] += 1
            seq = 0
            for it in items:
                seq += 1
                sid = ssub = sraw = sm = None
                txt = None
                if it is None:
                    sm = 'no_cite'
                    txt = 'No Act column with violations in the case record'
                else:
                    p, nm, n, bw, t, s, basis = it
                    sraw = p.upper()
                    sid, ssub, m = res[p]
                    if sid:
                        sm = 'act_column'
                        st['linked_' + p] += 1
                    else:
                        sm = 'act_column_unlinked'
                    txt = f'{nm}: {n} violation(s)' + (f'; back wages {bw:,.0f}' if bw else '') + ('' if sid else '; no statute link (Act column not confirmed)')
                    act_rows[p] += 1
                    act_bw[p] += bw or 0
                st['charge_' + sm] += 1
                st['charge_rows'] += 1
                rows.append(('agency_action', None, aid, None, None, tag, aid if len(items) == 1 else f'{aid}#{seq}', 'cited', seq, sraw, sid, ssub, sm, None, None, None, None, None, txt, None, None, None, None, None, None, None, date, 'findings_end_date'))
            if len(acts) >= 40000:
                flush()
    flush()
    con.commit()
    st['actions_with_statute_link'] = con.execute('select count(distinct action_id) from charge where source=? and statute_id is not null', (tag,)).fetchone()[0]
    out = dict(stats=dict(st), years={k: years[k] for k in sorted(years)}, act_rows=dict(act_rows), act_back_wages=dict(act_bw))
    json.dump(out, atomic_open(ROOT + 'work/load_stats/dol_whd_load.json', 'w'), indent=1)
    w = csv.writer(atomic_open(str(Path(paths.DOCS) / 'code_maps' / 'dol_whd_act_map.csv'), 'w', newline=''))
    w.writerow(['act_column', 'act', 'case_rows_with_violations', 'back_wages_usd', 'links_to', 'basis_note'])
    for p, nm, bwc, t, s, basis in ACTS:
        w.writerow([p, nm, act_rows[p], round(act_bw[p]), f'{t} U.S.C. {s}' if t else 'not linked', basis or 'column meaning not confirmed'])
    print(json.dumps(out, indent=1)[:2500])
if __name__ == '__main__':
    require_working_root()
    main()
