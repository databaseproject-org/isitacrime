"""Read statutes and citations and return structured U.S. Code records."""


import os as _os
import sys as _sys
_US = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
for _s in ('fetch', 'statutes', 'cites'):
    _sys.path.insert(0, _os.path.join(_US, _s))

import json
import os
import re
from collections import defaultdict

from cites import usc_refs
from common import work_directory, write_json
from usc import load_title

PEN = re.compile(r"\bimprison|\bfined (under|in accordance|not|no more)|\bfine of not|\bfine not (more than|exceeding)|\bpunish|\bmisdemeanor|\bfelony|\bcivil penalt|\bguilty of", re.I)
CRIM = re.compile(r"\bimprison|\bfined (under|in accordance|not|no more)|\bfine of not|\bfine not (more than|exceeding)|\bpunish\w* by (a )?fine|\bmisdemeanor|\bfelony|\bguilty of (?!an? unfair)", re.I)
SENTENCING_18 = {"227", "229", "232", "235", "237"}
CIVIL = re.compile(r"civil penalt", re.I)
REG = re.compile(r"\b(rules?|regulations?)\b", re.I)
REG_VIOL = re.compile(
    'violat\\w*[^.;]{0,160}\\b(rules?|regulations?)\\b|\\b(rules?|regulations?)\\b[^.;]{0,120}(shall be|is|are) (punished|guilty|fined|imprisoned)|fails? to comply[^.;]{0,120}\\b(regulations?|rules?)\\b|in violation of[^.;]{0,80}\\b(regulations?|rules?)\\b|(required|prescribed) (to [a-z]+ )?(by|under)[^.;]{0,120}\\b(regulations?|rules?)\\b|\\b(requirements?|prohibitions?|provisions?) of any (rule|regulation)s?\\b|violat\\w*[^.;]{0,700}\\bincluding a requirement of any (rule|regulation)', re.I)
REG_PROHIB = re.compile(
    '\\b(unlawful|prohibited|shall not|may not|no person)\\b[^.;]{0,250}\\b(regulations?|rules?)\\b(?! of (practice|evidence|procedure|civil|criminal))|violat\\w*[^.;]{0,160}\\b(regulations?|rules?)\\b|fails? to comply[^.;]{0,120}\\b(regulations?|rules?)\\b|\\bExport Administration Regulations\\b|\\b(regulations?|rules?)\\b[^.;]{0,200}\\b(is|are|shall be) (unlawful|prohibited)\\b|not in conformity with[^.;]{0,120}\\b(rules?|regulations?|standards?)\\b|\\b(requirements?|prohibitions?|provisions?) of any (rule|regulation)s?\\b|violat\\w*[^.;]{0,700}\\bincluding a requirement of any (rule|regulation)', re.I)

CONSEQ = re.compile('(shall|will|may|must) (also )?(be )?(fined|imprisoned|punished|sentenced)|\\bbe (fined|imprisoned|punished)|punishable|guilty of an? |commits? an? (class|felony|misdemeanor|offense)|upon conviction|imprisonment (for|of|not)|imprisoned (for|not)|fined (under|not|in accordance)|fine of not|criminal penalt', re.I)
DISQUAL = re.compile('(charged|indicted)\\b[^.;]{0,160}?\\b(felony|crime|offense)s?\\b|(convicted|conviction|plea of (guilty|nolo contendere)|pleaded (guilty|nolo contendere)( to)?( or was convicted)?)\\s+(of|for|to)\\s+[^.;]{0,120}?\\b(felony|felonies|misdemeanors?|offenses?|crimes?)\\b|\\b(crimes?|offenses?)\\s+punishable by imprisonment for (a term|more than)[^.;]{0,40}|\\ban? (felony|misdemeanor) under (Federal|State)( or (Federal|State))? law|\\b(felony|misdemeanor)\\s+(conviction|offense)s?\\b', re.I)

STRONG_PROHIB = re.compile(
    '\\b(unlawful|prohibited|shall not|may not|no person (shall|may))\\b[^.;]{0,300}\\b(violat\\w*|in violation of|fail\\w* to comply with|not in conformity with|contrary to|inconsistent with|prohibited by)\\b[^.;]{0,160}\\b(regulations?|rules?|standards?)\\b|^\\W*(\\([0-9A-Za-z]+\\)\\s*)*to (violate|fail to comply with) any[^.;]{0,60}\\b(regulations?|rules?|standards?)\\b|\\b(regulations?|rules?)\\b[^.;]{0,200}\\b(is|are|shall be) (unlawful|prohibited)\\b|\\b(unlawful|prohibited|shall not|may not|no person (shall|may))\\b[^.;]{0,300}\\bExport Administration Regulations\\b', re.I)
