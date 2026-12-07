"""Read CFR source notes and write links to Federal Register documents."""


from us.build.resources import required_path
try:
    from us.build.atomic import atomic_open, atomic_call
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_open, atomic_call
import argparse
import bisect
import calendar
import collections
import datetime
import glob
import hashlib
import json
import os
import re
import statistics
import time
from multiprocessing import Pool
from pathlib import Path

from us.build import lib
from us.build.lib import cfr_id, jdump, write_table

LOADER = 'us.build.loaders.cfr_history'
J = 'us'
FR_START = '1936-03-14'
LEVEL = {'DIV1': 'title', 'DIV2': 'subtitle', 'DIV3': 'chapter', 'DIV4': 'subchapter', 'DIV5': 'part', 'DIV6': 'subpart',
         'DIV7': 'subject_group'}
DIVS = set(LEVEL)

MON = {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m}
CITE = re.compile(r'(?<![\d.A-Z])(?P<vol>\d{1,3})\s*[Ff]\.?\s?[Rr]\.?,?\s+(?P<page>\d{1,6}(?:A-\d{1,6})?)'
                  r'(?P<more>(?:\s*(?:,\s*and|,|\.|-|–|and)\s*\d{1,6}(?!\d|\s*[Ff]\.?\s?[Rr]\b|\s*,?\s*\d{4}\b))*)')


NOFR = re.compile(r'(?<![\w.\-])(?P<vol>\d{2,3})\s+(?P<cfr>CFR\s+)?(?P<page>\d{2,6})(?=\s*,\s*(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)'
                  r'[a-z]*\.?\s*\d{1,2},\s*(?P<yr>\d{4}))')
DATE = re.compile(r'\s*[,.;]?\s*(?P<date>(?P<mon>Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[.,]*\s*(?P<day>\d{1,2})\s*[,.]?\s*(?P<year>\d{4}))')

GLUED = re.compile(r'((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s*\d{1,2},\s*(?:19|20)\d{2})(?=\d{1,3}\s*FR\s)')
VERB = re.compile(r'(redesignated and amended|amended and redesignated|revised and redesignated|redesignated and revised|'
                  r'further redesignated|correctly designated|redesig\w*|rede\w*gnated|re-designated|as amended|as amnded|as mended|amended|'
                  r'amnded|revised|rescinded|'
                  r'removed|added|correct\w*|republished|transferred|renumbered|reinstated|confirmed|nomenclature changes?|stayed|'
                  r'suspended|withdrawn|reissued|superseded|recodified|link to an amendment published)(\s+(?:at|by|in))?', re.I)


RANGE_START = re.compile(r'(?:^|(?<=[.;]\s))(?:Source\s*:\s*)?Sections?\s+[\w.\-()]+\s+(?:through|to)\s', re.I)
VERB_PLAIN = [('redesignated and amended', 'redesignated_and_amended'), ('amended and redesignated', 'redesignated_and_amended'),
              ('revised and redesignated', 'redesignated_and_revised'), ('redesignated and revised', 'redesignated_and_revised'),
              ('further redesignated', 'redesignated'), ('correctly designated', 'corrected'),
              ('as am', 'amended'), ('as mended', 'amended'), ('amnded', 'amended'), ('redesig', 'redesignated'), ('rede', 'redesignated'),
              ('re-designated', 'redesignated'), ('rescinded', 'rescinded'),
              ('amend', 'amended'), ('revised', 'revised'), ('removed', 'removed'), ('added', 'added'), ('correct', 'corrected'),
              ('republished', 'republished'), ('transferred', 'transferred'), ('renumbered', 'renumbered'), ('reinstated', 'reinstated'),
              ('confirmed', 'confirmed'), ('nomenclature', 'nomenclature_change'), ('stayed', 'stayed'), ('suspended', 'suspended'),
              ('withdrawn', 'withdrawn'), ('reissued', 'reissued'), ('superseded', 'superseded'), ('recodified', 'recodified'),
              ('link to an amendment', 'amendment_published_link')]
RANGE = re.compile(r'^\s*Sections?\s+(?P<a>[\w.\-()]+?)\s*(?:(?:through|to|–|-)\s*(?P<b>[\w.\-()]+?))?'
                   r'(?:,?\s+and\s+Appendix\s+\w+(?:\s+to\s+(?:Sub)?[Pp]art\s+[\w.\-]+)?)?\s+'
                   r'(?:appears?|are|is|was|were|contained|added|issued|published|appear)\b(?:\s+(?:at|in|by|under))?', re.I)
FILLER = re.compile(r'\bunless otherwise noted?\b|\balso\b|\bSource\s*:|\band\b|\bfurther\b|\bat\b|\bby\b|\bin\b|\bas\b|\bthe\b|\bof\b|\bon\b', re.I)


def txt(el):
    return re.sub(r'\s+', ' ', ''.join(el.itertext())).strip()


def verb_plain(v):
    v = v.lower()
    return next((p for k, p in VERB_PLAIN if v.startswith(k)), v.replace(' ', '_'))


def iso(mon, day, year):
    try:
        return datetime.date(int(year), MON[mon.lower()[:3]], int(day)).isoformat()
    except (ValueError, KeyError):
        return None


