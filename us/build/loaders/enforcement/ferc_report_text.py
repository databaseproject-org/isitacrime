"""Extract rows from a Federal Energy Regulatory Commission civil penalty report."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import require_working_root
from us.build.atomic import atomic_open
import pymupdf
import re
import sys
import json
CONT = re.compile('^(Prior\\b|Order |Initial Decision|Opinion No|Petition for|Notice of|Complaint|and FERC v\\.|FERC v\\.|Default Judgment|Stipulation|Docket No)')
CLOSE = re.compile('\\(\\s*[A-Za-z]+\\.?\\s*\\d{1,2}\\s*,\\s*\\d{4}\\s*\\)\\s*[.;]?\\s*$')

def parse(path):
    d = pymupdf.open(path)
    rows = []
    cur = None
    for pn, p in enumerate(d):
        ws = [w for w in p.get_text('words') if 24 <= w[1] <= 762]
        ex = []
        subs = sorted([w for w in ws if w[4].startswith('Subject(s)')], key=lambda w: w[1])
        ms = sorted([w for w in ws if w[4] == 'Measures'], key=lambda w: w[1])
        tops = sorted([w for w in ws if w[4] == 'Top' and w[0] < 45], key=lambda w: w[1])
        for s in subs:
            m = [w for w in ms if w[1] > s[1]]
            end = (m[0][3] if m else s[3] + 60) + 2
            start = s[1] - 12
            t = [w for w in tops if w[1] < s[1] and s[1] - w[1] < 120]
            if t:
                start = t[-1][1] - 1
            ex.append((start, end))
        if tops:
            last_top = tops[-1][1]
            if not any((a <= last_top <= b for a, b in ex)):
                ex.append((last_top - 1, 900))
        if pn == 0 and subs:
            ex.append((0, subs[0][1] - 1))
        ws = [w for w in ws if not any((a <= w[1] <= b for a, b in ex))]
        col = lambda w: 0 if w[0] < 177 else 1 if w[0] < 314.5 else 2
        c1 = sorted([w for w in ws if col(w) == 0], key=lambda w: (round(w[1]), w[0]))
        lines = []
        for w in c1:
            if lines and abs(lines[-1][0] - w[1]) < 4:
                lines[-1][1].append(w)
            else:
                lines.append([w[1], [w]])
        starts = []
        carry_row = cur
        for y, lw in lines:
            txt = ' '.join((x[4] for x in lw))
            if cur is None or (CLOSE.search(cur[0]) and (not CONT.match(txt)) and (not txt[:1].islower())):
                cur = ['', '', '', pn]
                rows.append(cur)
                starts.append((y, cur))
            cur[0] = (cur[0] + ' ' + txt).strip()
        for w in sorted([w for w in ws if col(w) in (1, 2)], key=lambda w: (round(w[1]), w[0])):
            tgt = None
            for y, r in starts:
                if w[1] >= y - 3:
                    tgt = r
            if tgt is None:
                tgt = carry_row
            if tgt is None:
                continue
            c = col(w)
            tgt[c] = (tgt[c] + ' ' + w[4]).strip()
    return rows
if __name__ == '__main__':
    require_working_root()
    r = parse(sys.argv[1])
    json.dump(r, atomic_open(sys.argv[2], 'w'), indent=0)
    print(len(r))
