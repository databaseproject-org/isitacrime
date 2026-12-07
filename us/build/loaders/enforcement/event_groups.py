"""Group actions and charges using source identifiers, dates and agency case numbers."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import require_working_root
import os
import re
import sys
import hashlib
import collections
from us.build.loaders.enforcement import derived as D

def h(s):
    return hashlib.sha1(s.encode()).hexdigest()[:12]

def ids_of(con, where):
    return {r[0] for r in con.execute(f'select action_id from agency_action where {where}').fetchall()}

def main():
    con = D.connect()
    con.execute('update agency_action set event_uid = null, event_primary = 1 where event_uid is not null or event_primary is null or event_primary <> 1')
    groups = []
    fda = ids_of(con, "action_id like 'fda:ca:%'")
    for lk, aids, tier in con.execute("select letter_key, action_ids, match_tier from fda_warning_letter where action_ids is not null and action_ids <> '' order by rowid").fetchall():
        ids = [i for i in sorted(set(re.findall('fda:ca:\\d+:\\d+', aids))) if i in fda]
        if ids:
            mem = [('fda_wl_list_row', lk, 'FDA warning letters list', 0)] + [('agency_action', i, 'FDA compliance actions (API)', 1 if k == 0 else 0) for k, i in enumerate(ids)]
            groups.append(('ev:fdawl:' + h(lk), mem, 'fda_letter_list_to_api', 'letter matched by ' + tier))
    fra_ids = ids_of(con, "source_label = 'FRA'")
    fra = collections.defaultdict(list)
    for a, fy, cn in con.execute('select action_id, fy, case_no from fra_case order by rowid').fetchall():
        fra[cn].append((fy, a))
    for cn, l in fra.items():
        if len(l) > 1 and all((a in fra_ids for _, a in l)):
            l.sort()
            groups.append(('ev:fra:' + h(cn), [('agency_action', a, 'FRA civil penalty report FY%s' % fy, 1 if k == 0 else 0) for k, (fy, a) in enumerate(l)], 'fra_same_case_number_other_fy', 'case number printed in %d reports' % len(l)))
    noaa_ids = ids_of(con, "source_label = 'NOAA'")
    noaa = collections.defaultdict(list)
    for a, cn, stage, rp in con.execute('select action_id, case_number, stage, report_period from noaa_case order by rowid').fetchall():
        noaa[cn].append((0 if stage == 'resolved' else 1, rp or '', a, stage))
    for cn, l in noaa.items():
        if len(l) > 1 and all((x[2] in noaa_ids for x in l)):
            l.sort(key=lambda t: (t[0], t[1]))
            groups.append(('ev:noaa:' + h(cn), [('agency_action', a, 'NOAA %s (%s)' % (st, rp), 1 if k == 0 else 0) for k, (_, rp, a, st) in enumerate(l)], 'noaa_same_case_number', 'one case, stages: ' + ','.join(sorted((x[3] for x in l)))))
    hz_ids = ids_of(con, "action_id like 'phmsa:hazmat_penalty:%'")
    hz = collections.defaultdict(list)
    for a, cn, dup, ry in con.execute('select action_id, case_number, dup_of, report_year from phmsa_hazmat_case order by rowid').fetchall():
        hz[cn].append((a, dup, ry))
    ol = collections.defaultdict(list)
    for r in con.execute('select case_number, order_date, order_type from phmsa_hazmat_order_list order by rowid').fetchall():
        ol[r[0]].append(r)
    for cn, l in hz.items():
        acts = [(a, ry) for a, dup, ry in l if a and a in hz_ids]
        others = [('phmsa_hazmat_report_row', '%s:%s' % (cn, ry), 'PHMSA annual report %s (folded duplicate)' % ry, 0) for a, dup, ry in l if dup]
        orders = [('phmsa_order_list_row', '%s:%s' % (cn, r[1]), 'PHMSA legal orders list (%s)' % r[2], 0) for r in ol.get(cn, [])]
        if len(acts) + len(others) + len(orders) >= 2 and acts:
            mem = [('agency_action', a, 'PHMSA annual report %s' % ry, 1 if k == 0 else 0) for k, (a, ry) in enumerate(sorted(acts, key=lambda t: t[1]))] + others + orders
            groups.append(('ev:phmsahz:' + h(cn), mem, 'phmsa_hazmat_case_number', 'annual-report rows, folded duplicates and legal orders list rows sharing a case number'))
    epa = con.execute("""select d.action_id, d.doj_docket_raw, a.entity_id, d.fed_penalty, d.concluded_date, d.activity_type_code, d.case_number
                         from epa_case_detail d join agency_action a using (action_id) order by d.rowid""").fetchall()
    byd = collections.defaultdict(list)
    for aid, dk, ent, fed, cd, t, cn in epa:
        if dk and ent:
            byd[dk, ent].append(aid)
    for (dk, ent), l in byd.items():
        if len(l) > 1:
            l.sort()
            groups.append(('ev:epadoj:' + h(dk + str(ent)), [('agency_action', a, 'EPA ICIS-FE&C', 1 if k == 0 else 0) for k, a in enumerate(l)], 'epa_same_doj_matter_same_entity', 'same DOJ matter number %s and same organization entity' % dk))
    in_groups = {m[1] for g in groups for m in g[1]}
    by_amt = collections.defaultdict(list)
    for aid, dk, ent, fed, cd, t, cn in epa:
        if t == 'JDC' and fed and (fed >= 1000000) and cd:
            by_amt[fed, cd].append((aid, cn))
    for (fed, cd), l in by_amt.items():
        if len(l) > 1 and len({x[1] for x in l}) > 1:
            ids = sorted((x[0] for x in l))
            if any((i in in_groups for i in ids)):
                continue
            groups.append(('ev:epaamt:' + h(str(fed) + cd), [('agency_action', a, 'EPA ICIS-FE&C', 1 if k == 0 else 0) for k, a in enumerate(ids)], 'epa_judicial_same_penalty_same_conclusion_date', 'judicial cases with an identical federal penalty of $1 million or more and the same conclusion date; different regional case numbers; same settlement assumed, not confirmed in a primary text'))
    bycase = collections.defaultdict(list)
    for aid, uid in con.execute('select action_id, case_uid from action_case_link order by rowid').fetchall():
        bycase[uid].append(aid)
    docs = collections.defaultdict(list)
    for uid, d in con.execute('select distinct case_uid, document_id from document_case where document_id is not null and case_uid in (select case_uid from action_case_link)').fetchall():
        docs[uid].append(d)
    for uid, l in bycase.items():
        mem = [('agency_action', a, 'agency action', 0) for a in sorted(set(l))] + [('document', d, 'press release, opinion or filing', 0) for d in sorted(docs.get(uid, []))] + [('case_index', uid, 'court case', 0)]
        if len(mem) >= 3:
            groups.append(('ev:case:' + h(uid), mem, 'shared_court_case', 'linked to the same federal court case; separate announcements kept as separate actions (not folded)'))
    rows = [(ev, kind, str(mid), src, prim, rule, evi) for ev, mem, rule, evi in groups for kind, mid, src, prim in mem]
    con.execute('create or replace table event_group(event_uid varchar, member_kind varchar, member_id varchar, source varchar, is_primary bigint, rule varchar, evidence varchar)')
    D.temp_table(con, 'eg_in', [
        ('event_uid', 'text'),
        ('member_kind', 'text'),
        ('member_id', 'text'),
        ('source', 'text'),
        ('is_primary', 'int'),
        ('rule', 'text'),
        ('evidence', 'text'),
    ], rows)
    con.execute('insert into event_group select * from eg_in')
    con.execute("""update agency_action a set event_uid = g.event_uid from (select member_id, min(event_uid) event_uid from event_group
                   where member_kind = 'agency_action' and rule <> 'shared_court_case' group by 1) g where a.action_id = g.member_id""")
    con.execute("""update agency_action set event_primary = 0 where action_id in (select member_id from event_group
                   where member_kind = 'agency_action' and is_primary = 0 and rule <> 'shared_court_case')""")
    D.method_def(con, 'event_group', [
        ('fda_letter_list_to_api', 'a warning letter in the downloaded FDA list and the API compliance-action rows matched to it by name and date (see fda_warning_letter.match_tier); API rows after the first are folded'),
        ('fra_same_case_number_other_fy', 'the same FRA case number printed in more than one fiscal-year report; later reports are folded'),
        ('noaa_same_case_number', 'the same NOAA case number at the charged and resolved stages or in more than one report period; the resolved row (else the earliest) is the primary'),
        ('phmsa_hazmat_case_number', 'PHMSA hazmat annual-report rows, folded duplicates and legal orders list rows with one case number'),
        ('epa_same_doj_matter_same_entity', 'EPA ICIS-FE&C activities with one DOJ matter number and one organization entity; later ones folded'),
        ('epa_judicial_same_penalty_same_conclusion_date', 'EPA judicial cases with an identical federal penalty of $1 million or more and the same conclusion date but different regional case numbers; assumed one settlement recorded on each region'),
        ('shared_court_case', 'actions, documents and the case linked to the same federal court case; listed together, not folded'),
    ])
    con.execute('checkpoint')
    print(con.execute("select rule, count(distinct event_uid), count(*) filter (where member_kind = 'agency_action'), count(*) filter (where member_kind = 'agency_action' and is_primary = 0) from event_group group by 1").fetchall())
    print('event_primary', con.execute('select event_primary, count(*) from agency_action group by 1').fetchall())
if __name__ == '__main__':
    require_working_root()
    main()
