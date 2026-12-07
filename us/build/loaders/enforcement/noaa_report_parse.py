"""Parse civil administrative actions from fisheries enforcement report text."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import require_working_root
from us.build.atomic import atomic_open
import re
import sys
import json
import os
import collections
REGIONS = {'ALASKA', 'NORTHEAST', 'PACIFIC ISLANDS', 'SOUTHEAST', 'WEST COAST', 'NORTHWEST', 'SOUTHWEST', 'GREATER ATLANTIC', 'NATIONAL', 'HEADQUARTERS', 'SOUTH ATLANTIC', 'WESTERN PACIFIC'}
CASE = '[A-Z]{2,6}\\d{4,8}[A-Z]?'
ENTRY = re.compile('^\\s*(\\d{1,3})\\.\\s*(' + CASE + '(?:\\s*(?:,|and|&)\\s*' + CASE + ')*)\\s*[;,\\u2013\\u2014-]\\s*(.*)$')
MONTHS = 'January February March April May June July August September October November December'.split()

def clean(l):
    return l.replace('\u200b', '').replace('\xa0', ' ').replace('‑', '-').strip()

def parse_file(path):
    raw = [clean(l) for l in open(path).read().split('\n')]
    lines = []
    for l in raw:
        if lines and re.match('^\\d{1,3}\\.$', lines[-1]) and l:
            lines[-1] = lines[-1] + ' ' + l
        elif lines and lines[-1] == '' and False:
            lines.append(l)
        else:
            lines.append(l)
    full = ' '.join(lines)
    m = re.search('Cases Charged in ((?:' + '|'.join(MONTHS) + ')(?: and (?:' + '|'.join(MONTHS) + '))? \\d{4})', full)
    period = m.group(1) if m else None
    stage = None
    region = None
    skip_foot = False
    ents = []
    cur = None
    for l in lines:
        if not l:
            continue
        if re.match('^Cases Charged in ', l) or (re.match('^Charged Cases\\s*\\d?$', l) and (not stage)):
            stage = 'charged'
            cur = None
            continue
        if re.match('^(Resolved|Settled and Resolved|Settled|Otherwise Resolved)\\b.*Cases?.*Before', l) or re.match('^Resolved Cases', l):
            stage = 'resolved'
            cur = None
            continue
        u = re.sub('\\d+$', '', l).strip()
        if u in REGIONS:
            region = u
            cur = None
            if stage is None:
                stage = 'charged'
            continue
        if re.match('^\\d{1,2}$', l):
            if skip_foot:
                skip_foot = False
            continue
        if skip_foot:
            continue
        if re.match('^\\d{1,2}\\s+[A-Z]', l) and (not ENTRY.match(l)) and (int(re.match('^(\\d{1,2})', l).group(1)) <= 12):
            skip_foot = True
            continue
        if l.startswith('None.'):
            continue
        m = ENTRY.match(l)
        if m:
            cur = dict(n=int(m.group(1)), case=m.group(2), region=region, stage=stage, period=period, text=m.group(3), file=os.path.basename(path))
            ents.append(cur)
        elif cur is not None and stage:
            cur['text'] += ' ' + l
    if period is None:
        mm = re.search('(' + '|'.join(MONTHS) + ')[-_ ]+(\\d{4})', os.path.basename(path))
        period = mm.group(1) + ' ' + mm.group(2) if mm else None
        for e in ents:
            e['period'] = period
    out = []
    for e in ents:
        cs = re.findall(CASE, e['case'])
        for c in cs:
            x = dict(e)
            x['case'] = c
            x['case_group'] = e['case'] if len(cs) > 1 else None
            out.append(x)
    return (period, out)
STATUTES = [
    ('Magnuson[ -]+Stevens(?: Fishery(?: Conservation and Management)?)?(?: Act)?|Magnuson-Stevens Act', 'Magnuson-Stevens Act'),
    ('Endangered Species(?: Act)?', 'Endangered Species Act'),
    ('Marine Mammal Protection Act', 'Marine Mammal Protection Act'),
    ('National Marine Sanctuar(?:y|ies) Act', 'National Marine Sanctuaries Act'),
    ('Northern Pacific Halibut Act|(?<!Pacific )Halibut Act', 'Northern Pacific Halibut Act'),
    ('Atlantic Coastal Fisheries Cooperative Management Act', 'Atlantic Coastal Fisheries Cooperative Management Act'),
    ('Atlantic Striped Bass Conservation Act', 'Atlantic Striped Bass Conservation Act'),
    ('Lacey Act', 'Lacey Act'),
    ('Land Remote Sensing Policy Act', 'Land Remote Sensing Policy Act'),
    ('Western and Central Pacific Fisheries Convention Implementation Act', 'Western and Central Pacific Fisheries Convention Implementation Act'),
    ('Antarctic (?:Living )?Marine Living Resources Convention Act|Antarctic Marine Living Resources Convention Act|Antarctic Living Marine Resources Convention Act', 'Antarctic Marine Living Resources Convention Act'),
    ('Atlantic Tunas Convention Act', 'Atlantic Tunas Convention Act'),
    ('High Seas Fishing Compliance Act', 'High Seas Fishing Compliance Act'),
    ('Tuna Conventions Act', 'Tuna Conventions Act'),
    ('National and Commercial Space Programs Act', 'National and Commercial Space Programs Act'),
    ('Frank Lobiondo Coast Guard Authorization Act', 'Frank LoBiondo Coast Guard Authorization Act'),
]

def money(s):
    return float(s.replace(',', ''))

def enrich(e):
    t = re.sub('\\s+', ' ', e['text']).strip()
    t = re.sub('(\\$[\\d,]+)\\.(\\d)(?!\\d)', '\\1', t)
    t = re.sub('(?<=[a-z\\)])(\\d)(?=\\s|$)', '', t) if False else t
    e['text'] = t
    m = re.match('(.*?)\\s+[–—\\-]+\\s+(.*)$', t)
    if m and len(m.group(1)) < 70 and ('charged' not in m.group(1)):
        e['vessel'], rest = (m.group(1).strip(), m.group(2))
    else:
        e['vessel'], rest = ('', t)
    e['body'] = rest
    mm = re.match('(.*?)\\s+(?:was|were)\\s+charged\\b', rest)
    e['respondent_text'] = mm.group(1) if mm else ''
    after = rest[mm.end():] if mm else rest
    ms = re.match('\\s*(?:jointly and severally\\s+)?(?:under|with|for)\\b(.*)$', after)
    stat = []
    for rx, nm in STATUTES:
        if re.search(rx, after):
            stat.append(nm)
    e['statutes'] = stat
    cut = re.split('\\.\\s+(?:An?\\s+(?:\\$[\\d,]+(?:\\.\\d\\d)?\\s+)?(?:NOVA|Written Warning|NOPS)|The (?:NOVA|case)|Both|No\\b)|\\.\\s+\\[See', after)[0]
    cm = None
    for rx, nm in STATUTES:
        for mt in re.finditer(rx, cut):
            cm = mt if cm is None or mt.end() > cm.end() else cm
    conduct = cut[cm.end():] if cm else cut
    conduct = re.sub('^\\s*(?:Act\\s*)?(?:,?\\s*(?:and|&)\\s*)?(?:the\\s+)?', '', conduct)
    conduct = re.sub('^[\\)\\s]*(?:with|for|by|when)\\s+', '', re.sub('^[\\)\\s,]+', '', conduct.strip()))
    e['conduct'] = conduct.strip(' .,;')
    nova = re.findall('\\$([\\d,]+(?:\\.\\d\\d)?)\\s+NOVA', t)
    e['nova_amounts'] = [money(x) for x in nova]
    e['nova'] = e['nova_amounts'][0] if e['nova_amounts'] else None
    sm = re.findall('settle[sd]?(?: for| with[^.$]{0,40}for)?(?: a total of)? \\$([\\d,]+(?:\\.\\d\\d)?)', t)
    e['settlement'] = money(sm[-1]) if sm else None
    am = re.search('amended to assess \\$([\\d,]+(?:\\.\\d\\d)?)', t)
    e['amended'] = money(am.group(1)) if am else None
    if sm or re.search('\\bsettled\\b', t):
        e['outcome'] = 'settled'
    elif re.search('default', t):
        e['outcome'] = 'default_final_decision'
    elif re.search('dismiss|withdrawn|rescinded|exculpatory', t, re.I):
        e['outcome'] = 'dismissed_or_withdrawn'
    elif re.search('paid in full', t):
        e['outcome'] = 'paid'
    elif re.search('returned to', t):
        e['outcome'] = 'returned_to_OLE'
    else:
        e['outcome'] = 'no_resolution_stated' if e['stage'] == 'resolved' else 'open'
    e['written_warning'] = bool(re.search('Written Warning', t))
    e['nops'] = bool(re.search('\\bNOPS\\b|Notice of Permit Sanction', t))
    e['paid_in_full'] = bool(re.search('paid in full', t))
    e['dismissed'] = bool(re.search('dismiss|withdrawn|rescinded|closed without', t, re.I))
    e['referred'] = bool(re.search('refer', t, re.I))
    return e
if __name__ == '__main__':
    require_working_root()
    d, out, flist = sys.argv[1:4]
    names = [l.strip() for l in open(flist) if l.strip()]
    allents, perfile = ([], {})
    for n in names:
        per, ents = parse_file(os.path.join(d, n))
        perfile[n] = dict(period=per, entries=len(ents))
        allents += [enrich(e) for e in ents]
    json.dump(dict(files=perfile, entries=allents), atomic_open(out, 'w'), indent=0)
    print(len(allents), 'entries from', len(names), 'files')
