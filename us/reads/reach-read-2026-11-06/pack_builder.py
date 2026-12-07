"""Read statutory penalties and related provisions. Write the excerpts and questions for the model."""


import json, os, re, sys

src, dst, heads_p = sys.argv[1:4]
H = json.load(open(heads_p, encoding="utf-8"))
os.makedirs(dst, exist_ok=True)
CITE_FULL = re.compile(r"\b(\d+) U\.S\.C\. (\d+[a-z0-9\-]*)")


CITE_SEC = re.compile(r"\bsections? ((?:\d+[a-zA-Z0-9\-]*(?:\([^)]{1,6}\))*(?:,? (?:and|or|through|to) |, )?)+)\s*"
                      r"(?:\([^)]{1,80}\)\s*)?"
                      r"(of (this title|title (\d+)|the Internal Revenue Code(?: of 1986)?|the [A-Z][^,;.]{0,80}?Act\b|this Act\b))?")
DASHES = str.maketrans({"–": "-", "—": "-", "‑": "-", "‐": "-"})
for f in os.listdir(src):
    p = json.load(open(os.path.join(src, f), encoding="utf-8"))
    title = p["statute"].split(" U.S.C. ")[0]
    sid = "us:usc:" + p["statute"].replace(" U.S.C. ", ":")
    text = p["section_text"].translate(DASHES)
    cites = []
    for m in CITE_FULL.finditer(text):
        cites.append(f"us:usc:{m.group(1)}:{m.group(2)}")
    for m in CITE_SEC.finditer(text):
        tail = m.group(2) or ""
        if re.search(r"Act\b", tail):
            continue
        t = m.group(4) or ("26" if "Internal Revenue" in tail else title)
        for n in re.findall(r"\d+[a-zA-Z0-9\-]*", re.sub(r"\([^)]*\)", "", m.group(1))):
            cites.append(f"us:usc:{t}:{n}")
    seen, cited = set(), []
    for c in cites:
        if c != sid and c not in seen:
            seen.add(c)
            cited.append({"cite": c.split("us:usc:")[1].replace(":", " U.S.C. ", 1), "heading": H.get(c, "(not in the local Code)")})
    p["section_heading"] = H.get(sid, "")
    p["cited_section_headings"] = cited[:60]
    json.dump(p, open(os.path.join(dst, f), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
print(len(os.listdir(dst)), "packs")
