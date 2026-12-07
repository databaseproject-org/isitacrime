"""Parse statutory and regulatory citations and resolve them to federal legal records."""


import os as _os
import sys as _sys
_US = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
for _s in ('fetch', 'statutes', 'cites'):
    _sys.path.insert(0, _os.path.join(_US, _s))

import re

NON_USC_PAT = re.compile(r"(Pub\. ?L\.|Public Law|\d+ Stat\.|E\.O\.|Executive Order|D\.C\. Code|R\.S\.|\bCFR\b|Reorganization Plan|FR \d)")


def normalize(text):
    t = text.replace("–", "-").replace("—", "-").replace(" ", " ")
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"^Authority:\s*", "", t)
    t = t.replace("U.S.C.A.", "U.S.C.")
    t = re.sub(r"U\.S\.C(?!\.)", "U.S.C.", t)
    t = re.sub(r"U\.S\.C\.\s*sec\.", "U.S.C.", t)

    t = re.sub(r"(\d) ([a-z]{1,3}) ?-(\d)", r"\1\2-\3", t)

    t = re.sub(r"(\d) ([a-z]{1,3}-\d)", r"\1\2", t)


    t = re.sub(r"(?<=\d) (?!(?:to|of|or|in|by|as|at|an|is|it|on|no|and|the|nt|et)\b)([a-z]{1,3})(?=\(|\s*[,;.)]|\s*$|\s+(?:and|or)\b)", r"\1", t)
    t = re.sub(r"(\w) \((\w{1,4})\)", r"\1(\2)", t)
    t = re.sub(r"\) \((\w{1,4})\)", r")(\1)", t)
    t = re.sub(r"et\.? ?seq\.?", "et seq.", t)


    t = re.sub(r"\b(\d+)\s+App\.\s+U\.\s?S\.\s?C\.", r"\1 U.S.C. App.", t)
    return t


TOKEN = re.compile(
    '^(?P<ch>(?:ch(?:apters?|s?\\.)|Chapters?)\\s*)?(?P<sec>[0-9]+[0-9A-Za-z]*(?:-[0-9A-Za-z]+)*)(?P<sub>(?:\\([0-9A-Za-z]+\\))*)\\s*(?P<tail>et seq\\.?|note|notes|appendix|(?:through|to)\\s+(?P<end>[0-9]+[0-9A-Za-z\\-]*))?'
)


_APP50 = None


def _app50_map():


    global _APP50
    if _APP50 is None:
        import json
        import os
        mech = json.load(open(os.path.join(_US, "registry", "mechanisms.json")))
        _APP50 = mech.get("app50_dpa_map", {}).get("map", {})
    return _APP50


def map_app50(t):


    amap = _app50_map()

    def rep(m):
        run, tail = m.group(2), ""
        cut = re.search(NON_USC_PAT.pattern + r"|\.\s+[A-Z]|\bas amended\b", run)
        if cut:
            run, tail = run[:cut.start()], run[cut.start():]
        nums = re.findall(r"\b\d{4}[a-z]?\b", run)
        if not nums or not all(n in amap for n in nums):
            return m.group(0)
        return "50 U.S.C. " + re.sub(r"\b(\d{4}[a-z]?)\b", lambda x: amap[x.group(1)], run) + tail
    return re.sub(r"(50 U\.S\.C\.\s*[Aa]pp(?:\.|endix)?,?\s*(?:\|\|\s*)?(?:§§?\s*)?)(\d{4}[^;]*)", rep, t)


BARE_LIST = re.compile('\\s*\\d+[A-Za-z0-9\\-]*(?:\\([0-9A-Za-z]+\\))*(?:\\s*(?:,\\s*and|,|and|&)\\s*\\d+[A-Za-z0-9\\-]*(?:\\([0-9A-Za-z]+\\))*)*(?:\\s*,?\\s*et\\s+seq\\.?)?\\s*\\)?\\s*\\.?\\s*')