REG_OR_STD = re.compile(r"\b(rules?|regulations?|standards?|Regulations)\b", re.I)
REQ_LINK = re.compile(r"(required|prescribed) (by|under)( or under)?( (the )?authority of)?[^.;]{0,30}\b(regulations?|rules?|this chapter|section \d)", re.I)
PROHIB_WORD = re.compile(r"\b(unlawful|prohibited|failure|refusal|fails?|refuses?|shall not|may not|no person)\b", re.I)

AGENCY_NEG = re.compile('\\b(Board|Secretary|Commission|Administrator|Bureau|Comptroller|Corporation|Director|Attorney General|Agency|agency|Council|court|Federal banking agenc\\w+|Government|United States)\\s+(shall|may|must)\\s+not\\b')


GENERAL_REG = re.compile('(regulations?|rules?|standards?)[^.;]{0,80}\\b(under|of|pursuant to) this (chapter|subchapter|title)\\b|\\b(thereunder|hereunder)\\b|(promulgated|prescribed|issued) by the (Secretary|Attorney General|Commission|Administrator|Board)', re.I)

NON_PROHIB = re.compile('civil (money )?penalt|bring an action|may bring|injunct|enjoin|[Ww]henever it appears|cease[- ]and[- ]desist|in the discretion|may (assess|impose|issue an order|institute|refer|board|search|inspect|seize|arrest)|shall not be (construed|deemed|liable)|(shall|does|do) not apply|\\bno provision of\\b|\\bnothing in\\b|\\bthe term\\b[^.]{0,80}\\bmeans\\b|\\bfinds that\\b|officers? authorized|(is|are) (hereby )?authorized to|^\\W*(\\([0-9A-Za-z]+\\)\\s*)*(The|the|Such|such)\\s+(Secretary|Administrator|Commission|Board|Attorney General|Director|Bureau|Comptroller|Corporation)\\b', re.I)
VIOL_SPAN = re.compile(r"(?:violat\w*|in violation of|prohibited (?:by|under|in)|(?:unlawful )?acts? described in|unlawful under|contrary to|any act prohibited by)[^.;]{0,260}", re.I)
SUBREF = re.compile(r"(?:described in|prohibited (?:by|in|under)|violat\w*(?: of)?|specified in)\s+(?:any provision of\s+|a provision of\s+)?(?:subsection|paragraph)\s+((?:\([0-9A-Za-z]{1,5}\))+)(?!\s+of section)", re.I)
MENS = [("willful", re.compile(r"\bwill?fully\b", re.I)),
        ("knowing", re.compile(r"\bknowingly\b|\bknowing\b", re.I)),
        ("intentional", re.compile(r"\bintentionally\b|with (the )?intent", re.I)),
        ("reckless", re.compile(r"\brecklessly\b", re.I)),
        ("negligent", re.compile(r"\bnegligently\b", re.I))]
NUMW = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
        "eleven": 11, "twelve": 12, "eighteen": 18, "fifteen": 15, "twenty": 20, "thirty": 30, "sixty": 60, "ninety": 90, "one hundred eighty": 180}
JAIL = re.compile('imprison\\w*\\s+(?:for\\s+)?(?:a\\s+term\\s+)?(?:of\\s+)?(?:\\([^)]*\\)\\s*)?(?:not|no)\\s+(?:more|longer)\\s+than\\s+([\\w\\- ]+?)\\s+(year|month|day)s?|imprison\\w*\\s+(?:\\([^)]*\\)\\s*)?(?:for\\s+)?(?:a\\s+(?:term|period)\\s+)?(?:of\\s+)?not\\s+(?:to\\s+exceed|exceeding)\\s+([\\w\\- ]+?)\\s+(year|month|day)s?|imprisonment\\s+(?:for\\s+)?(?:a\\s+period\\s+)?(?:of\\s+)?(?:up\\s+to\\s+)?([\\w\\- ]+?)\\s+(year|month|day)s?', re.I)
FINE = re.compile(r"\$\s?([\d,]+(?:\.\d\d)?)")


def _num(s):
    s = s.strip().lower()
    if s.isdigit():
        return int(s)
    m = re.search(r"\((\d+)\)", s)
    if m:
        return int(m.group(1))
    return NUMW.get(s)


