"""Link agency actions to federal court cases using docket numbers."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import require_working_root
import os
import re
import sys
import collections
from us.build.loaders.enforcement import derived as D
STATES = {
    'alabama': ('al', 'ala'),
    'alaska': ('ak', ''),
    'arizona': ('az', 'ariz'),
    'arkansas': ('ar', 'ark'),
    'california': ('ca', 'cal,calif'),
    'colorado': ('co', 'colo'),
    'connecticut': ('ct', 'conn'),
    'delaware': ('de', 'del'),
    'florida': ('fl', 'fla'),
    'georgia': ('ga', ''),
    'hawaii': ('hi', ''),
    'idaho': ('id', ''),
    'illinois': ('il', 'ill'),
    'indiana': ('in', 'ind'),
    'iowa': ('ia', ''),
    'kansas': ('ks', 'kan,kans'),
    'kentucky': ('ky', ''),
    'louisiana': ('la', ''),
    'maine': ('me', ''),
    'maryland': ('md', ''),
    'massachusetts': ('ma', 'mass'),
    'michigan': ('mi', 'mich'),
    'minnesota': ('mn', 'minn'),
    'mississippi': ('ms', 'miss'),
    'missouri': ('mo', ''),
    'montana': ('mt', 'mont'),
    'nebraska': ('ne', 'neb'),
    'nevada': ('nv', 'nev'),
    'newhampshire': ('nh', ''),
    'newjersey': ('nj', ''),
    'newmexico': ('nm', ''),
    'newyork': ('ny', ''),
    'northcarolina': ('nc', ''),
    'northdakota': ('nd', ''),
    'ohio': ('oh', ''),
    'oklahoma': ('ok', 'okla'),
    'oregon': ('or', 'ore'),
    'pennsylvania': ('pa', 'penn'),
    'rhodeisland': ('ri', ''),
    'southcarolina': ('sc', ''),
    'southdakota': ('sd', ''),
    'tennessee': ('tn', 'tenn'),
    'texas': ('tx', 'tex'),
    'utah': ('ut', ''),
    'vermont': ('vt', ''),
    'virginia': ('va', ''),
    'washington': ('wa', 'wash'),
    'westvirginia': ('wv', 'wva'),
    'wisconsin': ('wi', 'wis'),
    'wyoming': ('wy', ''),
    'districtofcolumbia': ('dc', ''),
    'dc': ('dc', ''),
}
ALIAS = {}
for full, (a, ab) in STATES.items():
    ALIAS[full] = a
    ALIAS[a] = a
    for x in ab.split(','):
        if x:
            ALIAS[x] = a
DES = {'northern': 'n', 'southern': 's', 'eastern': 'e', 'western': 'w', 'middle': 'm', 'central': 'c'}
DOCK = re.compile('(?:(\\d{1,2}):)?\\s*(\\d{2}|\\d{4})\\s*[- ]?\\s*(cv|cr|mc|mj|po)\\s*[- ]?\\s*0*(\\d{1,6})', re.I)
CARRIED = 'docket_number_state_unique'
CARRIED_EVIDENCE = 'EPA docket, facility state and filing date checked against Federal Judicial Center records.'
OWN = ('exact_docket_court_year_type_number', 'exact_docket_unique_office', 'entity_state_filed_within_2y_shared_statute')

def court_of(text):
    t = text.lower()
    m = re.search('(northern|southern|eastern|western|middle|central)?\\s*district\\s+of\\s+([a-z ]+)', t)
    if m:
        raw = re.sub('[^a-z]', '', m.group(2).replace('division', ''))
        st = ALIAS.get(raw)
        if not st:
            for k in sorted(ALIAS, key=len, reverse=True):
                if raw.startswith(k) and len(k) > 3:
                    st = ALIAS[k]
                    break
        if st:
            return st + (DES.get(m.group(1) or '', '') + 'd')
    s = re.split('filed|,|division|complaint| - |\\bon\\b|\\d', t)[0]
    s = re.sub('[\\s.]', '', s)
    m = re.match('^(n|s|e|w|m|c)?d(.*)$', s)
    if m and m.group(2) in ALIAS:
        return ALIAS[m.group(2)] + (m.group(1) or '') + 'd'
    m = re.match('^(n|s|e|w|m|c)d([a-z]{2})$', s)
    if m and m.group(2) in ALIAS:
        return ALIAS[m.group(2)] + m.group(1) + 'd'
    m = re.match('^([a-z]{2})(n|s|e|w|m|c)d$', s)
    if m and m.group(1) in ALIAS:
        return m.group(1) + m.group(2) + 'd'
    return None

def parse_docket(s):
    m = DOCK.search(s)
    if not m:
        return None
    off, yy, ty, num = m.groups()
    y = int(yy)
    y = y if y > 99 else 2000 + y if y <= 26 else 1900 + y
    return (off, y, ty.lower(), int(num))

def main():
    con = D.connect()
    cidx = collections.defaultdict(list)
    for uid, court, office, ty, yr, num in con.execute('select case_uid, court, office, case_type, year, num from case_index').fetchall():
        cidx[court, yr, ty, num].append(uid)
    con.execute('create or replace table action_case_link(action_id varchar, case_uid varchar, link_method varchar, confidence varchar, evidence varchar)')
    con.execute('update agency_action set case_uid = null, case_link_method = null, case_link_confidence = null where case_link_method in (?, ?, ?)', list(OWN))
    con.execute('insert into action_case_link select action_id, case_uid, case_link_method, ?, ? from agency_action where case_uid is not null and case_link_method = ?', ['medium', CARRIED_EVIDENCE, CARRIED])
    res = collections.Counter()
    links = []
    for aid, d in con.execute("select action_id, docket_raw from agency_action where docket_raw is not null and source_label = 'SEC' and action_id not like 'sec:ap:%' order by action_id").fetchall():
        p = parse_docket(d)
        if not p:
            res['sec:unparsed'] += 1
            continue
        off, y, ty, num = p
        pm = re.search('\\(([^)]*)\\)\\s*$', d)
        court = court_of(pm.group(1) if pm else d[DOCK.search(d).end():])
        if not court:
            res['sec:no_court_identified'] += 1
            continue
        if ty in ('cr', 'mj', 'po') and y < 2015:
            res['sec:docket_before_2015_outside_index'] += 1
            continue
        cand = cidx.get((court, y, ty, num), [])
        if off:
            cand = [u for u in cand if u.split(':')[1] == off]
        if not cand:
            res['sec:docket_not_in_index'] += 1
            continue
        if len(cand) > 1:
            res['sec:ambiguous_office'] += 1
            continue
        conf = 'high' if off or cand[0].split(':')[1] == '-' else 'medium'
        links.append((aid, cand[0], OWN[0] if conf == 'high' else OWN[1], conf, d))
        res['sec:linked'] += 1
    if links:
        con.executemany('insert into action_case_link values (?,?,?,?,?)', links)
    D.log('method 1', dict(res))
    ent = dict(con.execute('select action_id, entity_id from agency_action where action_id in (select action_id from action_case_link) and entity_id is not null').fetchall())
    case_ent = collections.defaultdict(set)
    for l in links:
        if ent.get(l[0]):
            case_ent[l[1]].add(ent[l[0]])
    D.temp_table(con, 'm2_case', [('case_uid', 'text')], [(u,) for u in case_ent])
    D.temp_table(con, 'm2_ent', [('entity_id', 'int')], [(e,) for e in {e for s in case_ent.values() for e in s}])
    case_st = collections.defaultdict(set)
    for uid, sid in con.execute('select distinct case_uid, statute_id from charge where case_uid in (select case_uid from m2_case) and statute_id is not null').fetchall():
        case_st[uid].add(sid)
    by_ent = collections.defaultdict(list)
    for e, aid, st, dt, ag in con.execute('select entity_id, action_id, state, coalesce(closed_date, opened_date), source_label from agency_action where entity_id in (select entity_id from m2_ent) order by rowid').fetchall():
        by_ent[e].append((aid, st, dt, ag))
    D.temp_table(con, 'm2_act', [('action_id', 'text')], [(a[0],) for l in by_ent.values() for a in l])
    act_st = collections.defaultdict(set)
    for aid, sid in con.execute('select distinct action_id, statute_id from charge where action_id in (select action_id from m2_act) and statute_id is not null').fetchall():
        act_st[aid].add(sid)
    m2 = []
    for uid, ents in case_ent.items():
        court, office, yr, ty, num = uid.split(':')
        cst = court[:2].upper()
        cs = case_st.get(uid)
        if not cs:
            continue
        for e in ents:
            for aid, st, dt, ag in by_ent.get(e, []):
                if st != cst or not dt or (not dt[:4].isdigit()) or (ag == 'SEC'):
                    continue
                ay = int(dt[:4])
                if not ay <= int(yr) <= ay + 2:
                    continue
                sh = act_st.get(aid, set()) & cs
                if sh:
                    m2.append((aid, uid, OWN[2], 'low', 'shared statute(s): ' + ','.join(sorted(sh)[:3])))
    if m2:
        con.executemany('insert into action_case_link values (?,?,?,?,?)', m2)
    D.log('method 2 links', len(m2))
    con.execute("""create or replace temp table best as select action_id, arg_min(case_uid, r) case_uid, arg_min(link_method, r) link_method, arg_min(confidence, r) confidence
                   from (select *, (case confidence when 'high' then 0 when 'medium' then 1 else 2 end) * 1e9 + row_number() over () r from action_case_link) group by 1""")
    con.execute("""update agency_action a set case_uid = b.case_uid, case_link_method = b.link_method, case_link_confidence = b.confidence
                   from best b where a.action_id = b.action_id and a.case_uid is null""")
    n_ap = 0 if 'sec_admin_litigation_link' not in D.tables(con) else con.execute("""update agency_action a set case_uid = x.case_uid, case_link_method = 'order_names_docket_of_litigation_release', case_link_confidence = 'medium'
        from (select l.admin_action_id, arg_min(r.case_uid, l.rowid) case_uid from sec_admin_litigation_link l join agency_action r on r.action_id = l.lr_action_id
              where r.case_uid is not null group by 1) x
        where a.action_id = x.admin_action_id and (a.case_uid is null or a.case_link_method = 'order_names_docket_of_litigation_release')""").fetchone()[0]
    D.log('SEC administrative proceedings linked through their litigation release', n_ap)
    con.execute("update agency_action set case_link_confidence = 'medium' where case_uid is not null and case_link_confidence is null")
    D.method_def(con, 'action_case_link', [(OWN[0], 'docket number with its office digit printed (or a court that numbers by court), court read from the text, year and type match one case in case_index'), (OWN[1], 'docket number without an office digit; only one office in that court holds that year, type and number'), (OWN[2], 'the case was exact-linked to an action of the same organization entity; this action is by another agency in the same state, dated at most 2 years before the case year, and shares a statute with the case charges. District is matched at state level, not by division'), (CARRIED, 'EPA docket and filing evidence from the supplied court records (see agency_action)')])
    con.execute('checkpoint')
    print(con.execute('select link_method, confidence, count(*) from action_case_link group by all order by 3 desc').fetchall())
if __name__ == '__main__':
    require_working_root()
    main()
