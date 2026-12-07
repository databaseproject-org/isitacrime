"""Read penalty text and the regulations it may reach. Write the excerpts and questions for the model."""


import collections
import json
import os
import re
import sys

from us.build.atomic import atomic_open
from us.build.resources import connect

OUT, IDS = sys.argv[1], json.load(open(sys.argv[2]))
PACK_CHARS = int(os.environ.get("PACK_CHARS", 60000))
MAX_SECTION = int(os.environ.get("MAX_SECTION", 40000))
DEF_CAP, DEF_ONE, GEN_ONE = 14000, 3000, 4000
R = connect(os.environ["RULES_DB"], read_only=True)


UNITS = {}


def load_units(nids):
    q = " or ".join(["id like ?"] * len(nids))
    for uid, text, attrs in R.execute(f"select id, text, attrs from nodes where kind = 'usc_paragraph' and ({q})",
                                      [n + "#%" for n in nids]).fetchall():
        UNITS.setdefault(uid.split("#", 1)[0], []).append((uid, text, attrs))


def labeled_units(nid):
    if nid not in UNITS:
        load_units([nid])
        UNITS.setdefault(nid, [])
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
            i = j + 1
    out.extend((t, ln) for t, ln, _ in keyed[i:])
    return out


def node(nid):
    r = R.execute("select text, attrs, label, parent, kind from nodes where id = ?", [nid]).fetchone()
    if not r:
        return None
    return {"text": r[0] or "", "attrs": json.loads(r[1] or "{}"), "label": r[2], "parent": r[3], "kind": r[4]}


def units_of(nid, plain):
    u = labeled_units(nid)
    return merge_section_text(u, plain) if u else [("", ln) for ln in plain.split("\n") if ln.strip()]


GEN_HEAD = re.compile(r"exception|exempt|applicab|nonapplic|scope|limitation|construction|saving|territor|coverage|"
                      r"\bapplication\b|excluded|inapplicab", re.I)
GEN_TEXT = re.compile(r"shall not apply|does not apply|do not apply|not apply to|shall apply only|applies only|apply only|"
                      r"only appl|nothing in this (section|subsection|chapter|subchapter|title|Act|part)|"
                      r"this (section|subsection|chapter|subchapter) shall not|shall not be (construed|deemed)|"
                      r"not be deemed applicable|is not applicable|are not applicable|exempt(ed)? from|"
                      r"shall not be applicable|except that this|this section does not|shall be inapplicable", re.I)
REACH = re.compile(r"regulation|rule|order|permit|license|imprison|fined|penalt|punish|notice|apply|except", re.I)


TERM = re.compile(r"[\"“]([^\"”]{2,90})[\"”](?:\s*(?:,|and|or)\s*[\"“][^\"”]{2,90}[\"”])*"
                  r"\s*(?:\([^)]{0,40}\)\s*)?(?:,[^,]{0,80},\s*)?(?:[—:]\s*(?:\([A-Za-z0-9]+\)\s*)?)?(?:means|includes|has the meaning|shall mean|"
                  r"shall include|refers to|does not include|shall be deemed|is defined)", re.I)
STOP = {"secretary", "administrator", "commission", "board", "director", "department", "agency", "attorney general",
        "under secretary", "council", "committee", "act", "chapter", "subchapter", "this act", "this chapter",
        "commissioner", "assistant secretary", "comptroller", "fund", "state", "states", "united states"}
POINTER = re.compile(r"(?:as defined (?:in|by|under)|defined in|has the meaning given (?:(?:such|that|the) term|it|them|those terms)?\s*(?:in|by|under)|"
                     r"have the meanings? given (?:(?:such|those|the) terms?)?\s*(?:in|by|under)|within the meaning of|"
                     r"as such term is defined in|as that term is defined in|the meaning given (?:such|that|the) term in)\s+"
                     r"(section|subsection|paragraph)\s+(\d+[a-zA-Z0-9\-]*|\([a-z0-9]+\))((?:\([a-zA-Z0-9]+\))*)"
                     r"(?:\s+of\s+(this title|title (\d+)|this chapter|this Act))?", re.I)


def term_re(term):
    t = re.escape(term.strip().lower()).replace("\\ ", r"\s+")
    return re.compile(r"(?<![a-z])" + t + r"(?:s|es)?(?![a-z])", re.I)


