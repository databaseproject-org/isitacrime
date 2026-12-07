"""Map Environmental Protection Agency law codes to federal statutes."""
from pathlib import Path
from us.build.resources import configured_path, required_path
import re
_SDWA = {
    '1401': '300f',
    '1411': '300g',
    '1412': '300g-1',
    '1413': '300g-2',
    '1414': '300g-3',
    '1415': '300g-4',
    '1416': '300g-5',
    '1417': '300g-6',
    '1418': '300g-7',
    '1419': '300g-8',
    '1420': '300g-9',
    '1421': '300h',
    '1422': '300h-1',
    '1423': '300h-2',
    '1424': '300h-3',
    '1425': '300h-4',
    '1431': '300i',
    '1432': '300i-1',
    '1433': '300i-2',
    '1441': '300j',
    '1445': '300j-4',
}
_RCRA = {
    '3001': '6921',
    '3002': '6922',
    '3003': '6923',
    '3004': '6924',
    '3005': '6925',
    '3006': '6926',
    '3007': '6927',
    '3008': '6928',
    '3010': '6930',
    '3013': '6934',
    '3014': '6935',
    '3015': '6936',
    '3017': '6938',
    '3018': '6939',
    '4005': '6945',
    '6001': '6961',
    '7003': '6973',
    '1004': '6903',
}
_RCRA_UST = {'9001': '6991', '9002': '6991a', '9003': '6991b', '9004': '6991c', '9005': '6991d', '9006': '6991e', '9007': '6991f'}
_CAA_SPECIAL = {'183': '7511b', '502': '7661a', '412': '7651k'}

def _caa(n):
    if n in _CAA_SPECIAL:
        return (_CAA_SPECIAL[n], 'caa_special')
    k = int(n)
    if 101 <= k <= 131:
        return (str(7300 + k), 'caa_title1_7300+n')
    if 160 <= k <= 169:
        return (str(7310 + k), 'caa_part_c_7310+n')
    if 171 <= k <= 173:
        return (str(7330 + k), 'caa_part_d_7330+n')
    if 202 <= k <= 206:
        return (str(7319 + k), 'caa_title2_7319+n')
    if 207 <= k <= 216:
        return (str(7334 + k), 'caa_title2_7334+n')
    if 217 <= k <= 219:
        return (str(7335 + k), 'caa_title2_7335+n')
    if 301 <= k <= 330:
        return (str(7300 + k), 'caa_title3_7300+n')
    if 601 <= k <= 612:
        return ('7671' + ('' if k == 601 else chr(ord('a') + k - 602)), 'caa_title6_7671+letter')
    return (None, 'caa_section_not_mapped')

def _cwa(n):
    k = int(n)
    for lo, hi, off in ((101, 130, 1150), (201, 220, 1080), (301, 330, 1010), (401, 410, 940), (501, 520, 860)):
        if lo <= k <= hi:
            return (str(off + k), f'cwa_{lo // 100}xx_{off}+n')
    return (None, 'cwa_section_not_mapped')

def _cercla(n):
    k = int(n)
    return (str(9500 + k), 'cercla_9500+n') if 101 <= k <= 130 else (None, 'cercla_section_not_mapped')

def _epcra(n):
    k = int(n)
    if 301 <= k <= 305:
        return (str(10700 + k), 'epcra_10700+n')
    if 311 <= k <= 313:
        return (str(10710 + k), 'epcra_10710+n')
    if 321 <= k <= 330:
        return (str(10720 + k), 'epcra_10720+n')
    return (None, 'epcra_section_not_mapped')

def _fifra(n):
    k = int(n)
    if k == 2:
        return ('136', 'fifra_136+letter')
    if 3 <= k <= 25:
        return ('136' + chr(ord('a') + k - 3), 'fifra_136+letter')
    return (None, 'fifra_section_not_mapped')

def _tsca(n):
    k = int(n)
    if 2 <= k <= 31:
        return (str(2599 + k), 'tsca_title1_2599+n')
    if 201 <= k <= 215:
        return (str(2440 + k), 'tsca_title2_2440+n')
    if 401 <= k <= 412:
        return (str(2280 + k), 'tsca_title4_2280+n')
    if k == 601:
        return ('2697', 'tsca_601_2697')
    return (None, 'tsca_section_not_mapped')