def parse_note(text, file_date):

    body = text.strip()
    body = re.sub(r'^\s*Source\s*:\s*', '', body)
    body = body.strip().lstrip('[').rstrip(']').strip()
    glued = bool(GLUED.search(body))
    body = GLUED.sub(r'\1; ', body)
    rng = None
    m = RANGE.match(body)
    lead_end = 0
    if m:
        rng = (m.group('a').rstrip('.,'), (m.group('b') or m.group('a')).rstrip('.,'))
        lead_end = m.end()
    cites, spans = [], []
    prev_end, prev_verb = lead_end, None
    found = [{'s': c.start(), 'e': c.end(), 'vol': c.group('vol'), 'page': c.group('page'), 'more': c.group('more'), 'how': 'cite'}
             for c in CITE.finditer(body)]
    for c in NOFR.finditer(body):
        if any(f['s'] <= c.start() < f['e'] for f in found):
            continue
        if abs(int(c.group('vol')) - (int(c.group('yr')) - 1935)) <= 1:
            found.append({'s': c.start(), 'e': c.end(), 'vol': c.group('vol'), 'page': c.group('page'), 'more': '',
                          'how': ('cite printed with "CFR" for "FR", read as FR (volume fits the date)' if c.group('cfr') else
                                  'cite printed without "FR", read as one (volume fits the date)')})
    found.sort(key=lambda f: f['s'])
    for c in found:
        if c['s'] < lead_end or c['s'] < prev_end:
            continue
        lead = body[prev_end:c['s']]
        vm = list(VERB.finditer(lead))
        if vm:
            v = vm[-1]
            printed_verb = (v.group(1) + (v.group(2) or '')).strip()
            verb = verb_plain(v.group(1))
            a0 = prev_end + v.end()
        else:
            printed_verb, verb = '', (prev_verb or 'original')
            a0 = prev_end


        pieces = body[a0:c['s']].split(';')
        k = len(pieces)
        while k > 0:
            pc = re.sub(r'^[\s,.:\[]+|[\s,.:]+$', '', pieces[k - 1])
            pc = re.sub(r'^(?:at|by|in)\s+', '', pc, flags=re.I)
            if (pc and (re.search(r'\d', pc) or re.fullmatch(r'Regs?\.?\s+[A-Z]{1,3}', pc)) and len(pc) <= 80) \
                    or (not pc and k == len(pieces)):
                k -= 1
            else:
                break
        kept = [re.sub(r'^(?:at|by|in)\s+', '', re.sub(r'^[\s,.:\[]+|[\s,.:]+$', '', x), flags=re.I) for x in pieces[k:]]
        printed_with = '; '.join(x for x in kept if x)
        pw_start = a0 + len(';'.join(pieces[:k])) + (1 if k else 0)
        end = c['e']
        d = DATE.match(body, end)
        date_printed, date_iso, checks, ymd = '', '', [], None
        if d:
            date_printed = d.group('date')
            ymd = (int(d.group('year')), MON[d.group('mon').lower()[:3]], int(d.group('day')))
            date_iso = iso(d.group('mon'), d.group('day'), d.group('year')) or ''
            if not date_iso:
                checks.append('date is not a calendar date')
            end = d.end()
        vol, page = int(c['vol']), c['page']
        if date_iso:
            if date_iso < FR_START:
                checks.append('date before the first Federal Register issue (1936-03-14)')
            if date_iso > file_date:
                checks.append(f'date after the eCFR file date ({file_date})')
            if abs(vol - (int(date_iso[:4]) - 1935)) > 1:
                checks.append('volume and printed date disagree (volume = year - 1935)')
        if vol == 0 or int(re.match(r'\d+', page).group()) == 0:
            checks.append('volume or page is zero')
        if c['how'] != 'cite':
            checks.append(c['how'])
        raw = body[c['s']:end].strip(' ,;')
        cites.append({'raw': raw, 'vol': vol, 'page': page, 'more': c['more'].strip(' ,.'), 'date_printed': date_printed,
                      'date': date_iso, 'verb': verb, 'printed_verb': printed_verb, 'printed_with': printed_with,
                      'position': len(cites) + 1, 'checks': checks, 'ymd': ymd})
        spans.append((c['s'], end))
        if printed_with:
            spans.append((pw_start, c['s']))
        prev_end, prev_verb = end, verb

    keep = list(body)
    for a, b in spans + ([(0, lead_end)] if lead_end else []):
        for k in range(max(a, 0), min(b, len(keep))):
            keep[k] = ' '
    rest = ''.join(keep)
    rest = VERB.sub(' ', rest)
    rest = FILLER.sub(' ', rest)
    rest = re.sub(r'[\s\[\]().,;:–\-]+', ' ', rest).strip()
    status = 'no_cite' if not cites else ('partial' if re.search(r'[A-Za-z0-9]', rest) else 'full')

    for i, c in enumerate(cites):
        c['before'] = next((x['date'] for x in reversed(cites[:i]) if x['date'] and not x['checks']), '')
        c['after'] = next((x['date'] for x in cites[i + 1:] if x['date'] and not x['checks']), '')
    return {'text': text.strip(), 'cites': cites, 'parse': status, 'residue': rest[:300], 'range': rng, 'glued': glued}


def split_ranges(text):

    starts = [m.start() for m in RANGE_START.finditer(text)]
    if len(starts) < 2:
        return [text]
    return [text[a:b].strip() for a, b in zip(starts, starts[1:] + [len(text)])]


class Division:

    def __init__(self, el, label):
        self.el, self.label, self.level = el, label, LEVEL[el.tag]
        self.blocks, self.ranges, self.sections = [], [], []
        self.content_since_note = True

    def add_note(self, note):
        if note['range']:
            self.ranges.append(note)
            return
        if self.content_since_note or not self.blocks:
            self.blocks.append([note])
        else:
            self.blocks[-1].append(note)
        self.content_since_note = False

    def current_block(self):
        return len(self.blocks) - 1 if self.blocks else None


def designation(n):

    n = re.sub(r'\s+', ' ', n or '').strip()
    return re.sub(r'\s*\[RESERVED\]$', '', n, flags=re.I)


