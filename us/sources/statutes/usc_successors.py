"""Resolve amended or repealed sections using U.S. Code disposition records."""


import os as _os
import sys as _sys
_US = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
for _s in ('fetch', 'statutes', 'cites'):
    _sys.path.insert(0, _os.path.join(_US, _s))

import re
from collections import defaultdict

NUM = r"[0-9]+[A-Za-z]*(?:[-–][0-9A-Za-z]+)*"
DER_COLON = re.compile(r"(?<![\d.§:])\b(\d{1,2})( App\.)?:(" + NUM + r")((?:\([0-9A-Za-z]+\))*)")
DER_USC = re.compile(r"\b(\d{1,2}) U\.S\.C\. (App\. )?(" + NUM + r")((?:\([0-9A-Za-z]+\))*)")
DER_APPACT = re.compile(r"\b(\d{1,2}) U\.S\.C\. App\. \((\w+) §(" + NUM + r")\)")
DER_START = re.compile(r"Derivation U\.S\. Code|Source \(U\.S\. Code\)")
DER_END = re.compile('Editorial Notes|Statutory Notes|Explanatory Notes|Executive Documents|\\bThe words\\b|\\bThe section\\b|\\bIn (?:subsection|section|clause|paragraph)\\b|Standard changes|\\bThis section\\b|\\bThe text\\b')
LIST = r"(?:" + NUM + r")(?:(?:,? (?:and|to|through) |, )(?:" + NUM + r"))*"
FORMERLY = re.compile(r"formerly classified to sections? (" + LIST + r")(?! of the (?:former )?Appendix)(?: of (this title|title (\d+)))?")
RENUM_THIS = re.compile(r"renumbered section (" + NUM + r") of this title as this section")
PRIOR_RENUM = re.compile(r"(?:\bA prior|\bAnother prior|\bPrior) sections? (" + LIST + ')(?:,? [^.]{0,120}?)? (?:was|were) (renumbered|transferred to) sections? (' + LIST + r") of (this title|title (\d+))")
SEG_START = re.compile(r"\bSections? (?=\d)")
TRANSFER = re.compile(r"^Sections? (" + LIST + '),\\s+(?:acts?\\b|Pub\\. L\\.|R\\.S\\.|as added|added|formerly|[A-Z][a-z]{2,8}\\.? \\d).{0,900}?\\b(?:was|were) (?:transferred|renumbered) (?:to |as )?sections? (' + LIST + r") of (this title|title (\d+))", re.S)
GROUP_HEAD = re.compile(r"§§?\s*(" + LIST + r")\.\s*(Renumbered|Transferred)(?: to)? §*\s*(" + LIST + r")")
REPEAL_HEAD = re.compile(r"§§?\s*(" + LIST + r")\.\s*Repealed\.\s*([^\]]+)")
LEGACY_HEAD = re.compile(r"Chapter (\d+[A-Z]?) legacy provisions", re.I)


def _norm(n):
    return n.replace("–", "-")


def expand(lst):


    out = []
    for tok in re.split(r",? and |, ", lst):
        tok = tok.strip()
        if not tok:
            continue
        m = re.match(r"^(" + NUM + r")(?: (?:to|through) (" + NUM + r"))?$", tok)
        if not m:
            continue
        a, b = _norm(m.group(1)), _norm(m.group(2)) if m.group(2) else None
        if b and a.isdigit() and b.isdigit() and 0 < int(b) - int(a) <= 300:
            out.extend(str(i) for i in range(int(a), int(b) + 1))
        else:
            out.extend([a] + ([b] if b else []))
    return out


def pairs(src, dst):
    s, d = expand(src), expand(dst)
    if len(s) == len(d):
        return list(zip(s, d))
    if len(d) == 1:
        return [(x, d[0]) for x in s]
    return []


class Successors:
    def __init__(self):
        self.map = defaultdict(list)
        self.repealed = {}
        self.chapters = {}
        self.dropped = []

    def add(self, old_t, old_s, new_t, new_s, kind, src, sub=""):
        e = {"title": str(new_t), "sec": _norm(new_s), "kind": kind, "sub": sub, "src": src}
        k = (str(old_t), _norm(old_s))
        if (e["title"], e["sec"]) == k:
            return
        if not any((x["title"], x["sec"], x["kind"], x["sub"]) == (e["title"], e["sec"], e["kind"], e["sub"]) for x in self.map[k]):
            self.map[k].append(e)

    def lookup(self, title, sec, sub=""):


        es = self.map.get((str(title), sec), [])
        if not es:
            return [], "", []
        for kinds in (("derivation", "derivation (App. form)", "derivation (appendix Act section)"),
                      ("codification", "renumbering", "transfer", "grouped renumbering")):
            cand = [e for e in es if e["kind"] in kinds]
            if not cand:
                continue
            if sub:
                exact = [e for e in cand if e["sub"].startswith(sub)]
                if exact:
                    cand = exact
            out, srcs = [], []
            for e in cand:
                if (e["title"], e["sec"]) not in out:
                    out.append((e["title"], e["sec"]))
                srcs.append(e["src"])
            return out, sorted({e["kind"] for e in cand})[0], sorted(set(srcs))[:6]
        return [], "", []


