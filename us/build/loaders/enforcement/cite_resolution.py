"""Normalize and trace citations through current and historical federal law."""
from pathlib import Path
from us.build.resources import configured_path, required_path
import collections
import datetime
import glob
import html
import json
import os
import re
LOOKALIKE = {'O': '0', 'o': '0', 'l': '1', 'I': '1', 'S': '5'}
SEC_PARTS = ('240', '230', '242', '270', '275')
SUBCHAPTER_T = range(175, 186)
TODAY = datetime.date.today().isoformat()
GENERIC_HEADING_WORDS = {'definitions', 'definition', 'purpose', 'scope', 'and', 'applicability', 'authority', 'general', 'effective', 'date', 'dates', 'policy', 'of', 'the', 'this', 'part', 'subpart', 'reserved', 'statutory', 'application', 'applications', 'severability', 'terms', 'used', 'in', 'cross', 'references', 'reference', 'other', 'provisions'}

class Tree:

    def __init__(self, con, prefix=''):
        q = lambda sql: con.execute(sql.replace('{R}', prefix)).fetchall()
        self.cfr = {i for i, in q("select id from {R}nodes where kind = 'cfr_section'")}
        self.cfr_units = {i: p for i, p in q("select id, parent from {R}nodes where kind in ('cfr_subpart', 'cfr_part', 'cfr_subchapter', 'cfr_chapter', 'cfr_title')")}
        self.parent = {i: p for i, p in q("select id, parent from {R}nodes where kind = 'cfr_section'")}
        self.parent.update(self.cfr_units)
        self.usc = collections.defaultdict(dict)
        for i, p in q("select id, parent from {R}nodes where kind = 'statute' and id like 'us:usc:%'"):
            _, _, t, sec = i.split(':', 3)
            self.usc[t].setdefault(sec.lower(), sec)
            self.parent[i] = p
        for i, p in q("select id, parent from {R}nodes where kind like 'usc_%'"):
            self.parent[i] = p
        self.nodes_usc = {f'us:usc:{t}:{s}' for t, d in self.usc.items() for s in d.values()}
        self.stub = {i for i, in q("select id from {R}nodes where kind = 'cfr_section' and load_id = 'rules-build' and coalesce(trim(text), '') = ''")}

    def usc_id(self, title, sec):
        s = self.usc.get(str(title), {}).get(sec.lower())
        return f'us:usc:{title}:{s}' if s else None

    def common_unit(self, a, b):

        def chain(x):
            out = []
            while x in self.parent and self.parent[x]:
                x = self.parent[x]
                out.append(x)
            return out
        cb = set(chain(b))
        u = next((u for u in chain(a) if u in cb), None)
        return u if u and u.count(':') > 2 else None

def _lookalike_variants(sec):
    pos = [k for k, ch in enumerate(sec) if ch in LOOKALIKE]
    if not pos:
        return []
    out = {''.join((LOOKALIKE.get(ch, ch) if k in pos else ch for k, ch in enumerate(sec)))}
    for k in pos:
        out.add(sec[:k] + LOOKALIKE[sec[k]] + sec[k + 1:])
    return sorted(out)

def _sec_rule_forms(rule):
    forms = {rule, re.sub('\\(([A-Za-z])\\)', '\\1', rule)}
    forms |= {f[:m.start()] + f[m.start():].lower() for f in list(forms) for m in [re.search('[A-Z]', f)] if m}
    return forms

