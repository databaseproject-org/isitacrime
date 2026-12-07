"""Extract statutory authority from the CFR and return changes in citations."""


from us.build.resources import configured_path
import json
import os
import re
import sys
from functools import lru_cache

from us.build.lib import jdump
from . import paths

_US = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(_US, 'cites') not in sys.path:
    sys.path.insert(0, os.path.join(_US, 'cites'))
from cites import parse_authority


SCOPED_V62 = re.compile(r"^\s*(?:Sections?|§§?|Secs?\.)\s+(.+?)\s+(?:is\s+|are\s+)?(?:also\s+)?(?:issued|promulgated|authorized)\s+(?:under|by)\b", re.I)
SCOPED_SUBPART_V62 = re.compile(r"^\s*Subparts?\s+(.+?)\s+(?:is\s+|are\s+)?(?:also\s+)?(?:issued|promulgated|authorized)\s+(?:under|by)\b", re.I)


SCOPED = re.compile(r"^\s*(?:Sections?|§§?|Secs?\.)\s+(.+?)\s+(?:is\s+|are\s+)?(?:also\s+)?(?:issued|promulgated|authorized|added)(?:\s+(?:under|by))?\s+(?=\d|sec|Pub|the\b|[A-Z])", re.I)
SCOPED_SUBPART = re.compile(r"^\s*Subparts?\s+(.+?)\s+(?:is\s+|are\s+)?(?:also\s+)?(?:issued|promulgated|authorized|added)(?:\s+(?:under|by))?\s+(?=\d|sec|Pub|the\b|[A-Z])", re.I)


def _in_list(n, lst):

    lst = lst.replace("\u2013", "-")
    for a, b in re.findall(r"(\d+[\w-]*\.\d+[\w-]*)\s*(?:through|-|to)\s*(\d+[\w-]*\.\d+[\w-]*)", lst):
        pa, pb = a.split(".")[0], b.split(".")[0]
        try:
            if pa == pb == n.split(".")[0] and float("0." + re.match(r"\d+", a.split(".")[1]).group(0)) <= \
                    float("0." + re.match(r"\d+", n.split(".")[1]).group(0)) <= float("0." + re.match(r"\d+", b.split(".")[1]).group(0)):
                if int(re.match(r"\d+", a.split(".")[1]).group(0)) <= int(re.match(r"\d+", n.split(".")[1]).group(0)) <= int(re.match(r"\d+", b.split(".")[1]).group(0)):
                    return True
        except (AttributeError, IndexError, ValueError):
            pass
    return n in re.findall(r"\d+[\w-]*\.\d+[\w-]*", lst)


def section_authority(s):


    levels = {a["level"] for a in s["authority"]}
    out = []
    for a in s["authority"]:
        if a["level"] == "part" and "subpart" in levels:
            continue
        pieces = re.split(r"(?<!U\.S\.C)(?<!\bseq)\.\s+(?=(?:Sections?|§§?|Secs?\.|Subparts?)\s)|;\s+(?=(?:Sections?|§§?|Secs?\.|Subparts?)\s)", a["text"])
        for pc in pieces:
            m = SCOPED.match(pc)
            if m and re.search(r"\d+\.\d+", m.group(1)):
                if _in_list(s["n"], m.group(1)):
                    out.append(pc)
                continue
            m = SCOPED_SUBPART.match(pc)
            if m:
                subs = re.findall(r"\b([A-Z]{1,3})\b", m.group(1))
                if s.get("subpart") in subs:
                    out.append(pc)
                continue
            out.append(pc)
    return list(dict.fromkeys(x.strip() for x in out if x.strip()))

SOURCE = 'v8.6:authority'


class Title:
    def __init__(self, t, release):
        self.t = t
        folder = configured_path('RC_USLM_PARSED')
        p = folder / f'title{t}.uslm{release}.v4.json' if folder else None
        self.ok = p is not None and p.exists()
        if not self.ok:
            return
        d = json.load(open(p, encoding='utf-8'))
        self.secs = d['sections']
        self.order = d['order']
        self.pos = {k: i for i, k in enumerate(self.order)}
        self.low = {}
        for k in self.secs:
            self.low.setdefault(k.lower(), k)
            if ',_' in k:
                for part in k.split(',_'):
                    self.low.setdefault(part.lower(), k)
        self.chap = {k: (self.secs[k].get('chapter') or '').split('—')[0].strip() for k in self.order}

    def key(self, s):
        return self.low.get(s.lower())