CLASS_MAX = {("felony", "A"): 99 * 365, ("felony", "B"): 25 * 365, ("felony", "C"): 12 * 365, ("felony", "D"): 6 * 365,
             ("felony", "E"): 3 * 365, ("misdemeanor", "A"): 365, ("misdemeanor", "B"): 180, ("misdemeanor", "C"): 30}


def jail_days(text):
    best = None

    for m in re.finditer(r"\bclass ([A-E]) (felony|misdemeanor)\b", text, re.I):
        d = CLASS_MAX.get((m.group(2).lower(), m.group(1).upper()))
        if d and (best is None or d > best[0]):
            best = (d, f"class {m.group(1).upper()} {m.group(2).lower()} (18 U.S.C. 3581(b))")
    for m in re.finditer(r"\((\w+)\s+(year|month)s? in the case of", text):
        n = _num(m.group(1))
        if n:
            days = n * (365 if m.group(2) == "year" else 30)
            best = (days, f"{m.group(1)} {m.group(2)}s")
    for m in JAIL.finditer(text):
        g = [x for x in m.groups() if x]
        if len(g) < 2:
            continue
        n = _num(g[0])
        if n is None:
            continue
        unit = g[1].lower()
        days = n * (365 if unit.startswith("year") else 30 if unit.startswith("month") else 1)
        if best is None or days > best[0]:
            best = (days, f"{g[0].strip()} {unit}{'s' if n != 1 else ''}")
    return best


def fine_stated(text):
    vals = [float(v.replace(",", "")) for v in FINE.findall(text)]
    fine_under = re.search(r"fined (?:in accordance with |under )(this title|title 18|Title 18)", text) is not None
    return (max(vals) if vals else None), fine_under


def mens_rea(text):
    found = [name for name, rx in MENS if rx.search(text)]

    if re.search(r"\bknowingly or will?fully\b|\bwill?fully or knowingly\b", text, re.I) and not re.search(r"\bwill?fully and knowingly|knowingly and will?fully", text, re.I):
        found = [f for f in found if f != "willful"]
    return found


def classify_offense(days, fine_only=False):

    if days is None:
        return "infraction (fine only; no imprisonment authorized in quoted text)" if fine_only else "term not stated"
    if days > 365:
        return "felony"
    if days > 180:
        return "misdemeanor (Class A)"
    if days > 30:
        return "misdemeanor (Class B)"
    if days > 5:
        return "misdemeanor (Class C)"
    return "infraction"


def effective_fine(days):

    if days is None:
        return None
    if days > 365:
        return 250000
    if days > 180:
        return 100000
    return 5000


def clauses(p):

    out = []
    for sent in re.split(r"(?<=\.)\s+(?=[A-Z(\u201c\"])", p):
        if len(sent) > 600 and ";" in sent:
            out.extend(c.strip() for c in sent.split(";") if c.strip())
        else:
            out.append(sent.strip())
    return out


CONT = re.compile(r"^(shall|be|is|are|may|will|must)\b")


def leadin_index(paras, i):


    for j in range(i - 1, max(-1, i - 40), -1):
        q = paras[j].rstrip()
        if q.endswith(("\u2014", ":", "--")):
            return j
        if not q.startswith("(") and not CONT.match(q) and not q.endswith((".", ";", ",")) and len(q) < 400:
            return j
        if not (q.startswith("(") or CONT.match(q)):
            return None
    return None


def units(x):


    if "_units" in x:
        return x["_units"]
    paras = x["paras"]
    out = []
    for i, p in enumerate(paras):
        L = leadin_index(paras, i)
        if L is not None and CONT.match(p):

            j = i - 1
            while j > 0 and paras[j].startswith("(") and i - j < 80:
                j -= 1
            q = paras[j].rstrip()
            if not paras[j].startswith("(") and (q.endswith(("\u2014", ":", "--")) or not q.endswith((".", ";", ","))):
                L = j
            out.append((" ".join(paras[L:i + 1]), p))
        elif L is not None and p.startswith("("):
            if PEN.search(paras[L]) and not PEN.search(p):


                out.append((paras[L] + " " + p, paras[L] + " " + p))
            else:
                out.append((p, paras[L] + " " + p))
        else:
            out.append((p, p))
    x["_units"] = out
    return out


def unit_clauses(unit, para):

    if unit != para:
        return [x for x in re.split(r"(?<=\.)\s+(?=[A-Z(\u201c\"])", unit) if x.strip()]
    return clauses(unit)


_CITE_FIX = None


