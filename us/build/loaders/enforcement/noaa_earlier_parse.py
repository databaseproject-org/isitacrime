"""Parse older fisheries enforcement reports from extracted text."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import require_working_root
from us.build.atomic import atomic_open
import importlib.util
import glob
import os
import re
import sys
import json
import collections
HERE = os.path.dirname(os.path.abspath(__file__))
from us.build.loaders.enforcement import noaa_report_parse as np3
np3.STATUTES += [
    ('Shark Finning Prohibition Act', 'Shark Finning Prohibition Act'),
    ('Pacific Salmon Treaty Act', 'Pacific Salmon Treaty Act'),
    ('Sea Turtle Conservation|Sea Turtle', 'Sea Turtle Conservation (ESA regulations)'),
    ('Northern Mariana Islands|Fish and Wildlife Act', 'Fish and Wildlife Act'),
    ('American Fisheries Act', 'American Fisheries Act'),
    ('Shore Protection Act|Ocean Dumping Act|Marine Protection, Research,? and Sanctuaries Act', 'Marine Protection, Research and Sanctuaries Act'),
    ('Whaling Convention Act', 'Whaling Convention Act'),
    ('Fur Seal Act', 'Fur Seal Act'),
    ('Pacific Whiting Act|Whiting Act', 'Pacific Whiting Act'),
    ('Tuna Convention', 'Tuna Conventions Act'),
    ('Dolphin Protection Consumer Information Act', 'Dolphin Protection Consumer Information Act'),
    ('\\bMMPA\\b', 'Marine Mammal Protection Act'),
    ('\\bESA\\b', 'Endangered Species Act'),
    ('\\bWCPFC\\b', 'Western and Central Pacific Fisheries Convention Implementation Act'),
    ('\\bNMSA\\b', 'National Marine Sanctuaries Act'),
    ('\\bMSA\\b|\\bMSFCMA\\b', 'Magnuson-Stevens Act'),
]
CASE = np3.CASE
SEP = '[;,–—‐‑-]'
ENTRY = re.compile('^\\s*(\\d{1,3})\\.\\s*(' + CASE + '(?:\\s*(?:,|and|&|/)\\s*' + CASE + ')*)\\s*(?:' + SEP + '+\\s*)?(.*)$')
HDR = re.compile('^\\s*(Page \\d+ of \\d+|(?:January|February|March|April|May|June|July|August|September|October|November|December)(?: \\d{1,2},)? \\d{4})\\s*$')
SETTLE = re.compile('^\\s*(Settled Cases?|Negotiated Settlement Agreements?|Settlement Agreements? Executed|Agreed Disposition or Settlement Agreement|Settlement Agreement|Settled (?:and Resolved )?Cases? Charged Before.*|Settlements?|Resolved Cases.*Before.*|Settled and Resolved Cases.*)\\s*\\d?\\s*$', re.I)
REG = {
    'alaska': 'ALASKA',
    'northeast': 'NORTHEAST',
    'northwest': 'NORTHWEST',
    'pacific islands': 'PACIFIC ISLANDS',
    'southeast': 'SOUTHEAST',
    'southwest': 'SOUTHWEST',
    'west coast': 'WEST COAST',
    'greater atlantic': 'GREATER ATLANTIC',
    'headquarters': 'HEADQUARTERS',
    'national': 'NATIONAL',
    'general counsel': 'GENERAL COUNSEL',
}
MONTHS = 'January February March April May June July August September October November December'.split()

def clean(l):
    return l.replace('\u200b', '').replace('\xa0', ' ').replace('‐', '-').replace('‑', '-').strip()

def period_of(name):
    b = os.path.basename(name)
    return re.sub('\\.txt$', '', b)

def parse_file(path):
    raw0 = [clean(x) for x in open(path).read().split('\n')]
    raw = []
    for x in raw0:
        if raw and re.match('^\\d{1,3}\\.$', raw[-1]) and x:
            raw[-1] = raw[-1] + ' ' + x
        else:
            raw.append(x)
    stage, region, cur, foot = ('charged', None, None, False)
    ents = []
    sect_started = False
    for l0 in raw:
        l = clean(l0)
        if HDR.match(l):
            foot = False
            if l.startswith('Page'):
                cur_page = True
            continue
        if not l:
            continue
        if foot:
            continue
        if SETTLE.match(l) and len(l) < 80:
            stage = 'resolved'
            cur = None
            continue
        if re.match('^(Charged Cases|NOVA and/or NOPS|Charged Cases and Resolutions)', l):
            cur = None
            continue
        key = re.sub('\\d+$', '', l).strip().lower()
        if key in REG and len(l) < 25:
            region = REG[key]
            cur = None
            continue
        m = ENTRY.match(l)
        if m:
            cur = dict(n=int(m.group(1)), case=m.group(2), region=region, stage=stage, period=None, text=m.group(3), file=os.path.basename(path))
            ents.append(cur)
            continue
        if re.match('^\\d{1,2}\\s+[A-Z(\\[]', l) and (not re.match('^\\d{1,3}\\.', l)) and (int(re.match('^(\\d{1,2})', l).group(1)) <= 9) and (cur is not None):
            foot = True
            continue
        if l.startswith('None.') or l.startswith('During this') or l.startswith('NOAA Office'):
            continue
        if cur is not None:
            cur['text'] += ' ' + l
    out = []
    for e in ents:
        cs = re.findall(CASE, e['case'])
        for c in cs:
            x = dict(e)
            x['case'] = c
            x['case_group'] = e['case'] if len(cs) > 1 else None
            out.append(x)
    return out

def head_counts(path):
    t = re.sub('\\s+', ' ', open(path).read().replace('‐', '-'))
    ch = re.search('NOAA charged (\\d+)', t)
    se = re.search('(?:settlements? in|NOAA settled|settled) (\\d+)(?: civil administrative)? cases?', t)
    return (int(ch.group(1)) if ch else None, int(se.group(1)) if se else None)
if __name__ == '__main__':
    require_working_root()
    d, out = sys.argv[1:3]
    allents, per = ([], {})
    for f in sorted(glob.glob(d + '/*.txt')):
        if os.path.getsize(f) < 100:
            per[os.path.basename(f)] = dict(entries=0, note='no text layer')
            continue
        ents = parse_file(f)
        c = collections.Counter((e['stage'] for e in ents))
        h = head_counts(f)
        per[os.path.basename(f)] = dict(charged=c['charged'], resolved=c['resolved'], head_charged=h[0], head_settled=h[1])
        allents += ents
    json.dump(dict(files=per, entries=allents), atomic_open(out, 'w'))
    for k, v in per.items():
        print(k[:58].ljust(58), v)
