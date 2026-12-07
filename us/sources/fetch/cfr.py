"""Fetch public eCFR records and save them at the requested destination."""


import os as _os
import sys as _sys
_US = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
for _s in ('fetch', 'statutes', 'cites'):
    _sys.path.insert(0, _os.path.join(_US, _s))

import json
import os
import re
from lxml import etree

from common import raw_directory, work_directory, http_get, write_json, ensure_dirs, sha256

ECFR = "https://www.ecfr.gov/api/versioner/v1"


def latest_date(title):
    data = json.loads(http_get(f"{ECFR}/titles.json"))
    for t in data["titles"]:
        if t["number"] == int(title):
            return t["up_to_date_as_of"], t
    raise SystemExit(f"title {title} not found in eCFR titles.json")


def fetch_title(title, date=None, refresh=False):
    if not date:
        date, _ = latest_date(title)
    dest = os.path.join(raw_directory(), "ecfr", f"title-{title}-{date}.xml")
    http_get(f"{ECFR}/full/{date}/title-{title}.xml", dest=dest, refresh=refresh)
    return dest, date


def _text(el):


    if el.find(".//MATH") is None:
        s = " ".join(el.itertext())
    else:
        parts = []

        def walk(e):
            if isinstance(e.tag, str) and e.tag == "MATH":
                parts.append(math_text(e))
                if e.tail:
                    parts.append(e.tail)
                return
            if e.text and isinstance(e.tag, str):
                parts.append(e.text)
            for c in e:
                walk(c)
            if e.tail and e is not el:
                parts.append(e.tail)
        walk(el)
        s = " ".join(parts)
    return re.sub(r"\s+", " ", s).strip()


_IMG_SERVER = "https://img.federalregister.gov/{0}/{0}_large.png"


def math_image(el):

    img = el.find(".//img")
    src = img.get("src") if img is not None else None
    if not src:
        return None, None
    name = re.sub(r"\.(gif|png|jpe?g|tif+)$", "", src.rsplit("/", 1)[-1], flags=re.I).upper()
    return name, _IMG_SERVER.format(name)


def math_text(el):

    name, _ = math_image(el)
    cap = re.sub(r"\s+", " ", " ".join(t for c in el if isinstance(c.tag, str) and c.tag != "img" for t in c.itertext())).strip()
    head = f"[Equation image {name}]" if name else "[Equation image]"
    return f"{head} {cap}" if cap else head


def _auth_text(div):
    a = div.find("AUTH")
    if a is None:
        return None
    return _text(a)


PARSER_VERSION = 5
_RESERVED = re.compile(r"\[\s*reserved\b", re.I)
_RESERVED_ALONE = re.compile(r"^[\W_]*reserved[\W_]*$", re.I)
_FLUSH = re.compile(r"^FP(\d*-[A-Z0-9]+)?$")
_HEADING = re.compile(r"^HD[1-9]$")


_SKIP = {"HEAD", "CITA", "XREF", "EDNOTE", "EFFDNOT", "APPRO", "CROSSREF", "SECAUTH", "PARAUTH", "img", "STARS"}


def table_rows(table):


    out = []
    for cap in table.iter("CAPTION", "TTITLE"):
        t = _text(cap)
        if t:
            out.append(t)
    boxhd = [_text(c) for c in table.iter("CHED")]
    if any(boxhd):
        out.append(" | ".join(c for c in boxhd if c))
    for row in table.iter("TR", "ROW"):
        cells = [_text(c) for c in row if c.tag in ("TD", "TH", "ENT")]
        cells = [c for c in cells if c]
        if cells:
            out.append(" | ".join(cells))
    return out