def cite_correction(item):

    global _CITE_FIX
    if _CITE_FIX is None:
        p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "registry", "cite_corrections.json")
        _CITE_FIX = json.load(open(p))["corrections"] if os.path.exists(p) and os.environ.get("RC_CITE_FIX", "1") == "1" else {}
    if not _CITE_FIX:
        return None
    t, k = item["title"], item["kind"]
    if k == "chapter":
        keys = [f"{t} U.S.C. ch. {item['sec']}"]
    else:
        key = f"{t} U.S.C. {item['sec']}{item.get('sub', '') if k == 'section' else ''}" + (f"-{item['end']}" if item.get("end") else "") + \
            (" et seq." if k == "etseq" else " note" if k == "note" else "")
        keys = [key, f"{t} U.S.C. {item['token']}"]
    for key in keys:
        if key in _CITE_FIX:
            return _CITE_FIX[key]
    return None


class Code:
    def __init__(self, source="auto", mechanisms=None):
        self.source = source
        self.titles = {}
        self.rev = None
        self._memo = {}
        self._links = {}
        self.mech = mechanisms or {}
        self.stat_defined = {(r["usc"].split(" U.S.C. ")[0], r["usc"].split(" U.S.C. ")[1]): r
                             for r in self.mech.get("provision_rules", []) if r.get("treat_as") == "statute-defined"}

    def load_all(self, titles):
        for t in titles:
            self.t(t)
        self.build_reverse()

    def link_targets(self, title, n, p, general=False, auth=None):


        key = (str(title), n, p["text"][:300], general, auth)
        if key not in self._links:
            self._links[key] = self._link_targets(str(title), n, p, general, auth)
        return self._links[key]

    def _ok(self, sent, general, auth):
        if CRIM.search(sent) or AGENCY_NEG.search(sent) or NON_PROHIB.search(sent):
            return False
        if not STRONG_PROHIB.search(sent):


            if general or not (REQ_LINK.search(sent) and PROHIB_WORD.search(sent)):
                return False
        if not general:
            return True
        return bool(GENERAL_REG.search(sent) or (auth and re.search(rf"\bsections?\s+[^.;]{{0,60}}\b{re.escape(auth)}\b", sent)))

    def _link_targets(self, title, n, p, general, auth):
        txt = p["text"]
        targets = []
        mc = re.search(r"violat\w*[^.;]{0,40}\b(?:any provision of )?this (chapter|subchapter)\b", txt)
        if mc:
            x0 = self.sec(title, n) or {}
            idx = self.t(title)
            for m2 in idx["order"]:
                y = idx["sections"][m2]
                if y.get("chapter") == x0.get("chapter") and (mc.group(1) == "chapter" or y.get("subchapter") == x0.get("subchapter")):
                    targets.append((title, m2, ""))
        for m in SUBREF.finditer(txt):
            targets.append((str(title), n, m.group(1)))
        if re.search(r"violat\w*[^.;]{0,40}\bthis section\b", txt):
            targets.append((str(title), n, ""))
        for m in VIOL_SPAN.finditer(txt):
            span = re.sub(r"\bof this chapter\b", "of this title", m.group(0))
            for (t, s2, sub) in usc_refs(span, title):
                targets.append((t, s2, sub))
        for (t, s2, sub) in targets:
            x = self.sec(t, s2)
            if not x:
                continue
            pp = x.get("ppath") or [""] * len(x["paras"])
            us = units(x)
            for i, para in enumerate(x["paras"]):
                if (t, s2) == (str(title), n) and para == p.get("para"):
                    continue
                if sub and not (pp[i] or "").startswith(sub):
                    continue
                if not REG_OR_STD.search(para):
                    continue
                ctx = us[i][1]
                for sent in clauses(para):
                    if self._ok(sent, general, auth):
                        return {"title": t, "sec": s2, "sub": sub, "text": sent}
                if ctx != para and self._ok(ctx, general, auth):
                    return {"title": t, "sec": s2, "sub": sub, "text": ctx, "leadin": True}
        return None

    def t(self, title):
        title = str(title)
        if title not in self.titles:
            try:
                self.titles[title] = load_title(title, self.source)
            except Exception as e:
                print(f"[usc] title {title} unavailable: {e}")
                self.titles[title] = None
        return self.titles[title]

    def sec(self, title, sec):
        idx = self.t(title)
        if not idx:
            return None
        return idx["sections"].get(sec)


    def _abbrev_end(self, start, end, idx):
        if end in idx["sections"]:
            return end
        if len(end) < len(start):
            cand = start[: len(start) - len(end)] + end
            if cand in idx["sections"]:
                return cand
        return None

    def _range(self, title, a, b):
        idx = self.t(title)
        order = idx["order"]
        i, j = order.index(a), order.index(b)
        return order[i: j + 1] if i <= j else None

    def resolve(self, item):

        fix = cite_correction(item)
        if fix:
            secs = [n.split(" U.S.C. ", 1)[1] if n.split(" U.S.C. ", 1)[0] == str(item["title"]) else n for n in fix["sections"]]
            return secs, f"cite correction {fix['rule']}: {fix['old_cite']} read as {fix['new_cite']}"
        title = item["title"]
        idx = self.t(title)
        if not idx:
            return [], f"title {title} not fetched"
        secs = idx["sections"]
        s = item["sec"]
        kind = item["kind"]
        if kind == "chapter":
            out = [n for n in idx["order"] if secs[n].get("chapter", "").split("—")[0].strip() == s]
            if out:
                return out, f"chapter {s}"
            return self.resolve_chapter_v7(item)
        if kind == "range" and item.get("end"):
            if s in secs:
                e = self._abbrev_end(s, item["end"], idx)
                if e:
                    r = self._range(title, s, e)
                    if r:
                        return r, "range"
            return [], "range endpoints not found"
        cands = [s]
        if re.search(r"\d1-\d", s):
            cands.append(re.sub(r"(\d)1-(\d)", r"\1l-\2", s, count=1))
        for c in cands:
            if c in secs:
                if kind == "etseq":


                    ch = secs[c].get("chapter", "")
                    out = [n for n in idx["order"] if secs[n].get("chapter", "") == ch] if ch else [c]
                    sc = secs[c].get("subchapter", "")
                    if len(out) > 400 and sc:


                        out = [n for n in out if secs[n].get("subchapter", "") == sc]
                        return out, f"et seq. (chapter {ch}, subchapter {sc}: chapter has more than 400 sections)"
                    return out, f"et seq. (chapter {ch})"
                return [c], "section" + (" (typo 1->l corrected)" if c != s else "")

        parts = s.split("-")
        for k in range(1, len(parts)):
            a, b = "-".join(parts[:k]), "-".join(parts[k:])
            if a in secs:
                e = self._abbrev_end(a, b, idx)
                if e:
                    r = self._range(title, a, e)
                    if r and len(r) > 1:
                        return r, "range"


        found = self.crosswalk(title, s, item.get("end"), item.get("sub", ""))
        if found:
            return found, "revision-note crosswalk (old cite listed as source in Historical and Revision Notes)"
        lo = s.split("-")[0]
        ml = re.match(r"^(\d+)([a-z]*)$", lo)
        for n in idx["order"]:
            if "_to_" not in n:
                continue
            a, b = n.split("_to_", 1)
            if a == s or b == s:
                return [n], "grouped-section document"
            ma, mb = re.match(r"^(\d+)([a-z]*)$", a), re.match(r"^(\d+)([a-z]*)$", b)
            if ml and ma and mb and not ml.group(2) and not ma.group(2) and not mb.group(2):
                if int(ma.group(1)) <= int(ml.group(1)) <= int(mb.group(1)) and int(mb.group(1)) - int(ma.group(1)) < 100:
                    return [n], "grouped-section document"
        return self.resolve_successor_v7(item)


    def successors_v7(self):
        if getattr(self, "_succ", None) is None:
            import usc_successors
            self._succ = usc_successors.build(self)
        return self._succ

    def resolve_successor_v7(self, item):
        title, s = item["title"], item["sec"]
        S = self.successors_v7()
        for key in dict.fromkeys([s, s.split("-")[0] if re.match(r"^\d+[a-z]*-\d+$", s) else s]):
            out, kind, srcs = S.lookup(title, key, item.get("sub", ""))
            if out:
                secs = [n if t == str(title) else f"{t} U.S.C. {n}" for t, n in out]
                return secs, f"v7 {kind}: {'; '.join(srcs[:3])}"
        rp = S.repealed.get((str(title), s))
        if rp:
            return [], f"REPEALED: {title} U.S.C. {s} repealed by {rp['law']} ({rp['src']})"
        return [], f"section {s} not found in title {title}"

    def resolve_chapter_v7(self, item):


        title, s = item["title"], item["sec"]
        idx = self.t(title)
        secs = idx["sections"]
        chs = {n: secs[n].get("chapter", "").split("\u2014")[0].strip() for n in idx["order"]}
        m = re.match(r"^(\d+)-(\d+)$", s)
        if m and any(c == m.group(1) for c in chs.values()) and any(c == m.group(2) for c in chs.values()):
            lo, hi = int(m.group(1)), int(m.group(2))
            out = [n for n in idx["order"] if re.match(r"^\d+$", chs[n]) and lo <= int(chs[n]) <= hi]
            if out:
                return out, f"v7 chapter range {s}"
        lg = self.successors_v7().chapters.get((str(title), s))
        if lg and lg["secs"]:
            return lg["secs"], f"v7 chapter legacy provisions ({lg['src']})"
        r = self.resolve(dict(item, kind="range" if m else "section", end=m.group(2) if m else None))
        if r[0]:
            return r[0], f"v7 section number parsed as a chapter: {r[1]}"
        if r[1].startswith("REPEALED"):
            return r
        return [], f"chapter {s} not found in title {title}"


    def build_reverse(self):
        self.rev = defaultdict(list)
        for title, idx in self.titles.items():
            if not idx:
                continue
            for n in idx["order"]:
                for i, p in enumerate(idx["sections"][n]["paras"]):
                    if PEN.search(p):
                        for (t, s, sub) in usc_refs(p, title):
                            self.rev[(t, s)].append((title, n, i))

    def crosswalk(self, title, sec, end=None, sub=""):
        idx = self.t(title)
        if not end and "-" in sec:
            sec, end = sec.split("-", 1)
        cands = [sec]
        m = re.match(r"^(\d+)([a-z]*)$", sec)
        if sub and re.fullmatch(r"\([a-z]{1,2}\)", sub) and m and not m.group(2):
            cands = [sec + sub.strip("()")]
        if end:
            me = re.match(r"^(\d+)([a-z]+)$", end) or re.match(r"^([a-z]+)$", end)
            ms = re.match(r"^(\d+)([a-z])$", sec)
            if ms and me:
                e = me.group(me.lastindex)
                cands = [ms.group(1) + chr(c) for c in range(ord(ms.group(2)), ord(e[-1]) + 1)]
        out = []
        for n in idx["order"]:
            notes = idx["sections"][n]["notes"]

            if any(re.search(rf"\b{title}(?: App\.)?:{re.escape(c)}\b(?![a-z\-])", notes) for c in cands):
                out.append(n)
        return out

    def chapter_clauses(self, title, ch):
        if not hasattr(self, "_chap"):
            self._chap = {}
        key = (title, ch)
        if key not in self._chap:
            idx = self.t(title)
            out = []
            for m in idx["order"]:
                y = idx["sections"][m]
                if y.get("chapter") != ch:
                    continue
                for i, (pp, _) in enumerate(units(y)):
                    if not PEN.search(pp):
                        continue
                    for p in unit_clauses(pp, y["paras"][i]):
                        if PEN.search(p) and REG.search(p) and re.search(r"this chapter|this subchapter", p):
                            out.append((m, y.get("subchapter", ""), i, p, pp, "reg"))
                        elif CRIM.search(p) and not REG_VIOL.search(p) and re.search(r"this (chapter|subchapter)", p):
                            out.append((m, y.get("subchapter", ""), i, p, pp, "crim"))
            self._chap[key] = out
        return self._chap[key]

    def part_clauses(self, title, pk):
        if not hasattr(self, "_part"):
            self._part = {}
        key = (title, pk)
        if key not in self._part:
            idx = self.t(title)
            out = []
            for m in idx["order"]:
                y = idx["sections"][m]
                if y.get("part_key") != pk:
                    continue
                for i, (pp, _) in enumerate(units(y)):
                    if not PEN.search(pp):
                        continue
                    for p in unit_clauses(pp, y["paras"][i]):
                        if PEN.search(p) and REG.search(p) and re.search(r"(under|of|violates?|violating) this part\b", p):
                            out.append((m, i, p, pp))
            self._part[key] = out
        return self._part[key]

    def penalty_paras(self, title, n, use_notes=False):
        x = self.sec(title, n)
        if not x:
            return []
        texts = [u[0] for u in units(x)] if not use_notes else [x["notes"]]
        out = []
        for i, p in enumerate(texts):
            if use_notes:

                for sent in re.split(r"(?<=[.;])\s+(?=[A-Z(])", p):
                    if PEN.search(sent):
                        out.append({"title": title, "sec": n, "text": sent, "where": "notes"})
            elif PEN.search(p):
                for sent in unit_clauses(p, x["paras"][i]):
                    if PEN.search(sent):
                        out.append({"title": title, "sec": n, "text": sent, "where": f"para {i}", "para": p,
                                    "ctx": units(x)[i][1] if units(x)[i][1] != x["paras"][i] else ""})
        return out

    def analyze(self, title, n, kind="section", depth=0):

        title = str(title)
        x = self.sec(title, n)
        prov = []
        trail = []
        if not x:
            return prov, ["not found"]
        use_notes = kind == "note"

        for p in self.penalty_paras(title, n, use_notes=use_notes):
            p["path"] = "same section" if not use_notes else "section notes"
            prov.append(p)

        for p in list(prov):
            for (t, s, sub) in usc_refs(p["text"], title):
                if (t, s) == (title, n):
                    continue
                tgt = self.penalty_paras(t, s)
                hit = [q for q in tgt if re.search(rf"\b{re.escape(n)}\b", q["text"])]
                for q in (hit or tgt):
                    if CRIM.search(p["text"]) is None or "provided" in p["text"]:
                        q = dict(q, path=f"pointer from {title} U.S.C. {n}")
                        prov.append(q)

        if self.rev is not None:
            for (st, sn, i) in self.rev.get((title, n), []):
                if (st, sn) == (title, n):
                    continue
                ptxt = self.titles[st]["sections"][sn]["paras"][i]
                for sent in clauses(ptxt):
                    if PEN.search(sent) and re.search(rf"(violat\w*|in violation of|contrary to|fails? to comply with|authorized by|prescribed under|issued under|promulgated under)[^.;]{{0,200}}\b{re.escape(n)}\b", sent):
                        prov.append({"title": st, "sec": sn, "text": sent, "where": f"para {i}", "para": ptxt,
                                     "path": f"reverse reference to {title} U.S.C. {n}"})

        idx = self.t(title)
        ch, sub = x.get("chapter", ""), x.get("subchapter", "")
        if ch and not use_notes and not x.get("status"):
            for (m, msub, i, p, pp, kind) in self.chapter_clauses(title, ch):
                if m == n:
                    continue
                if kind == "crim":
                    lk = self.link_targets(title, m, {"text": p, "para": self.sec(title, m)["paras"][i]}, general=True, auth=n)
                    if lk and lk["title"] == title and (self.sec(lk["title"], lk["sec"]) or {}).get("chapter") == ch:
                        prov.append({"title": title, "sec": m, "text": p, "where": f"para {i}", "para": pp, "link": lk,
                                     "path": f"same chapter ({ch}) criminal clause + two-hop: clause punishes violating "
                                             f"{lk['title']} U.S.C. {lk['sec']}{lk['sub']}, which itself prohibits violating regulations"})
                elif re.search(r"under this chapter|of this chapter", p) or (sub and msub == sub and re.search(r"this subchapter", p)):
                    prov.append({"title": title, "sec": m, "text": p, "where": f"para {i}", "para": pp,
                                 "path": f"same chapter ({ch}) penalty keyed to 'this chapter/subchapter'"})

        pk = x.get("part_key", "")
        if pk and not use_notes and not x.get("status"):
            for (m, i, p, pp) in self.part_clauses(title, pk):
                if m == n:
                    continue
                prov.append({"title": title, "sec": m, "text": p, "where": f"para {i}", "para": pp,
                             "path": f"same part ({pk.split('/')[-1]}) penalty keyed to 'this part'"})

        if x.get("status") in ("repealed", "transferred", "omitted", "renumbered") and depth == 0:
            succ = []
            subs = {}
            for (t, s, sub) in usc_refs(x["notes"], title):
                if (t, s) not in succ and (t, s) != (title, n):
                    succ.append((t, s))
                if sub:
                    subs.setdefault((t, s), set()).add(re.match(r"\([0-9A-Za-z]+\)", sub).group(0))
            trail.append(f"{x['status']}; successors named in Code note: " + ", ".join(f"{t} U.S.C. {s}" for t, s in succ))
            succ_nums = [s for _, s in succ] + [n]
            for (t, s) in succ:
                sp, st = self.analyze(t, s, depth=1)
                if (t, s) in subs:

                    sp = [q for q in sp if (q["title"], q["sec"]) != (t, s) or
                          any((q.get("para") or q["text"]).lstrip().startswith(sb) for sb in subs[(t, s)])]
                elif (t, s) in [(q["title"], q["sec"]) for q in sp]:
                    own = [q for q in sp if (q["title"], q["sec"]) == (t, s)]
                    keep = [q for q in own if any(re.search(rf"\b{re.escape(x)}\b", q["text"]) for x in succ_nums if x != s)]
                    if keep:
                        sp = [q for q in sp if (q["title"], q["sec"]) != (t, s)] + keep
                for q in sp:
                    q = dict(q, path=f"successor of {title} U.S.C. {n} -> " + q.get("path", ""))
                    prov.append(q)

        seen, out = set(), []
        for p in prov:
            k = (p["title"], p["sec"], p["text"][:200])
            if k not in seen:
                seen.add(k)
                out.append(p)
        return out, trail

    def classify(self, title, n, kind="section"):
        key = (str(title), n, kind)
        if key not in self._memo:
            self._memo[key] = self._classify(str(title), n, kind)
        return self._memo[key]

    def _classify(self, title, n, kind="section"):
        x = self.sec(title, n)
        if str(title) == "18" and x and x.get("chapter") in SENTENCING_18:
            return {"verdict": "sentencing provision", "provisions": [], "all_provisions": [],
                    "trail": [f"18 U.S.C. chapter {x.get('chapter')} sets penalty classes and fine/term schedules; it creates no offense"],
                    "max_jail_days": None, "max_jail": "", "stated_fine": None, "fine_under_title18": False, "mens_rea": []}
        prov, trail = self.analyze(title, n, kind)
        crim_reg, crim_other, civil_reg = [], [], []
        for p in prov:
            txt = p["text"]
            if re.search(r"\bterm\b[^.]{0,80}\bmeans\b", txt) and len(txt) < 400:
                continue
            if re.search(r"^§?\S*\s*Definitions?\b", (self.sec(p["title"], p["sec"]) or {}).get("heading", "")):
                continue

            stripped = DISQUAL.sub(" ", txt)
            is_crim = bool(CRIM.search(stripped)) and bool(CONSEQ.search(stripped)) and not re.match(r"^\s*\(?\w?\)?\s*Civil", txt)
            if re.search(r"\b(an|any) (officer or employee|employee)\b[^.;]{0,120}(who|that) (is subject to|knowingly|violates|by virtue)", txt, re.I):
                p["employee_only"] = True
                continue
            reg_link = bool(REG_VIOL.search(txt) or (p.get("ctx") and REG_VIOL.search(p["ctx"])))
            if p.get("path", "").startswith("reverse reference"):
                nn = re.escape(p["path"].split(" U.S.C. ")[-1])
                reg_link = bool(re.search(rf"(regulations?|rules?)[^.;]{{0,80}}(authorized|prescribed|issued|promulgated)[^.;]{{0,40}}\b{nn}\b", txt))
            if is_crim and not reg_link:
                lk = self.link_targets(p["title"], p["sec"], dict(p, text=p.get("ctx") or p["text"]))
                if lk:
                    reg_link = True
                    p["link"] = lk
                    p["path"] = p.get("path", "") + f" + two-hop: clause punishes violating {lk['title']} U.S.C. {lk['sec']}{lk['sub']}, which itself prohibits violating regulations"
            if is_crim and reg_link and (p["title"], p["sec"]) in self.stat_defined:
                p["path"] = p.get("path", "") + " [registry: treated as statute-defined: " + self.stat_defined[(p["title"], p["sec"])]["reason"][:120] + "]"
                reg_link = False
            if is_crim and reg_link:
                crim_reg.append(p)
            elif is_crim:
                crim_other.append(p)
            elif CIVIL.search(txt) and REG.search(txt):
                civil_reg.append(p)
        if crim_reg:
            verdict, use = "yes", crim_reg
        elif crim_other:
            verdict, use = "statutory-only", crim_other
        elif civil_reg:
            verdict, use = "civil-only", civil_reg
        else:
            verdict, use = "no", []
        days, label, fines, fine_under, mr = None, "", [], False, set()
        for p in use:
            jd = jail_days(p["text"])
            if jd and (days is None or jd[0] > days):
                days, label = jd
            f, fu = fine_stated(p["text"])
            if f:
                fines.append(f)
            fine_under = fine_under or fu
            for m in mens_rea(p["text"]):
                mr.add(m)
            p["jail"] = jd[1] if jd else ""
            p["mens"] = ",".join(mens_rea(p["text"])) or "none stated"
        return {"verdict": verdict, "provisions": use, "all_provisions": prov, "trail": trail,
                "max_jail_days": days, "max_jail": label, "stated_fine": max(fines) if fines else None,
                "fine_under_title18": fine_under, "mens_rea": sorted(mr)}


def mens_label(provs):

    tiers = []
    for p in provs:
        m = p.get("mens", "none stated")
        tiers.append((m, p.get("jail", "")))
    names = sorted(set(m for m, _ in tiers))
    if not names:
        return ""
    if names == ["none stated"]:
        return "none stated in the statute"
    if "none stated" in names:
        return "tiered: " + "; ".join(sorted(set(f"{m} ({j or 'term n/a'})" for m, j in tiers)))
    return ",".join(names)
