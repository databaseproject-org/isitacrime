"""Extract hazardous materials orders and citations from transportation agency reports."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
from us.build.atomic import atomic_open, atomic_copy
import os as _os
_RC_ROOT = str(working_root())
import os
import re
import sys
import csv
import json
import glob
import shutil
import hashlib
import collections
import fitz
from us.build.loaders.enforcement import hazmat_cites as H
SRC = sys.argv[1] if len(sys.argv) > 1 else _RC_ROOT + '/US/enforcement/agency_actions/raw/phmsa_hazmat_penalty/pdf'
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/raw/phmsa_hazmat_penalty/'
LABEL = re.compile('(Case|Ticket)\\s*#\\s*:?\\s*([0-9A-Za-z\\-]+)')
LOC = re.compile('^(.*?),?\\s+([A-Z]{2})\\s*$')
STATES = set('AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY PR GU VI AS MP'.split())
YEARS = range(2017, 2024)

def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as fh:
        for b in iter(lambda: fh.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()

def bands(page):
    rules = []
    for x in page.get_drawings():
        r = x['rect']
        if r.height < 2.5 and r.width > 30 and (40 < r.y0 < 760):
            rules.append((round(r.y0 + r.height / 2, 1), r.x0, r.x1))
    if not rules:
        return (None, None)
    merged = []
    for y in sorted({y for y, _, _ in rules}):
        if not merged or y - merged[-1] > 1.5:
            merged.append(y)
    xs = sorted({round(x0) for y, x0, x1 in rules if abs(y - merged[0]) < 2})
    return (merged, xs)

def col_of(x, xs):
    c = 0
    for i, b in enumerate(xs):
        if x >= b - 2:
            c = i
    return c

def lines_of(ws):
    ws = sorted(ws, key=lambda w: (round(w[1]), w[0]))
    lines, cy = ([], None)
    for w in ws:
        if cy is None or abs(w[1] - cy) > 3:
            lines.append([])
            cy = w[1]
        lines[-1].append(w)
    return [' '.join((x[4] for x in sorted(l, key=lambda w: w[0]))) for l in lines]

def parse_pdf(path, year):
    d = fitz.open(path)
    recs, cur = ([], None)
    intro = d[0].get_text()
    for pno, page in enumerate(d):
        ys, xs = bands(page)
        if not ys or len(xs) < 4:
            continue
        xs = xs[:4]
        words = [w for w in page.get_text('words') if w[1] < 715]
        edges = ys + [715]
        for bi in range(len(edges) - 1):
            y0, y1 = (edges[bi], edges[bi + 1])
            ws = [w for w in words if y0 - 0.5 <= (w[1] + w[3]) / 2 < y1]
            if not ws:
                continue
            cols = [[], [], [], []]
            for w in ws:
                cols[min(col_of(w[0], xs), 3)].append(w)
            txt = [lines_of(c) for c in cols]
            if txt[0] and txt[0][0].startswith('Company'):
                continue
            m = LABEL.search(' '.join(txt[0]))
            if m:
                cur = {
                    'year': year,
                    'page': pno + 1,
                    'kind': m.group(1).lower(),
                    'number': m.group(2),
                    'col0': txt[0],
                    'summary': ' '.join(txt[1]),
                    'cites': ' '.join(txt[2]),
                    'amount': ' '.join(txt[3]),
                    'parts': 1,
                }
                recs.append(cur)
            elif cur is not None:
                cur['col0'] += txt[0]
                cur['summary'] += ' ' + ' '.join(txt[1])
                cur['cites'] += ' ' + ' '.join(txt[2])
                cur['amount'] += ' ' + ' '.join(txt[3])
                cur['parts'] += 1
    return (recs, intro)

def money(s):
    m = re.findall('\\$\\s*([\\d,]+(?:\\.\\d+)?)', s) or re.findall('^\\s*([\\d,]+(?:\\.\\d+)?)\\s*$', s)
    return float(m[0].replace(',', '')) if m else None

def build(R):
    st = collections.Counter()
    seen, acts, cases, others = ({}, [], [], [])
    ids = set()
    for r in R:
        txt0 = '\n'.join(r['col0'])
        mm = re.search('(Case|Ticket)\\s*#', txt0)
        pre = [l for l in (txt0[:mm.start()] if mm else txt0).split('\n') if l.strip()]
        name, loc, state = (' '.join(pre).strip(), None, None)
        if pre:
            k = len(pre) - 1
            if re.fullmatch('[A-Z]{2}', pre[k].strip()) and pre[k].strip() in STATES and (k >= 1):
                k -= 1
            cand = ' '.join(pre[k:]).strip()
            m = LOC.match(cand)
            if m and m.group(2) in STATES and (',' in cand):
                loc, state = (cand, m.group(2))
                name = ' '.join(pre[:k]).strip()
        name = re.sub('\\s+', ' ', name)
        amt = money(r['amount'])
        key = (r['year'], r['number'], re.sub('[^a-z0-9]', '', name.lower()), amt)
        if key in seen:
            st['exact_duplicate_row_dropped'] += 1
            cases.append({'year': r['year'], 'number': r['number'], 'company': name, 'dup_of': seen[key]})
            continue
        aid = f'phmsa:hazmat_penalty:{r['year']}:{r['number']}'
        if aid in ids:
            aid += ':' + hashlib.sha1((name.lower() + '|' + (loc or '')).encode()).hexdigest()[:6]
            st['same_number_different_company'] += 1
        ids.add(aid)
        seen[key] = aid
        cfr, oth = H.expand(r['cites'])
        cm = re.match('(\\d{2})(T?)-(\\d{4})-([A-Z]+)-([A-Z]+)', r['number'])
        acts.append({
            'action_id': aid,
            'agency': 'PHMSA',
            'dataset': 'hazmat annual civil penalty report',
            'native_id': f'{r['year']}:{r['number']}',
            'action_type': 'Ticket' if r['kind'] == 'ticket' else 'Case',
            'kind': 'administrative',
            'respondent': name or None,
            'date': f'{r['year']}-12-31',
            'date_kind': 'closed_in_calendar_year',
            'closed_date': None,
            'penalty_proposed': None,
            'penalty_assessed': None,
            'penalty_paid': amt,
            'url': f'https://www.phmsa.dot.gov/enforcement-documents/{r['year']}-Annual-Civil-Penalty-Report.pdf',
            'state': state,
            'cites': list(cfr) + [t for t, b in oth],
            'charge_text': re.sub('\\s+', ' ', r['summary']).strip() or None,
            'charge_disposition': 'closed, penalty collected',
        })
        for t, b in oth:
            others.append({'action_id': aid, 'cite_text': t, 'basis': b})
        cases.append({
            'year': r['year'],
            'page': r['page'],
            'action_id': aid,
            'number': r['number'],
            'kind': r['kind'],
            'company': name,
            'location': loc,
            'state': state,
            'opened_yy': cm.group(1) if cm else None,
            'type_code': cm.group(4) if cm else None,
            'region_code': cm.group(5) if cm else None,
            'penalty_collected': amt,
            'cites_as_printed': re.sub('\\s+', ' ', r['cites']).strip(),
            'n_cfr_cites': len(cfr),
            'n_other_cites': len(oth),
        })
        st['actions'] += 1
        st['cfr_cites'] += len(cfr)
        st['other_cites'] += len(oth)
        st['no_cite'] += not cfr and (not oth)
        st['no_amount'] += amt is None
    return (acts, cases, others, st)

def intro_facts(intro):
    t = re.sub('\\s+', ' ', intro)
    m = re.search('(\\d[\\d,]*) enforcement cases and (\\d[\\d,]*) tickets', t)
    d = re.search('collection of \\$([\\d,]+(?:\\.\\d+)?)', t)
    return (int(m.group(1).replace(',', '')), int(m.group(2).replace(',', '')), float(d.group(1).replace(',', ''))) if m and d else (None, None, None)

def orders_list(src, root):
    out = []
    for f in ('HazMat Enforcement Actions Search _ PHMSA.pdf', 'HazMat Enforcement Actions Search _ PHMSA_2.pdf'):
        p = f'{src}/{f}'
        if not os.path.exists(p):
            p = f'{root}orders_list/{f}'
        if not os.path.exists(p):
            continue
        os.makedirs(root + 'orders_list', exist_ok=True)
        if os.path.abspath(p) != os.path.abspath(f'{root}orders_list/{f}'):
            atomic_copy(shutil.copyfile, p, f'{root}orders_list/{f}')
        lines = '\n'.join((pg.get_text() for pg in fitz.open(p))).split('\n')
        typ = None
        for i, l in enumerate(lines):
            if l.strip() in ('Compromise Orders', 'Final Orders', 'Decisions on Appeal', 'Consent Orders', 'Orders of Compromise', 'Notices of Probable Violation'):
                typ = l.strip()
            if re.fullmatch('\\d{2}T?-\\d{3,4}(?:-[A-Z0-9]+){0,3}', l.strip()) and i + 1 < len(lines) and re.fullmatch('\\d{2}/\\d{2}/\\d{4}', lines[i + 1].strip()):
                out.append({'case_number': l.strip(), 'order_date': lines[i + 1].strip(), 'order_type': typ, 'file': f})
    return out
if __name__ == '__main__':
    require_working_root()
    os.makedirs(ROOT + 'pdf', exist_ok=True)
    files = {}
    for y in YEARS:
        g = [f for f in glob.glob(f'{SRC}/{y}-*ivil-*enalty-*eport.pdf')] or [f for f in glob.glob(f'{ROOT}pdf/{y}-*.pdf')]
        files[y] = g[0]
    with atomic_open(ROOT + 'MANIFEST.tsv', 'w') as m:
        m.write('path\tbytes\tsha256\tcopied\tsource\n')
        for y, f in files.items():
            dst = ROOT + 'pdf/' + os.path.basename(f)
            if os.path.abspath(f) != os.path.abspath(dst):
                atomic_copy(shutil.copyfile, f, dst)
            m.write(f'{dst}\t{os.path.getsize(dst)}\t{sha(dst)}\t2026-10-26\tPHMSA hazmat annual civil penalty report {y} Agency download\n')
    R, tie = ([], [])
    for y, f in files.items():
        recs, intro = parse_pdf(ROOT + 'pdf/' + os.path.basename(f), y)
        R += recs
        tie.append((y, intro_facts(intro), recs))
    with atomic_open(ROOT + 'rows.jsonl', 'w') as fh:
        for r in R:
            fh.write(json.dumps(r) + '\n')
    acts, cases, others, st = build(R)
    with atomic_open(ROOT + 'parsed_actions.jsonl', 'w') as fh:
        for a in acts:
            fh.write(json.dumps(a) + '\n')
    keys = sorted({k for c in cases for k in c})
    with atomic_open(ROOT + 'hazmat_case.csv', 'w', newline='') as fh:
        w = csv.DictWriter(fh, keys)
        w.writeheader()
        w.writerows(cases)
    with atomic_open(ROOT + 'hazmat_cite_other.csv', 'w', newline='') as fh:
        w = csv.DictWriter(fh, ['action_id', 'cite_text', 'basis'])
        w.writeheader()
        w.writerows(others)
    by = collections.defaultdict(list)
    for r in R:
        r['amt'] = money(r['amount'])
    with atomic_open(ROOT + 'tie_out.csv', 'w', newline='') as fh:
        w = csv.writer(fh)
        w.writerow([
            'year',
            'report_says_cases',
            'report_says_tickets',
            'report_says_collected',
            'rows_cases',
            'rows_tickets',
            'rows_collected',
            'cases_diff',
            'tickets_diff',
            'collected_diff',
        ])
        for y, (c, t, d), recs in tie:
            rc = sum((1 for r in recs if r['kind'] == 'case'))
            rt = sum((1 for r in recs if r['kind'] == 'ticket'))
            rd = round(sum((money(r['amount']) or 0 for r in recs)), 2)
            w.writerow([
                y,
                c,
                t,
                d,
                rc,
                rt,
                rd,
                rc - c if c is not None else '',
                rt - t if t is not None else '',
                round(rd - d, 2) if d is not None else '',
            ])
    ol = orders_list(SRC, ROOT)
    nums = {r['number'] for r in R}
    with atomic_open(ROOT + 'orders_list.csv', 'w', newline='') as fh:
        w = csv.DictWriter(fh, ['case_number', 'order_date', 'order_type', 'file', 'in_annual_reports'])
        w.writeheader()
        for o in ol:
            o['in_annual_reports'] = int(o['case_number'] in nums)
            w.writerow(o)
    st['orders_list_rows'] = len(ol)
    st['orders_list_in_annual_reports'] = sum((1 for o in ol if o['in_annual_reports']))
    json.dump(dict(st), atomic_open(ROOT + 'parse_stats.json', 'w'), indent=1)
    print(dict(st))