def correct_cfr(tree, title, sec):
    t = str(int(title))
    part = sec.split('.')[0]
    sub = f'us:cfr:{t}:{part}:subpart:{sec}'
    if '.' in sec and sub in tree.cfr_units:
        return (sub, 'subpart_cited')
    cands = collections.OrderedDict()

    def add(s, rule):
        i = f'us:cfr:{t}:{s}'
        if i in tree.cfr and i not in cands:
            cands[i] = rule
    for v in _lookalike_variants(sec):
        add(v, 'lookalike_character')
    m = re.match('^(\\d+[a-z]?\\.\\d+[A-Za-z]*)0?(\\d+)$', sec)
    if m and re.search('[A-Za-z]$', m.group(1)):
        add(f'{m.group(1)}-{m.group(2)}', 'dash_dropped')
    m = re.match('^(\\d+[a-z]?\\.\\d+)([A-Za-z])$', sec)
    if m and (not (t == '17' and part in SEC_PARTS)):
        add(m.group(1), 'letter_trimmed')
    m = re.match('^(\\d+)\\.(.+)$', sec)
    if t == '17' and m and (m.group(1) in SEC_PARTS):
        rule = m.group(2)
        forms = _sec_rule_forms(rule)
        d = re.match('^(\\d+[a-z]+)0?(\\d+)$', rule)
        if d:
            forms.add(f'{d.group(1)}-{d.group(2)}')
        hits = {f'us:cfr:17:{p}.{f}' for p in SEC_PARTS for f in forms} & tree.cfr
        if re.fullmatch('\\d+', rule) and any((i.startswith(f'us:cfr:17:{m.group(1)}.{rule}-') for i in tree.cfr)):
            hits = set()
        if len(hits) == 1:
            i = hits.pop()
            cands.setdefault(i, 'sec_rule_part')
    sp = re.match('^(\\d+\\.\\d+[a-z]?)-(\\d+\\.\\d+[a-z]?)$', sec)
    if sp and f'us:cfr:{t}:{sp.group(1)}' in tree.cfr and (f'us:cfr:{t}:{sp.group(2)}' in tree.cfr):
        u = tree.common_unit(f'us:cfr:{t}:{sp.group(1)}', f'us:cfr:{t}:{sp.group(2)}')
        if u:
            cands[u] = 'span_to_unit'
    if len(cands) == 1:
        return next(iter(cands.items()))
    return (None, None)

def correct_cfr_stub(tree, title, sec, printed='', paragraph=None):
    t = str(int(title))
    if f'us:cfr:{t}:{sec}' not in tree.stub or not sec or sec[-1] not in LOOKALIKE:
        return (None, None)
    after = bool(paragraph) or bool(re.search(re.escape(sec) + '\\s*\\(', printed or ''))
    if not after:
        return (None, None)
    hits = [f'us:cfr:{t}:{v}' for v in _lookalike_variants(sec) if f'us:cfr:{t}:{v}' in tree.cfr and f'us:cfr:{t}:{v}' not in tree.stub]
    return (hits[0], 'lookalike_character') if len(hits) == 1 else (None, None)

def official_successors(path):
    import csv
    if not os.path.exists(path):
        return {}
    out = collections.defaultdict(list)
    for r in csv.DictReader(open(path, encoding='utf-8')):
        out[r['old_section_id']].append(r)
    return dict(out)

def _lettered_siblings(tree, t, num):
    n = num.lower()
    return sorted((s for k, s in tree.usc.get(str(t), {}).items() if k.startswith(n) and k[len(n):len(n) + 1].isalpha()))

def _span_ends(sec):
    m = re.match('^([0-9]+[A-Za-z]{0,3})[-–]([0-9]+[A-Za-z]{0,3})$', sec)
    if not m:
        return None
    a, b = m.groups()
    da, db = (re.match('\\d+', a).group(), re.match('\\d+', b).group())
    if int(db) < int(da) and len(db) < len(da):
        b = da[:len(da) - len(db)] + b
    return (a, b)

def raw_usc_section(raw):
    m = re.search('U\\.?\\s*S\\.?\\s*C\\.?\\s*A?\\.?\\s*(?:§+\\s*)?([0-9][0-9A-Za-z]*(?:[-–][0-9][0-9A-Za-z]*)?)', raw or '')
    return m.group(1) if m else None