def carry_title(t):

    segs = t.split(";")
    last = None
    for i, seg in enumerate(segs):
        if i and last and BARE_LIST.fullmatch(seg) and re.search(r"\d", seg):
            lead = re.match(r"\s*", seg).group(0)
            segs[i] = f"{lead}{last} U.S.C. {seg[len(lead):]}"
        ms = list(re.finditer(r"(\d+)\s+U\.S\.C\.", segs[i]))
        if ms:
            after = segs[i][ms[-1].end():]
            last = None if (")" in after and after.count(")") > after.count("(")) or "||" in after else ms[-1].group(1)
        else:
            last = None
    return ";".join(segs)


def parse_authority(text):
    t = carry_title(map_app50(normalize(text)))
    items = []
    non_usc = []

    for m in re.finditer(r"(\d+)\s+U\.S\.C\.\s*", t):
        title = m.group(1)
        rest = t[m.end():]

        stop = len(rest)


        depth = 0
        for i, ch in enumerate(rest):
            if ch == "(":
                depth += 1
            elif ch == ")":
                if depth == 0:
                    stop = min(stop, i)
                    break
                depth -= 1
        for pat in [r";", r"\d+\s+U\.S\.C\.", NON_USC_PAT.pattern, r"\bas amended\b", r"\bunless\b", r"\bparticularly\b", r"\bSec\.\s", r"\bsec\.\s", r"\.\s*$", r"\.\s+[A-Z]"]:
            mm = re.search(pat, rest)
            if mm and mm.start() < stop:
                stop = mm.start()
        run = rest[:stop]


        run = re.sub(r"\$\s?\d{1,3}(?:,\d{3})+(?:\.\d+)?\b|\b\d{1,3}(?:,\d{3}){2,}\b|\b\d{1,3},\d{3}\b(?=\s+[a-z])", " # ", run)

        chapter_mode = False
        prev_base = None
        for raw in re.split(r",|\band\b|&", run):
            tok = raw.strip().rstrip(".").strip()
            if not tok:
                continue
            if re.match(r"^(ch(apters?|s?\.)|Chapters?)", tok):
                chapter_mode = True
            if tok in ("or", "nor", "see"):
                continue
            if re.match(r"^[a-z]{1,3}(-\d+)?$", tok) and prev_base:
                tok = prev_base + tok
            mt = TOKEN.match(tok)
            if not mt:
                continue
            sec = mt.group("sec")
            sub = mt.group("sub") or ""
            tail = (mt.group("tail") or "").strip()
            if mt.group("ch") or chapter_mode:
                items.append({"title": title, "token": tok, "kind": "chapter", "sec": sec, "end": None, "sub": ""})
                continue
            base = re.match(r"^\d+", sec)
            prev_base = base.group(0) if base else prev_base
            mnt = re.fullmatch(r"(\d+[A-Za-z]*?)nt", sec)
            if mnt and not tail:
                sec, tail = mnt.group(1), "note"
            if tail.startswith("et seq"):
                kind, end = "etseq", None
            elif tail in ("note", "notes", "appendix"):
                kind, end = "note", None
            elif mt.group("end"):
                kind, end = "range", mt.group("end")
            else:
                kind, end = "section", None
            items.append({"title": title, "token": tok, "kind": kind, "sec": sec, "end": end, "sub": sub})

    for part in re.split(r";", t):
        if NON_USC_PAT.search(part) and "U.S.C." not in part:
            non_usc.append(part.strip())
    return items, non_usc


SEC_LIST = r"(?P<list>[0-9][0-9A-Za-z\-]*(?:\([0-9A-Za-z]+\))*(?:(?:,\s*|\s*,?\s*(?:and|or|to|through)\s+)[0-9][0-9A-Za-z\-]*(?:\([0-9A-Za-z]+\))*)*)"
REF = re.compile(r"\b[Ss]ections?\s+" + SEC_LIST + r"\s+of\s+(?P<where>this title|[Tt]itle\s+(?P<t>\d+))")
REF_BARE = re.compile(r"\b[Ss]ections?\s+" + SEC_LIST + r"(?!\s+of\s+)")