def def_units(nid):

    n = node(nid)
    if not n:
        return []
    lines = units_of(nid, n["text"])

    out = []
    labels = [re.match(r"^\[([^\]]*)\]", ln) for _, ln in lines]
    for i, (_, ln) in enumerate(lines):
        m = TERM.search(ln[:400])
        if not m:
            continue
        lab = labels[i].group(1) if labels[i] else ""
        base = lab.replace(", continued", "")
        body = [ln]
        for j in range(i + 1, len(lines)):
            lj = labels[j].group(1) if labels[j] else ""
            if base and lj.startswith(base) and lj != base:
                body.append(lines[j][1])
            else:
                break
        out.append((base, m.group(1).strip(), "\n".join(body)[:DEF_ONE]))
    return out


def ancestors(nid):
    chain, p = [], (node(nid) or {}).get("parent")
    while p:
        n = node(p)
        if not n:
            break
        chain.append((p, n["kind"]))
        p = n["parent"]
    return chain


SCOPE_KIND = {"subchapter": "usc_subchapter", "chapter": "usc_chapter", "subpart": "usc_subpart", "part": "usc_part",
              "subtitle": "usc_subtitle", "division": "usc_division", "title": "usc_title", "act": "usc_chapter"}
DEFS_BY_SCOPE = collections.defaultdict(list)
for sid, attrs, text in R.execute("select id, attrs, substr(text, 1, 400) from nodes where kind='statute' and "
                                  "attrs ilike '%\"heading\":\"%definition%'").fetchall():
    a = json.loads(attrs or "{}")
    if not re.search(r"definition", a.get("heading", ""), re.I):
        continue


    m = re.search(r"\bthis (subchapter|chapter|subpart|part|subtitle|division|title|act|section)\b",
                  (a.get("lead_text") or "") + " " + (text or "")[:300], re.I)
    word = m.group(1).lower() if m else ""
    if word in ("section", "title"):
        continue
    anc = ancestors(sid)
    want = SCOPE_KIND.get(word)
    scope = next((x for x in anc if x[1] == want), None) if want else None
    if scope is None and anc:
        scope = anc[0]
    if scope:
        DEFS_BY_SCOPE[scope[0]].append((sid, scope[1]))


SMALL = set("the a an of and or any such this that these those shall may be is are in on to for by with from under as "
            "all each other its his her their which who whom section subsection chapter title secretary person "
            "persons united states federal state lands land".split())


IDENT = re.compile(r"\b(?:identification of|identify|identified as|designation of|designate|designated as|list of|"
                   r"listing of)\s+(?:the\s+|any\s+|such\s+|all\s+)?([A-Za-z]+)\s+([A-Za-z]+)", re.I)


PLACED = re.compile(r"\b([A-Za-z]+)\s+([A-Za-z]+)\s+(?:located\s+)?(?:on|within|in)\s+(?:the\s+)?"
                    r"(?:[A-Z][a-z]+|lands\b|waters\b|navigable\b|public\b|national\b)")


def chapter_siblings(st):
    chap = next((a for a, k in ancestors(st) if k == "usc_chapter"), None)
    if not chap:
        return []
    return R.execute("select id, label, text from nodes where kind='statute' and id <> ? and (parent = ? or parent in "
                     "(select id from nodes where parent = ?) or parent in (select id from nodes where parent in "
                     "(select id from nodes where parent = ?)))", [st, chap, chap, chap]).fetchall()