def leader_rows(ldrwk):


    out, cur = [], None
    for ch in ldrwk:
        if not isinstance(ch.tag, str):
            continue
        t = _text(ch)
        if ch.tag == "LDRFIG":
            if cur is not None:
                if t:
                    cur.append(t)
            elif t:
                out.append([t])
            continue
        if cur is not None:
            out.append(cur)
        cur = [t] if t else None
        if ch.tag not in ("FL-1", "FL-2", "FL-3", "FL-4") and cur is not None:
            out.append(cur)
            cur = None
    if cur is not None:
        out.append(cur)
    return [" | ".join(x for x in row if x) for row in out if any(row)]


def _is_table(el):
    return el.tag in ("TABLE", "GPOTABLE")


def section_paras(div8):

    for _, p in section_blocks(div8):
        yield p


def section_blocks(div8):


    for el in div8:
        if not isinstance(el.tag, str) or el.tag in _SKIP:
            continue
        if el.tag in ("P", "FP"):
            t = _text(el)
            if t:
                yield el, {"tag": el.tag, "text": t}
        elif el.tag == "P-2":
            t = _text(el)
            if t:
                yield el, {"tag": "P-2", "text": t}
        elif el.tag == "MATH":
            name, url = math_image(el)
            yield el, {"tag": "MATH", "text": math_text(el), "image": name, "image_url": url,
                       "math_xml": re.sub(r"\s+", " ", etree.tostring(el, encoding="unicode", with_tail=False)).strip()}
        elif _is_table(el) or (el.tag == "DIV" and el.find(".//TABLE") is not None) or (el.tag == "DIV" and el.find(".//GPOTABLE") is not None):
            for p in _div_blocks(el):
                yield None, p
        elif el.tag in ("EXTRACT", "NOTE", "EXAMPLE"):
            t = _text(el)
            if t:
                yield el, {"tag": el.tag, "text": t}
        elif _FLUSH.match(el.tag):
            t = _text(el)
            if t:
                yield el, {"tag": "FP", "text": t}
        elif _HEADING.match(el.tag):
            t = _text(el)
            if t:
                yield el, {"tag": "HD", "text": t}
        elif el.tag == "LDRWK":
            for t in leader_rows(el):
                yield None, {"tag": "LDRWK", "text": t}
        elif el.tag == "FTNT":
            t = _text(el)
            if t:
                su = el.find(".//SU")
                num = re.sub(r"\s+", "", su.text or "") if su is not None else ""
                yield el, {"tag": "FTNT", "text": t, **({"footnote": num} if num else {})}
        elif el.tag in ("BOXTXT", "DIV"):
            t = _text(el)
            if t:
                yield el, {"tag": el.tag, "text": t}


DROPPED_KNOWN = {"TCAP": 242, "BCAP": 128, "AUTH": 8}
_READ = {"P", "FP", "TABLE", "GPOTABLE", "DIV", "EXTRACT", "NOTE", "EXAMPLE", "LDRWK", "BOXTXT", "P-2", "MATH", "HED1", "FTNT"}


def trailing_headings(div8):


    hs = [el for el in div8 if isinstance(el.tag, str) and el.tag == "HED1"]
    if not hs:
        return []
    nxt = None
    for e in div8.itersiblings():
        if isinstance(e.tag, str) and re.fullmatch(r"DIV[1-8]", e.tag):
            nxt = e
            break
    if nxt is None:
        for a in div8.iterancestors():
            sib = next((e for e in a.itersiblings() if isinstance(e.tag, str) and re.fullmatch(r"DIV[1-8]", e.tag)), None)
            if sib is not None:
                nxt = sib
                break
    intro = f"{nxt.get('TYPE', '').lower()} {nxt.get('N', '')}".strip() if nxt is not None else None
    return [{"text": _text(h), "introduces": intro} for h in hs if _text(h)]


def dropped_tags(div8):

    return [el.tag for el in div8 if isinstance(el.tag, str) and el.tag not in _SKIP and el.tag not in _READ
            and not _FLUSH.match(el.tag) and not _HEADING.match(el.tag)]


