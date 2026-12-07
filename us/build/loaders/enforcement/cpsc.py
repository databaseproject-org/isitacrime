"""Load notices of violation from the Consumer Product Safety Commission workbook."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
from us.build.atomic import atomic_open
import os as _os
_RC_ROOT = str(working_root())
import os
import re
import sys
import json
import datetime
import collections
from us.build.loaders.enforcement import common as lib
from us.build.loaders.enforcement import workbook_rows as xlsx_min
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/'
FILE = ROOT + 'raw/cpsc/CPSC-NOV-DATA-2026-10-20.xlsx'
URL = 'https://www.cpsc.gov/Recalls/Violations'
AS_OF = '2026-10-25'

def main():
    con = lib.found()
    con.executescript(Path(__file__).with_name('schema_cpsc.sql').read_text(encoding='utf-8'))
    con.execute('pragma synchronous=off')
    ref = lib.Ref()
    stats = collections.Counter()
    MONTHS = {m: i + 1 for i, m in enumerate(['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december'])}
    _proh = {}

    def prohib(rid, para):
        k = (rid, para)
        if k not in _proh:
            pid, pm, _ = ref.prohibition(rid, para)
            _proh[k] = (pid, pm)
        return _proh[k]

    def nov_date(s):
        s = (s or '').strip()
        m = re.match('^([A-Za-z]+)[,.]?\\s+(\\d{4})$', s)
        if m and m.group(1).lower() in MONTHS:
            return (f'{m.group(2)}-{MONTHS[m.group(1).lower()]:02d}', 'month')
        if re.match('^\\d{5}(\\.\\d+)?$', s):
            return ((datetime.date(1899, 12, 30) + datetime.timedelta(days=int(float(s)))).isoformat(), 'day')
        m = re.match('^(\\d{1,2})/(\\d{1,2})/(\\d{4})$', s)
        if m:
            return (f'{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}', 'day')
        return (None, None)
    CFR = re.compile('16\\s*C\\.?\\s?F\\.?\\s?R\\.?\\s*(?:parts?|§+|sections?)?\\s*', re.I)
    CFRTOK = re.compile('\\s*(?:,|&|and|or|/)?\\s*(?:§+\\s*)?(\\d{3,4}(?:\\.\\d+)?|\\.\\d+)((?:\\s?\\([0-9A-Za-z]+\\))*)', re.I)
    USC = re.compile('(\\d+)\\s*U\\.?\\s?S\\.?\\s?C\\.?\\s*(?:A\\.?)?\\s*§*\\s*', re.I)
    USCTOK = re.compile('\\s*(?:,|&|and|or)?\\s*(?:§+\\s*)?(\\d+[A-Za-z]?(?:\\([0-9A-Za-z]+\\))*)', re.I)

    def parse_cites(cell):
        s = re.sub('\\s+', ' ', (cell or '').replace('?', ' ').replace('\u202f', ' ').replace('–', '-')).strip()
        out = []
        if not s:
            return out
        pos, found = (0, False)
        for m in CFR.finditer(s):
            if m.start() < pos:
                continue
            i, part, first = (m.end(), None, True)
            while True:
                t = CFRTOK.match(s, i)
                if not t or (not first and (not t.group(1))):
                    break
                tok, para = (t.group(1), re.sub('\\s', '', t.group(2) or '') or None)
                if tok.startswith('.'):
                    if not part:
                        break
                    sec = part + tok
                    meth = 'part_inherited_from_prior_cite'
                else:
                    sec = tok
                    part = tok.split('.')[0]
                    meth = None
                out.append(('cfr', '16 CFR ' + tok + (para or ''), part, sec if '.' in sec else None, para, meth))
                i, first = (t.end(), False)
                found = True
            pos = i
        for m in USC.finditer(s):
            title, i, first = (m.group(1), m.end(), True)
            while True:
                t = USCTOK.match(s, i)
                if not t:
                    break
                tail = s[t.end():t.end() + 12]
                out.append(('usc', f'{title} U.S.C. ' + t.group(1), title, t.group(1)))
                i, first = (t.end(), False)
                if re.match('\\s*(?:,|&|and|or)?\\s*\\d+\\s*(?:U\\.?S\\.?C|C\\.?F\\.?R)', s[i:], re.I):
                    break
            found = True
        if re.match('^Sec\\.\\s*1404', s):
            out.append(('vgba', s))
            found = True
        if not found:
            out.append(('other', s))
        return out
    INS = lib.INSERT_CHARGES
    con.execute("delete from charge where source='agency:cpsc'")
    con.execute("delete from agency_action where source_label='CPSC'")
    con.execute('delete from cpsc_nov_detail')
    con.commit()
    acts, dets, rows = ([], [], [])
    it = xlsx_min.rows(FILE, 0)
    hdr_row, header = (0, None)
    for n, r in enumerate(it, start=1):
        r = (r + [None] * 10)[:10]
        if header is None:
            if r[0] == 'NOV Date':
                header = r
                assert r[4] == 'VIO 1 CITATION' and r[6] == 'FIRM NAME', r
            continue
        if not any(r):
            continue
        stats['rows_read'] += 1
        nd, ndk = nov_date(r[0])
        if nd is None:
            stats['date_unparsed'] += 1
        firm = (r[6] or '').strip() or None
        ind = lib.respondent_is_individual(firm)
        stats['respondent_is_individual_' + ind] += 1
        city = r[8] or ''
        m = re.search(',\\s*([A-Z]{2})(?:\\s+\\d{5})?\\s*$', city)
        st = m.group(1) if m else None
        aid = f'cpsc:nov:{n}'
        acts.append((aid, 'CPSC', 'notices of violation (spreadsheet 2026-10-20)', str(n), (r[5] or '').strip() or None, {'no': 'organization', 'yes': 'individual', 'unknown': 'unknown'}[ind], firm, st, None, None, None, None, nd, None, None, None, None, URL, AS_OF, ind))
        dets.append((aid, n, r[0], ndk, r[1], r[2], r[3], r[4], (r[5] or '').strip() or None, (r[9] or '').strip() or None))
        cites = parse_cites(r[4])
        if not cites:
            stats['no_cite_cell'] += 1
            cites = [('none',)]
        seq = 0
        for c in cites:
            seq += 1
            sid = ssub = sm = craw = cpart = rid = cpar = cm = pid = pm = sraw = None
            if c[0] == 'cfr':
                _, craw, part, sec, para, meth = c
                cpart = f'16 CFR Part {int(part)}'
                cpar = para
                if sec is None:
                    cm = 'part_only'
                else:
                    rid, cm = ref.cfr('16', sec)
                    if rid and cm in ('exact', 'suffix_trimmed', 'letter_trimmed'):
                        pid, pm = prohib(rid, para)
                stats['cfr_cite_' + cm] += 1
            elif c[0] == 'usc':
                _, sraw, title, sec = c
                sid, ssub, sm = ref.statute(title, sec)
                if sm == 'prefix_subsection' and '(' not in sec and re.search('[0-9][A-Za-z]$', sec.strip()):
                    sid, ssub, sm = (None, None, 'lettered_section_not_in_store')
                stats['usc_cite_' + sm] += 1
            elif c[0] == 'vgba':
                sraw = c[1]
                mm = re.match('^Sec\\.\\s*1404((?:\\([0-9A-Za-z]+\\))*)', c[1].replace(' ', ''))
                sid, ssub0, sm0 = ref.statute('15', '8003')
                ssub = mm.group(1) or None if mm else None
                sm = 'vgba_sec_1404_to_usc_8003'
                stats['vgba'] += 1
            elif c[0] == 'other':
                sraw, sm = (c[1], 'non_cfr_reference')
                stats['non_cfr_reference'] += 1
            rows.append(('agency_action', None, aid, None, None, 'agency:cpsc', aid if len(cites) == 1 else f'{aid}#{seq}', 'cited', seq, sraw, sid, ssub, sm, craw, cpart, rid, cpar, cm, (r[3] or '').strip() or None, None, None, None, None, None, None, None, nd, 'nov_sent'))
            stats['charge_rows'] += 1
        stats['actions'] += 1
    con.executemany(lib.INSERT_ACTIONS, acts)
    con.executemany('insert into cpsc_nov_detail values (' + ','.join('?' * 10) + ')', dets)
    con.executemany(INS, rows)
    con.commit()
    linked = sum((v for k, v in stats.items() if k in ('cfr_cite_exact', 'cfr_cite_suffix_trimmed', 'cfr_cite_letter_trimmed')))
    stats = dict(stats)
    stats['charge_rows_linked_to_cfr_section_with_text'] = con.execute("select count(*) from charge where source='agency:cpsc' and cfr_method in ('exact','suffix_trimmed','letter_trimmed')").fetchone()[0]
    stats['charge_rows_linked_to_statute_in_store'] = con.execute("select count(*) from charge where source='agency:cpsc' and statute_method in ('exact','paragraph_only_in_store','prefix_subsection')").fetchone()[0]
    stats['actions_with_any_link'] = con.execute("select count(distinct action_id) from charge where source='agency:cpsc' and (cfr_method in ('exact','suffix_trimmed','letter_trimmed') or statute_method in ('exact','paragraph_only_in_store','prefix_subsection'))").fetchone()[0]
    json.dump(stats, atomic_open(ROOT + 'work/load_stats/cpsc_load.json', 'w'), indent=1)
    print(json.dumps(stats, indent=1))
if __name__ == '__main__':
    require_working_root()
    main()
