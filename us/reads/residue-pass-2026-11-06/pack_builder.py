"""Read statutory penalties with unresolved targets. Write the excerpts and questions for the model."""


from us.build.resources import connect
import json, os, re, sys
import duckdb

R = connect(os.environ['RULES_DB'], read_only=True)
items = json.load(open(sys.argv[1]))
single, H, out = sys.argv[2], json.load(open(sys.argv[3])), sys.argv[4]
os.makedirs(os.path.join(out, "packs"), exist_ok=True)
PARENT = dict(R.execute("select id, parent from nodes where kind like 'usc_%' or kind = 'statute'").fetchall())
TEXT = dict(R.execute("select id, text from nodes where kind = 'statute'").fetchall())
PEN_HEAD = re.compile(r"penalt|offen[cs]e|violation|criminal|prohibited acts|unlawful|enforcement|fines?\b", re.I)
PEN_TEXT = re.compile(r"imprison|fined|guilty of a (misdemeanor|felony)|criminal penalt", re.I)


def ancestors(sid):
    out, p = [], PARENT.get(sid)
    while p:
        out.append({"id": p, "heading": H.get(p, "")})
        p = PARENT.get(p)
    return out


def chapter_of(sid):
    p = PARENT.get(sid)
    while p and ":ch:" not in p:
        p = PARENT.get(p)
    if p:
        return p.split(":subch:")[0].split(":part:")[0]
    return None


def candidates(sid):
    title, sec = sid.split(":")[2], sid.split(":")[3]
    ch = chapter_of(sid)
    cands = []
    for s, t in TEXT.items():
        if s == sid or not t:
            continue
        same_ch = ch and chapter_of(s) == ch
        cites = re.search(rf"\bsections?\s+(?:[\w().,\-–]+\s+(?:and|or|,)\s+)*{re.escape(sec)}\b", t) and (
            s.split(":")[2] == title or re.search(rf"{re.escape(sec)}[^.;]{{0,40}}of title {title}\b", t))
        if (same_ch and PEN_HEAD.search(H.get(s, "")) and PEN_TEXT.search(t)) or (cites and PEN_TEXT.search(t)):
            cands.append((0 if cites else 1, s))
    cands.sort()
    res = []
    for _, s in cands[:6]:
        t = TEXT[s]
        m = re.search(rf"\b{re.escape(sec)}\b", t)
        start = max(0, (m.start() if m else 0) - 1200)
        res.append({"statute": s.split("us:usc:")[1].replace(":", " U.S.C. ", 1), "heading": H.get(s, ""), "text": t[start:start + 3000]})
    return res


n = 0
for it in items["unresolved"]:
    stem = it["statute"].replace(" U.S.C. ", "_USC_").replace("/", "-").replace(" ", "_")
    p = json.load(open(os.path.join(single, stem + ".json")))
    sid = "us:usc:" + it["statute"].replace(" U.S.C. ", ":")
    pack = {"statute": f"unresolved|{it['tier']}", "item": "unresolved", "section": it["statute"], "tier": it["tier"],
            "unresolved_words": it["words"], "section_heading": p.get("section_heading", ""),
            "units_above": ancestors(sid), "section_text": p["section_text"][:20000], "notes": p.get("notes", [])}
    json.dump(pack, open(os.path.join(out, "packs", f"u_{n:03d}.json"), "w"), indent=1, ensure_ascii=False); n += 1
for kind in ("orphans", "charged"):
    for cite in items[kind]:
        sid = "us:usc:" + cite.replace(" U.S.C. ", ":")
        if sid not in TEXT:
            continue
        pack = {"statute": f"{kind[:-1] if kind == 'orphans' else 'charged'}|{cite}", "item": kind, "section": cite,
                "section_heading": H.get(sid, ""), "section_text": (TEXT[sid] or "")[:15000],
                "units_above": ancestors(sid), "candidate_penalty_sections": candidates(sid)}
        json.dump(pack, open(os.path.join(out, "packs", f"{kind[0]}_{n:03d}.json"), "w"), indent=1, ensure_ascii=False); n += 1
print(n, "packs")