def raw_usc_paragraph(raw):
    m = re.search('U\\.?\\s*S\\.?\\s*C\\.?\\s*A?\\.?\\s*(?:§+\\s*)?[0-9][0-9A-Za-z\\-]*((?:\\s?\\([0-9A-Za-z]+\\))+)', raw or '')
    return m.group(1).replace(' ', '').lower() if m else None

def correct_usc(tree, title, sec):
    t = str(title)
    if not t.isdigit() or not sec:
        return (None, None)
    cands = collections.OrderedDict()
    if 'l' in sec or 'O' in sec or 'o' in sec:
        v = sec.replace('l', '1').replace('O', '0').replace('o', '0')
        i = tree.usc_id(t, v)
        if i and (not _lettered_siblings(tree, t, v)):
            cands[i] = 'lookalike_character'
    if re.fullmatch('[0-9]+1', sec):
        i = tree.usc_id(t, sec[:-1] + 'l')
        if i:
            cands.setdefault(i, 'lookalike_character')
    ends = _span_ends(sec)
    if ends and _num_key(ends[0]) and _num_key(ends[1]) and (_num_key(ends[1]) <= _num_key(ends[0])):
        ends = None
    if ends:
        a, b = (tree.usc_id(t, ends[0]), tree.usc_id(t, ends[1]))
        if a and b and (a != b):
            u = tree.common_unit(a, b)
            if u:
                cands.setdefault(u, 'span_to_unit')
    if len(cands) == 1:
        return next(iter(cands.items()))
    return (None, None)

def range_entry(tree, title, sec):
    t, s = (str(title), (sec or '').lower())
    if not t.isdigit() or not re.fullmatch('\\d+[a-z]*(?:-\\d{1,2}[a-z]?)?', s):
        return (None, None)
    k = _num_key(s)
    if not k:
        return (None, None)
    if not hasattr(tree, '_ranges'):
        tree._ranges = collections.defaultdict(list)
        for tt, d in tree.usc.items():
            for low, spelled in d.items():
                if '_to_' in low:
                    a, b = low.split('_to_', 1)
                    ka, kb = (_num_key(a), _num_key(b))
                    if ka and kb:
                        tree._ranges[tt].append((ka, kb, f'us:usc:{tt}:{spelled}'))
    hits = [i for a, b, i in tree._ranges.get(t, []) if a <= k <= b]
    return (hits[0], 'moved_to_range_entry:exact') if len(hits) == 1 else (None, None)

def _iso(d):
    return str(d)[:10] if d else None

