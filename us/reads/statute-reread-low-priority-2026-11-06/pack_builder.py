"""Read selected excerpts of U.S. Code penalty provisions. Write the excerpts and questions for the model."""


import collections
import json
import os
import re
import sys

from us.build.atomic import atomic_open
from us.build.resources import connect

R = connect(os.environ["RC_RULES_DB"], read_only=True)
uni, out = json.load(open(sys.argv[1])), sys.argv[2]
os.makedirs(os.path.join(out, "packs"), exist_ok=True)

KEY = re.compile(r"imprison|\bfined\b|felony|misdemeanor|punish|penalt|court-martial|military commission|unlawful|shall not", re.I)
NEAR = re.compile(r"violat|punish|penalt|provided in|prescribed in|fined|imprison|class [a-e]|felony|misdemeanor|"
                  r"subject to|in accordance with|under section|conspir|attempt", re.I)
CLASS = re.compile(r"class [a-e] (felony|misdemeanor)|\binfraction\b", re.I)
CITE_FULL = re.compile(r"\b(\d+) U\.S\.C\. (\d+[a-z0-9\-]*)")
CITE_SEC = re.compile(r"\bsections? ((?:\d+[a-zA-Z0-9\-]*(?:\([^)]{1,6}\))*(?:,? (?:and|or|through|to) |, )?)+)\s*"
                      r"(of (this title|this chapter|title (\d+)|the Internal Revenue Code(?: of 1986)?|the [A-Z][^,;.]{0,80}?Act\b|this Act\b))?")
SEC_NUM = re.compile(r"\d+[a-zA-Z0-9\-]*")
UNITS = {}
MAX_SECTION, MAX_REF, MAX_REFS_TOTAL, MAX_REFS = 30000, 8000, 30000, 6


MAX_SECTION = int(os.environ.get("MAX_SECTION", MAX_SECTION))
ONLY = set(filter(None, os.environ.get("ONLY", "").split("|")))


def node(nid):
    r = R.execute("select text, attrs from nodes where id = ?", [nid]).fetchone()
    if not r:
        return None, {}
    return r[0] or "", json.loads(r[1] or "{}")


def labeled_units(nid):


    if not UNITS:
        for uid, text, attrs in R.execute("select id, text, attrs from nodes where kind = 'usc_paragraph'").fetchall():
            UNITS.setdefault(uid.split("#", 1)[0], []).append((uid, text, attrs))
    units = []
    for uid, text, attrs in UNITS.get(nid, []):
        a = json.loads(attrs or "{}")
        units.append((a.get("seq", 0), uid.split("#", 1)[1], text or "", a.get("heading") or "", a.get("continuation") or ""))
    units.sort()
    out, stack = [], []

    def label(path):
        return "".join(f"({p})" for p in path.split("."))

    for _, path, text, heading, cont in units:
        while stack and not path.startswith(stack[-1][0] + "."):
            p, c = stack.pop()
            out.append((p.split(".")[0], f"[{label(p)}, continued] {c}"))
        body = " ".join(x for x in (heading + "." if heading else "", text) if x)
        if body:
            out.append((path.split(".")[0], f"[{label(path)}] {body}"))
        if cont:
            stack.append((path, cont))
    while stack:
        p, c = stack.pop()
        out.append((p.split(".")[0], f"[{label(p)}, continued] {c}"))
    return out


def merge_section_text(units, plain):


    norm = lambda s: re.sub(r"\s+", " ", s).strip()
    keyed = []
    for top, line in units:
        body = norm(re.sub(r"^\[[^\]]*\]\s*", "", line))
        keyed.append((top, line, body))
    out, i = [], 0
    for pl in plain.split("\n"):
        p = norm(pl)
        if not p:
            continue
        j = next((k for k in range(i, min(i + 40, len(keyed))) if keyed[k][2] and
                  (keyed[k][2].endswith(p[:60]) or p[:60] in keyed[k][2])), None)
        if j is None:
            out.append((keyed[i][0] if i < len(keyed) else (keyed[-1][0] if keyed else ""), "[section text] " + pl.strip()))
        else:
            out.extend((t, ln) for t, ln, _ in keyed[i:j + 1])


            body = keyed[j][2]
            if p not in body:
                k = body.find(p[:60])
                rest = p[len(body) - k:].strip() if k >= 0 and p.startswith(body[k:]) else p
                if rest:
                    out.append((keyed[j][0], "[section text] " + rest))
            i = j + 1
    out.extend((t, ln) for t, ln, _ in keyed[i:])
    return out


