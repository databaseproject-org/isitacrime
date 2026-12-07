"""Load Mine Safety and Health Administration violations and penalties from the agency bulk archives."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
from us.build.atomic import atomic_open
import os as _os
_RC_ROOT = str(working_root())
import csv
import re
import os
import json
import zipfile
import datetime
import collections
from us.build.loaders.enforcement import common as lib
RTYPE = {'no': 'organization', 'yes': 'individual', 'unknown': 'unknown'}
csv.field_size_limit(10 ** 8)
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/'
RAW = ROOT + 'raw/msha/'
X = RAW + 'x/'

def main():
    for z, f in (('Violations', 'Violations.txt'), ('AssessedViolations', 'AssessedViolations.txt'), ('CivilPenaltyDocketsDecisions', 'CivilPenaltyDocketsDecisions.txt'), ('Mines', 'Mines.txt')):
        if not os.path.exists(X + f):
            with zipfile.ZipFile(RAW + z + '.zip') as zf:
                zf.extract(f, X)
    con = lib.found()
    con.executescript(Path(__file__).with_name('schema_msha_epa_fmcsa.sql').read_text(encoding='utf-8'))
    con.execute('pragma synchronous=off')
    ref = lib.Ref()
    stats = collections.Counter()

    def rd(name, cols):
        with open(X + name, encoding='latin-1', newline='') as fh:
            for r in csv.DictReader(fh, delimiter='|'):
                yield {c: (r.get(c) or '').strip() for c in cols}

    def mdy(s):
        for f in ('%m/%d/%Y', '%m/%d/%y'):
            try:
                return datetime.datetime.strptime(s, f).date().isoformat()
            except ValueError:
                pass
        return None

    def num(s):
        try:
            return float(s.replace(',', '').replace('$', ''))
        except ValueError:
            return None
    con.execute("delete from charge where source='agency:msha'")
    con.execute("delete from agency_action where source_label='MSHA'")
    con.execute('delete from msha_detail')
    con.commit()
    mines = {r['MINE_ID']: r['STATE'] for r in rd('Mines.txt', ('MINE_ID', 'STATE'))}
    assessed = {}
    for r in rd('AssessedViolations.txt', ('VIOLATION_NO', 'ASSESS_CASE_NO', 'ASSESS_TYPE_CD', 'ASSESS_CASE_STATUS_CD', 'ASSESS_CASE_STATUS_DT', 'PROPOSED_PENALTY_AMT', 'CURRENT_ASSESSMENT_AMT', 'PAID_PROPOSED_PENALTY_AMT', 'CFR_STANDARD_CD')):
        assessed[r['VIOLATION_NO']] = (r['ASSESS_CASE_NO'], r['ASSESS_TYPE_CD'], r['ASSESS_CASE_STATUS_CD'], mdy(r['ASSESS_CASE_STATUS_DT']), num(r['PROPOSED_PENALTY_AMT']), num(r['CURRENT_ASSESSMENT_AMT']), num(r['PAID_PROPOSED_PENALTY_AMT']), r['CFR_STANDARD_CD'])
    dockets = {}
    for r in rd('CivilPenaltyDocketsDecisions.txt', ('VIOLATION_NO', 'DECISION_TYPE_CODE', 'DECISION_DT', 'ORIGINAL_PENALTY_AMT', 'DECISION_PENALTY_AMT')):
        d = mdy(r['DECISION_DT']) or ''
        cur = dockets.get(r['VIOLATION_NO'])
        n = cur[4] + 1 if cur else 1
        if cur is None or d >= cur[3]:
            dockets[r['VIOLATION_NO']] = (r['DECISION_TYPE_CODE'] or None, num(r['ORIGINAL_PENALTY_AMT']), num(r['DECISION_PENALTY_AMT']), d, n)
        else:
            dockets[r['VIOLATION_NO']] = cur[:4] + (n,)
    print('lookups', len(mines), len(assessed), len(dockets), flush=True)

    def mine_act(sec):
        m = re.match('^(\\d{3})((?:\\([0-9A-Za-z]+\\))*)', sec.replace(' ', ''))
        if not m:
            return (None, None, 'unparsed')
        n = int(m.group(1))
        if 101 <= n <= 120:
            u = 710 + n
        elif 301 <= n <= 318:
            u = 560 + n
        else:
            return (None, m.group(2) or None, 'mine_act_section_not_mapped')
        i, sub, meth = ref.statute('30', str(u))
        return (i, m.group(2) or None, 'mine_act_section_to_usc:' + meth)
    SEC = re.compile('^(\\d+[a-z]?\\.\\d+[a-z]?(?:-\\d+)?)((?:\\([0-9A-Za-z]+\\))*)(.*)$')
    _cite_cache = {}
    _proh_cache = {}

    def prohib(rid, para):
        k = (rid, para)
        if k not in _proh_cache:
            pid, pm, _ = ref.prohibition(rid, para)
            _proh_cache[k] = (pid, pm)
        return _proh_cache[k]

    def cites(ps):
        if ps in _cite_cache:
            return _cite_cache[ps]
        out = []
        s = ps.replace(' ', '')
        if not s:
            _cite_cache[ps] = out
            return out
        parts = [s]
        m = re.match('^(\\d+)\\.5001(\\([a-z]\\))?', s)
        if m and ('5005' in s or '/5' in s or '(a/5)' in s):
            parts = [f'{m.group(1)}.5001{m.group(2) or ''}', f'{m.group(1)}.5005']
        elif '/' in s:
            a, b = s.split('/', 1)
            part = a.split('.')[0]
            parts = [a, part + b if b.startswith('.') else b]
        for p in parts:
            mm = SEC.match(p)
            if not mm:
                out.append((ps, None, None, None, 'unparsed'))
                continue
            sec, para, tail = (mm.group(1), mm.group(2) or None, mm.group(3))
            rid, meth = ref.cfr('30', sec)
            if meth == 'constructed_not_in_store':
                base = re.match('^(\\d+[a-z]?\\.\\d+[a-z]?)', sec).group(1)
                rid2, meth2 = ref.cfr('30', base)
                if meth2 in ('exact', 'stub_in_store'):
                    rid, meth = (rid2, meth2 + '_tail_dropped')
                    tail = tail or sec[len(base):]
            elif tail:
                meth = meth + '_tail_dropped'
            out.append((ps if len(parts) == 1 else p, rid, '30 CFR Part ' + sec.split('.')[0], para, meth))
        _cite_cache[ps] = out
        return out
    V_COLS = ('VIOLATION_NO', 'VIOLATOR_ID', 'VIOLATOR_NAME', 'VIOLATOR_TYPE_CD', 'MINE_ID', 'MINE_TYPE', 'COAL_METAL_IND', 'VIOLATION_ISSUE_DT', 'TERMINATION_DT', 'SIG_SUB', 'SECTION_OF_ACT_1', 'PART_SECTION', 'CIT_ORD_SAFE', 'LIKELIHOOD', 'INJ_ILLNESS', 'NO_AFFECTED', 'NEGLIGENCE', 'PROPOSED_PENALTY', 'AMOUNT_DUE', 'AMOUNT_PAID', 'LAST_ACTION_CD', 'DOCKET_NO', 'CONTESTED_IND')
    INS = lib.INSERT_CHARGES
    URL = 'https://arlweb.msha.gov/OpenGovernmentData/DataSets/Violations.zip'
    acts, dets, rows = ([], [], [])
    seen = set()

    def flush():
        con.executemany(lib.INSERT_ACTIONS, acts)
        con.executemany('insert into msha_detail values (' + ','.join('?' * 25) + ')', dets)
        con.executemany(INS, rows)
        acts.clear()
        dets.clear()
        rows.clear()
    for r in rd('Violations.txt', V_COLS):
        no = r['VIOLATION_NO']
        stats['rows_read'] += 1
        if no in seen:
            stats['duplicate_violation_no_skipped'] += 1
            continue
        seen.add(no)
        aid = f'msha:violation:{no}'
        a = assessed.get(no)
        dk = dockets.get(no)
        vp, vd, vpd = (num(r['PROPOSED_PENALTY']), num(r['AMOUNT_DUE']), num(r['AMOUNT_PAID']))
        if a:
            prop, cur, paid = (a[4] if a[4] is not None else vp, a[5] if a[5] is not None else vd, a[6] if a[6] is not None else vpd)
            stats['with_assessed_row'] += 1
            if a[4] is not None and vp is not None and (abs(a[4] - vp) > 0.005):
                stats['proposed_disagrees_between_files'] += 1
            if a[6] is not None and vpd is not None and (abs(a[6] - vpd) > 0.005):
                stats['paid_disagrees_between_files'] += 1
        else:
            prop, cur, paid = (vp, vd, vpd)
        if dk:
            stats['with_docket_decision_row'] += 1
        nm = (r['VIOLATOR_NAME'] or '').strip() or None
        ind = lib.respondent_is_individual(nm)
        stats['respondent_is_individual_' + ind] += 1
        acts.append((aid, 'MSHA', 'violations (full files, 2026-10-16)', no, r['CIT_ORD_SAFE'] or None, RTYPE[ind], nm, mines.get(r['MINE_ID']) or None, None, r['DOCKET_NO'] or None, None, 'review_commission_docket_not_linked' if r['DOCKET_NO'] else None, mdy(r['VIOLATION_ISSUE_DT']), mdy(r['TERMINATION_DT']), prop, cur, paid, URL, '2026-10-16', ind))
        dets.append((aid, r['MINE_ID'] or None, mines.get(r['MINE_ID']) or None, r['MINE_TYPE'] or None, r['COAL_METAL_IND'] or None, r['VIOLATOR_ID'] or None, r['VIOLATOR_TYPE_CD'] or None, r['SIG_SUB'] or None, r['NEGLIGENCE'] or None, r['LIKELIHOOD'] or None, r['INJ_ILLNESS'] or None, int(r['NO_AFFECTED']) if r['NO_AFFECTED'].isdigit() else None, r['SECTION_OF_ACT_1'] or None, a[0] if a else None, a[1] if a else None, a[2] if a else None, a[3] if a else None, a[4] if a else None, a[5] if a else None, a[6] if a else None, dk[0] if dk else None, dk[1] if dk else None, dk[2] if dk else None, dk[4] if dk else None, 1 if r['CONTESTED_IND'] == 'Y' else 0))
        sid, ssub, sm = mine_act(r['SECTION_OF_ACT_1']) if r['SECTION_OF_ACT_1'] else (None, None, None)
        text = f'{('significant and substantial; ' if r['SIG_SUB'] == 'Y' else '')}negligence {r['NEGLIGENCE'] or 'n/a'}'
        cl = cites(r['PART_SECTION'])
        if not cl:
            cl = [(None, None, None, None, None)]
            stats['violations_without_cfr_cite'] += 1
        for k, (raw, rid, part, para, cm) in enumerate(cl):
            pid, pm = prohib(rid, para) if rid else (None, None)
            rows.append(('agency_action', None, aid, None, None, 'agency:msha', aid if len(cl) == 1 else f'{aid}#{k}', 'cited', k + 1, 'Mine Act ' + r['SECTION_OF_ACT_1'] if r['SECTION_OF_ACT_1'] else None, sid, ssub, sm, raw, part, rid, para, cm, text, None, r['LAST_ACTION_CD'] or None, None, None, None, None, None, mdy(r['VIOLATION_ISSUE_DT']), 'issued'))
            stats['charge_rows'] += 1
        stats['actions'] += 1
        if len(acts) >= 100000:
            flush()
            print('loaded', stats['actions'], flush=True)
    flush()
    con.commit()
    stats = dict(stats)
    stats['paid_note'] = 'penalties from the Assessed file where present, else the Violations file'
    json.dump(stats, atomic_open(ROOT + 'work/load_stats/msha_load.json', 'w'), indent=1)
    print(stats)
if __name__ == '__main__':
    require_working_root()
    main()
