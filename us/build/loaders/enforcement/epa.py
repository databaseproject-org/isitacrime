"""Load Environmental Protection Agency enforcement cases from its bulk downloads."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
from us.build.atomic import atomic_open
import os as _os
_RC_ROOT = str(working_root())
import csv
import re
import json
import collections
import zipfile
import os
import datetime
from us.build.loaders.enforcement import common as lib
from us.build.loaders.enforcement import epa_crosswalk as epa_xw
RTYPE = {'no': 'organization', 'yes': 'individual', 'unknown': 'unknown'}
NO_ORDER_OUTCOMES = {'Withdrawn by Region/State', 'EPA Did Not Pursue', 'Voluntarily Dismissed After Filing', 'Withdrawn By EPA HQ', 'Dismissed By Tribunal', 'Withdrawn: Deferred To State', 'EPA HQ Declined To Refer', 'Litigated, Lost', 'DOJ Declined'}

def admin_type(outcome):
    if (outcome or '') in NO_ORDER_OUTCOMES:
        return 'administrative (formal): closed with no order'
    if re.search('With Pen(?:alty)?', outcome or ''):
        return 'administrative (formal): penalty outcome'
    return 'administrative (formal)'
csv.field_size_limit(10 ** 8)
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/'
RAW = ROOT + 'raw/epa/'
X = RAW + 'x/'
NEED = ('CASE_ENFORCEMENTS', 'CASE_LAW_SECTIONS', 'CASE_PENALTIES', 'CASE_ENFORCEMENT_CONCLUSIONS', 'CASE_MILESTONES', 'CASE_REGIONAL_DOCKETS', 'CASE_FACILITIES')

def main():
    for n in NEED:
        if not os.path.exists(X + n + '.csv'):
            with zipfile.ZipFile(RAW + 'case_downloads.zip') as zf:
                zf.extract(n + '.csv', X)
    con = lib.found()
    con.executescript(Path(__file__).with_name('schema_msha_epa_fmcsa.sql').read_text(encoding='utf-8'))
    con.execute('pragma synchronous=off')
    ref = lib.Ref()
    st = collections.Counter()

    def rd(name, cols):
        with open(X + name + '.csv', encoding='latin-1', newline='') as fh:
            for r in csv.DictReader(fh):
                yield {c: (r.get(c) or '').strip() for c in cols}

    def mdy(s):
        for f in ('%m/%d/%Y', '%m/%d/%y'):
            try:
                d = datetime.datetime.strptime(s, f).date().isoformat()
                return d if d >= '1930' else None
            except ValueError:
                pass
        return None

    def num(s):
        try:
            return float(s.replace(',', ''))
        except ValueError:
            return None
    con.execute("delete from charge where source='agency:epa'")
    con.execute("delete from agency_action where source_label='EPA'")
    con.execute('delete from epa_case_detail')
    con.execute('delete from epa_law_section_crosswalk')
    con.commit()
    pen = {r['ACTIVITY_ID']: r for r in rd('CASE_PENALTIES', ('ACTIVITY_ID', 'FED_PENALTY', 'ST_LCL_PENALTY', 'TOTAL_SEP', 'COMPLIANCE_ACTION_COST', 'FEDERAL_COST_RECOVERY_AMT', 'STATE_LOCAL_COST_RECOVERY_AMT', 'PENALTY_COLLECTED_AMT'))}
    regdock = {}
    for r in rd('CASE_REGIONAL_DOCKETS', ('ACTIVITY_ID', 'REGIONAL_DOCKET_NMBR')):
        regdock.setdefault(r['ACTIVITY_ID'], r['REGIONAL_DOCKET_NMBR'])
    prim = collections.defaultdict(collections.Counter)
    for r in rd('CASE_ENFORCEMENT_CONCLUSIONS', ('ACTIVITY_ID', 'PRIMARY_LAW')):
        if r['PRIMARY_LAW']:
            prim[r['ACTIVITY_ID']][r['PRIMARY_LAW']] += 1
    ms = collections.defaultdict(dict)
    for r in rd('CASE_MILESTONES', ('ACTIVITY_ID', 'SUB_ACTIVITY_TYPE_CODE', 'ACTUAL_DATE')):
        c, d = (r['SUB_ACTIVITY_TYPE_CODE'], mdy(r['ACTUAL_DATE']))
        if d and c in ('DOJ', 'CMF', 'CPOA', 'CONCJ', 'CLSA', 'CLOSE', 'FOE', 'CAFO'):
            cur = ms[r['ACTIVITY_ID']].get(c)
            ms[r['ACTIVITY_ID']][c] = d if cur is None else min(cur, d) if c in ('DOJ', 'CMF', 'CPOA') else max(cur, d)
    fstates = collections.defaultdict(set)
    for r in rd('CASE_FACILITIES', ('ACTIVITY_ID', 'STATE_CODE')):
        if len(r['STATE_CODE']) == 2:
            fstates[r['ACTIVITY_ID']].add(r['STATE_CODE'].upper())
    laws = collections.defaultdict(list)
    for r in rd('CASE_LAW_SECTIONS', ('ACTIVITY_ID', 'RANK_ORDER', 'STATUTE_CODE', 'LAW_SECTION_CODE', 'LAW_SECTION_DESC')):
        laws[r['ACTIVITY_ID']].append(r)
    print('side tables', len(pen), len(regdock), len(prim), len(ms), len(laws), flush=True)
    keys = lib.Keys(con)
    idx = collections.defaultdict(list)
    for uid, court, office, ct, y, n in con.execute("select case_uid, court, office, case_type, year, num from case_index where case_type='cv'"):
        idx[y, n].append((uid, court, office))
    filed = {u: f for u, f in con.execute('select case_uid, filedate from civil_cases_us_party where case_uid is not null')}
    STATE_OK = lambda court, state: court != 'nmid' and court[:2].upper() == state
    _EMBED = re.compile('\\d{1,2}:\\d{2,4}\\s?-?\\s?cv\\s?-?\\s?\\d{1,6}', re.I)

    def docket_text(raw):
        if lib.docket_parse(raw):
            return raw
        m = _EMBED.search(raw or '')
        return m.group(0).replace(' ', '') if m else raw

    def kind_of(raw):
        if not raw or raw.strip('. ') == '' or raw.upper().startswith('NOT ASSIGNED') or (raw.upper() in ('N/A', 'NONE', 'UNKNOWN')):
            return 'none'
        if lib.docket_parse(docket_text(raw)):
            return 'court_docket'
        if re.match('^\\d{1,3}-\\d+(-\\d+)*(/\\d+)?[A-Za-z]?$', raw):
            return 'doj_matter_number'
        return 'other'

    def link(raw, states):
        p = lib.docket_parse(docket_text(raw))
        if not p:
            return (None, None, 'not_a_court_docket')
        off, y, t, n = p
        if t != 'cv':
            return (None, None, 'not_a_civil_docket')
        cands = idx.get((y, n), [])
        if not cands:
            return (None, None, 'docket_not_in_index')
        if not states:
            return (None, None, 'no_court_identified')
        c2 = [c for c in cands if any((STATE_OK(c[1], x) for x in states))]
        if off and len(c2) > 1:
            c2 = [c for c in c2 if str(c[2]).strip() == off.lstrip('0') or str(c[2]).strip() == off] or c2
        if not c2:
            return (None, None, 'docket_not_in_state')
        if len(c2) > 1:
            return (None, None, 'ambiguous_court_or_office')
        return (c2[0][0], c2[0][1], 'docket_number_state_unique')
    INS = lib.INSERT_CHARGES_CODE
    URL = 'https://echo.epa.gov/files/echodownloads/case_downloads.zip'
    acts, dets, rows = ([], [], [])
    xw = {}
    date_check = collections.Counter()
    for r in rd('CASE_ENFORCEMENTS', ('ACTIVITY_ID', 'ACTIVITY_NAME', 'STATE_CODE', 'REGION_CODE', 'FISCAL_YEAR', 'CASE_NUMBER', 'ACTIVITY_TYPE_CODE', 'ACTIVITY_STATUS_DESC', 'ACTIVITY_STATUS_DATE', 'LEAD', 'CASE_STATUS_DATE', 'DOJ_DOCKET_NMBR', 'ENF_OUTCOME_DESC', 'TOTAL_PENALTY_ASSESSED_AMT')):
        aid_n = r['ACTIVITY_ID']
        aid = f'epa:icis:{aid_n}'
        t = r['ACTIVITY_TYPE_CODE']
        st['actions'] += 1
        st['judicial' if t == 'JDC' else 'administrative'] += 1
        nm = (r['ACTIVITY_NAME'] or '').strip() or None
        ind = lib.respondent_is_individual(nm)
        st['respondent_is_individual_' + ind] += 1
        p = pen.get(aid_n, {})
        fed, stl, sep = (num(p.get('FED_PENALTY', '')), num(p.get('ST_LCL_PENALTY', '')), num(p.get('TOTAL_SEP', '')))
        cac, fcr, scr, coll = (num(p.get('COMPLIANCE_ACTION_COST', '')), num(p.get('FEDERAL_COST_RECOVERY_AMT', '')), num(p.get('STATE_LOCAL_COST_RECOVERY_AMT', '')), num(p.get('PENALTY_COLLECTED_AMT', '')))
        tot = num(r['TOTAL_PENALTY_ASSESSED_AMT'])
        if fed is not None and tot is not None:
            st['fed_penalty_equals_total_assessed' if abs(fed - tot) < 0.5 else 'fed_penalty_differs_from_total_assessed'] += 1
        m = ms.get(aid_n, {})
        raw = r['DOJ_DOCKET_NMBR']
        kind = kind_of(raw)
        st['docket_kind_' + kind + ('_judicial' if t == 'JDC' else '_admin')] += 1
        uid = court = None
        if kind == 'court_docket':
            uid, court, lm = link(raw, fstates.get(aid_n, frozenset()) | ({r['STATE_CODE'].upper()} if r['STATE_CODE'] else frozenset()))
            st['link_' + lm + ('_judicial' if t == 'JDC' else '_admin')] += 1
            if uid:
                cf = filed.get(uid)
                fm = mdy(cf) if cf else None
                cm = m.get('CMF') or m.get('DOJ')
                if fm and cm:
                    d = abs((datetime.date.fromisoformat(fm) - datetime.date.fromisoformat(cm)).days)
                    date_check['within_1y' if d <= 365 else 'over_1y'] += 1
                    if d > 365:
                        uid, court, lm = (None, None, 'docket_date_disagrees')
                else:
                    date_check['no_date_to_compare'] += 1
        elif kind == 'doj_matter_number':
            lm = 'doj_matter_number_not_a_court_docket'
        elif kind == 'none':
            lm = None
        else:
            lm = 'unrecognized_docket_format'
        primary = prim[aid_n].most_common(1)[0][0] if prim.get(aid_n) else None
        opened = m.get('CMF') or m.get('CPOA') or m.get('DOJ')
        closed = m.get('CONCJ') or m.get('CLSA') or m.get('CLOSE') or m.get('FOE') or m.get('CAFO')
        assessed = fed if fed is not None else tot
        acts.append((aid, 'EPA', 'ICIS-FE&C case downloads (file dated 2026-10-17)', r['CASE_NUMBER'], 'judicial' if t == 'JDC' else admin_type(r['ENF_OUTCOME_DESC']), RTYPE[ind], nm, r['STATE_CODE'] or (next(iter(fstates[aid_n])) if len(fstates.get(aid_n, ())) == 1 else None), court, raw if kind != 'none' else None, uid, lm if kind != 'none' else None, opened, closed, None, assessed, coll, URL, '2026-10-17', ind))
        dets.append((aid, aid_n, r['CASE_NUMBER'], t, int(r['FISCAL_YEAR']) if r['FISCAL_YEAR'].isdigit() else None, r['REGION_CODE'] or None, r['LEAD'] or None, r['ACTIVITY_STATUS_DESC'] or None, mdy(r['ACTIVITY_STATUS_DATE']), r['ENF_OUTCOME_DESC'] or None, raw if kind != 'none' else None, kind, regdock.get(aid_n), fed, stl, sep, cac, fcr, scr, coll, tot, len(laws.get(aid_n, [])), primary, m.get('DOJ'), m.get('CMF') or m.get('CPOA'), closed))
        for lw in sorted(laws.get(aid_n, []), key=lambda x: int(x['RANK_ORDER']) if x['RANK_ORDER'].isdigit() else 99):
            stc, code = (lw['STATUTE_CODE'], lw['LAW_SECTION_CODE'])
            parts = epa_xw.resolve(stc, code)
            for k, pr in enumerate(parts):
                sid = sm = cp = cm = rule_code = None
                sraw = f'{stc} {code}'
                if pr['usc_title']:
                    sid, sm = epa_xw.lookup(ref, pr['usc_title'], pr['usc_section'])
                elif pr['cfr_part']:
                    cp, cm, sraw, rule_code = (pr['cfr_part'], 'part_only', None, sraw)
                elif pr['rule'] == 'not_a_section':
                    cm, sraw, rule_code = ('epa_label_not_a_section', None, sraw)
                else:
                    sm = 'epa_section_not_mapped'
                rows.append(('agency_action', None, aid, None, None, 'agency:epa', f'{aid}#{lw['RANK_ORDER']}.{k}', 'cited', int(lw['RANK_ORDER']) if lw['RANK_ORDER'].isdigit() else None, sraw, sid, pr['usc_sub'], sm, code if cp else None, cp, None, None, cm, lw['LAW_SECTION_DESC'] or None, None, r['ENF_OUTCOME_DESC'] or r['ACTIVITY_STATUS_DESC'] or None, t, None, None, None, None, mdy(r['CASE_STATUS_DATE']), 'case_status', rule_code))
                st['charge_rows'] += 1
                st['charge_rows_resolved_to_store_text'] += sm == 'exact'
            key = (stc, code)
            x = xw.setdefault(key, [lw['LAW_SECTION_DESC'], [], [], [], [], [], 0])
            if x[6] == 0:
                for pr in parts:
                    if pr['usc_title']:
                        sid2, sm2 = epa_xw.lookup(ref, pr['usc_title'], pr['usc_section'])
                        x[1].append(pr['usc_title'])
                        x[2].append(pr['usc_section'])
                        x[3].append(pr['usc_sub'] or '')
                        x[4].append(sid2 + ':' + sm2)
                        x[5].append(pr['rule'])
                    else:
                        x[1].append('')
                        x[2].append('')
                        x[3].append('')
                        x[4].append((pr['cfr_part'] or '') + ':' + (pr['note'] or pr['rule']))
                        x[5].append(pr['rule'])
            x[6] += 1
        if len(acts) >= 20000:
            con.executemany(lib.INSERT_ACTIONS, acts)
            con.executemany('insert into epa_case_detail values (' + ','.join('?' * 26) + ')', dets)
            con.executemany(INS, rows)
            acts.clear()
            dets.clear()
            rows.clear()
    con.executemany(lib.INSERT_ACTIONS, acts)
    con.executemany('insert into epa_case_detail values (' + ','.join('?' * 26) + ')', dets)
    con.executemany(INS, rows)
    con.executemany('insert into epa_law_section_crosswalk values (?,?,?,?,?,?,?,?,?,?)', [(k[0], k[1], v[0], ';'.join(v[1]), ';'.join(v[2]), ';'.join(v[3]), ';'.join((a.rsplit(':', 1)[0] for a in v[4])), ';'.join((a.rsplit(':', 1)[-1] for a in v[4])), ';'.join(v[5]), v[6]) for k, v in xw.items()])
    con.commit()
    st = dict(st)
    st['date_check_linked_filed_vs_epa_complaint_date'] = dict(date_check)
    with atomic_open(ROOT + 'work/load_stats/epa_load.json', 'w') as fh:
        json.dump(st, fh, indent=1)
    print(json.dumps(st, indent=1))
if __name__ == '__main__':
    require_working_root()
    main()