def _split_list(lst):
    out = []
    for tok in re.split(r",\s*|\s+(?:and|or)\s+", lst):
        tok = re.sub(r"^(and|or)\s+", "", tok.strip())
        if not tok:
            continue
        rng = re.split(r"\s+(?:to|through)\s+", tok)
        for x in rng:
            m = re.match(r"([0-9][0-9A-Za-z\-]*)((?:\([0-9A-Za-z]+\))*)", x)
            if m:
                out.append((m.group(1), m.group(2)))
    return out


def usc_refs(text, cur_title, bare_ok=False):

    refs = []

    text = re.sub(r"\s+(?:to|through)\s+\([0-9A-Za-z]+\)", "", text)
    text = re.sub(r"(\)),\s*(?:and\s+|or\s+)?\([0-9A-Za-z]+\)(?=[,\s])", r"\1", text)
    text = re.sub(r"(\)),\s*(?:and\s+|or\s+)?\([0-9A-Za-z]+\)(?=[,\s])", r"\1", text)
    for m in REF.finditer(text):
        t = m.group("t") or str(cur_title)
        for sec, sub in _split_list(m.group("list")):
            refs.append((t, sec, sub))
    if bare_ok:
        for m in REF_BARE.finditer(text):
            for sec, sub in _split_list(m.group("list")):
                refs.append((str(cur_title), sec, sub))
    return refs


if __name__ == "__main__":
    tests = [
        "Authority: 16 U.S.C. 1, 3, 47-1, 460l-6a(e).",
        "Authority: 16 U.S.C. 3, 472, 551, 668dd, 3101-3126; 18 U.S.C. 3551-3586; 43 U.S.C. 1733.",
        "Authority: 16 U.S.C. 460d; 16 U.S.C. 4601-6a; Sec. 210, Pub. L. 90-483, 82 Stat. 746.; 33 U.S.C. 1, 28 Stat. 362.",
        "Authority: 16 U.S.C. 460 l -6a, 460 l -6d, 472, 497b, 497c, 551, 580d, 1134, 3210; 30 U.S.C. 185; 43 U.S.C. 1740, 1761-1772.",
        "Authority: 94 Stat. 3000; 16 U.S.C. 470 a-1, a-2, d.",
        "Authority: 44 U.S.C. 2111, 2904, 2905, 3102, and Chapter 33.",
        "Authority: 44 U.S.C. Chapters 21, 29, 31, and 33.",
        "Authority: 29 U.S.C. 792 (b) (3); 42 U.S.C. 12204.",
        "Authority: Pub. L. 104-333, 110 Stat. 4097 (16 U.S.C. 460bb note); 28 U.S.C. 2672.",
        "Authority: 16 U.S.C. 470aaa through 470aaa-11.",
        "Authority: 89 Stat. 1117; 16 U.S.C. 460gg-460gg-13.",
        "Authority: 16 U.S.C. 1  et seq.,  particularly 16 U.S.C. 1a-2(k), and, 16 U.S.C. 470h-3.",
        "Authority: Secs. 1-3, 39 Stat. 535, as amended, sec. 1, 47 Stat. 1420, secs. 1, 2, 67 Stat. 495, 496; 16 U.S.C. 1, 1b, 1c, 2, 3, 9a E.O. 6166, June 10, 1933.",
        "Authority: 36 U.S.C 2105; 36 U.S.C. 2106",
        "Authority: 44 U.S.C. 2104; 44 U.S.C. 2108; 44 U.S.C. ch. 22; 44 U.S.C. 3103.",
        "Authority: Pub. L. 96-95, 93 Stat. 721, as amended, 102 Stat. 2983 (16 U.S.C. 470aa-mm)(Sec. 10(a).",
    ]
    for s in tests:
        items, non = parse_authority(s)
        print(s)
        print("   ", [(i["title"], i["kind"], i["sec"], i["end"], i["sub"]) for i in items], non)
    print(usc_refs("See section 1865(a) of Title 18, and sections 100751(a), 100752, 100753, and 102101 of Title 54.", 16))
    print(usc_refs("are provided by section 1865 of title 18.", 54))