def node_id(t, dv):


    n, tag = designation(dv.el.get('N')), dv.el.tag
    up = dv.parent
    while up is not None and up.el.tag == 'DIV7':
        up = up.parent
    anc = []
    a = dv.parent
    while a is not None:
        anc.append(a)
        a = a.parent
    if tag == 'DIV1':
        return f'{J}:cfr:{t}'
    if tag == 'DIV2':
        return f'{J}:cfr:{t}:subtitle:{n}'
    if tag == 'DIV3':
        return f'{J}:cfr:{t}:ch:{n}'
    if tag == 'DIV4':
        ch = next((x for x in anc if x.el.tag == 'DIV3'), None)
        return f'{ch.nid}:subch:{n}' if ch is not None else f'{up.nid if up is not None else J + ":cfr:" + t}:subch:{n}'
    if tag == 'DIV5':
        return f'{J}:cfr:{t}:{n}'
    if tag == 'DIV6':
        pt = next((x for x in anc if x.el.tag == 'DIV5'), None)
        return f'{pt.nid}:subpart:{n}' if pt is not None else f'{up.nid if up is not None else J + ":cfr:" + t}:subpart:{n}'
    return None


NONTEXT = {'HEAD', 'AUTH', 'SOURCE', 'NOTE', 'EDNOTE', 'EFFDNOT', 'CROSSREF', 'CITA', 'SECAUTH', 'APPRO', 'PRTPAGE', 'STARS',
           'XREF', 'FTNT', 'DIV'} | {f'DIV{i}' for i in range(1, 10)}


def division_content(el):

    secs = [d for d in el.iter('DIV8') if d.get('TYPE') == 'SECTION' and not any(a.get('TYPE') == 'APPENDIX' for a in d.iterancestors())]
    if secs:
        return 'holds_sections'
    if any(isinstance(c.tag, str) and c.tag not in NONTEXT for c in el):
        return 'rule_text_under_division'
    if any(True for _ in el.iter('DIV9')) or any(d.get('TYPE') != 'SECTION' for d in el.iter('DIV8')):
        return 'holds_appendix_or_table_only'
    return 'heading_with_note_or_crossref'


def nat_key(n):

    return tuple((0, int(x)) if x.isdigit() else (1, x.lower()) for x in re.findall(r'\d+|[A-Za-z]+', n))


def owner_label(t, div, chain):
    part = next((d for d in chain if d.el.tag == 'DIV5'), None)
    pn = part.el.get('N') if part is not None else ''
    if div.el.tag == 'DIV5':
        return f'{t} CFR part {pn}'
    if div.el.tag == 'DIV6':
        return f'{t} CFR part {pn} subpart {div.el.get("N")}'
    if div.el.tag == 'DIV7':
        h = div.el.find('HEAD')
        return f'{t} CFR part {pn}, subject group "{txt(h) if h is not None else div.el.get("N")}"'
    return f'{t} CFR {div.level} {div.el.get("N")}'