class CfrHistory:

    def __init__(self, con, tree, amendments, wanted):
        self.tree = tree
        self.wanted = wanted
        con.execute('create or replace temp table _want(t bigint, sec varchar)')
        con.executemany('insert into _want values (?, ?)', [(int(t), s) for t, s in wanted])
        parts = {(t, s.split('.')[0]) for t, s in wanted}
        con.execute('create or replace temp table _want_part(t bigint, part varchar)')
        con.executemany('insert into _want_part values (?, ?)', [(int(t), p) for t, p in parts])
        v = f"'{amendments}/ecfr_versions.parquet'"
        L = f"'{amendments}/lsa_links.parquet'"
        self.ver = {}
        for t, ident, first, last, removed, name in con.execute(f'\n                select title, identifier, min(date), max(date), max(date) filter (where removed),\n                       arg_max(name, date) filter (where not removed)\n                from read_parquet({v}) e\n                where exists (select 1 from _want_part w where w.t = e.title and w.part = e.part)\n                group by 1, 2').fetchall():
            self.ver[str(t), ident] = dict(first=first, last=last, removed=removed, name=name)
        self.lsa = collections.defaultdict(list)
        for row in con.execute(f"\n                select title, section, range_end, label_kind, action, issue, raw_line, citation, publication_date, effective_on,\n                       target_fr_document_id, node_note\n                from read_parquet({L}) l\n                where not coalesce(is_proposed, false) and label_kind in ('section', 'section_range', 'part')\n                  and exists (select 1 from _want_part w where w.t = l.title and w.part = l.part)").fetchall():
            self.lsa[str(row[0]), row[3]].append(row)
        self.t_keep = {}
        for i, text in con.execute("""select id, text from federal_rules.nodes where kind = 'cfr_section' and id like 'us:cfr:46:1%'
                                      and text like '%applicable to the vessel on March 10, 1996%'""").fetchall():
            p = int(i.split(':')[3].split('.')[0])
            if p in SUBCHAPTER_T:
                q = re.search('[^.]*applicable to the vessel on March 10, 1996[^.]*\\.', text)
                self.t_keep.setdefault(p, (i, q.group(0).strip() if q else ''))
        self.headings = collections.defaultdict(list)
        for i, attrs in con.execute("select id, json_extract_string(attrs, '$.heading') from federal_rules.nodes where kind = 'cfr_section'").fetchall():
            _, _, t, sec = i.split(':', 3)
            if '.' in sec and attrs:
                self.headings[t, sec.split('.', 1)[1]].append((i, _norm_heading(attrs)))

    def _lsa_for(self, t, sec):
        part = sec.split('.')[0]
        rows = [r for r in self.lsa[t, 'section'] if r[1] == sec]
        for r in self.lsa[t, 'section_range']:
            if r[1] and r[2] and (r[1].split('.')[0] == part) and _in_range(sec, r[1], r[2]):
                rows.append(r)
        return rows

    def explain(self, cited_id, years):
        _, _, t, sec = cited_id.split(':', 3)
        part = sec.split('.')[0]
        out = dict(cited_id=cited_id, id_kind='cfr_section', outcome='not_found', rule=None, removed_on=None, date_basis=None, successor_ids=None, applies_through=None, heading=None, reason=None, evidence=None, evidence_source=None)
        ver = self.ver.get((t, sec))
        lsa = self._lsa_for(t, sec)
        removed = [r for r in lsa if re.match('\\s*(Removed|Removed and reserved)\\b', r[4] or '') or (r[3] == 'section_range' and re.search('\\bremoved\\b', r[4] or '', re.I))]
        redes = []
        for r in lsa:
            m = re.search('Redesignated as (?:new )?(?:§+\\s*)?([0-9][0-9A-Za-z.()]*[0-9A-Za-z](?:--?[0-9][0-9A-Za-z.()]*[0-9A-Za-z])?)', r[4] or '')
            if not m:
                continue
            new = m.group(1)
            rg = re.match('^(\\d+)\\.(\\d+)-{1,2}\\d+\\.(\\d+)$', new)
            if rg and r[3] == 'section_range':
                lo = _sec_key(r[1])
                k = _sec_key(sec)
                if lo and k and (not k[2]):
                    new = f'{rg.group(1)}.{int(rg.group(2)) + k[1] - lo[1]}'
            elif '-' in new and '.' in new.split('-')[-1]:
                continue
            redes.append((r, new))
        if ver:
            out['heading'] = _clean_heading(ver['name'])
        if redes:
            r, new = sorted(redes, key=lambda x: x[0][5])[-1]
            new_id = f'us:cfr:{t}:{new}'
            out.update(outcome='moved' if new_id in self.tree.cfr else 'removed', rule='lsa_redesignated', removed_on=_iso(r[9]) or _iso(r[8]) or r[5], date_basis=_basis(r), successor_ids=new_id if new_id in self.tree.cfr else None, reason=f'redesignated as {t} CFR {new} ({r[7] or r[5]})' + ('' if new_id in self.tree.cfr else '; that section is not in the current CFR either'), evidence=_line(r[6]), evidence_source=f'List of CFR Sections Affected, issue {r[5]}')
            return out
        if ver and ver['removed']:
            out.update(outcome='removed', rule='ecfr_versioner_removed', removed_on=_iso(ver['removed']), date_basis='eCFR versioner: date removed', reason=f'in the eCFR from {ver['first']} (start of its record) until removed on {ver['removed']}', evidence=f'eCFR versioner title {t}, identifier {sec}: {ver['name']}; removed {ver['removed']}', evidence_source=f'eCFR versioner (https://www.ecfr.gov/api/versioner/v1/versions/title-{t}.json)')
        elif removed:
            r = sorted(removed, key=lambda x: x[5])[-1]
            out.update(outcome='removed', rule='lsa_removed', removed_on=_iso(r[9]) or _iso(r[8]) or r[5], date_basis=_basis(r), reason=f'removed by {r[7] or 'a Federal Register document'} (LSA {r[5]})', evidence=_line(r[6]), evidence_source=f'List of CFR Sections Affected, issue {r[5]}')
        elif ver:
            out.update(outcome='removed', rule='ecfr_versioner_last_seen', removed_on=_iso(ver['last']), date_basis='eCFR versioner: last version listed', reason=f'in the eCFR versioner {ver['first']} to {ver['last']}, not a node of the current tree', evidence=f'eCFR versioner title {t}, identifier {sec}: {ver['name']}', evidence_source='eCFR versioner')
        elif lsa:
            first, last = (min((r[5] for r in lsa)), max((r[5] for r in lsa)))
            r = sorted(lsa, key=lambda x: x[5])[-1]
            out.update(outcome='removed', rule='lsa_listed_no_removal', removed_on=None, reason=f'the LSA lists changes to it ({first} to {last}) but no removal or redesignation: removed with a revision of its part or subpart, as far as the LSA shows ({r[11] or 'no note'})', evidence=_line(r[6]), evidence_source=f'List of CFR Sections Affected, issues {first} to {last}')
        if out['outcome'] == 'removed':
            if out['heading'] and (not set(_norm_heading(out['heading']).split()) <= GENERIC_HEADING_WORDS):
                succ = [i for i, h in self.headings.get((t, sec.split('.', 1)[1]), []) if h == _norm_heading(out['heading']) and i != cited_id]
                if len(succ) == 1:
                    out.update(outcome='moved', successor_ids=succ[0], rule=out['rule'] + '+same_heading', reason=out['reason'] + f'; its last heading "{out['heading']}" is the heading of {succ[0].split(':')[2]} CFR {succ[0].split(':')[3]}, the same number in another part')
            return out
        members = {k: v for k, v in self.ver.items() if k[0] == t and k[1].startswith(sec + '-')}
        if '.' in sec and members and all((v['removed'] for v in members.values())):
            last = max((v['removed'] for v in members.values()))
            out.update(outcome='removed', rule='subpart_sections_removed', removed_on=_iso(last), date_basis='eCFR versioner: date removed', reason=f'cited as a subpart; its {len(members)} sections ({min(members)[1]} to {max(members)[1]}) were removed by {last}', evidence='; '.join((f'{k[1]} removed {v['removed']}' for k, v in sorted(members.items())[:6])), evidence_source='eCFR versioner')
            return out
        if t == '46' and part.isdigit() and (int(part) in SUBCHAPTER_T) and re.fullmatch('\\d+\\.\\d{2}(-\\d+)?[a-z]?', sec):
            keep = self.t_keep.get(int(part))
            out.update(outcome='removed', rule='subchapter_t_before_1996', removed_on='1996-03-11', date_basis='date the 1996 rules took effect', applies_through=keep[0] if keep else None, reason='numbering of the small passenger vessel rules (46 CFR subchapter T) before the rewrite that took effect on March 11, 1996; a vessel built before then still complies with the rules applicable to it on March 10, 1996' + (f' ({keep[0].split(':')[3]})' if keep else ' (this part has no such section; 46 CFR 177.115 to 183.115 do)') + '. Not checked against a 1995 edition of the CFR.', evidence=keep[1] if keep else None, evidence_source='current text of 46 CFR ' + (keep[0].split(':')[3] if keep else '177.115 to 183.115') + ' (eCFR)')
            return out
        pr = [r for r in self.lsa[t, 'part'] if r[1] in (None, '') and re.search('\\bremoved\\b', r[4] or '', re.I) and re.match(f'\\s*(?:Part\\s+)?{re.escape(part)}\\b', r[6] or '')]
        if pr and f'us:cfr:{t}:{part}' not in self.tree.cfr_units:
            r = sorted(pr, key=lambda x: x[5])[-1]
            out.update(outcome='removed', rule='lsa_part_removed', removed_on=_iso(r[9]) or _iso(r[8]) or r[5], date_basis=_basis(r), reason=f'part {part} removed (LSA {r[5]}); the section itself is not listed', evidence=_line(r[6]), evidence_source=f'List of CFR Sections Affected, issue {r[5]}')
            return out
        rv = [r for r in self.lsa[t, 'part'] if r[1] in (None, '') and re.match('\\s*Revised\\b', r[4] or '') and re.match(f'\\s*(?:Part\\s+)?{re.escape(part)}\\b', r[6] or '')]
        if rv and years and (f'us:cfr:{t}:{part}' in self.tree.cfr_units):
            later = [r for r in rv if int(str(_iso(r[9]) or _iso(r[8]) or r[5])[:4]) >= min(years)]
            if later:
                r = sorted(later, key=lambda x: x[5])[0]
                out.update(outcome='removed', rule='lsa_part_revised', removed_on=_iso(r[9]) or _iso(r[8]) or r[5], date_basis=_basis(r), reason=f'part {part} was revised as a whole ({r[7] or 'LSA ' + r[5]}) after the first charge citing this section, and the current part has no such section: it went with the revision, as far as the LSA shows (the section itself is not listed)', evidence=_line(r[6]), evidence_source=f'List of CFR Sections Affected, issue {r[5]}')
                return out
        has_part = f'us:cfr:{t}:{part}' in self.tree.cfr_units
        dash = re.fullmatch('\\d+[a-z]?\\.\\d+[a-z]?-\\d+[a-z]?', sec)
        early = years and max(years) < 1997
        if early:
            rule, why = ('charged_before_lsa_record', f'cited only in {min(years)} to {max(years)}, before the LSA the database holds (1997 on): may have been removed before 1997')
        elif not re.fullmatch('\\d+[a-z]?\\.\\d+(-\\d+)?', sec):
            rule, why = ('not_a_section_number', 'not shaped like a CFR section number (a misread cite)')
        elif has_part:
            rule, why = ('no_record_dash_numbered' if dash else 'no_record_part_current', 'part in the current CFR; no LSA (1997 on) or eCFR versioner (2017 on) record of this section: a misread number, or removed before 1997')
        else:
            rule, why = ('no_record_part_absent', 'part not in the current CFR and no LSA record of it: removed before 1997 or a misread cite')
        out.update(rule=rule, reason=why)
        return out

