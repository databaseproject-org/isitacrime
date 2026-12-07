"""Parse Federal Railroad Administration case-report pages and their printed citations."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
import os as _os
_RC_ROOT = str(working_root())
import pymupdf
import re
import sys
import json
import os
A = re.compile('^(\\d{4})-?(\\d{1,4})\\(([A-Z]+)\\)$')
A_NOFAM = re.compile('^(\\d{4})-(\\d{1,4})$')
A_SPLIT = re.compile('^(\\d{4})-$')
FAMW = re.compile('^\\(([A-Z]+)\\)$')
TAIL = re.compile('^(\\d{1,4})\\(([A-Z]+)\\)$')
MONEY = re.compile('^\\$[\\d,]+(\\.\\d\\d)?$')
DATE = re.compile('^\\d{1,2}/\\d{1,2}/\\d{4}$')
SRC = _RC_ROOT + '/US/enforcement/agency_actions/raw/fra_enforcement/'
FILES = {
    2010: 'Annual_Enforcement_Report_2010_ocr.pdf',
    2011: 'Annual_Enforcement_Report_2011.pdf',
    2012: 'FRA Annual Enforcement Report FY 2012..pdf',
    2013: 'FRA Annual Enforcement Report FY 2013.pdf',
    2014: "FRA's FY 2014 Enforcement Report.pdf",
    2015: 'Enforcement Report FY 2015.pdf',
    2016: 'Enforcement Report 2016_Final.pdf',
    2017: 'FY 17 Enforcement Report_Final.pdf',
    2018: 'FY 18 Enforcement Report.pdf',
    2019: 'FY 19 Enforcement Report.pdf',
    2020: 'Enforcement Report_FY2020 (with note).pdf',
    2021: 'Enforcement Report_FY2021 (with note).pdf',
    2022: 'Enforcement Report_FY2022 (with note).pdf',
    2023: 'Enforcement Report_FY2023 (with note).pdf',
    2024: 'Federal Railroad Administration Annual Enforcement Report Fiscal Year 2024.pdf',
    2025: 'FY2025 Annual Enforcement Report.pdf',
}
ym = lambda w: (w[1] + w[3]) / 2
OCR_YEARS = {2010}
KNOWN_FAMILIES = set('AD AR BSS BW CC CIS EO EP EQ FCS GC GS HMT HS HSR LI LIS PEP PEQ REF REM RMM ROP ROR RSP RW SA SI TH TS'.split())
OCR_FIXES = {}
_TOKEN_FIXES = {}

def token_fixes(fy):
    if fy not in _TOKEN_FIXES:
        import csv
        p = SRC + 'ocr_corrections.csv'
        _TOKEN_FIXES[fy] = {x['case_no']: x['value'] for x in csv.DictReader(open(p)) if int(x['fy']) == fy and x['field'] == '_token'} if os.path.exists(p) else {}
    return _TOKEN_FIXES[fy]

def fix_ocr_words(ws, fy, count=True):
    c = OCR_FIXES.setdefault(fy, {}) if count else {}

    def n(k):
        c[k] = c.get(k, 0) + 1
    out = []
    ws = sorted(ws, key=lambda w: (round(ym(w)), w[0]))
    tf = token_fixes(fy)
    if tf:
        ws = [list(w[:4]) + [tf.get(w[4], w[4])] + list(w[5:]) for w in ws]
    i = 0
    while i < len(ws):
        w = list(ws[i])
        t = w[4]
        if re.match('^\\d{4}-\\d{1,3}$', t) and i + 1 < len(ws):
            v = ws[i + 1]
            if abs(ym(v) - ym(w)) < 3 and 0 <= v[0] - w[2] < 9 and re.match('^\\d{1,3}\\([A-Z]+\\)$', v[4]):
                w = [w[0], min(w[1], v[1]), v[2], max(w[3], v[3]), t + v[4]] + list(w[5:])
                n('case_number_joined')
                i += 1
                t = w[4]
        t2 = t
        m = re.match('^(\\d{4}-?\\d{1,4})\\s?[({]+([A-Za-z0-9!\\]\\[|}]{1,5}?)[)}\\]]?$', t2)
        if m and (not A.match(t2)):
            fam = re.sub('[1!\\]\\[|]', 'I', m[2].upper()).replace('}', '').replace('0', 'O')
            fam = {'LII': 'LI', 'SII': 'SI'}.get(fam, fam)
            if fam in KNOWN_FAMILIES:
                t2 = f'{m[1]}({fam})'
            else:
                n('family_code_not_repaired')
        if re.match('^[‘’\'`\\"]+[A-Z][A-Z0-9]{1,7}$', t2):
            t2 = re.sub('^[‘’\'`\\"]+', '', t2)
        if re.match('^[A-Z0-9]*[!|][A-Z0-9!|]*$', t2) and len(t2) <= 8 and re.search('[A-Z]', t2):
            t2 = re.sub('[!|]', 'I', t2)
        if re.match('^[S$]{1,2}[\\dOoSl,.]+$', t2) and re.search('\\d', t2) and (not re.match('^\\$[\\d,]+(\\.\\d\\d)?$', t2)):
            t2 = '$' + t2.lstrip('S$').replace('O', '0').replace('o', '0').replace('l', '1').replace('S', '5')
            t2 = re.sub('\\.(\\d{3})(?=\\D|$)', ',\\1', t2)
        m = re.match('^(\\d{1,2})/(\\d{1,2})/(\\d{4})$', t2)
        if m:
            mo, dd, yy = (m[1], m[2], m[3])
            if int(mo) > 12 and mo[0] == '6':
                mo = '0' + mo[1:]
            elif mo == '16':
                mo = '10'
            if yy not in (str(fy - 1), str(fy)) and yy[:3] == str(fy)[:3] and (yy[3] == '6') and (str(fy)[3] == '0'):
                yy = str(fy)
            if (mo, yy) != (m[1], m[3]):
                t2 = f'{mo}/{dd}/{yy}'
        if re.match('^\\d{1,2}/\\d{1,2}/[\\dOo]{4}$', t2) and re.search('[Oo]', t2):
            t2 = t2.replace('O', '0').replace('o', '0')
        if re.match('^\\d{3,4}/\\d{4}$', t2) and len(t2) in (8, 9) and (int(t2[:2]) <= 12):
            t2 = t2[:2] + '/' + t2[2:]
        if t2 != t:
            n('token_repaired')
            w[4] = t2
        out.append(w)
        i += 1
    j = 0
    res = []
    for w in out:
        p = res[-1] if res else None
        if p is not None and re.fullmatch('\\d{1,2}', p[4]) and re.fullmatch('\\d', w[4]) and (abs(ym(p) - ym(w)) < 3) and (0 <= w[0] - p[2] < 3.5):
            p[2], p[4] = (w[2], p[4] + w[4])
            n('digits_joined')
            continue
        res.append(w)
    for k, w in enumerate(res):
        if MONEY.match(w[4]):
            prev = res[k - 1] if k else None
            nxt = res[k + 1] if k + 1 < len(res) else None
            if prev is not None and abs(ym(prev) - ym(w)) < 3 and (prev[4].lower() in ('from', 'to')) or (nxt is not None and abs(ym(nxt) - ym(w)) < 3 and (nxt[4].lower() == 'to')):
                w[4] = 'USD' + w[4][1:]
                n('comment_amount_set_aside')
    return res

def build_anchors(ws):
    used = set()
    anchors = []
    for i, w in enumerate(ws):
        t = w[4]
        m = A.match(t)
        if m:
            anchors.append(dict(x0=w[0], x1=w[2], y0=w[1], y1=w[3], year=m[1], num=m[2], fam=m[3]))
            used.add(i)
            continue
        m = A_SPLIT.match(t)
        if m:
            best = None
            for j, v in enumerate(ws):
                if j in used:
                    continue
                mm = TAIL.match(v[4])
                if mm and 0 < v[1] - w[1] < 25 and (abs(v[0] - w[0]) < 45):
                    if best is None or v[1] < ws[best][1]:
                        best = j
            if best is not None:
                v = ws[best]
                mm = TAIL.match(v[4])
                anchors.append(dict(x0=w[0], x1=w[2], y0=w[1], y1=w[3], year=m[1], num=mm[1], fam=mm[2]))
                used.update([i, best])
            continue
        m = A_NOFAM.match(t)
        if m:
            fam = ''
            hit = None
            for j, v in enumerate(ws):
                if j in used or not FAMW.match(v[4]):
                    continue
                same = abs(ym(v) - ym(w)) < 3 and 0 <= v[0] - w[2] < 8
                below = 0 < v[1] - w[1] < 22 and abs(v[0] - w[0]) < 60
                if same:
                    hit = j
                    break
                if below and (hit is None or v[1] < ws[hit][1]):
                    hit = j
            if hit is not None:
                fam = FAMW.match(ws[hit][4])[1]
                used.add(hit)
            anchors.append(dict(x0=w[0], x1=w[2], y0=w[1], y1=w[3], year=m[1], num=m[2], fam=fam))
            used.add(i)
    return (anchors, used)

def parse(fy):
    d = pymupdf.open(SRC + FILES[fy])
    rows, pagelog = ([], [])
    carry = None
    for pn, p in enumerate(d):
        ws = [list(w) for w in p.get_text('words')]
        if fy in OCR_YEARS:
            ws = fix_ocr_words(ws, fy)
        if sum((1 for w in ws if MONEY.match(w[4]))) < 5:
            continue
        anchors, used = build_anchors(ws)
        if not anchors or not any((DATE.match(w[4]) for w in ws)):
            continue
        anchors.sort(key=lambda a: (a['y0'], a['x0']))
        for a in anchors:
            a['ym'] = (a['y0'] + a['y1']) / 2
        H = p.rect.height
        hdr_bottom = max([w[3] for w in ws if w[4] in ('Comments', 'POCA', 'PRCA') and w[3] < 135] or [0]) if any((w[4] == 'Comments' and w[3] < 135 for w in ws)) else 0
        body_idx = [i for i, w in enumerate(ws) if i not in used and ym(w) >= hdr_bottom and (not (w[1] > H - 45 and re.match('^\\d{1,3}$', w[4]) and (270 < (w[0] + w[2]) / 2 < 340)))]
        B = [ws[i] for i in body_idx]
        xmoney = min([w[0] for w in B if MONEY.match(w[4])] or [9999])
        dts = [w for w in B if DATE.match(w[4])]
        xc = max((w[2] for w in dts)) + 1 if dts else xmoney + 250
        xd = min([w[0] for w in dts] or [9999])
        BARE = re.compile('^\\d{3,7}$|^\\d{1,3}(,\\d{3})+$')
        bare = [w for w in B if BARE.match(w[4]) and xmoney - 3 <= w[0] and (w[2] <= xd - 2)]
        mt = sorted([w for w in B if MONEY.match(w[4])] + bare, key=ym)
        clusters = []
        for w in mt:
            if clusters and abs(ym(w) - clusters[-1]['ym']) <= 3.5:
                c = clusters[-1]
                c['money'].append(w)
                c['ym'] = sum((ym(x) for x in c['money'])) / len(c['money'])
            else:
                clusters.append(dict(ym=ym(w), money=[w], ints=[], dates=[], cwords=[]))
        for w in B:
            t = w[4]
            if not clusters:
                break
            near = min(clusters, key=lambda c: abs(c['ym'] - ym(w)))
            if abs(near['ym'] - ym(w)) <= 3.5:
                if DATE.match(t):
                    near['dates'].append(w)
                elif re.match('^\\d{1,4}$', t) and w[0] < xmoney - 5:
                    near['ints'].append(w)
        for w in B:
            t = w[4]
            if w[0] >= xc - 3 and (not DATE.match(t)) and (not MONEY.match(t)) and clusters:
                above = [c for c in clusters if c['ym'] <= ym(w) + 3]
                (above[-1] if above else clusters[0])['cwords'].append(w)
        if len(clusters) > len(anchors):
            keep = [c for c in clusters if c['ints'] or c['dates']]
            if len(keep) < len(clusters) and len(keep) >= len(anchors):
                clusters = keep
        seq_ok = len(anchors) == len(clusters)
        pairs = []
        if seq_ok:
            pairs = list(zip(anchors, clusters))
        else:
            for a in anchors:
                c = min(clusters, key=lambda c: abs(c['ym'] - a['ym']))
                pairs.append((a, c))
        near_dis = sum((1 for a, c in pairs if abs(a['ym'] - c['ym']) > 4)) if seq_ok else None
        codes = [w for w in B if re.match('^(?=.*[A-Za-z])[A-Za-z0-9]{1,8}$', w[4]) and w[2] < xmoney - 5 and (w[4] not in ('NO', 'OF'))]
        for a in anchors:
            lead = [w for w in codes if abs(ym(w) - a['ym']) <= 4 and w[2] <= a['x0'] + 1]
            trail = [w for w in codes if abs(ym(w) - a['ym']) <= 4 and w[0] >= a['x1'] - 1]
            a['lead'] = max(lead, key=lambda w: w[2])[4] if lead else ''
            a['trail'] = min(trail, key=lambda w: w[0])[4] if trail else ''
        for a, c in pairs:
            if a['lead']:
                a['resp'] = a['lead'].upper()
                src = 'lead'
            elif carry:
                a['resp'] = carry.upper()
                src = 'carry'
            else:
                a['resp'] = ''
                src = 'none'
            a['rsrc'] = src
            if src == 'carry':
                carry = None
            if a['trail']:
                carry = a['trail']
        nmo = [len(c['money']) for c in clusters]
        pagelog.append(dict(fy=fy, page=pn, anchors=len(anchors), clusters=len(clusters), dates=len(dts), seq_ok=seq_ok, nearest_disagree=near_dis, bad_money_clusters=sum((1 for n in nmo if n != 3)), trailing_codes=sum((1 for a in anchors if a['trail']))))
        for a, c in pairs:
            vals = [w[4] for w in sorted(c['money'], key=lambda w: w[0])]
            ints = sorted(c['ints'], key=lambda w: w[0])
            dt = sorted(c['dates'], key=lambda w: w[0])
            cw = sorted(c['cwords'], key=lambda w: (round(w[1] / 2), w[0]))
            rows.append(dict(fy=fy, page=pn, resp=a['resp'], rsrc=a['rsrc'], year=a['year'], num=a['num'], fam=a['fam'], case_no=f'{a['resp']} {a['year']}-{a['num']}' + (f'({a['fam']})' if a['fam'] else ''), viol=ints[0][4] if ints else '', poca=vals[0] if len(vals) > 0 else '', prca=vals[1] if len(vals) > 1 else '', settle=vals[2] if len(vals) > 2 else '', date=dt[0][4] if dt else '', comment=' '.join((w[4] for w in cw)), nmoney=len(vals), seq_ok=seq_ok))
    if fy in OCR_YEARS:
        ocr_second_pass(rows, fy)
        ocr_corrections(rows, fy)
    return (rows, pagelog)
SECOND_OCR = {2010: 'Annual_Enforcement_Report_2010_ocr_psm6.pdf'}

def ocr_second_pass(rows, fy):
    c = OCR_FIXES.setdefault(fy, {})
    if fy not in SECOND_OCR or not os.path.exists(SRC + SECOND_OCR[fy]):
        return
    d = pymupdf.open(SRC + SECOND_OCR[fy])
    pages = {}
    for r in rows:
        if r['fy'] != fy or r['resp'].upper() == 'INDPEN':
            continue
        if r['page'] not in pages:
            pages[r['page']] = fix_ocr_words([list(w) for w in d[r['page']].get_text('words')], fy, count=False)
        ws = pages[r['page']]
        key = f'{r['year']}-{r['num']}' + (f'({r['fam']})' if r['fam'] else '')
        an = [w for w in ws if w[4] == key]
        dig = []
        if len(an) == 1:
            a = an[0]
            money = [w for w in ws if MONEY.match(w[4]) and abs(ym(w) - ym(a)) < 5 and (w[0] > a[2])]
            xm = min((w[0] for w in money)) if money else a[2] + 140
            dig = [w for w in ws if re.fullmatch('\\d{1,3}', w[4]) and abs(ym(w) - ym(a)) < 5 and (a[2] < w[0] < xm)]
        v2 = dig[0][4] if len(dig) == 1 else None
        k = None
        if not r['viol']:
            if v2:
                r['viol'], k = (v2, 'violations_from_second_pass')
            else:
                k = 'violations_left_blank'
        elif v2 and v2 != r['viol']:
            if {v2, r['viol']} == {'1', '4'}:
                r['viol'], k = ('1', 'violations_1_or_4_read_as_1')
            elif v2.startswith(r['viol']) and len(v2) > len(r['viol']):
                r['viol'], k = (v2, 'violations_two_digits_from_second_pass')
            else:
                k = 'violations_passes_disagree_first_kept'
        if k:
            c[k] = c.get(k, 0) + 1

def ocr_corrections(rows, fy):
    import csv
    p = SRC + 'ocr_corrections.csv'
    if not os.path.exists(p):
        return
    c = OCR_FIXES.setdefault(fy, {})
    fix = {(x['case_no'], x['field']): x['value'] for x in csv.DictReader(open(p)) if int(x['fy']) == fy and x['field'] != '_token'}
    for r in rows:
        orig = r['case_no']
        for (cn, fld), v in fix.items():
            if orig == cn and r['fy'] == fy:
                r[fld] = v
                c['cells_corrected_from_the_image'] = c.get('cells_corrected_from_the_image', 0) + 1
if __name__ == '__main__':
    require_working_root()
    allr, allp = ([], [])
    for fy in FILES:
        r, pl = parse(fy)
        allr += r
        allp += pl
    json.dump(allr, open(sys.argv[1], 'w'))
    json.dump(allp, open(sys.argv[2], 'w'))
    print(len(allr))
