"""Summarize the years covered by each enforcement source."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import require_working_root
import os
import re
import sys
import collections
from us.build.loaders.enforcement import derived as D
Y0, Y1 = (1900, 2026)
CASE_SRC = {
    'fjc_criminal': 'fjc_criminal',
    'doj_release': 'doj_press_releases',
    'recap_doc': 'courtlistener_recap',
    'pacer_wy': 'pacer_wy',
    'caselaw': 'caselaw',
    'caselaw2': 'caselaw2',
    'caselaw_key': 'caselaw_key',
}

def reg_id(agency, dataset):
    d = (dataset or '').lower()
    if agency == 'EPA':
        return 'epa_air' if 'icis-air' in d else 'epa_rcra' if 'rcra' in d else 'epa_sdwa' if 'sdwa' in d else 'epa_icis_fec'
    if agency == 'SEC' and d.startswith('administrative'):
        return 'sec_admin_proceedings'
    if agency == 'FDA citations':
        return 'fda_dd_citations'
    if agency == 'FDA classifications':
        return 'fda_dd_classifications'
    if agency == 'FDA compliance actions':
        return 'fda_dd_compliance'
    if agency == 'FDA import refusals':
        return 'fda_dd_refusals'
    if agency == 'PHMSA':
        return 'phmsa_hazmat_penalty' if 'hazmat' in d else 'phmsa_pipeline'
    return {
        'BIS': 'bis',
        'CPSC': 'cpsc',
        'DOL OSHA': 'osha',
        'DOL WHD': 'dol_whd',
        'FCC': 'fcc',
        'FERC': 'ferc',
        'FMCSA': 'fmcsa_closed_cases',
        'FRA': 'fra',
        'FSIS': 'fsis',
        'FDIC': 'fdic',
        'FTC': 'ftc',
        'MSHA': 'msha',
        'NHTSA': 'nhtsa',
        'NOAA': 'noaa',
        'NRC': 'nrc',
        'OFAC': 'ofac',
        'SEC': 'sec_litigation',
        'USCG': 'uscg',
        'USDA APHIS': 'aphis',
        'cfpb': 'cfpb',
        'cftc': 'cftc',
        'fincen': 'fincen',
        'frb': 'frb',
        'occ': 'occ',
    }.get(agency, agency)

def main():
    con = D.connect()
    cells = collections.defaultdict(collections.Counter)
    bad = collections.Counter()
    for ag, ds, ym, n in con.execute('select source_label, substr(dataset, 1, 60), substr(opened_date, 1, 7), count(*) from agency_action group by all').fetchall():
        src = '%s / %s' % (ag, ds)
        if ym is None or not re.match('^\\d{4}-\\d{2}$', ym):
            bad[src, 'no or malformed date'] += n
            continue
        y, m = (int(ym[:4]), int(ym[5:]))
        if not Y0 <= y <= Y1 or not 1 <= m <= 12:
            bad[src, 'implausible year %s' % ym[:4]] += n
            continue
        cells[src, reg_id(ag, ds)][y, m] += n
    for s, ym, n in con.execute("select source, substr(date, 1, 7), count(*) from charge where source not like 'agency:%' and source <> 'fjc_criminal' group by all").fetchall():
        if ym is None or not re.match('^\\d{4}-\\d{2}$', ym):
            if ym and re.match('^\\d{4}$', ym):
                cells[s, CASE_SRC.get(s, s)][int(ym), 0] += n
            else:
                bad[s, 'no or malformed date'] += n
            continue
        y, m = (int(ym[:4]), int(ym[5:]))
        if not Y0 <= y <= Y1 or not 1 <= m <= 12:
            bad[s, 'implausible year %s' % ym[:4]] += n
            continue
        cells[s, CASE_SRC.get(s, s)][y, m] += n
    for ty, y, n in con.execute("select case_type, year, count(*) from case_index where case_type <> 'cv' group by all").fetchall():
        if y and Y0 <= y <= Y1:
            cells['fjc_criminal and CourtListener criminal, magistrate and petty-offense cases (case_index, by docket year)', 'fjc_criminal'][int(y), 0] += n
    for fd, n in con.execute("select substr(filedate, 7, 4) || '-' || substr(filedate, 1, 2), count(*) from civil_cases_us_party group by 1").fetchall():
        if fd and re.match('^\\d{4}-\\d{2}$', fd) and (Y0 <= int(fd[:4]) <= Y1):
            cells['fjc_civil (United States as plaintiff, by filing month)', 'fjc_civil'][int(fd[:4]), int(fd[5:])] += n
    reg = {r[0]: r[1:] for r in con.execute('select source_id, period_first, period_last from source_register').fetchall()}

    def win(rid):
        r = reg.get(rid)
        if not r or not r[0] or (not r[1]):
            return None

        def p(s, last):
            m = re.match('^(\\d{4})(?:-(\\d{2}))?', str(s))
            if not m:
                return None
            y = int(m.group(1))
            mo = int(m.group(2)) if m.group(2) else 12 if last else 1
            return (y, mo) if Y0 <= y <= Y1 else None
        a, b = (p(r[0], False), p(r[1], True))
        return (a, b) if a and b else None
    rows = []
    for (src, rid), cnt in sorted(cells.items()):
        yrs = {y for y, m in cnt}
        w = win(rid)
        y_lo = min(yrs | ({w[0][0]} if w else set()))
        y_hi = max(yrs | ({w[1][0]} if w else set()))
        for y in range(y_lo, y_hi + 1):
            ms = {m for yy, m in cnt if yy == y and m}
            yr_only = (y, 0) in cnt
            n = sum((v for (yy, m), v in cnt.items() if yy == y))
            wm = None
            if w:
                lo = max((w[0][0], w[0][1]), (y, 1))
                hi = min((w[1][0], w[1][1]), (y, 12))
                wm = max(0, hi[1] - lo[1] + 1) if lo[0] == y and hi[0] == y and (lo <= hi) else 0
            st = 'data' if n else 'zero_rows_inside_pulled_window' if wm else 'not_pulled'
            rows.append((src, rid, y, None if yr_only and (not ms) else len(ms), n, wm, st))
    con.execute('create or replace table source_coverage(source varchar, register_id varchar, year bigint, months_covered bigint, rows bigint, window_months bigint, status varchar)')
    con.executemany('insert into source_coverage values (?,?,?,?,?,?,?)', rows)
    D.method_def(con, 'source_coverage', [('definition', 'one row per source and year: months_covered = calendar months with at least one row; rows; window_months = months of that year inside the register period; status data, zero_rows_inside_pulled_window or not_pulled. Built by source_coverage.py')])
    con.execute('checkpoint')
    print('coverage rows', len(rows), '| rows with a bad date', sum(bad.values()), 'in', len(bad), 'groups')
if __name__ == '__main__':
    require_working_root()
    main()