def definitions_for(st, text, punished_text):

    found, seen, size = [], set(), 0
    low_all = text.lower()

    def add(cite, term, body, why):
        nonlocal size
        key = (cite, term.lower())
        if key in seen or size + len(body) > DEF_CAP:
            return
        seen.add(key); size += len(body)
        found.append({"cite": cite, "term": term, "why": why, "text": body})

    label = node(st)["label"]

    for lab, term, body in def_units(st):
        if term.lower() not in STOP:
            add(f"{label}{lab.replace('[', '').replace(']', '')}" if lab else label, term, body, "this section's definition")

    title = st.split(":")[2]
    for m in POINTER.finditer(text):
        kind, num, sub, scope, t2 = m.group(1).lower(), m.group(2), m.group(3) or "", m.group(4) or "", m.group(5)
        if kind != "section":
            continue
        tt = t2 or title
        rid = f"us:usc:{tt}:{num}"
        rn = node(rid)
        if not rn or rid == st:
            continue
        ctx = text[max(0, m.start() - 160):m.start()].lower()
        if sub:
            lines_r = units_of(rid, rn["text"])
            body = "\n".join(ln for _, ln in lines_r if ln.startswith("[" + sub))
            if not body:
                sub = "(" + re.match(r"\(([a-zA-Z0-9]+)\)", sub).group(1) + ")"
                body = "\n".join(ln for _, ln in lines_r if ln.startswith("[" + sub))
            if body:
                add(f"{rn['label']}{sub}", "(as referenced)", body[:DEF_ONE], f"the section points to it: \"{m.group(0)[:80]}\"")
            continue
        for lab, term, body in def_units(rid):
            if term.lower() in ctx or term_re(term).search(low_all):
                add(f"{rn['label']}{lab.replace('[', '').replace(']', '')}", term, body, f"the section points to it: \"{m.group(0)[:80]}\"")

    for anc, kind in ancestors(st):
        for sid, skind in DEFS_BY_SCOPE.get(anc, []):
            if sid == st:
                continue
            sn = node(sid)
            for lab, term, body in def_units(sid):
                if term.lower() in STOP:
                    continue
                if term_re(term).search(low_all):
                    add(f"{sn['label']}{lab.replace('[', '').replace(']', '')}", term, body,
                        skind.replace("usc_", "") + " definitions section")


    low_p = punished_text.lower()
    lines_e = []
    for sid, slabel, stext in chapter_siblings(st):
        for ln in (stext or "").split("\n"):
            for m in IDENT.finditer(ln):
                w1, w2 = m.group(1).lower(), m.group(2).lower()
                if w1 in SMALL or len(w1) < 4 or len(w2) < 4:
                    continue
                phrase = (w1 + " " + w2).rstrip("s")
                if term_re(phrase).search(low_p):
                    lines_e.append((slabel, phrase, ln))
                    break
            else:
                continue
            break


        for m in PLACED.finditer(stext or ""):
            w1, w2 = m.group(1).lower(), m.group(2).lower()
            if w1 in SMALL or len(w1) < 4 or len(w2) < 4:
                continue
            phrase = (w1 + " " + w2).rstrip("s")
            if term_re(phrase).search(low_p):
                s0 = max(stext.rfind("\n", 0, m.start()), stext.rfind(". ", 0, m.start()))
                lines_e.append((slabel, phrase, stext[s0 + 1:s0 + 1 + 600].strip()))
                break

    lines_e.sort(key=lambda x: not re.search(r"\b(on|within|located|in the)\b", x[2][x[2].lower().find(x[1]):], re.I))
    for slabel, phrase, ln in lines_e[:3]:
        add(slabel, phrase, ln[:600], "a section of the same chapter identifies, lists or places this class")
    return found


def grant_text(st, tier_list):


    ids = []
    for t in tier_list:
        for x in (t.get("reaches_regulations") or []) + (t.get("reaches_instruments") or []):
            if not isinstance(x, dict):
                continue
            cand = list(x.get("issued_under") or [])
            if st in cand:
                continue
            cand += [f"us:usc:{a}:{b}" for a, b in re.findall(r"\b(\d+) U\.S\.C\. (\d+[a-zA-Z0-9\-]*)", x.get("words") or "")]
            for c in cand:
                c = c.split("#")[0]
                if c != st and c not in ids:
                    ids.append(c)
    out = []
    for gid in ids[:3]:
        g = node(gid)
        if not g or g["kind"] != "statute" or not g["text"]:
            continue
        lines_g = units_of(gid, g["text"])
        body = "\n".join(ln for _, ln in lines_g)
        if len(body) > 6000:
            body = "\n".join(ln for _, ln in lines_g if REACH.search(ln))[:6000]
        out.append({"statute": g["label"], "heading": g["attrs"].get("heading", ""), "text": body})
    return out


tiers = {}
for tid, st, cite, act, mt, paras in R.execute("select tier_id, statute_node, cite, act_quote, max_term, paragraphs "
                                               "from penalty_tiers_flat").fetchall():
    if tid in IDS:
        tiers[tid] = {"tier_id": tid, "cite": cite, "act_quote": act, "statute": st, "max_term": mt,
                      "paragraphs": list(paras or []), "reaches_regulations": [], "reaches_instruments": []}
for tid, kind, words, role, iu, quote in R.execute("select tier_id, target_kind, subject_words, role, issued_under, quote "
                                                   "from penalty_targets_by_tier where target_kind in "
                                                   "('regulation', 'instrument') order by tier_id, position").fetchall():
    if tid in tiers:
        tiers[tid]["reaches_" + ("regulations" if kind == "regulation" else "instruments")].append(
            {"words": words, "role": role, "quote": quote, "issued_under": list(iu or [])})
missing = sorted(set(IDS) - set(tiers))
by_st = collections.defaultdict(list)
for t in tiers.values():
    by_st[t["statute"]].append(t)
load_units(sorted(by_st))