def build(code):
    S = Successors()
    for title, idx in code.titles.items():
        if not idx:
            continue
        secs = idx["sections"]
        for n in idx["order"]:
            x = secs[n]
            notes = x.get("notes") or ""
            head = x.get("heading") or ""
            here = f"{title} U.S.C. {n}"
            for ms in DER_START.finditer(notes):

                blk = notes[ms.end(): ms.end() + 20000]
                me = DER_END.search(blk)
                blk = blk[: me.start()] if me else blk
                for m in DER_COLON.finditer(blk):
                    S.add(m.group(1), m.group(3), title, n, "derivation (App. form)" if m.group(2) else "derivation",
                          f"{here} revision notes '{m.group(0)}'", m.group(4))
                for m in DER_APPACT.finditer(blk):
                    S.add(m.group(1), m.group(3), title, n, "derivation (appendix Act section)",
                          f"{here} revision notes '{m.group(0)}'")
                for m in DER_USC.finditer(blk):
                    if m.group(2) and DER_APPACT.match(blk, m.start()):
                        continue
                    S.add(m.group(1), m.group(3), title, n, "derivation (App. form)" if m.group(2) else "derivation",
                          f"{here} revision notes '{m.group(0)}'", m.group(4))
            for m in FORMERLY.finditer(notes):
                ot = m.group(3) or title
                for o in expand(m.group(1)):
                    S.add(ot, o, title, n, "codification", f"{here} note '{m.group(0)}'")
            for m in RENUM_THIS.finditer(notes):
                S.add(title, m.group(1), title, n, "renumbering", f"{here} note '{m.group(0)}'")
            for m in PRIOR_RENUM.finditer(notes):
                nt = m.group(5) or title
                for o, d in pairs(m.group(1), m.group(3)):
                    if d in (code.titles.get(str(nt)) or {}).get("sections", {}):
                        S.add(title, o, nt, d, "renumbering", f"{here} note '{m.group(0)[:160]}'")
            if "transferred" in notes or "renumbered section" in notes:
                starts = [m.start() for m in SEG_START.finditer(notes)] + [len(notes)]
                for a, b in zip(starts, starts[1:]):
                    m = TRANSFER.match(notes[a:b])
                    if not m:
                        continue
                    nt = m.group(4) or title
                    for o, d in pairs(m.group(1), m.group(2)):
                        if d in (code.titles.get(str(nt)) or {}).get("sections", {}):
                            S.add(title, o, nt, d, "transfer", f"{here} note '{re.sub(r'\s+', ' ', m.group(0))[:160]}'")
            mg = GROUP_HEAD.search(head)
            if mg:
                for o, d in pairs(mg.group(1), mg.group(3)):
                    if d in secs:
                        S.add(title, o, title, d, "grouped renumbering", f"{here} heading '{head.strip('[]')}'")
            mr = REPEAL_HEAD.search(head)
            if mr and x.get("status") == "repealed":
                for o in expand(mr.group(1)):
                    S.repealed.setdefault((str(title), o), {"law": mr.group(2).strip().rstrip("]").strip(), "src": f"{here} heading '{head.strip('[]')[:160]}'"})
            ml = LEGACY_HEAD.search(head)
            if ml:
                txt = " ".join(x.get("paras") or [])
                mm = re.search(r"means the following sections of this title: (.+?)\.?$", txt)
                if mm:
                    lst = re.sub(r"\(\w+\)", "", mm.group(1)).replace("–", " to ")
                    S.chapters[(str(title), ml.group(1))] = {"secs": [s for s in expand(lst) if s in secs], "src": f"{here} '{head}'"}


    for k, es in list(S.map.items()):
        keep = []
        for e in es:
            if e["kind"] in ("renumbering", "transfer", "grouped renumbering"):
                x = (code.titles.get(e["title"]) or {}).get("sections", {}).get(e["sec"], {})
                if re.search(rf"renumbered section {re.escape(k[1])} of this title as this section,? (?:and )?transferred", x.get("notes") or ""):
                    S.dropped.append({"old": f"{k[0]} U.S.C. {k[1]}", "new": f"{e['title']} U.S.C. {e['sec']}", "why": "renumbered and transferred to another subchapter"})
                    continue
            keep.append(e)
        S.map[k] = keep
    return S
