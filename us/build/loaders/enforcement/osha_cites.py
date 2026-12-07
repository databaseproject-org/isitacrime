"""Interpret the regulation codes printed in occupational safety violations."""
from pathlib import Path
from us.build.resources import configured_path, required_path
import re
ROMAN = re.compile('^[IVXLC]+$')

def parse(std):
    s = re.sub('\\s+', ' ', (std or '').strip().upper())
    if not s:
        return {'kind': 'unparsed', 'raw': s}
    toks = s.split(' ')
    t0 = toks[0]
    m = re.match('^(19\\d\\d)(\\d{4})$', t0)
    if m:
        part, sec = (m.group(1), str(int(m.group(2))))
        para = ''
        lvl = 0
        for t in toks[1:]:
            mm = re.match('^([A-Z])(\\d{2})?$', t)
            if mm and lvl == 0:
                para += f'({mm.group(1).lower()})'
                if mm.group(2) and mm.group(2) != '00':
                    para += f'({int(mm.group(2))})'
                lvl = 1
                continue
            if lvl >= 1 and ROMAN.match(t):
                para += f'({t.lower()})'
            elif lvl >= 1 and re.match('^[A-Z]{1,2}$', t):
                para += f'({t})'
            elif re.match('^\\d{1,2}$', t):
                para += f'({int(t)})'
            else:
                break
        return {'kind': 'cfr', 'raw': f'29 CFR {part}.{sec}{para}', 'title': '29', 'section': f'{part}.{sec}', 'para': para or None, 'part': part}
    m = re.match('^5([AB])(\\d{4})$', t0)
    if m:
        sub = f'({m.group(1).lower()})({int(m.group(2))})' if int(m.group(2)) else f'({m.group(1).lower()})'
        return {'kind': 'act', 'raw': f'29 U.S.C. 654{sub}', 'title': '29', 'section': '654', 'para': sub, 'part': None}
    return {'kind': 'unparsed', 'raw': s}