@lru_cache(None)
def title(t, release):
    return Title(str(t), release)


def _abbrev_end(T, start, end):
    k = T.key(end)
    if k:
        return k
    if len(end) < len(start):
        k = T.key(start[: len(start) - len(end)] + end)
        if k:
            return k
    return None


def _range(T, a, b, why):
    if not a or not b:
        return [], 'not found: ' + why
    if T.chap[a] != T.chap[b]:
        return ([a, b] if a != b else [a]), 'range_across_chapters'
    i, j = T.pos[a], T.pos[b]
    if i > j:
        return [], 'not found: range runs backwards'
    return T.order[i:j + 1], 'range'


def letter_section(T, k, sub):

    m = re.fullmatch(r'\(([a-z])\)', sub)
    if not m:
        return None
    x = m.group(1)
    pp = T.secs[k].get('ppath') or []
    top = {p.split(')')[0] + ')' for p in (pp if isinstance(pp, list) else re.findall(r"'([^']*)'", str(pp))) if p.startswith('(')}
    if f'({x})' in top:
        return None
    kx = T.key(k + x)
    return kx if kx and T.chap.get(kx) == T.chap.get(k) and not T.secs[kx].get('status') else None


def expand(item, release):

    T = title(item['title'], release)
    if not T.ok:
        return [], 'unresolved: no file for title ' + str(item['title'])
    s, kind = item['sec'], item['kind']
    if kind == 'chapter':
        out = [k for k in T.order if T.chap[k] == s]
        return (out, 'chapter') if out else ([], 'unresolved: chapter ' + s + ' not in title ' + item['title'])
    if kind == 'range' and item.get('end'):
        a = T.key(s)
        b = _abbrev_end(T, s, item['end']) if a else None
        return _range(T, a, b, 'range endpoints not found')
    cands = [s]
    if re.search(r'\d1-\d', s):
        cands.append(re.sub(r'(\d)1-(\d)', r'\1l-\2', s, count=1))
    for c in cands:
        k = T.key(c)
        if k:
            if kind == 'section':
                kl = letter_section(T, k, item.get('sub') or '')
                if kl:
                    return [kl], 'section'
            if kind == 'etseq':
                i = T.pos[k]
                ch = T.chap[k]
                return ([m for m in T.order[i:] if T.chap[m] == ch] if ch else [k]), 'etseq'
            return [k], 'note' if kind == 'note' else 'section'
    parts = s.split('-')
    for j in range(1, len(parts)):
        a, b = '-'.join(parts[:j]), '-'.join(parts[j:])
        ka = T.key(a)
        if ka:
            kb = _abbrev_end(T, a, b)
            if kb:
                return _range(T, ka, kb, 'range endpoints not found')
    return [], f'not found: section {s} is not in title {item["title"]}'


_SEC = r'\d+[A-Za-z]{0,4}(?:-\d+[A-Za-z]{0,4})*(?:\([0-9A-Za-z]{1,4}\))*'
_CHAIN = r'(' + _SEC + r')(?:[ \t]+' + _SEC + r')*'
_BARE_MID = re.compile(r'(?<![\w.(\-])(' + _SEC + r')[ \t]+(?=' + _CHAIN + r'(?:\s*[,;)]|\s+(?:and|et seq)\b))')
_BARE_END = re.compile(r'(?<![\w.(\-])(' + _SEC + r')[ \t]+(?=' + _CHAIN + r'\.?\s*$)')


def _comma(m):

    a, b = int(re.match(r'\d+', m.group(1)).group()), int(re.match(r'\d+', m.group(2)).group())
    return m.group(1) + (', ' if b >= a else ' ')
_RUN_STOP = re.compile(r';|\d+\s+U\.S\.C\.|\bPub\.|\bStat\.|\b[Ss]ecs?\.|\bE\.\s?O\.|\bas amended\b|\bR\.\s?S\.|(?<![\w)])\(')