def _div_blocks(el):

    if _is_table(el):
        for r in table_rows(el):
            yield {"tag": "TABLE", "text": r}
        return
    for ch in el:
        if not isinstance(ch.tag, str) or ch.tag in _SKIP:
            continue
        if _is_table(ch) or ch.tag == "DIV":
            yield from _div_blocks(ch)
        else:
            t = _text(ch)
            if t:
                yield {"tag": "P" if ch.tag == "P" else ch.tag, "text": t}


def parse_title(path):
    tree = etree.parse(path)
    sections = []
    for div8 in tree.iter("DIV8"):
        if div8.get("TYPE") != "SECTION":
            continue

        anc = list(div8.iterancestors())
        if any(a.get("TYPE") == "APPENDIX" for a in anc):
            continue
        chapter = next((a for a in anc if a.tag == "DIV3"), None)
        part = next((a for a in anc if a.tag == "DIV5"), None)
        subpart = next((a for a in anc if a.tag == "DIV6"), None)
        subjgrp = next((a for a in anc if a.tag == "DIV7"), None)
        head = _text(div8.find("HEAD")) if div8.find("HEAD") is not None else ""

        auths = []
        for lvl, d in (("section", div8), ("subjgrp", subjgrp), ("subpart", subpart), ("part", part)):
            if d is not None:
                t = _auth_text(d)
                if t:
                    auths.append({"level": lvl, "text": t})

        for el in div8.iter("SECAUTH", "PARAUTH"):
            t = re.sub(r"^\(?\s*Authority:\s*|\)\s*$", "", _text(el))
            if t and t not in [a["text"] for a in auths]:
                auths.insert(0, {"level": "section-inline" if el.tag == "SECAUTH" else "paragraph-inline", "text": t})
        paras = list(section_paras(div8))
        trailing = trailing_headings(div8)
        chap_head = _text(chapter.find("HEAD")) if chapter is not None else ""
        agency = re.split(r"[—-]", chap_head, maxsplit=1)[-1].strip() if "—" in chap_head else chap_head
        heading = re.sub(r"^§+\s*[\w.\-–]+\s*", "", head).strip()
        sections.append({
            "n": div8.get("N"),
            "head": head,
            "heading": heading,
            "chapter": chapter.get("N") if chapter is not None else "",
            "chapter_head": chap_head,
            "agency": agency,
            "part": part.get("N") if part is not None else "",
            "part_head": _text(part.find("HEAD")) if part is not None and part.find("HEAD") is not None else "",
            "subpart": subpart.get("N") if subpart is not None else "",
            "authority": auths,
            "paras": paras,
            "reserved": bool(_RESERVED.search(head) or _RESERVED_ALONE.match(heading)) and not paras,
            **({"trailing_headings": trailing} if trailing else {}),
        })
    return sections


def run(title, refresh=False, date=None):
    ensure_dirs(work_directory())
    path, date = fetch_title(title, date=date, refresh=refresh)
    cache = os.path.join(work_directory(), f"cfr_title{title}.json")
    if os.path.exists(cache) and not refresh:
        old = json.load(open(cache))
        if old.get("meta", {}).get("xml_sha256") == sha256(path):
            print(f"[cfr] title {title} as of {date}: {len(old['sections'])} sections (cached parse)")
            return old["meta"], old["sections"]
    secs = parse_title(path)
    meta = {"title": title, "ecfr_date": date, "parser_version": PARSER_VERSION, "xml_path": path, "xml_sha256": sha256(path),
            "source_url": f"{ECFR}/full/{date}/title-{title}.xml", "n_sections": len(secs)}
    write_json(os.path.join(work_directory(), f"cfr_title{title}.json"), {"meta": meta, "sections": secs})
    print(f"[cfr] title {title} as of {date}: {len(secs)} sections")
    return meta, secs


if __name__ == "__main__":
    import sys
    run(sys.argv[1] if len(sys.argv) > 1 else "36")