def load_title(args):

    t, = args
    from lxml import etree
    d = json.load(open(required_path('RC_CFR_PARSE') / f'cfr_title{t}.json', encoding='utf-8'))
    meta = d['meta']
    date = meta['ecfr_date']
    src = f'ecfr {date} source note ({LOADER})'
    xml = Path(meta['xml_path'])
    xml = xml if xml.is_absolute() else required_path('RC_CFR_RAW') / 'ecfr' / xml.name
    parsed = {s['n']: s for s in d['sections']}
    stats = collections.Counter()
    tree = etree.parse(str(xml))
    sections = []
    divisions = []
    div_notes = []

    def walk(el, chain):
        cur = chain[-1][0] if chain else None
        for ch in el:
            tag = ch.tag
            if not isinstance(tag, str):
                continue
            if ch.get('TYPE') == 'APPENDIX':
                continue
            if tag == 'SOURCE' or (tag == 'HEAD' and ch.find('SOURCE') is not None):
                for s in ([ch] if tag == 'SOURCE' else ch.findall('SOURCE')):
                    stats[f'SOURCE notes at {LEVEL.get(el.tag, el.tag)}'] += 1
                    if cur is not None and cur.el is el:
                        parts = split_ranges(txt(s))
                        if len(parts) > 1:
                            stats['SOURCE notes split into range clauses'] += 1
                        for x in parts:
                            cur.add_note(parse_note(x, date))
                    else:
                        stats['SOURCE notes outside a division (ignored)'] += 1
            elif tag == 'CITA':
                stats[f'CITA directly under {LEVEL.get(el.tag, el.tag)} (linked from that node, rule 9)'] += 1
                prev = ch.getprevious()
                while prev is not None and not isinstance(prev.tag, str):
                    prev = prev.getprevious()
                div_notes.append((cur, ch, prev.tag if prev is not None else ''))
            elif tag == 'DIV8':
                if ch.get('TYPE') != 'SECTION':
                    stats[f'DIV8 of type {ch.get("TYPE")} skipped'] += 1
                    continue
                snap = [(dv, dv.current_block()) for dv, _ in chain]
                sections.append((ch.get('N'), ch, snap))
                for dv, _ in chain:
                    dv.sections.append(ch.get('N'))
                if cur is not None:
                    cur.content_since_note = True
            elif tag in DIVS:
                dv = Division(ch, ch.get('N'))
                dv.parent = cur
                dv.nid = node_id(t, dv)
                divisions.append(dv)
                walk(ch, chain + [(dv, None)])
                if cur is not None:
                    cur.content_since_note = True
            elif ch.find('.//DIV8') is not None:
                walk(ch, chain)
    walk(tree.getroot(), [])


    order_applied = []
    for dv in list(divisions):
        for note in list(dv.ranges):
            a_, b_ = note['range']
            p_ = getattr(dv, 'parent', None)
            if note.get('_from') or (a_ in dv.sections and b_ in dv.sections) or p_ is None:
                continue
            if a_ in p_.sections and b_ in p_.sections:
                p_.ranges.append(dict(note, _from=dv))
                note['_moved'] = True
                stats['range notes applied among the sections of the enclosing division'] += 1
            elif dv.sections:
                note['_whole'] = True
                stats['range notes whose ends are not sections, applied to every section of their division'] += 1
            else:

                title_secs = divisions[0].sections if divisions else []
                pfx = a_.split('.')[0]
                ka, kb = nat_key(a_), nat_key(b_)
                members = [x for x in title_secs if x.split('.')[0] == pfx and ka <= nat_key(x) <= kb]
                if members:
                    host = dv
                    while host.parent is not None and not set(members) <= set(host.sections):
                        host = host.parent
                    host.ranges.append(dict(note, _from=dv, _members=set(members)))
                    note['_moved'] = True
                    stats['range notes applied by section order (rule 2d)'] += 1
                    order_applied.append(f'{t} CFR: {note["text"][:160]} -> {len(members)} sections at the {host.level}: '
                                         f'{members[0]} ... {members[-1]}; {", ".join(members[:40])}')

    xml_ns = [n for n, _, _ in sections]
    stats['sections in XML'] = len(xml_ns)
    miss_xml = sorted(set(parsed) - set(xml_ns))
    miss_parse = sorted(set(xml_ns) - set(parsed))
    if len(set(xml_ns)) != len(xml_ns):
        dups = [n for n, c in collections.Counter(xml_ns).items() if c > 1]
        raise SystemExit(f'title {t}: sections printed twice in the XML: {dups[:10]}')
    edges, occ, diag = {}, [], []
    for n, el, snap in sections:
        if n not in parsed:
            continue
        sid = cfr_id(f'{t} CFR {n}')
        s = parsed[n]
        has_text = any((p.get('text') or '').strip() for p in (s.get('paras') or []))
        own = [c for c in el if isinstance(c.tag, str) and c.tag == 'CITA']
        nested = [c for c in el.iter('CITA') if c.getparent() is not el]
        if nested:
            stats['CITA nested inside a section (left out)'] += len(nested)
        notes, level, owner, at_level, applied_at = [], None, '', 0, ''
        state = 'reserved' if s.get('reserved') else ('no_text' if not has_text else '')
        if own:
            notes = [parse_note(txt(c), date) for c in own]
            level, owner = 'section', f'{t} CFR {n}'
        else:
            chain = [dv for dv, _ in snap]
            for k in range(len(snap) - 1, -1, -1):
                dv, bi = snap[k]
                inr = []
                for note in dv.ranges:
                    a, b = note['range']
                    if note.get('_members') is not None:
                        if n in note['_members']:
                            inr.append(note)
                    elif note.get('_whole'):
                        inr.append(note)
                    elif a in dv.sections and b in dv.sections:
                        if dv.sections.index(a) <= dv.sections.index(n) <= dv.sections.index(b):
                            inr.append(note)
                if inr:
                    notes = inr
                elif bi is not None:
                    notes = dv.blocks[bi]
                if notes:
                    level, owner = dv.level, owner_label(t, dv, chain[:k + 1])
                    if inr and inr[0].get('_from'):
                        fr_ = inr[0]['_from']
                        level, owner, applied_at = fr_.level, owner_label(t, fr_, chain[:k + 1]), dv.level
                    at_level = len(notes)
                    break
        n_cites = 0
        for ni, note in enumerate(notes):
            first = True
            for c in note['cites']:
                kind = 'enacted_by' if (first and c['verb'] in ('original', 'added')) else 'amended_by'
                first = False
                dst = f"us:fr:{c['vol']}:{c['page']}"
                key = (sid, dst, kind)
                n_cites += 1
                if key in edges:
                    edges[key]['attrs'].setdefault('positions', [edges[key]['attrs']['position']]).append(c['position'])
                    continue
                at = {'cite': c['raw'], 'date_printed': c['date_printed'], 'date': c['date'], 'position': c['position'],
                      'note_level': level, 'note_owner': owner, 'verb': c['verb'], 'printed_verb': c['printed_verb'],
                      'printed_with': c['printed_with'], 'parse': note['parse'], 'checks': c['checks']}
                if len(notes) > 1:
                    at['note_seq'] = ni + 1
                    if level != 'section':
                        at['notes_at_level'] = at_level
                if note['range']:
                    at['note_range'] = f'{note["range"][0]} through {note["range"][1]}'
                if note.get('_whole'):
                    at['note_range_ends_not_sections'] = True
                if applied_at:
                    at['note_range_applied_at'] = applied_at
                if note.get('_members') is not None:
                    at['note_range_by_section_order'] = True
                if level != 'section':
                    at['inherited_from'] = level
                if state:
                    at['section_state'] = state
                edges[key] = {'jurisdiction': J, 'src': sid, 'dst': dst, 'kind': kind, 'route': f'{level}_source_note',
                              'evidence': note['text'][:1500], 'source': src,
                              'attrs': {k: v for k, v in at.items() if v not in ('', [], None)}, '_c': c}
        diag.append({'title': int(t), 'section': sid, 'n': n, 'reserved': bool(s.get('reserved')), 'has_text': has_text,
                     'own_notes': len(own), 'nested_cita': len(nested), 'note_level': level or '', 'note_owner': owner,
                     'notes_applied': len(notes), 'cites': n_cites,
                     'parse': ('none' if not notes else 'partial' if any(x['parse'] == 'partial' for x in notes)
                               else 'no_cite' if all(x['parse'] == 'no_cite' for x in notes) else 'full'),
                     'enacted': False,
                     'note_text': ' || '.join(x['text'] for x in notes)[:2000],
                     'residue': ' || '.join(x['residue'] for x in notes if x['residue'])[:500]})

    sec_ids = {cfr_id(f'{t} CFR {n}') for n, _, _ in sections}
    clash = {dv.nid: dv.nid.rsplit(':', 1)[0] + ':part:' + dv.nid.rsplit(':', 1)[1] for dv in divisions
             if dv.el.tag == 'DIV5' and dv.nid in sec_ids}

    def fix(i):
        for old, new in clash.items():
            if i == old or i.startswith(old + ':'):
                return new + i[len(old):]
        return i
    div_kinds = collections.Counter()
    div_list = []
    seq = collections.Counter()
    for dv, cel, follows in div_notes:
        host = dv
        while host is not None and host.nid is None:
            host = host.parent
        if host is None:
            stats['CITA under a division with no node (left out)'] += 1
            continue
        nid = fix(host.nid)
        node_level = 'group' if dv.el.tag == 'DIV7' else dv.level
        kind_ = division_content(dv.el)
        div_kinds[(node_level, kind_)] += 1
        note = parse_note(txt(cel), date)
        seq[nid] += 1
        h = dv.el.find('HEAD')
        div_list.append(f'{nid} [{node_level}, {kind_}, after {follows or "nothing"}] {txt(h)[:70] if h is not None else ""} | {note["text"][:140]}')
        first = True
        for c in note['cites']:
            kind = 'enacted_by' if (first and c['verb'] in ('original', 'added')) else 'amended_by'
            first = False
            dst = f"us:fr:{c['vol']}:{c['page']}"
            key = (nid, dst, kind)
            if key in edges:
                edges[key]['attrs'].setdefault('positions', [edges[key]['attrs']['position']]).append(c['position'])
                continue
            at = {'cite': c['raw'], 'date_printed': c['date_printed'], 'date': c['date'], 'position': c['position'],
                  'node_level': node_level, 'note_level': node_level,
                  'note_owner': f'{t} CFR ' + (f'{dv.level} {dv.label}' if node_level != 'group' else f'subject group "{txt(h) if h is not None else dv.label}"'),
                  'division_content': kind_, 'printed_after': follows, 'note_seq': seq[nid], 'verb': c['verb'],
                  'printed_verb': c['printed_verb'], 'printed_with': c['printed_with'], 'parse': note['parse'], 'checks': c['checks']}
            edges[key] = {'jurisdiction': J, 'src': nid, 'dst': dst, 'kind': kind, 'route': f'{node_level}_own_note',
                          'evidence': note['text'][:1500], 'source': src,
                          'attrs': {k: v for k, v in at.items() if v not in ('', [], None)}, '_c': c}
    unres = []
    for dv in divisions:
        for note in dv.ranges:
            if note.get('_from'):
                continue
            a_, b_ = note['range']
            stats['range notes'] = stats.get('range notes', 0) + 1
            if not (a_ in dv.sections and b_ in dv.sections) and not note.get('_moved') and not note.get('_whole'):
                stats['range notes whose sections are not found at their level (applied to none)'] += 1
                unres.append(f'{t} CFR {dv.level} {dv.label}: {note["text"][:200]} (sections at the level: {len(dv.sections)})')
    src_row = {'jurisdiction': J, 'id': f'us:ecfr:title-{t}:{date}:source-notes', 'kind': 'ecfr_title_xml',
               'label': f'eCFR title {t}, {date}: source notes', 'url': meta.get('source_url', ''), 'date': date,
               'sha256': sha256(xml), 'attrs': {'read_by': LOADER, 'file': str(meta['xml_path']), 'part': 'cfr_history'}}
    stats['sections in parse not in XML walk'] = len(miss_xml)
    stats['sections in XML walk not in parse'] = len(miss_parse)
    stats = dict(stats)
    stats['_range_notes_unresolved'] = unres
    stats['_range_by_order'] = order_applied
    stats['_division_notes'] = {f'{a} | {b}': v for (a, b), v in div_kinds.items()}
    stats['_division_note_list'] = div_list
    return t, list(edges.values()), occ, diag, stats, src_row, miss_xml[:20], miss_parse[:20], date


