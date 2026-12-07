"""Find regulation and statute citations in text."""
from pathlib import Path
from us.build.resources import configured_path, required_path
import re

def norm(t):
    t = t.replace('\xa0', ' ').replace('‑', '-').replace('–', '-').replace('—', '-')
    t = re.sub('-\\n(?=[a-z])', '', t)
    t = re.sub('\\s+', ' ', t)
    t = re.sub('§\\s*§', '§§', t)
    t = re.sub('C\\s*\\.\\s*F\\s*\\.\\s*R\\s*\\.', 'C.F.R.', t)
    t = re.sub('U\\s*\\.\\s*S\\s*\\.\\s*C\\s*\\.', 'U.S.C.', t)
    return t
PARA = '(?:\\s?\\([A-Za-z0-9]{1,5}\\))*'

def cfr_cites(text, title, plo, phi):
    t = norm(text)
    out = []
    sec_re = '(?<![\\d.$,])(\\d{3})\\.(\\d{1,4}[a-z]?)(%s)' % PARA
    lead = re.compile('(?:%s\\s*C\\.F\\.R\\.\\s*)?(?:Parts?|§§?|Sections?|Sec\\.)\\s*' % title)
    for m in re.finditer('(?:%s\\s*C\\.F\\.R\\.\\s*)?(?:§§?|Sections?|Sec\\.|[Pp]arts?)\\s*(?=\\d{3}\\.\\d)' % title, t):
        j = m.end()
        first = True
        grp_last = None
        while True:
            sm = re.compile(sec_re).match(t, j)
            pm = re.compile('((?:\\([A-Za-z0-9]{1,5}\\))+)').match(t, j)
            if sm:
                part = int(sm.group(1))
                j = sm.end()
                grp_last = None
                if plo <= part <= phi and (not re.match('-\\d', t[j:j + 2])):
                    sec = f'{sm.group(1)}.{sm.group(2)}'
                    para = re.sub('\\s', '', sm.group(3)) or None
                    grp_last = sec
                    out.append(dict(raw=t[m.start():j], sec=sec, para=para, part_only=False, ctx=t[max(0, sm.start() - 220):j + 60]))
            elif pm and grp_last:
                j = pm.end()
                out.append(dict(raw=grp_last + pm.group(1), sec=grp_last, para=re.sub('\\s', '', pm.group(1)), part_only=False, ctx=out[-1]['ctx']))
            else:
                break
            nm = re.compile('\\s*(?:,|;|and|or|&)\\s*(?:and\\s+|or\\s+)?(?:(?:§§?|Sections?)\\s*)?(?=\\d{3}\\.\\d|\\()').match(t, j)
            if not nm:
                break
            j = nm.end()
    for m in re.finditer('%s\\s*C\\.F\\.R\\.\\s*[Pp]arts?\\s*(\\d{3})(?![\\d.])' % title, t):
        if plo <= int(m.group(1)) <= phi:
            out.append(dict(raw=m.group(0), sec=m.group(1), para=None, part_only=True, ctx=t[max(0, m.start() - 220):m.end() + 60]))
    return out

def usc_cites(text):
    t = norm(text)
    out = []
    for m in re.finditer('(\\d+)\\s*U\\.S\\.C\\.\\s*(?:§§?|[Ss]ections?)?\\s*(\\d+[a-z]?)(%s)' % PARA, t):
        if re.match('\\s?-\\s?\\d', t[m.end():m.end() + 3]):
            continue
        if len(m.group(2)) <= 3 and (not m.group(3)) and re.match('\\s[0-9IlO]', t[m.end():m.end() + 2]):
            continue
        out.append(dict(raw=m.group(0), title=m.group(1), sec=m.group(2) + (re.sub('\\s', '', m.group(3)) or ''), ctx=t[max(0, m.start() - 220):m.end() + 60]))
    return out
