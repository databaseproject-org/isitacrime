"""Load Federal Railroad Administration case summaries, report figures and citation links."""
from pathlib import Path
from us.build.loaders.enforcement import paths
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
import os as _os
_RC_ROOT = str(working_root())
import os
import re
import sys
import csv
import json
import collections
import datetime
from us.build.loaders.enforcement import common as lib
from us.build.loaders.enforcement import cites as C
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/'
RAW = ROOT + 'raw/fra_enforcement/'
AS_OF = os.environ.get('AS_OF', '2026-10-26')
TAG = 'agency:fra_enforcement'
SRC = 'fra_enforcement'
MAP = {
    'AD': (['219'], [], 'high', 'legend "Alcohol and Drug Use" = heading of Part 219 (Control of alcohol and drug use)'),
    'AR': (['225'], [], 'high', 'legend "Accident Reports Regulations" = Part 225 (Railroad accidents/incidents: reports classification, and investigations)'),
    'BSS': (['237'], [], 'high', 'legend "Bridge Safety Standards" = heading of Part 237'),
    'BW': (['214'], [], 'medium', 'legend "Bridge Worker Safety Standards": the bridge worker rules are a subpart of Part 214 (Railroad workplace safety); the part heading does not name them (section-heading hits in the evidence column)'),
    'CC': (['242'], [], 'high', 'legend "Conductor Certification Regulations" = Part 242 (Qualification and certification of conductors)'),
    'CIS': (['272'], [], 'high', 'legend "Critical Incident Stress" = Part 272 (Critical incident stress plans)'),
    'EO': ([], [], 'none', 'legend "FRA Emergency Order": an order issued to one respondent; Part 216 holds the procedures, not conduct rules; no part mapped'),
    'EP': (['209'], [], 'high', 'legend "Railroad Safety Enforcement" = Part 209 (Railroad safety enforcement procedures)'),
    'EQ': (['240'], [], 'high', 'legend "Engineer Qualifications" = Part 240 (Qualification and certification of locomotive engineers)'),
    'FCS': (['215'], [], 'high', 'legend "Freight Car Safety Standards" = Part 215 (Railroad freight car safety standards)'),
    'GC': (['234'], [], 'high', 'legend "Grade Crossing Signal Safety" = Part 234 (Grade crossing safety)'),
    'GS': (['223'], [], 'high', 'legend "Safety Glazing Standards" = Part 223 (Safety glazing standards: locomotives, passenger cars and cabooses)'),
    'HMT': (['171', '172', '173', '174', '178', '179', '180'], [], 'medium', 'legend "Hazardous Materials Regulations" = the Hazardous Materials Regulations, 49 CFR Parts 171-180; Parts 175 (aircraft), 176 (vessel) and 177 (highway) are left out because the cases are rail and shipper cases. FRA enforces these parts for rail carriage and shippers; which part a given case rests on is not in the report'),
    'HS': (['228'], ['49 U.S.C. 21103'], 'medium', 'legend "Hours of Service Laws" = the hours of service statute, 49 U.S.C. chapter 211 (21103 and following); Part 228 (Passenger train employee hours of service; recordkeeping and reporting; sleeping quarters) is the matching rule part. The statute governs freight train employees, so Part 228 is a partial match'),
    'HSR': (['228'], [], 'high', 'legend "Hours of Service Recordkeeping" = the recordkeeping and reporting subparts of Part 228'),
    'LI': (['229'], [], 'high', 'legend "Locomotive Safety Standards" = Part 229 (Railroad locomotive safety standards)'),
    'LIS': (['230'], [], 'high', 'legend "Steam Locomotive Safety Standards and Statutes" = Part 230 (Steam locomotive inspection and maintenance standards)'),
    'PEP': (['239'], [], 'high', 'legend "Passenger Train Emergency Preparedness" = Part 239'),
    'PEQ': (['238'], [], 'high', 'legend "Passenger Equipment Safety Standards" = Part 238'),
    'REM': (['221'], [], 'high', 'legend "Rear End Marking Devices" = Part 221'),
    'RMM': (['214'], [], 'medium', 'legend "Roadway Maintenance Machines": a subpart of Part 214 (Railroad workplace safety); the part heading does not name it (section-heading hits in the evidence column)'),
    'ROP': (['218'], [], 'high', 'legend "Railroad Operating Practices" = Part 218. The report legend maps RSP to Part 220 (Railroad communications)'),
    'ROR': (['217'], [], 'high', 'legend "Railroad Operating Rules" = Part 217'),
    'RSP': (['220'], [], 'medium', 'legend "Railroad Communications" (FY2015 to FY2019 and FY2024/25; FY2020 to FY2022 print "Railroad Standards and Procedures") = Part 220 (Railroad communications). The legend name changes between years under one code'),
    'RW': (['214'], [], 'medium', 'legend "Roadway Worker Protection": a subpart of Part 214 (Railroad workplace safety); the part heading does not name it (section-heading hits in the evidence column)'),
    'SA': (['231', '232'], [], 'medium', 'legend "Safety Appliance Statutes" (later "Safety Appliance and Brake Standards and Regulations") = Part 231 (Railroad safety appliance standards) and Part 232 (Brake system safety standards); the safety appliance statutes themselves (49 U.S.C. ch. 203, sections 20301 to 20306 are in the store with text) are not linked: the report does not identify which section of chapter 203 applies'),
    'SI': (['236'], [], 'high', 'legend "Signal Inspection Regulations" (and positive train control, a subpart) = Part 236 (Rules, standards, and instructions governing signal and train control systems)'),
    'TH': (['222'], [], 'high', 'legend "Train Horn/Quiet Zone" = Part 222 (Use of locomotive horns at public highway-rail grade crossings)'),
    'TS': (['213'], [], 'high', 'legend "Track Safety Standards" = Part 213'),
}
EVID_KEYS = {'BW': ('214', 'bridge worker|bridge'), 'RW': ('214', 'roadway worker'), 'RMM': ('214', 'roadway maintenance machine'), 'SI': ('236', 'positive train control'), 'HS': ('228', 'hours of service'), 'HSR': ('228', 'record')}