def split_bare_numbers(text):


    if 'U.S.C' not in text:
        return text
    out, pos = [], 0
    for m in re.finditer(r'\d+\s+U\.S\.C\.\s*', text):
        if m.start() < pos:
            continue
        start = m.end()
        stop = _RUN_STOP.search(text, start)
        end = stop.start() if stop else len(text)
        seg = text[start:end]
        new = _BARE_MID.sub(_comma, seg)
        if end == len(text):
            new = _BARE_END.sub(_comma, new)
        out.append(text[pos:start] + new)
        pos = end
    out.append(text[pos:])
    return ''.join(out)


def parse_text(text):
    return parse_authority(split_bare_numbers(text))


OWN_NOTE_REPLACES = False
"""See the public documentation for setup and limitations."""
OWN_LEVELS = ('section', 'section-inline')
WIDER_LEVELS = ('part', 'subpart', 'subjgrp')
_ADDITIVE_NOTE = re.compile(r'\balso\b', re.I)
_ADDITIVE_WIDER = re.compile(r'as noted in (?:the )?specific sections|and as otherwise noted', re.I)


def _scoped(text):
    return bool(SCOPED.match(text) or SCOPED_SUBPART.match(text))


_PRA = re.compile(r'Pub\.?\s*L\.?\s*(?:No\.\s*)?96-511|Paperwork Reduction Act|44\s+U\.S\.C\.\s+35\d\d', re.I)


def _paperwork_only(text):

    if not _PRA.search(text or ''):
        return False
    rest = re.sub(r'44\s+U\.S\.C\.\s+35\d\d\w*(?:\s+et\s+seq\.?)?', '', text)
    rest = re.sub(r'Pub\.?\s*L\.?\s*(?:No\.\s*)?96-511', '', rest)
    return not re.search(r'\d+\s+U\.S\.C\.|Pub\.?\s*L\.?\s*(?:No\.\s*)?\d+-\d+', rest)


def _links_current(text, release):

    for it in parse_text(text)[0]:
        members, _ = expand(it, release)
        T = title(it['title'], release)
        if any(not T.secs[m].get('status') for m in members):
            return True
    return False


def own_note_active(lines, release):

    own = [t for t, lv in lines if lv in OWN_LEVELS and not _scoped(t) and not _paperwork_only(t)]
    return bool(own) and any(_links_current(t, release) for t in own)


def section_lines(sec, release, replace=None):


    replace = OWN_NOTE_REPLACES if replace is None else replace
    texts = section_authority(sec)
    level = {}
    for a in sec.get('authority') or []:
        for t in section_authority(dict(sec, authority=[a])):
            level.setdefault(t, a['level'])
    out = [(t, level.get(t, 'part')) for t in texts]
    if replace and own_note_active(out, release):
        own = [t for t, lv in out if lv in OWN_LEVELS and not _scoped(t) and not _paperwork_only(t)]
        if not any(_ADDITIVE_NOTE.search(t) for t in own):
            out = [(t, lv) for t, lv in out
                   if not (lv in WIDER_LEVELS and not _scoped(t) and not _ADDITIVE_WIDER.search(t))]
    return out


_cache = {}


def edges_for(section_id, sec, release):

    per = {}
    for text, _level in section_lines(sec, release):
        key = (text, release)
        if key not in _cache:
            items, _ = parse_text(text)
            _cache[key] = [(it, *expand(it, release)) for it in items]
        for it, members, how in _cache[key]:
            h = how.split(':')[0]
            if not members:
                continue
            T = title(it['title'], release)
            for m in members:
                if T.secs[m].get('status'):
                    continue
                sid = f'us:usc:{it["title"]}:{m}'
                e = per.setdefault(sid, ([], []))
                if h not in e[0]:
                    e[0].append(h)
                if it['token'] not in e[1]:
                    e[1].append(it['token'])
    return [{'jurisdiction': 'us', 'src': sid, 'dst': section_id, 'kind': 'authorizes', 'route': 'authority_line',
             'evidence': ('; '.join(toks))[:300], 'source': SOURCE, 'attrs': jdump({'how': hows})}
            for sid, (hows, toks) in per.items()]
