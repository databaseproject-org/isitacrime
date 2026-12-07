"""Build action records from parsed Federal Energy Regulatory Commission listings."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import require_working_root
from us.build.atomic import atomic_open
import json
import re
import sys
import csv
import collections
import os
MON = {'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6, 'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12}
norm = lambda s: re.sub('\\s+', ' ', s.replace('\u202f', ' ').replace('\xa0', ' ').replace('‑', '-').replace('–', '-')).strip()
FPA = {
    '31': '823b',
    '201': '824',
    '202': '824a',
    '203': '824b',
    '204': '824c',
    '205': '824d',
    '206': '824e',
    '207': '824f',
    '208': '824g',
    '210': '824i',
    '211': '824j',
    '212': '824k',
    '213': '824l',
    '214': '824m',
    '215': '824o',
    '216': '824p',
    '220': '824t',
    '222': '824v',
    '301': '825',
    '307': '825f',
    '309': '825h',
    '311': '825j',
    '315': '825n',
    '316': '825o',
    '316A': '825o-1',
}
NGA = {'1': '717', '3': '717b', '4': '717c', '4A': '717c-1', '5': '717d', '7': '717f', '8': '717g', '19': '717r', '20': '717s', '21': '717t'}
NGPA = {'311': '3371', '315': '3375', '316': '3376'}

def pdate(s):
    m = re.search('\\(\\s*([A-Za-z]+)\\.?\\s+(\\d{1,2})\\s*,\\s*(\\d{4})\\s*\\)', s)
    if not m:
        return None
    mo = MON.get(m.group(1)[:3].lower())
    return f'{m.group(3)}-{mo:02d}-{int(m.group(2)):02d}' if mo else None

def money(tok, mult):
    v = float(tok.replace(',', ''))
    return v * (1000000.0 if mult and 'million' in mult.lower() else 1000000000.0 if mult and 'billion' in mult.lower() else 1)

def amounts(text):
    t = norm(text)
    out = collections.Counter()
    for m in re.finditer('\\$\\s?([\\d,]+(?:\\.\\d+)?)(?:\\s*(million|billion))?', t):
        v = money(m.group(1), m.group(2))
        pre = t[max(0, m.start() - 45):m.start()].lower()
        post = t[m.end():m.end() + 40].lower()

        def last(ks):
            return max([pre.rfind(k) for k in ks])
        pk = re.match('\\s*(?:,?\\s*(?:plus|including|inclusive of)\\s+interest,?\\s*)?(?:in\\s+|of\\s+)?(civil penalt|penalt|disgorge|refund|restitution)', post)
        cp, dg, ot = (last(['civil penalt', 'penalty', 'penalties']), last(['disgorge']), last(['restitution', 'payment', 'offset', 'enhancement', 'donation', 'mitigation']))
        best = max([(cp, 'civil_penalty'), (dg, 'disgorgement'), (ot, 'other')], key=lambda x: x[0])
        if pk:
            kind = {'civil penalt': 'civil_penalty', 'penalt': 'civil_penalty', 'disgorge': 'disgorgement', 'refund': 'other', 'restitution': 'other'}[pk.group(1)]
        elif best[0] < 0:
            kind = 'civil_penalty' if re.match('\\s*(civil penalt|penalt)', post) else 'disgorgement' if post.strip().startswith('disgorge') or 'disgorgement' in post[:30] else 'unclassified'
        else:
            kind = best[1]
        if not pk and re.match('\\s*(in |of )?(reliability|compliance)', post) and ('offset' in pre[-25:]):
            kind = 'other'
        out[kind] += v
        out['n_' + kind] += 1
    return out

def tariff_cites(t):
    res = []
    for m in re.finditer('((?:[A-Z][A-Za-z&.\\-]*\\s+){0,4})(Tariff|tariff|OATT|Operating Agreement|Market Rule 1|Business Practice Manual[s]?|Manual \\d+)', t):
        name = norm(m.group(1) + m.group(2))
        name = re.sub('^(?:the|The|of|and|its|their|under|with|by|in|to|a|an)\\s+', '', name)
        name = re.sub('^(?:Commission|Commission’s|Enforcement|FERC|Federal|Energy|Power|Act)\\s+(?=\\S)', '', name) if False else name
        tail = t[m.end():m.end() + 22]
        secs = re.findall('^[,\\s]*(?:[Ss]ections?|§§?|Attachment [A-Z]+)\\s*((?:[IVX]+\\.|\\d)[\\w.()]*(?:\\s*(?:,|and)\\s*(?:\\d[\\w.()]*))*)', tail)
        before = t[max(0, m.start() - 0):m.start()]
        res.append((name, secs[0] if secs else ''))
        pre = t[max(0, m.start() - 60):m.start()]
        mm = re.search('(?:[Ss]ections?|§§?)\\s*(\\d[\\w.()]*)(?:,\\s*[\\w.()]+)*\\s+of\\s+(?:the\\s+)?$', pre)
        if mm and (not secs):
            res[-1] = (name, mm.group(1))
    return res

def cites_from(findings, subj):
    t = norm(findings)
    t = re.sub('(?<=[-§])\\s+(?=\\d)', '', t)
    t = re.sub('(§§?|C\\.F\\.R\\.)\\s*(?:1|l)\\.?\\s*c\\b', '\\1 1c', t)
    t = re.sub('\\b1\\.c\\.(\\d)', '1c.\\1', t)
    t = re.sub('(§§?\\s*\\d{1,3})C\\b', lambda m: m.group(1) + 'c', t)
    cfr, usc, std, tar, other, proc = ([], [], [], [], [], [])
    for m in re.finditer('18\\s*C\\.?F\\.?R\\.?\\s*(?:§§?|[Ss]ections?|Parts?)?\\s*([0-9]{1,3}[a-z]?(?:\\.\\d+[a-z]?)?)((?:\\([a-z0-9]+\\))*)((?:\\s*(?:,|and)\\s*(?:§§?\\s*)?(?:\\([a-z0-9]+\\)|[0-9]{1,3}\\.\\d+[a-z]?(?:\\([a-z0-9]+\\))*))*)', t):
        tok, para, rest = (m.group(1), m.group(2), m.group(3) or '')
        whole = m.group(0)
        part_word = bool(re.search('Parts?\\s', whole[:22]))
        toks = [(tok, para)]
        for r2 in re.finditer('(?:§§?\\s*)?([0-9]{1,3}\\.\\d+[a-z]?)((?:\\([a-z0-9]+\\))*)|(\\([a-z0-9]+\\))', rest):
            if r2.group(1):
                toks.append((r2.group(1), r2.group(2) or ''))
            elif toks and '.' in toks[-1][0]:
                toks.append((toks[-1][0], r2.group(3)))
        for tk, pr in toks:
            tk = tk.lower()
            if tk in ('1b', '385') or tk.startswith('1b'):
                proc.append('18 CFR Part ' + tk)
                continue
            if '.' in tk:
                cfr.append(('18 CFR ' + tk + pr, 'section'))
            else:
                cfr.append(('18 CFR Part ' + tk, 'part'))
    for m in re.finditer('(?<![\\d.])(?:§§?\\s*|[Ss]ections?\\s+)(35\\.41|35\\.10b|35\\.37|284\\.\\d+|1c\\.\\d|358\\.\\d+|366\\.\\d|37\\.\\d+|39\\.\\d+|157\\.\\d+|357\\.\\d+|401\\.\\d+|125\\.\\d+)(?!\\.\\d)((?:\\([a-z0-9]+\\))*)(?:\\s*(?:and|,)\\s*(\\([a-z0-9]+\\)))?', t):
        sec, para = (m.group(1), m.group(2) or '')
        post = t[m.end():m.end() + 70]
        if re.match('(?:\\([a-z0-9]+\\))*\\s*(?:\\(\\w+\\)\\s*)?of\\s+(?:the\\s+)?(?:[A-Z][\\w&.\\-]*[ ,]+){0,5}(?:Tariff|OATT|Operating Agreement|Manual)', post):
            continue
        cfr.append(('18 CFR ' + sec + para, 'section'))
        if m.group(3):
            cfr.append(('18 CFR ' + sec + m.group(3), 'section'))
    for m in re.finditer("(?:Parts?|§)\\s*(1c|33|35|37|125|284|358|366|157|39|40|41)\\b(?:\\s*(?:and|,)\\s*(33|35|37|125|284|358))?[^.]{0,40}(?:Commission’s|Commission\\'s)?\\s*(?:regulations|rules)?", t):
        if re.search('Parts? ', m.group(0)[:6]):
            for g in (m.group(1), m.group(2)):
                if g:
                    cfr.append(('18 CFR Part ' + g, 'part'))
    if re.search('Anti-Manipulation Rule', t) and (not any((c[0].startswith('18 CFR 1c') for c in cfr))):
        cfr.append(('18 CFR Part 1c', 'part'))
    if re.search('(?:§|section|Section)\\s*[1l]\\.?c\\b(?!\\.\\d)', t) and (not any((c[0].startswith('18 CFR 1c') or c[0] == '18 CFR Part 1c' for c in cfr))):
        cfr.append(('18 CFR Part 1c', 'part'))
    for m in re.finditer('(?:§§?|[Ss]ections?)\\s*1c\\.(\\d)', t):
        cfr.append(('18 CFR 1c.' + m.group(1), 'section'))
    for m in re.finditer('(\\d{1,2})\\s*U\\.S\\.C\\.\\s*(?:§§?\\s*)?([0-9]+[a-z]?(?:-\\d+)?)((?:\\([a-z0-9]+\\))*)', t):
        title, sec = (m.group(1), m.group(2))
        ctx = t[max(0, m.start() - 70):m.start()]
        entry = f'{title} U.S.C. {sec}{m.group(3) or ''}'
        (proc if re.search('for review|petition|district court|review', ctx[-40:]) or sec.startswith(('823b', '717r')) else usc).append(entry)
    for m in re.finditer('(?:(?:FPA|Federal Power Act|NGA|Natural Gas Act|NGPA|Natural Gas Policy Act)(?: of 1978)?(?:\\s*\\(\\w+\\))?\\s*(?:\\(§\\s*\\d+\\))?[,]?\\s*(?:section|Section|§)\\s*(\\d+[A-Za-z]?)((?:\\([a-z0-9]+\\))*)|(?:section|Section|§)\\s*(\\d+[A-Za-z]?)((?:\\([a-z0-9]+\\))*)\\s+of\\s+(?:the\\s+)?(FPA|Federal Power Act|NGA|Natural Gas Act|NGPA|Natural Gas Policy Act))', t):
        sec = (m.group(1) or m.group(3)).upper() if m.group(1) or m.group(3) else None
        para = (m.group(2) if m.group(1) else m.group(4)) or ''
        act = m.group(0)
        isg = re.search('NGPA|Natural Gas Policy', act)
        isn = not isg and re.search('NGA|Natural Gas Act', act)
        mp = NGPA if isg else NGA if isn else FPA
        title = '15' if isg or isn else '16'
        if sec in ('31', '19', '20') or sec.startswith('717R'):
            proc.append(f'{('FPA' if title == '16' else 'NGA')} section {sec}{para}: penalty review procedure')
            continue
        if sec not in mp and sec[:-1] in mp and (sec[-1] == 'A') and (sec[:-1] not in ('31',)):
            sec = sec[:-1]
        if sec in mp:
            e = f'{title} U.S.C. {mp[sec]}{para}'
            if re.search('for review|review in', t[m.start():m.end() + 40]) or (sec in ('31', '19', '20') and re.search('review|Court|court', t[m.start():m.end() + 60])):
                proc.append(f'{('FPA' if title == '16' else 'NGA')} section {sec}{para}: review procedure')
            else:
                usc.append(e)
        else:
            other.append(f'{('NGPA' if isg else 'NGA' if isn else 'FPA')} section {sec}{para}')
    ids = sorted(set(re.findall('\\b([A-Z]{3,4}-\\d{3}(?:-\\d+)?)(?:\\b|\\s*R\\d)', t)))
    ids = [i for i in ids if not re.match('(IN|EL|RP|RM|OR|NP|PL)-', i)]
    for i in ids:
        std.append(i)
    if re.search('Reliability Standards?', t) and (not std):
        mm = re.search('(\\d+)\\s+Requirements? of (\\d+)\\s+Reliability Standards?', t)
        std.append(f'{mm.group(1)} Requirements of {mm.group(2)} Reliability Standards (ids not named)' if mm else 'Reliability Standard (id not named)')
    seen = set()
    for name, sec in tariff_cites(t):
        key = (name, sec)
        if key in seen:
            continue
        seen.add(key)
        tar.append(norm(name + (f' section {sec}' if sec else '')).rstrip('.,;'))
    if re.search('Market Behavior Rules?', t):
        other.append('Market Behavior Rule')
    if re.search('Standards of Conduct', t) and (not any((c[0].startswith('18 CFR 358') or c[0] == '18 CFR Part 358' for c in cfr))):
        other.append('Standards of Conduct (Part 358 not cited)')
    dedupe = lambda xs: list(dict.fromkeys(xs))
    return (dedupe(cfr), dedupe(usc), dedupe(std), dedupe(tar), dedupe(other), dedupe(proc))

def main():
    W = sys.argv[1]
    full = [r for r in json.load(open(W + '/ferc_rows.json')) if 'last updated' not in r[0]]
    r26 = [r for r in json.load(open(W + '/ferc2026_rows.json')) if 'Total Civil Penalties assessed' not in r[0]]
    acts = {}
    order = []

    def add(r, src):
        subj = norm(r[0])
        subj_d = re.sub('(?<=-)\\s+(?=\\d)', '', subj)
        dk = re.findall('\\b((?:IN|EL|OR|RP|RM|NP|PL|ER|CP)\\d{2}-\\d+-\\d{3}|P-\\d+-\\d{3})\\b', subj_d)
        oc = re.findall('(\\d{2,3})\\s*FERC\\s*¶\\s*(61,\\d{3})\\s*\\(([^)]*)\\)', subj_d.replace('\u202f', ' '))
        cites = [f'{a} FERC ¶ {b}' for a, b, c in oc]
        name0 = re.split(',?\\s+Docket Nos?\\.|,\\s+(?:Order|\\d{2,3} FERC)|\\s+\\d{2,3} FERC|\\s+Docket', subj_d)[0].strip(' ,;')
        if len(name0) < 3:
            return
        key = dk[0] if dk else cites[0] + ' | ' + name0[:40] if cites else name0[:60]
        d = pdate(subj_d.replace('\u202f', ' ').replace(' ,', ','))
        if not d and oc:
            d = pdate('(' + oc[-1][2] + ')')
        name = re.split(',?\\s+Docket Nos?\\.|,\\s+(?:Order|\\d{2,3} FERC)|\\s+\\d{2,3} FERC|\\s+Docket', subj_d)[0].strip(' ,;')
        rec = dict(key=key, docket=dk[0] if dk else None, subject=name, order_cites=cites, date=d, sanctions=norm(r[1]), findings=norm(r[2]), src=[src])
        if key in acts:
            o = acts[key]
            o['src'].append(src)
            if src == 'full' and o['src'][0] == 'full':
                o['merged_rows'] = o.get('merged_rows', 1) + 1
                if d and o['date'] and (d > o['date']):
                    o['closed_date'] = d
                    o['sanctions'] = rec['sanctions']
                    o['findings'] = o['findings'] + ' || ' + rec['findings']
                else:
                    o['findings'] = o['findings'] + ' || ' + rec['findings']
                o['order_cites'] = list(dict.fromkeys(o['order_cites'] + cites))
        else:
            acts[key] = rec
            order.append(key)
    for r in full:
        add(r, 'full')
    n_full = len(order)
    in_full = set(order)
    for r in r26:
        add(r, 'y2026')
    only26 = [k for k in order if k not in in_full]
    rows = []
    allc = []
    for k in order:
        a = acts[k]
        cfr, usc, std, tar, other, proc = cites_from(a['findings'] + ' ' + a['sanctions'], a['subject'])
        a.update(cfr=cfr, usc=usc, std=std, tariff=tar, other=other, proc=proc)
        am = amounts(a['sanctions'])
        sn = a['sanctions'].lower()
        clean = am['n_civil_penalty'] == 1 and sum((v for kk, v in am.items() if kk.startswith('n_'))) == 1 and (not re.search('disgorge|offset|refund|restitution|propos', sn))
        a['civil_penalty_clean'] = am['civil_penalty'] if clean else None
        a['civil_penalty'] = am['civil_penalty'] or None
        a['disgorgement'] = am['disgorgement'] or None
        a['other_payment'] = am['other'] or None
        a['unclassified'] = am['unclassified'] or None
        for c, kind in cfr:
            allc.append((k, c, 'cfr_' + kind, 'findings text'))
        for u in usc:
            allc.append((k, u, 'statute', 'findings text'))
        for s in std:
            allc.append((k, s, 'reliability_standard', 'findings text'))
        for t in tar:
            allc.append((k, t, 'tariff', 'findings text'))
        for o in other:
            allc.append((k, o, 'other_text', 'findings text'))
        for p in proc:
            allc.append((k, p, 'procedure_not_a_charge', 'findings text'))
    json.dump(dict(order=order, acts=acts, n_full=n_full, only26=only26, n26=len(r26)), atomic_open(W + '/ferc_actions.json', 'w'), indent=1, default=str)
    with atomic_open(W + '/ferc_cites.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['action_key', 'cite_text', 'basis', 'source'])
        w.writerows(allc)
    with atomic_open(W + '/ferc_parsed_actions.jsonl', 'w') as f:
        for k in order:
            a = acts[k]
            cites = [c for c, kd in a['cfr']] + a['usc'] + ['NERC Reliability Standard ' + s for s in a['std']] + a['tariff'] + a['other']
            bases = ['cfr_' + kd for c, kd in a['cfr']] + ['statute'] * len(a['usc']) + ['reliability_standard'] * len(a['std']) + ['tariff'] * len(a['tariff']) + ['other_text'] * len(a['other'])
            aid = 'ferc:civil_penalty:' + re.sub('[^A-Za-z0-9.-]+', '_', k)
            f.write(json.dumps(dict(action_id=aid, agency='FERC', dataset='civil penalty actions', native_id=k, action_type='Civil penalty order (stipulation and consent agreement, order assessing penalty or order approving settlement)', kind='administrative', respondent=a['subject'], date=a['date'], date_kind='order_date', closed_date=a.get('closed_date'), penalty_proposed=None, penalty_assessed=a['civil_penalty_clean'], penalty_paid=None, url='https://www.ferc.gov/alphabetical-list-civil-penalty-actions', state=None, docket_raw=a['docket'], cites=cites, bases=bases, charge_text=a['sanctions'][:300])) + '\n')
    print(len(order), 'actions;', n_full, 'from full list;', len(r26), 'rows in 2026 file;', len(only26), 'only in 2026 file:', only26)
if __name__ == '__main__':
    require_working_root()
    main()