items, report = [], collections.Counter()
for st in sorted(by_st):
    n = node(st)
    plain = n["text"]
    lines = units_of(st, plain)
    tops_order = []
    for top, _ in lines:
        if top and top not in tops_order:
            tops_order.append(top)
    by_top = collections.defaultdict(list)
    heads = {}
    for top, ln in lines:
        by_top[top].append(ln)
    for uid, text, attrs in UNITS.get(st, []):
        p = uid.split("#", 1)[1]
        if "." not in p:
            heads[p] = (json.loads(attrs or "{}").get("heading") or "")
    punished_all = set()
    tier_out = []
    for t in sorted(by_st[st], key=lambda x: x["tier_id"]):
        tops = []
        for p in t.get("paragraphs", []):
            for m in re.finditer(r"(?:^|[;,]\s*|\s)\(([a-z]{1,2})\)", p):
                if m.group(1) in by_top and m.group(1) not in tops:
                    tops.append(m.group(1))
            m0 = re.match(r"\s*\(([a-z]{1,2})\)", p)
            if m0 and m0.group(1) in by_top and m0.group(1) not in tops:
                tops.append(m0.group(1))
        tops = [x for x in tops_order if x in tops]
        punished_all |= set(tops)
        ptext = "\n".join(ln for x in tops for ln in by_top[x])
        t2 = {"tier_id": t["tier_id"], "cite": t["cite"], "paragraphs": t.get("paragraphs", []), "act_quote": t["act_quote"],
              "max_term": t.get("max_term"), "reaches_regulations": t.get("reaches_regulations"),
              "reaches_instruments": t.get("reaches_instruments"),
              "punished_subsections": [f"({x})" for x in tops],
              "punished_text": ptext if tops else "(the tier's paragraphs are not lettered subsections: read section_text)"}
        tier_out.append(t2)
        report["tiers"] += 1
        report["tiers spanning >1 subsection"] += len(tops) > 1

    gen = []
    for top in tops_order:
        if top in punished_all:
            continue
        body = "\n".join(by_top[top])
        if GEN_HEAD.search(heads.get(top, "")) or GEN_TEXT.search(body):
            gen.append({"subsection": f"({top})", "heading": heads.get(top, ""), "text": body[:GEN_ONE]})
    if not tops_order or tops_order == [""]:
        for sent in re.split(r"(?<=[.;:])\s+(?=[A-Z])", plain):
            if GEN_TEXT.search(sent):
                gen.append({"subsection": "(sentence)", "heading": "", "text": sent[:GEN_ONE]})

    full = "\n".join(ln for _, ln in lines)
    shown = "whole section, labeled"
    if len(full) > MAX_SECTION:
        keep = punished_all | {g["subsection"][1:-1] for g in gen} | ({tops_order[0]} if tops_order else set())
        keep |= {top for top in tops_order if REACH.search("\n".join(by_top[top])[:3000])}
        full = "\n".join(ln for top, ln in lines if top in keep or top == "")
        shown = ("excerpts, labeled: the first subsection, every punished subsection, the general provisions and every "
                 "subsection with rule, order, permit, penalty or reach words, whole")
        if len(full) > MAX_SECTION * 2:
            full = full[:MAX_SECTION * 2]; shown += " (cut at the size limit)"
        report["sections excerpted"] += 1
    punished_text = "\n".join(t["punished_text"] for t in tier_out) if punished_all else plain
    defs = definitions_for(st, plain, punished_text)
    report["statutes"] += 1
    report["statutes with general provisions"] += bool(gen)
    report["statutes with definitions"] += bool(defs)
    report["definition entries"] += len(defs)
    report["definitions from other sections"] += sum(1 for d in defs if not d["cite"].startswith(n["label"]))
    grants = grant_text(st, by_st[st])
    report["statutes with grant text"] += bool(grants)
    items.append({"statute": n["label"], "heading": n["attrs"].get("heading", ""), "section_text": full,
                  "text_shown": shown, "general_provisions": gen, "definitions": defs, "grant_text": grants,
                  "tiers": tier_out})

os.makedirs(os.path.join(OUT, "packs"), exist_ok=True)
packs, cur, size = [], [], 0
for it in items:
    sz = len(json.dumps(it, ensure_ascii=False))
    if cur and size + sz > PACK_CHARS:
        packs.append(cur); cur, size = [], 0
    cur.append(it); size += sz
if cur:
    packs.append(cur)
for i, p in enumerate(packs, 1):
    stem = f"applies2_{i:04d}"
    json.dump({"statute": stem, "statutes": p}, atomic_open(os.path.join(OUT, "packs", stem + ".json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
report.update(packs=len(packs), chars=sum(len(json.dumps(p, ensure_ascii=False)) for p in packs), missing_tiers=len(missing))
print(json.dumps(report))
