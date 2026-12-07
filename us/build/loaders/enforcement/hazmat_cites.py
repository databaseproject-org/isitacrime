"""Expand hazardous materials citations into individual regulation sections."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import require_working_root
import re
ROMAN = {'i', 'ii', 'iii', 'iv', 'v', 'vi', 'vii', 'viii', 'ix', 'x', 'xi', 'xii', 'xiii', 'xiv', 'xv'}
SEC = re.compile('^(\\d{3})\\s*\\.\\s*(\\d+(?:-\\d+)?[a-z]?)\\s*((?:\\(\\s*[0-9A-Za-z]{1,4}\\s*\\)\\s*)*)$')
PAR = re.compile('\\(\\s*([0-9A-Za-z]{1,4})\\s*\\)')
PERMIT = re.compile('\\b(SP|DOT-SP|DOT-E|E|CA|EX|DOT-EX|COMPETENT AUTHORITY)[\\s\\-]*\\d{3,}|\\bCA\\d{6,}|special permit|approval|exemption|competent authority', re.I)
STD = re.compile('\\b(CGA|ASME|ASTM|API|ISO|NFPA|TC|CFR|AAR|IMDG|ICAO|UN|TIH|ANSI)\\b')

def level(tok, prev):
    if tok.isdigit():
        return 2
    if tok.isupper() and tok.isalpha():
        return 4
    if tok in ROMAN and (len(prev) >= 3 and prev[2] in ROMAN or (len(prev) == 2 and tok == 'i') or (len(prev) >= 2 and len(tok) > 1)):
        return 3
    return 1

def _rng(m):
    a, b = (m.group(1), m.group(2))
    if a.isdigit() and b.isdigit() and (0 < int(b) - int(a) < 30):
        return ', '.join((f'({k})' for k in range(int(a), int(b) + 1)))
    if len(a) == 1 and len(b) == 1 and a.isalpha() and (0 < ord(b) - ord(a) < 26):
        return ', '.join((f'({chr(k)})' for k in range(ord(a), ord(b) + 1)))
    return m.group(0)

def expand(text):
    t = re.sub('\\s+', ' ', text or '').strip()
    t = t.replace('–', '-').replace('—', '-')
    t = re.sub('\\[([0-9A-Za-z]{1,3})\\]', '(\\1)', t)
    t = re.sub('\\)\\s*(\\d)(?=\\s*[,;&]|\\s*$)', ')(\\1)', t)
    t = re.sub('\\(\\s*(\\d+|[A-Za-z])\\s*\\)?\\s*-\\s*\\(?\\s*(\\d+|[A-Za-z])\\s*\\)', _rng, t)
    cfr, other = ([], [])
    if not t:
        return (cfr, other)
    for grp in re.split(';', t):
        grp = grp.strip(' .,')
        if not grp:
            continue
        parts = [p.strip() for p in re.split(',|&|\\band\\b', grp) if p.strip()]
        cur_sec, prev = (None, [])
        i = 0
        for p in parts:
            p2 = re.sub('\\s+', ' ', p)
            m = SEC.match(p2.replace(' (', '(').replace('( ', '('))
            if m:
                cur_sec = f'{m.group(1)}.{m.group(2)}'
                prev = PAR.findall(m.group(3))
                cfr.append(f'49 CFR {cur_sec}' + ''.join((f'({x})' for x in prev)))
                continue
            toks = PAR.findall(p2) if re.fullmatch('(?:\\(\\s*[0-9A-Za-z]{1,4}\\s*\\)\\s*)+', p2) else None
            if toks and cur_sec:
                L = level(toks[0], prev)
                new = prev[:L - 1] + toks
                if L - 1 > len(prev):
                    new = prev + toks
                prev = new
                cfr.append(f'49 CFR {cur_sec}' + ''.join((f'({x})' for x in new)))
                continue
            mp = re.fullmatch('(?:49 CFR\\s*)?(?:Part|Parts)\\s+(\\d{3})', p2, re.I)
            if mp:
                cfr.append(f'49 CFR Part {mp.group(1)}')
                continue
            if other and re.match('(Paragraph|Para\\.?|section|Section|Sec\\.?)\\b', p2):
                other[-1] = (other[-1][0] + ' & ' + p2, other[-1][1])
                continue
            basis = 'permit' if PERMIT.search(p2) else 'standard' if STD.search(p2) else 'text'
            other.append((p2, basis))
    return (cfr, other)
if __name__ == '__main__':
    require_working_root()
    for s in ['173.24(b)(2), (f)(1)(i), & (ii); 173.410(f); 173.465(e)(1); 173.466(a)(2); 173.462(a)(1), (2), (3), & (4)', '172.200; 172.300; 172.400 & (a); 172.500; 172.402(a); 172.702(a); 172.704(a)(1), (2), (3), (4), (c)(1), (2), & (d); 107.601(a)(6); 107.608(a) & (b); 107.612', '178.35(g); CGA C-11 (section 8.2.7)', '180.407(a) & (c); SP-20936', 'CA2009070021 & Paragraph 5.d', '172.704(d), (3), (4) & (5)']:
        print(s, '\n  ->', expand(s))
