"""Resolve docket references in federal prosecution notices."""
from pathlib import Path
from us.build.resources import configured_path, required_path
import csv
import os
import re
from us.build.loaders.enforcement import common as lib
from us.build.loaders.enforcement import paths as paths
FIRST_DOCKET_YEAR = lib.FIRST_DOCKET_YEAR
STATES = {
    'Alabama': 'al',
    'Alaska': 'ak',
    'Arizona': 'az',
    'Arkansas': 'ar',
    'California': 'ca',
    'Colorado': 'co',
    'Connecticut': 'ct',
    'Delaware': 'de',
    'Columbia': 'dc',
    'Florida': 'fl',
    'Georgia': 'ga',
    'Guam': 'gu',
    'Hawaii': 'hi',
    'Idaho': 'id',
    'Illinois': 'il',
    'Indiana': 'in',
    'Iowa': 'ia',
    'Kansas': 'ks',
    'Kentucky': 'ky',
    'Louisiana': 'la',
    'Maine': 'me',
    'Maryland': 'md',
    'Massachusetts': 'ma',
    'Michigan': 'mi',
    'Minnesota': 'mn',
    'Mississippi': 'ms',
    'Missouri': 'mo',
    'Montana': 'mt',
    'Nebraska': 'ne',
    'Nevada': 'nv',
    'New Hampshire': 'nh',
    'New Jersey': 'nj',
    'New Mexico': 'nm',
    'New York': 'ny',
    'North Carolina': 'nc',
    'North Dakota': 'nd',
    'Northern Mariana Islands': 'nmi',
    'Ohio': 'oh',
    'Oklahoma': 'ok',
    'Oregon': 'or',
    'Pennsylvania': 'pa',
    'Puerto Rico': 'pr',
    'Rhode Island': 'ri',
    'South Carolina': 'sc',
    'South Dakota': 'sd',
    'Tennessee': 'tn',
    'Texas': 'tx',
    'Utah': 'ut',
    'Vermont': 'vt',
    'Virgin Islands': 'vi',
    'Virginia': 'va',
    'Washington': 'wa',
    'West Virginia': 'wv',
    'Wisconsin': 'wi',
    'Wyoming': 'wy',
}
PART = {'northern': 'n', 'southern': 's', 'eastern': 'e', 'western': 'w', 'middle': 'm', 'central': 'c'}
_DISTRICT = re.compile('\\b(?:(Northern|Southern|Eastern|Western|Middle|Central)\\s+)?District\\s+of\\s+(?:the\\s+)?(' + '|'.join(sorted(STATES, key=len, reverse=True)) + ')\\b')
CONFIDENCE = {'docket_number': 'high', 'docket_number_office_from_text': 'high', 'docket_number_unique_office': 'medium', 'docket_number_court_from_text': 'medium', 'docket_number_court_from_office': 'medium', 'docket_number_office_from_division_code': 'medium'}

def division_codes(path=None):
    path = path or os.path.join(paths.CODE_MAPS, 'court_division_codes.csv')
    out = {}
    for r in csv.DictReader(open(path, newline='')):
        out[r['court'], r['code'].upper()] = r['office']
    return out

def districts_named(text, courts):
    found = set()
    for part, state in _DISTRICT.findall(text or ''):
        c = STATES[state] + (PART[part.lower()] if part else '') + 'd'
        if c in courts:
            found.add(c)
    return found

def _printed_pattern(raw):
    return re.sub('[^A-Za-z0-9]+', '[^A-Za-z0-9]{0,3}', raw.strip())

def office_from_text(text, y, t, n):
    yy = f'{y % 100:02d}'
    pat = re.compile('(?<![\\d:])(\\d)\\s*:\\s*' + yy + '\\s*-\\s*' + t + '\\s*-\\s*0*' + str(n) + '(?!\\d)', re.I)
    return {m.group(1) for m in pat.finditer(text or '')}

def office_from_division_code(text, raw, court, codes):
    if not raw or not any((k[0] == court for k in codes)):
        return set()
    names = '|'.join(sorted({k[1] for k in codes if k[0] == court}))
    pat = re.compile('(?i)' + _printed_pattern(raw) + '[- ]{1,2}(' + names + ')\\b')
    return {codes[court, m.group(1).upper()] for m in pat.finditer(text or '')}

class Linker:

    def __init__(self, ci, keys, courts, codes):
        self.ci, self.keys, self.courts, self.codes = (ci, keys, courts, codes)
        self.st = {}

    def _count(self, k):
        self.st[k] = self.st.get(k, 0) + 1

    def link(self, court, office_court, text, case_numbers):
        out = []
        named = None
        for item in [x for x in (case_numbers or '').split(';') if x]:
            core, t, off, raw = (item.split('|') + ['', '', '', ''])[:4]
            how_court = ''
            c = court
            if not c:
                if named is None:
                    named = districts_named(text, self.courts)
                if len(named) == 1:
                    c, how_court = (next(iter(named)), 'court_from_text')
                elif office_court and (not named or office_court in named):
                    c, how_court = (office_court, 'court_from_office')
                else:
                    out.append((None, raw, 'no_court_identified'))
                    self._count('no_court_identified')
                    continue
            if len(core) != 7 or not core.isdigit() or t not in ('cr', 'mj', 'po', 'cv'):
                out.append((None, raw, 'unparsed'))
                self._count('unparsed')
                continue
            yy = int(core[:2])
            y = 2000 + yy if yy < 50 else 1900 + yy
            n = int(core[2:])
            if y < FIRST_DOCKET_YEAR:
                out.append((None, raw, 'docket_before_index'))
                self._count('docket_before_index')
                continue
            u = self.keys.uid(c, off or None, t, y, n)
            cand = self.ci.get((c, t, y, n), [])
            res = None
            if u in cand:
                res = (u, 'docket_number')
            elif not off and len(cand) == 1:
                res = (cand[0], 'docket_number_unique_office')
            elif not off and len(cand) > 1:
                offs = office_from_text(text, y, t, n)
                hit = [self.keys.uid(c, o, t, y, n) for o in offs]
                hit = [h for h in hit if h in cand]
                if len(set(hit)) == 1:
                    res = (hit[0], 'docket_number_office_from_text')
                else:
                    offs = office_from_division_code(text, raw, c, self.codes)
                    hit = [h for h in (self.keys.uid(c, o, t, y, n) for o in offs) if h in cand]
                    res = (hit[0], 'docket_number_office_from_division_code') if len(set(hit)) == 1 else (None, 'ambiguous_office')
            else:
                res = (None, 'docket_not_in_index')
            if how_court:
                if res[0] is None:
                    res = (None, 'no_court_identified')
                else:
                    self._count(f'{how_court}:{res[1]}')
                    res = (res[0], 'docket_number_' + how_court)
            out.append((res[0], raw, res[1]))
            self._count(res[1])
        return out