def sha256(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


K_NEIGHBOURS, TOL_DAYS = 5, 14
CONF_RANK = {'high': 3, 'medium': 2, 'low': 1}


class PageDates:


    def __init__(self, edges):
        pts = collections.defaultdict(set)
        self.same_vp = collections.defaultdict(collections.Counter)
        self.same_pd = collections.defaultdict(collections.Counter)
        for e in edges:
            c = e['_c']
            if c['checks'] or not c['date'] or not str(c['page']).isdigit():
                continue
            pts[c['vol']].add((int(c['page']), datetime.date.fromisoformat(c['date']).toordinal()))
            self.same_vp[(c['vol'], c['page'])][c['date']] += 1
            self.same_pd[(c['page'], c['date'])][c['vol']] += 1
        self.vols = {}
        for v, ss in pts.items():
            arr = sorted(ss)
            self.vols[v] = ([x for x, _ in arr], [y for _, y in arr])

    def fit(self, vol, page, iso):

        if vol not in self.vols or not str(page).isdigit() or not iso:
            return None
        pages, ords = self.vols[vol]
        p = int(page)
        i, j = bisect.bisect_right(pages, p), bisect.bisect_left(pages, p)
        lo_pts, hi_pts = ords[max(0, i - K_NEIGHBOURS):i], ords[j:j + K_NEIGHBOURS]
        year = vol + 1935
        lo = statistics.median(lo_pts) if lo_pts else datetime.date(year, 1, 1).toordinal()
        hi = statistics.median(hi_pts) if hi_pts else datetime.date(year, 12, 31).toordinal()
        lo, hi = min(lo, hi), max(lo, hi)
        d = datetime.date.fromisoformat(iso).toordinal()
        if p > pages[-1] * 1.15:
            return (False, int(hi - lo), (datetime.date.fromordinal(int(lo)).isoformat(), f'after page {pages[-1]}, the last clean page'))
        return (lo - TOL_DAYS <= d <= hi + TOL_DAYS, int(hi - lo),
                (datetime.date.fromordinal(int(lo)).isoformat(), datetime.date.fromordinal(int(hi)).isoformat()))


def conf_of(window):
    return 'high' if window <= 31 else 'medium' if window <= 120 else 'low'


def valid_date(y, m, d):
    try:
        return datetime.date(y, m, d).isoformat()
    except ValueError:
        return ''


def resolve(c, T, file_date):

    vol, page, ymd, checks = c['vol'], c['page'], c.get('ymd'), set(c['checks'])
    iso = c['date']
    nofr = any('read as' in x for x in checks)
    if 'volume or page is zero' in checks:
        return {'outcome': 'unresolved', 'reason': 'volume or page is zero'}
    if 'date is not a calendar date' in checks:
        same = T.same_vp.get((vol, page))
        if same:
            d = same.most_common(1)[0][0]
            return {'outcome': 'corrected', 'vol': vol, 'date': d, 'basis': 'same cite elsewhere', 'confidence': 'high'}
        return {'outcome': 'unresolved', 'reason': 'the printed day is not a calendar day and no clean copy of the cite exists'}
    date_checks = checks - {x for x in checks if 'read as' in x}
    if nofr and not date_checks:
        if iso and T.same_vp.get((vol, page), {}).get(iso):
            return {'outcome': 'confirmed', 'vol': vol, 'date': iso, 'basis': 'same cite elsewhere', 'confidence': 'high'}
        f = T.fit(vol, page, iso)
        if f and f[0]:
            return {'outcome': 'confirmed', 'vol': vol, 'date': iso, 'basis': 'page range', 'confidence': conf_of(f[1])}
        return {'outcome': 'unresolved', 'reason': f'read without "FR" but page {page} does not fit {iso} in volume {vol}'
                + (f' (expected {f[2][0]} to {f[2][1]})' if f else ' (no clean cites in that volume)')}
    if not ymd:
        return {'outcome': 'unresolved', 'reason': 'no printed date'}
    py, pm, pd = ymd
    plausible = bool(iso) and FR_START <= iso <= file_date
    a_fit = b_fit = None
    dA = valid_date(vol + 1935, pm, pd) if 1 <= vol <= 200 else ''
    if dA and dA <= file_date:
        a_fit = T.fit(vol, page, dA)
    vB = int(iso[:4]) - 1935 if plausible else None
    if vB and vB != vol:
        b_fit = T.fit(vB, page, iso)
    a_ok, b_ok = bool(a_fit and a_fit[0]), bool(b_fit and b_fit[0])


    vs = {v for v in T.same_pd.get((page, iso), {}) if v != vol} if plausible else set()
    same_a = {d for d in T.same_vp.get((vol, page), {}) if (int(d[5:7]), int(d[8:10])) == (pm, pd)}
    if len(vs) == 1 and not same_a:
        return {'outcome': 'corrected', 'vol': vs.pop(), 'date': iso, 'basis': 'same cite elsewhere',
                'confidence': 'medium' if a_ok else 'high'}
    if len(same_a) == 1 and not vs:
        return {'outcome': 'corrected', 'vol': vol, 'date': same_a.pop(), 'basis': 'same cite elsewhere',
                'confidence': 'medium' if b_ok else 'high'}
    if vs and same_a:
        return {'outcome': 'unresolved', 'reason': f'ambiguous: both readings are printed cleanly elsewhere (volume {sorted(vs)} on {iso}; '
                                                   f'volume {vol} on {sorted(same_a)})'}
    if a_ok and b_ok:

        lo_, hi_ = c.get('before') or '0000', c.get('after') or '9999'
        inA, inB = lo_ <= dA <= hi_, lo_ <= iso <= hi_
        if inA != inB and (c.get('before') or c.get('after')):
            if inA:
                return {'outcome': 'corrected', 'vol': vol, 'date': dA, 'basis': 'volume-year + note order', 'confidence': 'medium'}
            return {'outcome': 'corrected', 'vol': vB, 'date': iso, 'basis': 'page range + note order', 'confidence': 'medium'}
        return {'outcome': 'unresolved', 'reason': f'ambiguous: the page fits both volume {vol} on {dA} and volume {vB} on {iso}'
                                                   + ('' if (c.get('before') or c.get('after')) else '; no clean cite around it in the note')}
    if a_ok:
        return {'outcome': 'corrected', 'vol': vol, 'date': dA, 'basis': 'volume-year', 'confidence': conf_of(a_fit[1])}
    if b_ok:
        return {'outcome': 'corrected', 'vol': vB, 'date': iso, 'basis': 'page range', 'confidence': conf_of(b_fit[1])}
    why = []
    if a_fit:
        why.append(f'in volume {vol} page {page} is expected {a_fit[2][0]} to {a_fit[2][1]}, not {dA}')
    elif dA:
        why.append(f'volume {vol} has no clean cites')
    else:
        why.append(f'volume {vol} with the printed month and day gives no usable date')
    if b_fit:
        why.append(f'in volume {vB} (from the printed year) page {page} is expected {b_fit[2][0]} to {b_fit[2][1]}, not {iso}')
    elif vB:
        why.append(f'volume {vB} has no clean cites')
    return {'outcome': 'unresolved', 'reason': '; '.join(why)}


def correct(E, file_date):

    T = PageDates(E)
    done, log = {}, []
    for e in E:
        c = e['_c']
        if not c['checks']:
            continue
        k = (c['vol'], c['page'], c['date_printed'], tuple(sorted(c['checks'])))
        if k not in done:
            r = resolve(c, T, file_date)
            done[k] = r
            log.append(dict(r, cite=c['raw'], printed_vol=c['vol'], page=c['page'], printed_date=c['date_printed'],
                            checks=c['checks'], example=e['src']))
        r = done[k]
        at = e['attrs']
        at['correction_outcome'] = r['outcome']
        at['printed'] = {'cite': c['raw'], 'volume': c['vol'], 'page': c['page'], 'date': c['date_printed']}
        if r['outcome'] in ('corrected', 'confirmed'):
            at['corrected'] = {'volume': r['vol'], 'page': c['page'], 'date': r['date']}
            at['correction_basis'], at['confidence'] = r['basis'], r['confidence']
            at['date'] = r['date']
            e['dst'] = f"us:fr:{r['vol']}:{c['page']}"
        else:
            at['correction_reason'] = r['reason']

    merged, out = {}, []
    for e in E:
        k = (e['src'], e['dst'], e['kind'])
        if k in merged:
            m = merged[k]['attrs']
            m.setdefault('positions', [m['position']]).append(e['attrs']['position'])
            continue
        merged[k] = e
        out.append(e)
    E[:] = out
    return log


def doc_rows(E, src):
    by = collections.defaultdict(lambda: {'raw': collections.Counter(), 'dates': collections.Counter(), 'with': collections.Counter(),
                                          'sections': set(), 'notes': 0, 'checks': collections.Counter(), 'printed': collections.Counter(),
                                          'basis': collections.Counter(), 'conf': [], 'outcome': collections.Counter()})
    vp = {}
    for e in E:
        c, at, dst = e['_c'], e['attrs'], e['dst']
        D = by[dst]
        D['raw'][c['raw']] += 1
        if at.get('date'):
            D['dates'][at['date']] += 1
        if c['printed_with']:
            D['with'][c['printed_with']] += 1
        D['sections'].add(e['src'])
        D['notes'] += 1
        for x in c['checks']:
            D['checks'][x] += 1
        if at.get('correction_outcome'):
            D['outcome'][at['correction_outcome']] += 1
        if at.get('corrected'):
            D['printed'][c['raw']] += 1
            D['basis'][at['correction_basis']] += 1
            D['conf'].append(at['confidence'])
        vol, page = dst.split(':')[2:4]
        vp[dst] = (int(vol), page)
    rows = []
    for dst in sorted(by, key=lambda x: (vp[x][0], int(re.match(r'\d+', vp[x][1]).group()), vp[x][1])):
        D, (vol, page) = by[dst], vp[dst]
        date = (sorted(D['dates'].items(), key=lambda x: (-x[1], str(x[0])))[0][0]) if D['dates'] else ''


        top = lambda c, n=None: [k for k, _ in sorted(c.items(), key=lambda x: (-x[1], str(x[0])))][:n]
        attrs = {'volume': vol, 'page': page, 'date': date, 'cites_printed': top(D['raw'], 5),
                 'sections_linked': len(D['sections']), 'notes': D['notes'], 'lookup': 'not looked up',
                 'source': src}
        if len(D['dates']) > 1:
            attrs['dates_printed'] = {k: D['dates'][k] for k in top(D['dates'])}
        if D['with']:
            attrs['printed_with'] = top(D['with'], 10)
        if D['checks']:
            attrs['checks'] = dict(D['checks'])
        if D['outcome']:
            attrs['correction_outcome'] = dict(D['outcome'])
        if D['printed']:
            attrs['printed'] = top(D['printed'], 10)
            attrs['corrected'] = {'volume': vol, 'page': page, 'date': date}
            attrs['correction_basis'] = [b for b, _ in D['basis'].most_common()]
            attrs['confidence'] = min(D['conf'], key=lambda x: CONF_RANK[x])
        rows.append({'jurisdiction': J, 'id': dst, 'kind': 'fr_document', 'label': f'{vol} FR {page}', 'text': '', 'source_url': '',
                     'fingerprint': '', 'parent': '', 'attrs': jdump(attrs)})
    return rows


def review(prev, E, DIAG, summary):


    import pyarrow.parquet as pq
    prev = Path(prev)
    pe, pb = prev / 'edges__history.parquet', prev / 'build_info.json'
    had = pe.exists()
    b_src, b_unres, b_partial = set(), set(), set()
    if had:
        t = pq.read_table(pe, columns=['src', 'evidence', 'attrs']).to_pydict()
        for src, ev, at in zip(t['src'], t['evidence'], t['attrs']):
            b_src.add(src)
            a = json.loads(at or '{}')
            if a.get('correction_outcome') == 'unresolved':
                b_unres.add((a.get('printed') or {}).get('cite') or a.get('cite'))
            if a.get('parse') == 'partial':
                b_partial.add(ev)
    binfo = json.load(open(pb)) if pb.exists() else {}
    b_partial |= set(binfo.get('notes_without_cite', []))
    b_ranges = set(binfo.get('range_notes_unresolved', []))
    unres = {}
    for e in E:
        a = e['attrs']
        if a.get('correction_outcome') == 'unresolved':
            c = a['printed']['cite']
            if c not in b_unres:
                unres.setdefault(c, {'cite': c, 'reason': a.get('correction_reason', ''), 'sections': []})['sections'].append(e['src'])
    partial = sorted({e['evidence'] for e in E if e['attrs'].get('parse') == 'partial'} - b_partial)
    partial += sorted(set(summary.get('notes_without_cite', [])) - b_partial)
    linked = {e['src'] for e in E}
    lost = sorted(r['section'] for r in DIAG if r['has_text'] and not r['reserved'] and r['section'] not in linked and r['section'] in b_src)
    out = {'compared_with': str(prev) if had else 'no previous cfr_history part: every item of each kind is listed',
           'unresolved_typo_cites': sorted(unres.values(), key=lambda x: x['cite']),
           'partial_notes': partial,
           'range_notes_unresolved': sorted(set(summary.get('range_notes_unresolved', [])) - b_ranges),
           'sections_lost_all_links': lost}
    out['counts'] = {k: len(v) for k, v in out.items() if isinstance(v, list)}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--staging', default=str(lib.STAGING_DIR))
    ap.add_argument('--titles', default='', help='comma-separated CFR titles; defaults to every supplied title')
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--diagnostics', default='', help='folder for section_notes.parquet (one row per section; not a store table)')
    ap.add_argument('--review-against', default='', help='folder containing the baseline links and their recorded counts')
    a = ap.parse_args()
    parses = required_path('RC_CFR_PARSE')
    titles = sorted(int(m.group(1)) for p in glob.glob(str(parses / 'cfr_title*.json')) if (m := re.fullmatch(r'cfr_title(\d+)\.json', Path(p).name)))
    if a.titles:
        titles = [t for t in titles if str(t) in a.titles.split(',')]
    if not titles:
        raise SystemExit(f'no parse files (cfr_title<N>.json) in {parses}')
    out = Path(a.staging) / 'cfr_history'
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    E, DIAG, SRC, stats, missing, dates, unresolved = [], [], [], collections.Counter(), {}, set(), []
    by_order, div_kinds, div_list = [], collections.Counter(), []
    with Pool(a.workers) as pool:
        order = sorted(titles, key=lambda x: -os.path.getsize(required_path('RC_CFR_PARSE') / f'cfr_title{x}.json'))
        for t, e, occ, diag, st, srow, mx, mp, date in pool.imap_unordered(load_title, [(x,) for x in order]):
            unresolved += st.pop('_range_notes_unresolved')
            by_order += st.pop('_range_by_order')
            div_kinds.update(st.pop('_division_notes'))
            div_list += st.pop('_division_note_list')
            E += e; DIAG += diag; SRC.append(srow); stats.update(st); dates.add(date)
            if mx or mp:
                missing[t] = {'in_parse_not_xml': mx, 'in_xml_not_parse': mp}
            print(f'  title {t}: {len(diag)} sections, {len(e)} edges, {time.time() - t0:.0f}s', flush=True)


    if not dates:
        raise SystemExit('no eCFR date in the parse files')
    date = max(dates)
    src = f'ecfr {" and ".join(sorted(dates))} source note ({LOADER})'
    log = correct(E, date)
    docs = doc_rows(E, src)
    have = {r['id'] for r in docs}
    dangling = [e for e in E if e['dst'] not in have]
    if dangling:
        raise SystemExit(f'{len(dangling)} edges to an fr_document not made')
    enacted = {e['src'] for e in E if e['kind'] == 'enacted_by'}
    cnt = collections.Counter((r['outcome'], r.get('basis', ''), r.get('confidence', '')) for r in log)
    edges_out = collections.Counter(e['attrs'].get('correction_outcome') for e in E if e['attrs'].get('correction_outcome'))
    for r in DIAG:
        r['enacted'] = r['section'] in enacted
    counts = {'fr_documents': write_table(docs, 'nodes', out / 'nodes__fr_documents.parquet'),
              'history': write_table(E, 'edges', out / 'edges__history.parquet'),
              'sources': write_table(sorted(SRC, key=lambda r: r['id']), 'sources', out / 'sources__ecfr_source_notes.parquet')}
    if a.diagnostics:
        import pyarrow as pa
        import pyarrow.parquet as pq
        Path(a.diagnostics).mkdir(parents=True, exist_ok=True)
        json.dump(log, atomic_open(Path(a.diagnostics) / 'corrections.json', 'w'), indent=1, default=str)
        json.dump(sorted(div_list), atomic_open(Path(a.diagnostics) / 'division_notes.json', 'w'), indent=1)
        atomic_call(pq.write_table, pa.Table.from_pylist(DIAG), Path(a.diagnostics) / 'section_notes.parquet', compression='zstd')
    kinds = collections.Counter((e['kind'], e['route']) for e in E)
    summary = {'ecfr_date': date, 'ecfr_dates': sorted(dates), 'titles': len(titles), 'rows': counts, 'sections': len(DIAG),
               'edges_by_kind_route': {f'{k} {r}': v for (k, r), v in sorted(kinds.items())}, 'stats': dict(stats),
               'section_walk_mismatch': missing, 'range_notes_unresolved': sorted(unresolved), 'range_notes_by_section_order': by_order,
               'division_notes_by_level_and_content': dict(sorted(div_kinds.items())),
               'corrections_distinct_cites_by_outcome_basis_confidence': {' | '.join(k): v for k, v in sorted(cnt.items())},
               'corrections_edges_by_outcome': dict(edges_out),
               'notes_without_cite': sorted({r['note_text'] for r in DIAG if r['parse'] == 'no_cite'}),
               'seconds': round(time.time() - t0, 1)}
    json.dump(summary, atomic_open(out / 'build_info.json', 'w'), indent=1, default=str)
    print(json.dumps({k: v for k, v in summary.items() if k != 'notes_without_cite'}, indent=1, default=str))
    if a.review_against:
        rv = review(a.review_against, E, DIAG, summary)
        json.dump(rv, atomic_open(out / 'review.json', 'w'), indent=1, default=str)
        print('Comparison ' + json.dumps(rv['counts']))


if __name__ == '__main__':
    main()