def section_text(nid, plain, cap):


    units = labeled_units(nid) if nid else []
    if units:
        units = merge_section_text(units, plain)
    if not units:
        text = plain
        if len(text) <= cap:
            return text, "whole section"
        parts = [p for p in text.split("\n") if KEY.search(p)]
        s = text[:min(6000, cap // 3)] + "\n[... section continues; below: every paragraph with penalty, crime or prohibition words ...]\n" + "\n".join(parts)
        return s[:cap], "excerpts: opening, every paragraph with penalty, crime or prohibition words"
    text = "\n".join(line for _, line in units)
    if len(text) <= cap:
        return text, "whole section, labeled"
    keep_tops = {top for top, line in units if KEY.search(line)}
    first_top = units[0][0]
    lines = [line for top, line in units if top in keep_tops or top == first_top]
    s = "\n".join(lines)
    note = "excerpts, labeled: the first subsection and every subsection with penalty, crime or prohibition words, whole"
    if len(s) > cap:
        s = s[:cap]
        note += " (cut at the size limit)"
    return s, note


def shown(text, cap, nid=None):
    return section_text(nid, text, cap) if nid else section_text("", text, cap)


SPLIT = re.compile(r"(?<=[.;:])(?<!U\.S\.C\.)(?<!\bsec\.)(?<!\bSec\.)\s+|\n")
THAT_ACT = re.compile(r"\bsections? [0-9][0-9A-Za-z\-()., ]*?(?:through [0-9][0-9A-Za-z\-()]*\s*)?of (?:that|such|said|the same) Act\b")
LIST_TAIL = re.compile(r"\b(\d+) U\.S\.C\. (\d+[a-z0-9\-]*)((?:\([^)]{1,6}\))*(?:(?:,|,? and|,? or|,? through| to|[-\u2013])\s*\d+[a-z0-9\-]*(?:\([^)]{1,6}\))*)+)")
SECS_BY_TITLE = {}


def _range(title, a, b):

    if title not in SECS_BY_TITLE:
        SECS_BY_TITLE[title] = [r[0].split(":")[-1] for r in R.execute(
            "select id from nodes where kind = 'statute' and id like ?", [f"us:usc:{title}:%"]).fetchall()]
    try:
        lo, hi = int(a), int(b)
    except ValueError:
        return [a, b]
    return sorted({s_ for s_ in SECS_BY_TITLE[title] if re.fullmatch(r"\d+", s_) and lo <= int(s_) <= hi} | {a, b}, key=int)


def references(cite, text):
    title, sec = cite.split(" U.S.C. ")
    refs = []
    for sentence in SPLIT.split(text):
        if not sentence or not NEAR.search(sentence):
            continue
        for m in CITE_FULL.finditer(sentence):
            refs.append(f"{m.group(1)} U.S.C. {m.group(2)}")
        for m in LIST_TAIL.finditer(sentence):
            t, first, tail = m.group(1), m.group(2), re.sub(r"\([^)]*\)", "", m.group(3))
            nums = [first] + re.findall(r"\d+[a-z0-9\-]*", tail)
            for x, y in re.findall(r"(\d+[a-z0-9\-]*)\s*(?:through|to|[-\u2013])\s*(\d+[a-z0-9\-]*)", first + tail):
                nums += _range(t, x, y)
            refs += [f"{t} U.S.C. {n}" for n in nums]
        bare = THAT_ACT.sub(" ", sentence)
        for m in CITE_SEC.finditer(bare):
            tail = m.group(2) or ""
            if re.search(r"Act\b", tail):
                continue
            t = m.group(4) or ("26" if "Internal Revenue" in tail else title)
            for n in SEC_NUM.findall(re.sub(r"\([^)]*\)", "", m.group(1))):
                refs.append(f"{t} U.S.C. {n}")
    if CLASS.search(text):
        refs += ["18 U.S.C. 3581", "18 U.S.C. 3571"]
    seen, outl = set(), []
    for r in refs:
        if r != cite and r not in seen:
            seen.add(r); outl.append(r)
    return outl


report = collections.Counter()
missing = collections.Counter()
for u in uni:
    text, attrs = node(u["node"])
    if attrs.get("text_is", "").startswith("the penalty text quoted"):
        report["skipped: quoted-text node"] += 1
        continue
    if not text:
        report["skipped: no text"] += 1
        continue
    body, how = shown(text, MAX_SECTION, u["node"])
    ref_text, ref_missing, total = [], [], 0
    for rc in references(u["cite"], text)[:MAX_REFS * 2]:
        if len(ref_text) >= MAX_REFS or total >= MAX_REFS_TOTAL:
            break
        t, s = rc.split(" U.S.C. ")
        rtext, rattrs = node(f"us:usc:{t}:{s}")
        if not rtext or rattrs.get("text_is", "").startswith("the penalty text quoted"):
            ref_missing.append(rc); missing[rc] += 1
            continue
        rs, rhow = shown(rtext, min(MAX_REF, MAX_REFS_TOTAL - total), f"us:usc:{t}:{s}")
        ref_text.append({"statute": rc, "heading": rattrs.get("heading", ""), "text": rs, "text_shown": rhow})
        total += len(rs)
    report["packs"] += 1
    report["packs with references"] += bool(ref_text)
    pack = {"statute": u["cite"], "heading": attrs.get("heading", ""), "release_point": attrs.get("release_point"),
            "section_text": body, "text_shown": how, "referenced_text": ref_text, "referenced_missing": ref_missing}
    stem = u["cite"].replace(" U.S.C. ", "_USC_").replace("/", "-").replace(" ", "_")
    json.dump(pack, atomic_open(os.path.join(out, "packs", stem + ".json"), "w"), indent=1, ensure_ascii=False)
json.dump({"counts": report, "missing_references_top": missing.most_common(60)},
          atomic_open(os.path.join(out, "refs_report.json"), "w"), indent=1)
print(dict(report))