def mdy(s):
    for f in ('%m/%d/%Y', '%m/%d/%y'):
        try:
            return datetime.datetime.strptime((s or '').strip(), f).date().isoformat()
        except ValueError:
            pass
    return None

def fl(s):
    return float(s) if s not in (None, '') else None

def status_of(comment, poca=None, prca=None):
    c = (comment or '').lower()
    if 'case' in c and 'ter' in c:
        return 'case terminated'
    if 'partial' not in c and 'ermin' in c and (prca == 0) and ((poca or 0) > 0):
        return 'case terminated'
    if 'partial' in c:
        return 'partially terminated'
    if 'ermin' in c or 'terminat' in c:
        return 'violations terminated'
    return ''

def write_csv(path, cols, rows):
    with open(path, 'w', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        w.writerows(rows)
if __name__ == '__main__':
    require_working_root()
    cases = list(csv.DictReader(open(RAW + 'cases.csv')))
    fam_leg = list(csv.DictReader(open(RAW + 'legend_family.csv')))
    resp_leg = list(csv.DictReader(open(RAW + 'legend_respondent.csv')))
    facts = list(csv.DictReader(open(RAW + 'summary_facts.csv')))
    famname = collections.defaultdict(dict)
    for r in fam_leg:
        famname[int(r['fy'])].setdefault(r['code'], r['name'])
    anyfam = {}
    for fy in sorted(famname, reverse=True):
        for c, n in famname[fy].items():
            anyfam.setdefault(c, n)
    respname = collections.defaultdict(dict)
    for r in resp_leg:
        respname[int(r['fy'])].setdefault(r['code'], r['name'])
    ocr_years = {int(k) for k in json.load(open(RAW + 'parse_stats.json')).get('ocr_repairs', {})}

    def resp_of(fy, code):
        code = (code or '').upper()
        if code in respname[fy]:
            return (respname[fy][code], 'legend_same_year')
        for d in sorted(respname, key=lambda y: (y in ocr_years, abs(y - fy))):
            if code in respname[d]:
                return (respname[d][code], f'legend_FY{d}')
        return (None, 'code_only')
    s = lib.store()
    nfam = collections.Counter((c['family'] for c in cases))
    yrs = collections.defaultdict(set)
    for c in cases:
        yrs[c['family']].add(int(c['fy']))
    names_by_code = collections.defaultdict(list)
    for fy in sorted(famname):
        for code, n in famname[fy].items():
            if n not in names_by_code[code]:
                names_by_code[code].append(n)
    maprows = []
    for code in sorted(set(MAP) | set((c['family'] for c in cases))):
        parts, stats, conf, why = MAP.get(code, ([], [], 'none', 'no mapping: ' + ('not in any legend' if code else 'the report prints no family code for this case')))
        heads = []
        for p in parts:
            r = s.execute("select any_value(json_extract_string(attrs,'$.part_head')), count(*) from nodes where kind='cfr_section' and id like ? and json_extract_string(attrs,'$.part')=?", [f'us:cfr:49:{p}.%', p]).fetchone()
            heads.append(f'{r[0]} ({r[1]} sections in the store)' if r[0] else f'Part {p}: not in the store')
        ev = []
        if code in EVID_KEYS:
            p, kw = EVID_KEYS[code]
            h = s.execute("select count(*), min(json_extract_string(attrs,'$.n')) from nodes where kind='cfr_section' and id like ? and json_extract_string(attrs,'$.part')=? and regexp_matches(lower(json_extract_string(attrs,'$.heading')), ?)", [f'us:cfr:49:{p}.%', p, kw]).fetchone()
            ev.append(f'{h[0]} section headings in Part {p} match "{kw}" (first: 49 CFR {h[1]})' if h[0] else f'no section heading in Part {p} matches "{kw}"')
        for st in stats:
            sid = 'us:usc:' + st.replace('49 U.S.C. ', '49:')
            r = s.execute('select count(*), max(case when attrs like \'%"stub":true%\' then 1 else 0 end) from nodes where id=?', [sid]).fetchone()
            ev.append(f'{st}: ' + ('node not in the store' if not r[0] else 'node is a stub without text' if r[1] else 'node with text'))
        maprows.append([
            code,
            ' | '.join(names_by_code.get(code, [])) or '(not in any legend)',
            min(yrs[code]) if code in yrs else '',
            max(yrs[code]) if code in yrs else '',
            nfam.get(code, 0),
            '; '.join((f'49 CFR Part {p}' for p in parts)),
            '; '.join(heads),
            '; '.join(stats),
            'family_code',
            conf,
            why,
            '; '.join(ev),
        ])
    write_csv(str(Path(paths.DOCS) / 'code_maps' / 'fra_family_code_map.csv'), [
        'family_code',
        'legend_names_by_year',
        'first_fy',
        'last_fy',
        'cases',
        'cfr_parts',
        'part_headings_in_store',
        'statutes',
        'basis',
        'confidence',
        'why',
        'evidence_in_store',
    ], maprows)
    con = lib.found()
    con.execute('pragma synchronous=off')
    ref = lib.Ref()
    for t in ('fra_case', 'fra_family_legend', 'fra_respondent_legend', 'fra_family_map', 'fra_case_link', 'fra_report_fact'):
        con.execute(f'drop table if exists {t}')
    con.execute("""create table fra_case(action_id text primary key, fy integer, report_page integer, respondent_code text, respondent_name text, respondent_name_source text,
        case_year integer, case_number text, family_code text, family_name text, case_no text, violations integer, poca real, prca real, settlement real, settlement_date text,
        comment text, termination_status text, respondent_code_source text, rows_paired_by_order integer, dup_in_other_fy integer, individual_case integer)""")
    con.execute('create table fra_family_legend(fy integer, code text, name text)')
    con.execute('create table fra_respondent_legend(fy integer, report_page integer, code text, name text)')
    con.execute('create table fra_family_map(family_code text, cfr_part text, statute text, basis text, confidence text, why text)')
    con.execute('create table fra_case_link(action_id text, family_code text, link_kind text, target text, target_id text, basis text, confidence text)')
    con.execute('create table fra_report_fact(fy integer, report_page integer, section text, subsection text, subject text, entity text, metric text, value real, value_kind text)')
    con.executemany('insert into fra_family_legend values (?,?,?)', [(int(r['fy']), r['code'], r['name']) for r in fam_leg])
    con.executemany('insert into fra_respondent_legend values (?,?,?,?)', [(int(r['fy']), int(r['page']), r['code'], r['name']) for r in resp_leg])
    for code, (parts, stats, conf, why) in MAP.items():
        for p in parts:
            con.execute('insert into fra_family_map values (?,?,?,?,?,?)', (code, f'49 CFR Part {p}', None, 'family_code', conf, why))
        for st in stats:
            con.execute('insert into fra_family_map values (?,?,?,?,?,?)', (code, None, st, 'family_code', conf, why))
    con.executemany('insert into fra_report_fact values (?,?,?,?,?,?,?,?,?)', [(int(f['fy']), int(f['page']), f['section'], f['subsection'], f['subject'], f['entity'], f['metric'], fl(f['value'].replace('$', '').replace(',', '').replace('%', '')), f['kind']) for f in facts])
    dupkey = collections.Counter()
    fys = collections.defaultdict(set)
    for c in cases:
        k = (c['resp'].upper(), c['case_year'], c['case_num'])
        fys[k].add(int(c['fy']))
    st = collections.Counter()
    acts, kinds, chg, flinks, fcases = ([], [], [], [], [])
    seen = set()
    stat_cache = {}
    for c in cases:
        fy = int(c['fy'])
        code = c['resp'].upper()
        indiv = code == 'INDPEN'
        fam = c['family']
        aid = f'fra:enforcement:{fy}:{code}:{c['case_year']}-{c['case_num']}' + (f'({fam})' if fam else '')
        if aid in seen:
            st['duplicate_action_id'] += 1
            continue
        seen.add(aid)
        if indiv:
            name, nsrc = ('Individual (FRA civil penalty case against an individual)', 'indpen_prefix')
            flag = 'yes'
        else:
            name, nsrc = resp_of(fy, code)
            flag = lib.respondent_is_individual(name) if name else 'unknown'
        st['name_' + nsrc.split('_FY')[0]] += 1
        poca, prca, settle = (fl(c['poca']), fl(c['prca']), fl(c['settlement']))
        sd = mdy(c['settle_date'])
        if c['settle_date'] and (not sd):
            st['unparsed_date'] += 1
        status = status_of(c['comment'], poca, prca)
        famnm = famname[fy].get(fam) or anyfam.get(fam) if fam else None
        other = len(fys[code, c['case_year'], c['case_num']] - {fy})
        acts.append((aid, 'FRA', 'safety civil penalty cases closed (annual enforcement report)', f'{fy}:{c['case_no']}', 'Civil penalty case closed (settlement)', {'no': 'organization', 'yes': 'individual', 'unknown': 'unknown'}[flag], name or code, None, None, None, None, None, None, sd, poca, settle, None, f'FRA Annual Enforcement Report FY{fy}, appendix "Safety Cases Closed in FY {fy}", page {c['page']} of the PDF', AS_OF, flag))
        kinds.append((aid, 'administrative', SRC))
        fcases.append((aid, fy, int(c['page']), code, name, nsrc, int(c['case_year']), c['case_num'], fam or None, famnm, c['case_no'], int(c['violations']) if c['violations'] else None, poca, prca, settle, sd, c['comment'] or None, status or None, c['resp_source'], int(c['seq_paired']), other, 1 if indiv else 0))
        parts, stats, conf, why = MAP.get(fam, ([], [], 'none', ''))
        sraw = sid = ssub = sm = craw = cpart = cm = None
        if len(parts) == 1:
            craw = cpart = f'49 CFR Part {parts[0]}'
            cm = 'part_only'
            st['charge_single_part'] += 1
        elif len(parts) > 1:
            cm = 'family_multi_part'
            st['charge_multi_part'] += 1
        elif fam:
            cm = 'family_not_mapped'
            st['charge_family_not_mapped'] += 1
        else:
            cm = 'no_family_code'
            st['charge_no_family_code'] += 1
        for stt in stats:
            if stt not in stat_cache:
                f = C.find(stt)
                r = C.resolve(f[0], ref)
                stat_cache[stt] = (r['raw'], r['id'], r['sub'], r['method'])
            sraw, sid, ssub, sm = stat_cache[stt]
        for p in parts:
            flinks.append((aid, fam, 'cfr_part', f'49 CFR Part {p}', None, 'family_code', conf))
        for stt in stats:
            flinks.append((aid, fam, 'statute', stt, stat_cache[stt][1], 'family_code', conf))
        ctext = f'{fam}: {famnm}' if fam and famnm else fam or None
        disp = status or ('settled' if sd else 'closed')
        ptext = '; '.join((x for x in (f'POCA ${poca:,.0f}' if poca is not None else '', f'PRCA ${prca:,.0f}' if prca is not None else '', f'settlement ${settle:,.0f}' if settle is not None else '', f'{c['violations']} violation(s)' if c['violations'] else '') if x)) or None
        chg.append(('agency_action', None, aid, None, None, TAG, aid, 'cited', 1, sraw, sid, ssub, sm, craw, cpart, None, None, cm, ctext, None, disp, None, None, None, None, ptext, sd, 'settlement_date'))
        st['actions'] += 1
    con.execute('delete from charge where source=?', (TAG,))
    con.execute("delete from agency_action where action_id like 'fra:enforcement:%'")
    con.executemany(lib.INSERT_ACTIONS, acts)
    lib.set_action_kinds(con, kinds)
    con.executemany(lib.INSERT_CHARGES, chg)
    con.executemany('insert into fra_case values (' + ','.join('?' * 22) + ')', fcases)
    con.executemany('insert into fra_case_link values (?,?,?,?,?,?,?)', flinks)
    con.commit()
    q = lambda sql, *a: con.execute(sql, a).fetchone()[0]
    st = dict(st)
    st['agency_action_rows'] = q("select count(*) from agency_action where source_label='FRA'")
    st['charge_rows'] = q('select count(*) from charge where source=?', TAG)
    st['cases_csv_rows'] = len(cases)
    st['cases_with_cfr_part_link'] = q("select count(distinct action_id) from fra_case_link where link_kind='cfr_part'")
    st['cases_with_any_link'] = q('select count(distinct action_id) from fra_case_link')
    st['case_link_rows'] = q('select count(*) from fra_case_link')
    st['respondent_is_individual_yes'] = q("select count(*) from agency_action where source_label='FRA' and respondent_is_individual='yes'")
    json.dump(st, open(ROOT + 'work/load_stats/fra_enforcement_load.json', 'w'), indent=1)
    print(json.dumps(st, indent=1))