def _norm_heading(h):
    return re.sub('[^a-z0-9]+', ' ', re.sub('^\\s*§+\\s*[0-9A-Za-z.\\-()]+\\s*', '', h or '').lower()).strip()

def _clean_heading(h):
    return re.sub('^\\s*§+\\s*[0-9A-Za-z.\\-()]+\\s*', '', h or '').strip() or None

def _line(s):
    return re.sub('\\.{3,}', ' ... ', re.sub('\\s+', ' ', s or '')).strip()

def _basis(r):
    return 'Federal Register document: effective date' if r[9] else 'Federal Register document: publication date' if r[8] else 'LSA issue month'

def _sec_key(s):
    m = re.match('^(\\d+)\\.(\\d+)([a-z]*)$', s)
    return (int(m.group(1)), int(m.group(2)), m.group(3)) if m else None

def _in_range(sec, lo, hi):
    k, a, b = (_sec_key(sec), _sec_key(lo), _sec_key(hi.split('--')[-1]))
    return bool(k and a and b and (a <= k <= b))

def _cells(tr):
    return [re.sub('\\s+', ' ', html.unescape(re.sub('<[^>]+>', ' ', td))).strip() for td in re.findall('<td[^>]*>(.*?)</td>', tr, re.S)]

def _num_key(s):
    m = re.match('^(\\d+)([a-z]*)(?:-(\\d+))?$', s.lower())
    return (int(m.group(1)), m.group(2), int(m.group(3) or 0)) if m else None