def _sdwa(n):
    return (_SDWA[n], 'sdwa_table') if n in _SDWA else (None, 'sdwa_section_not_mapped')

def _rcra(n):
    if n in _RCRA:
        return (_RCRA[n], 'rcra_table')
    if n in _RCRA_UST:
        return (_RCRA_UST[n], 'rcra_ust_table')
    return (None, 'rcra_section_not_mapped')

def _mprsa(n):
    k = int(n)
    return (str(1310 + k), 'mprsa_1310+n') if 101 <= k <= 108 else (None, 'mprsa_section_not_mapped')
ACTS = {
    'CAA': ('42', '\\d{3}', _caa),
    'CWA': ('33', '\\d{3}', _cwa),
    'CERCLA': ('42', '\\d{3}', _cercla),
    'EPCRA': ('42', '\\d{3}', _epcra),
    'FIFRA': ('7', '\\d{1,2}', _fifra),
    'SDWA': ('42', '\\d{4}', _sdwa),
    'RCRA': ('42', '\\d{4}', _rcra),
    'MPRSA': ('33', '\\d{3}', _mprsa),
}

def _subs(rest):
    groups = re.findall('\\[([^\\]]+)\\]', rest)
    if groups:
        if any((len(g) > 1 and (not g.isdigit()) for g in groups)):
            return (None, True)
        return (''.join((f'({g.lower()})' for g in groups)), False)
    rest = re.sub('[\\(\\)]', '', rest)
    rest = rest.split('-')[0] if re.match('^[A-Z0-9]*-[A-Z]{2,}', rest) else rest.replace('-', '')
    if not rest:
        return (None, False)
    if re.search('[A-Z]{2,}', rest):
        return (None, True)
    toks = re.findall('[A-Z]|\\d+', rest)
    return (''.join((f'({t.lower()})' for t in toks)), False)

def resolve(statute, code):
    out = []
    for part in code.split('/'):
        part = part.strip()
        r = {'usc_title': None, 'usc_section': None, 'usc_sub': None, 'rule': None, 'note': None, 'cfr_part': None}
        if re.fullmatch('PART\\d+', part) and statute in ('CAA', 'AIM'):
            r.update(rule='part_label', cfr_part='40 CFR Part ' + part[4:], note='part_only')
        elif statute == 'APPS' and re.fullmatch('\\d{4}', part):
            r.update(usc_title='33', usc_section=part, rule='apps_section_is_usc')
        elif statute == 'TSCA' and part.startswith('1018'):
            r.update(usc_title='42', usc_section='4852d', rule='tsca_1018_is_42_usc_4852d(Residential Lead-Based Paint Hazard Reduction Act sec. 1018)', usc_sub=_subs(part[4:])[0])
        elif statute in ACTS or statute == 'TSCA':
            title, rx, fn = ACTS.get(statute, ('15', None, _tsca))
            part2 = part
            if statute == 'TSCA':
                m = re.match('^(\\d+)(.*)$', part2)
                if m:
                    d = m.group(1)
                    if len(d) >= 3 and d[0] in '246' and (201 <= int(d[:3]) <= 215 or 401 <= int(d[:3]) <= 412 or int(d[:3]) == 601):
                        sec, rest = (d[:3], d[3:] + m.group(2))
                    else:
                        sec, rest = (d[:2], d[2:] + m.group(2))
                    m = (sec, rest)
            else:
                mm = re.match('^(' + rx + ')(.*)$', part2)
                m = (mm.group(1), mm.group(2)) if mm else None
            if m:
                sec, rest = m
                usc, rule = fn(sec)
                sub, dropped = _subs(rest)
                if usc:
                    r.update(usc_title=title, usc_section=usc, usc_sub=sub, rule=rule + ('+label_dropped' if dropped else ''))
                else:
                    r.update(rule=rule, note='section_not_mapped')
            else:
                r.update(rule='not_a_section', note='label_or_statute_level')
        else:
            r.update(rule='statute_not_mapped', note='statute_not_mapped')
        out.append(r)
    return out

def lookup(ref, title, section):
    sec = ref.usc.get(str(int(title)), {}).get(section.lower())
    if sec is not None:
        i = f'us:usc:{int(title)}:{sec}'
        return (i, 'exact_stub' if i in ref.usc_stubs else 'exact')
    return (f'us:usc:{int(title)}:{section}', 'constructed_not_in_store')
