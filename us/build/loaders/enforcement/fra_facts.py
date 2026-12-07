"""Extract summary figures from Federal Railroad Administration reports."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import require_working_root
from us.build.atomic import atomic_open
import pymupdf
import re
import sys
import json
import os
from us.build.loaders.enforcement.fra_cases import FILES, SRC
VAL = re.compile('^\\$?[\\d,]+(\\.\\d+)?%?$')
ROMAN = re.compile('^(I|II|III|IV|V|VI|VII|VIII|IX|X|XI)\\.$')
LETTER = re.compile('^[A-H]\\.$')
NUM = re.compile('^\\d{1,2}\\.$')
SKIP = re.compile('^(Violation Type|Number of Recommended|Violations|Violation|Type|\\d{1,3})$')

def lines_of(fy):
    d = pymupdf.open(SRC + FILES[fy])
    out = []
    for pn, p in enumerate(d):
        t = p.get_text()
        if re.search('^APPENDIX A', t, re.M) or 'Safety Cases Closed in FY' in t:
            break
        for ln in t.split('\n'):
            s = ln.strip()
            if s:
                out.append((pn, s))
    return out

def facts(fy):
    L = lines_of(fy)
    rows = []
    sec = sub = subj = ''
    buf = []
    i = 0

    def title_after(i):
        parts = []
        j = i + 1
        while j < len(L) and len(parts) < 3:
            s = L[j][1]
            if VAL.match(s) or ROMAN.match(s) or LETTER.match(s) or NUM.match(s) or s.endswith(':') or SKIP.match(s):
                break
            parts.append(s)
            j += 1
            if not s.endswith((',', '&', 'AND', 'OF', 'BY', 'FOR', 'THE', 'TO', 'SORTED', 'INITIAL', 'ENFORCEMENT')) and len(s) < 60:
                break
        return (' '.join(parts), j)
    while i < len(L):
        pn, s = L[i]
        if ROMAN.match(s):
            sec, j = title_after(i)
            sec = s + ' ' + sec
            sub = subj = ''
            buf = []
            i = j
            continue
        if LETTER.match(s):
            sub, j = title_after(i)
            sub = s + ' ' + sub
            subj = ''
            buf = []
            i = j
            continue
        if NUM.match(s) and i + 1 < len(L) and (not VAL.match(L[i + 1][1])):
            subj, j = title_after(i)
            subj = s + ' ' + subj
            buf = []
            i = j
            continue
        if VAL.match(s) and buf:
            m = ' '.join(buf).strip().rstrip(':').strip()
            if 2 < len(m) <= 140 and sec:
                v = s
                rows.append(dict(fy=fy, page=pn, section=sec, subsection=sub, subject=subj, metric=m, value=v, kind='usd' if v.startswith('$') else 'pct' if v.endswith('%') else 'count'))
            buf = []
            i += 1
            continue
        if SKIP.match(s):
            i += 1
            continue
        if len(s) > 110 or (re.search('\\.\\s*$', s) and len(s) > 60):
            buf = []
        else:
            buf.append(s)
            if len(buf) > 4:
                buf = buf[-4:]
        i += 1
    out = []
    ent = ''
    last_sub = None
    for r in rows:
        if re.match('^(I|II)\\.\\s+(INTRODUCTION|DISCUSSION)|^X\\.\\s', r['section']):
            continue
        m = re.sub('(:|\\s)\\d{1,2}$', '', r['metric']) if re.search('[A-Za-z]:?\\d{1,2}$', r['metric']) else r['metric']
        m = m.rstrip(':').strip()
        key = (r['section'], r['subsection'], r['subject'])
        if key != last_sub:
            ent = ''
            last_sub = key
        mm = re.match("^((?:[A-Z][A-Z0-9&.,'/\\-]*\\s+)+)((?:Number|Initial|Final|Total|Amount|Difference)\\b.*)$", m)
        if mm and len(mm.group(1).strip()) > 2:
            ent = mm.group(1).strip()
            m = mm.group(2)
        r = dict(r, metric=m, entity=ent if r['section'].startswith(('IV', 'III')) and 'Class' in r['subsection'] + r['subject'] or (ent and 'BREAKDOWN' in r['subsection']) else '')
        out.append(r)
    return out
if __name__ == '__main__':
    require_working_root()
    allr = []
    for fy in FILES:
        r = facts(fy)
        allr += r
        print(fy, len(r))
    json.dump(allr, atomic_open(sys.argv[1], 'w'))