class UscHistory:

    def __init__(self, uslm=None):
        rel = None
        if uslm and os.path.exists(f'{uslm}/release_point.json'):
            rel = json.load(open(f'{uslm}/release_point.json')).get('release_point')
        self.release = rel
        self.enacted = {}
        self.rows = collections.defaultdict(list)
        for f in sorted(glob.glob(f'{uslm}/usc*@{rel or '*'}.xml')) if uslm else []:
            self.add_title(str(int(re.search('usc(\\d+)', os.path.basename(f)).group(1))), open(f, encoding='utf-8').read())

    def add_title(self, t, s):
        e = re.search('<note topic="enacting"[^>]*>(.*?)</note>', s, re.S)
        if e:
            d = re.search('<date date="(\\d{4}-\\d{2}-\\d{2})"', e.group(1)) or re.search('/us/act/(\\d{4}-\\d{2}-\\d{2})/', e.group(1))
            if d:
                self.enacted[t] = (d.group(1), re.sub('\\s+', ' ', html.unescape(re.sub('<[^>]+>', '', e.group(1)))).strip())
        for m in re.finditer('Table Showing Disposition of All Sections of Former Title\\s*</span>\\s*([0-9]+)', s):
            if m.group(1) != t:
                continue
            body = s[m.end():s.find('</table>', m.end())]
            for tr in re.findall('<tr[^>]*>(.*?)</tr>', body, re.S):
                c = _cells(tr)
                if len(c) >= 2:
                    self.rows[t].append((_former_tokens(c[0]), c[-1], c[0]))

    def explain(self, tree, cited_id, years, sources):
        out = dict(cited_id=cited_id, id_kind='statute', outcome='not_found', rule=None, removed_on=None, date_basis=None, successor_ids=None, applies_through=None, heading=None, reason=None, evidence=None, evidence_source=None)
        if not cited_id.startswith('us:usc:'):
            out.update(outcome='outside_rules', rule='state_statute', reason='a state statute id; the rules database holds federal law')
            return out
        if cited_id.count(':') < 3:
            out.update(rule='not_a_section_id', reason='not shaped like a U.S. Code section id')
            return out
        _, _, t, sec = cited_id.split(':', 3)
        if not t.isdigit() or int(t) > 54:
            out.update(rule='not_a_code_title', reason=f'title {t} is not a title of the U.S. Code')
            return out
        if not re.match('^[1-9][0-9]*[a-z]*', sec):
            out.update(rule='not_a_section_number', reason='not a section number (a misread cite)')
            return out
        v = sec.replace('l', '1')
        if 'l' in sec and tree.usc_id(t, v) and _lettered_siblings(tree, t, v):
            sib = _lettered_siblings(tree, t, v)
            out.update(rule='lookalike_ambiguous', reason=f'read as {t} U.S.C. {v} with the letter l for the digit 1, but {', '.join(sib[:4])}{(' ...' if len(sib) > 4 else '')} also exist and the reader may have dropped a letter (OCR "183lo" is 1831o): not applied')
            return out
        hits = [(r, txt, raw) for r, txt, raw in self.rows.get(t, []) if _former_has(r, sec)]
        if hits:
            date, law = self.enacted.get(t, (None, None))
            succ, other = ([], [])
            for _, txt, _ in hits:
                s, o = _targets(t, txt)
                succ += s
                other += o
            succ = list(dict.fromkeys((i for i in succ if i in tree.nodes_usc or tree.usc_id(i.split(':')[2], i.split(':')[3]))))
            plausible = 'fjc_criminal' in sources or (date and years and (min(years) <= int(date[:4]) + 2))
            ev = '; '.join((f'former {t} U.S.C. {raw} -> {txt}' for _, txt, raw in hits))
            src = f'OLRC USLM XML release {self.release}, title {t}: Table Showing Disposition of All Sections of Former Title {t}'
            if not plausible:
                out.update(rule='former_number_cited_long_after', reason=f'a former section of title {t}, which was re-enacted as positive law on {date or 'a date not read'}; cited {min(years)} to {max(years)} by {', '.join(sorted(sources))}, long after: most likely a misread cite, not that section', evidence=ev, evidence_source=src)
                return out
            outcome = 'renumbered' if succ else 'repealed' if any(('Rep' in x for x in other)) else 'removed'
            out.update(outcome=outcome, rule='former_section_disposition', removed_on=date, date_basis='date the title was enacted as positive law', successor_ids=';'.join(succ) or None, reason=f'a section of title {t} before it was re-enacted as positive law on {date} ({law}); ' + (f'now {', '.join((x.split(':')[2] + ' U.S.C. ' + x.split(':')[3] for x in succ))}' if succ else ', '.join(sorted(set(other))) or 'no successor named'), evidence=ev, evidence_source=src)
            return out
        if t in self.enacted:
            out.update(rule='no_section_positive_law_title', reason=f'title {t} was re-enacted as positive law on {self.enacted[t][0]}; no current section and no former section by this number in its disposition table: a misread cite')
        else:
            out.update(rule='no_section_or_placeholder', reason=f'the current Code (release {self.release}) has no section and no repealed or transferred placeholder by this number: a misread cite, or an act section number read as a Code section')
        return out

def _former_tokens(cell):
    c = re.sub('\\([^()]*\\)', ' ', cell)
    c = re.sub('\\([^()]*\\)', ' ', c)
    out = []
    for tok in re.split('[,;]', c):
        tok = tok.strip().replace(' ', '')
        if not tok:
            continue
        m = re.match('^([0-9]+[a-z]*(?:-[0-9]+)?)[–—]([0-9]+[a-z]*(?:-[0-9]+)?)$', tok)
        if m:
            out.append((m.group(1), m.group(2)))
        elif re.match('^[0-9]+[a-z]*(?:-[0-9]+)?$', tok):
            out.append(tok)
    return out

def _former_has(tokens, sec):
    k = _num_key(sec)
    for tok in tokens:
        if isinstance(tok, tuple):
            a, b = (_num_key(tok[0]), _num_key(tok[1]))
            if k and a and b and (a <= k <= b):
                return True
        elif tok.lower() == sec.lower():
            return True
    return False

def _targets(t, txt):
    succ, other = ([], [])
    for part in re.split(';', txt):
        part = part.strip()
        for m in re.finditer('T\\.\\s*(\\d+)\\s*§+\\s*([0-9][0-9A-Za-z\\-]*)', part):
            succ.append(f'us:usc:{m.group(1)}:{m.group(2)}')
        if re.match('T\\.', part):
            continue
        for w in ('Rep.', 'Elim.', 'Omitted', 'Omit.', 'Expired', 'Exp.', 'Transferred'):
            if w in part:
                other.append(w)
        for m in re.finditer('(?:^|,\\s*)([0-9]+[A-Za-z]*(?:-[0-9]+[A-Za-z]*)?)(?:\\([^)]*\\))*', part):
            succ.append(f'us:usc:{t}:{m.group(1)}')
    return (succ, other)
