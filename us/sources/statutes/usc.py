"""Resolve U.S. Code citations against the supplied statutory records."""


from us.build.resources import required_path
import os as _os
import sys as _sys
_US = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
for _s in ('fetch', 'statutes', 'cites'):
    _sys.path.insert(0, _os.path.join(_US, _s))

import io
import json
import os
import re
import zipfile
from lxml import html as LH, etree

from common import raw_directory, work_directory, http_get, write_json, read_json, ensure_dirs

PARSER_VERSION = 4
GOVINFO_EDITION = os.environ.get("USC_GOVINFO_EDITION", "2024")
HOUSE_DL = "https://uscode.house.gov/download/download.shtml"
def usc_directory():
    return str(required_path("RC_USC_RAW"))
_house_state = {"checked": False, "ok": False, "rp_url": None, "why": ""}


def _clean(s):
    return re.sub(r"\s+", " ", s or "").strip()


def house_release_point():
    if _house_state["checked"]:
        return _house_state
    _house_state["checked"] = True
    try:
        page = http_get(HOUSE_DL, refresh=True).decode("utf-8", "replace")
    except Exception as e:
        _house_state["why"] = f"download page fetch failed: {e}"
        return _house_state
    if "Under Maintenance" in page or "under maintenance" in page:
        _house_state["why"] = "uscode.house.gov returned an 'Under Maintenance' page"
        return _house_state
    m = re.search(r'href="(releasepoints/us/pl/[^"]+?)/xml_usc\d+@[^"]+\.zip"', page)
    if not m:
        _house_state["why"] = "no release-point XML link found on download page"
        return _house_state
    _house_state.update(ok=True, rp_url="https://uscode.house.gov/download/" + m.group(1))
    return _house_state


def parse_uslm(xml_bytes, title):

    ns = {"u": "http://xml.house.gov/schemas/uslm/1.0"}
    root = etree.fromstring(xml_bytes)
    order, sections = [], {}
    for sec in root.iter("{http://xml.house.gov/schemas/uslm/1.0}section"):
        ident = sec.get("identifier") or ""
        m = re.match(rf"/us/usc/t{title}/s([^/]+)$", ident)
        if not m:
            continue
        num = m.group(1)
        heading = _clean("".join(sec.findtext("u:heading", default="", namespaces=ns)))
        status = sec.get("status") or ""
        chap = sub = ""
        for a in sec.iterancestors():
            aid = a.get("identifier") or ""
            mc = re.search(r"/ch(\w+)$", aid)
            ms = re.search(r"/sch(\w+)$", aid)
            if mc and not chap:
                chap = mc.group(1)
            if ms and not sub:
                sub = ms.group(1)
        paras, notes = [], []
        for el in sec.iter():
            tag = etree.QName(el).localname
            if tag in ("chapeau", "content", "continuation") or (tag in ("subsection", "paragraph") and el.find("u:content", ns) is None and el.find("u:chapeau", ns) is None):
                pass

        body_parts = []
        for child in sec:
            tag = etree.QName(child).localname
            if tag in ("notes", "sourceCredit", "num", "heading"):
                if tag == "notes":
                    notes.append(_clean(" ".join(child.itertext())))
                continue
            for p in child.iter():
                lt = etree.QName(p).localname
                if lt in ("chapeau", "content", "continuation"):

                    nums = [_clean(a.findtext("u:num", default="", namespaces=ns)) for a in p.iterancestors()
                            if etree.QName(a).localname in ("subsection", "paragraph", "subparagraph", "clause", "subclause")]
                    t = _clean(" ".join(p.itertext()))
                    if t:
                        body_parts.append((" ".join(reversed(nums)) + " " + t).strip())
            if not list(child.iter()) or etree.QName(child).localname == "content":
                pass
        if not body_parts:
            t = _clean(" ".join(x for c in sec if etree.QName(c).localname not in ("notes", "sourceCredit", "num", "heading") for x in c.itertext()))
            if t:
                body_parts = [t]
        if re.search(r"\b(Repealed|Transferred|Omitted|Renumbered)\b", heading) or status in ("repealed", "transferred", "omitted"):
            status = status or re.search(r"\b(Repealed|Transferred|Omitted|Renumbered)\b", heading).group(1).lower()
        order.append(num)
        sections[num] = {"heading": heading, "status": status, "chapter": chap, "subchapter": sub,
                         "paras": body_parts, "notes": " ".join(notes)}
    return order, sections


HEAD_LEVEL = {"subsection-head": 1, "paragraph-head": 2, "subparagraph-head": 3, "clause-head": 4, "subclause-head": 5}
_ROMAN = {"i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii", "xiii", "xiv", "xv", "xvi", "xvii", "xviii", "xix", "xx"}


def _path_update(state, text, head_level):

    toks = re.findall(r"\(([0-9A-Za-z]{1,5})\)", re.match(r"^\s*((?:\([0-9A-Za-z]{1,5}\))*)", text).group(1))
    for i, tok in enumerate(toks):
        if head_level and i == 0:
            lvl = head_level
        elif tok.isdigit():
            lvl = 2
        elif tok.isupper():
            lvl = 3
        elif tok in _ROMAN and not (len(tok) == 1 and len(state.get(1) or "") == 1 and ord(tok) == ord(state[1]) + 1 and 3 not in state):
            lvl = 4
        elif tok.islower():
            lvl = 1
        else:
            lvl = 5
        state[lvl] = tok
        for k in [k for k in state if isinstance(k, int) and k > lvl]:
            del state[k]

def parse_govinfo_html(text, title):
    order, sections = [], {}
    chunks = text.split("<!-- documentid:")
    for ch in chunks[1:]:
        m = re.match(r"(\S+)", ch)
        docid = m.group(1)
        if not docid.startswith(f"{title}_") or docid.startswith(f"{title}_-"):
            continue
        num = docid[len(title) + 1:]
        if not num:
            continue
        ip = re.search(r"<!-- itempath:([^>]*?) -->", ch)
        itempath = ip.group(1) if ip else ""
        chap = re.search(r"/CHAPTER ([^/]+)/", itempath + "/")
        sub = re.search(r"/SUBCHAPTER ([^/]+)/", itempath + "/")
        frag = LH.fromstring("<div>" + ch.split("-->", 1)[1] + "</div>")
        h = frag.xpath('.//h3[contains(@class,"section-head")]')
        heading = _clean(h[0].text_content()) if h else ""
        statute = re.search(r"<!-- field-start:statute -->(.*?)<!-- field-end:statute -->", ch, re.S)
        paras, ppath = [], []
        if statute:
            sf = LH.fromstring("<div>" + statute.group(1) + "</div>")
            state = {}
            for p in sf.xpath(".//p|.//td|.//h4"):
                t = _clean(p.text_content())
                if p.tag == "h4":
                    _path_update(state, t, HEAD_LEVEL.get(p.get("class", ""), None))
                    continue
                if t:
                    _path_update(state, t, None)
                    paras.append(t)
                    ppath.append("".join(f"({state[k]})" for k in sorted(k for k in state if isinstance(k, int))))

        rest = ch.split("-->", 1)[1]
        if statute:
            rest = ch[statute.end():]
        nf = LH.fromstring("<div>" + re.sub(r"<!--.*?-->", " ", rest, flags=re.S) + "</div>")
        notes = _clean(nf.text_content())
        status = ""
        ms = re.search(r"\b(Repealed|Transferred|Omitted|Renumbered|Reserved)\b", heading)
        if ms and not statute:
            status = ms.group(1).lower()
        order.append(num)
        pk = re.match(r"^(.*/PART [^/]+)/", itempath + "/")
        sections[num] = {"heading": heading, "status": status, "ppath": ppath,
                         "part_key": pk.group(1) if pk else "",
                         "chapter": chap.group(1).strip() if chap else "",
                         "subchapter": sub.group(1).strip() if sub else "",
                         "paras": paras, "notes": notes[:400000], "itempath": itempath}

    for m in re.finditer(r'<h3 class="section-head">\[?&sect;&sect;?([0-9][0-9A-Za-z\-&;]*?)\.\s*(Repealed|Transferred|Omitted|Renumbered)(.*?)</h3>(.{0,3000}?)(?=<h3|<!-- documentid|$)', text, re.S):
        num = re.sub(r"&ndash;|&#8211;", "-", m.group(1))
        if num in sections:
            continue
        note = _clean(LH.fromstring("<div>" + m.group(3) + " " + re.sub(r"<!--.*?-->", " ", m.group(4), flags=re.S) + "</div>").text_content())
        order.append(num)
        sections[num] = {"heading": f"§{num}. {m.group(2)}" + _clean(m.group(3))[:200], "status": m.group(2).lower(), "ppath": [], "part_key": "",
                         "chapter": "", "subchapter": "", "paras": [], "notes": note, "itempath": ""}
    return order, sections


def govinfo_title_url(title):
    return f"https://www.govinfo.gov/content/pkg/USCODE-{GOVINFO_EDITION}-title{title}/html/USCODE-{GOVINFO_EDITION}-title{title}.htm"


def govinfo_section_url(title, sec):
    return f"https://www.govinfo.gov/link/uscode/{title}/{sec}?link-type=html&year={GOVINFO_EDITION}"


def house_section_url(title, sec):
    return f"https://uscode.house.gov/view.xhtml?req=granuleid:USC-prelim-title{title}-section{sec}&num=0&edition=prelim"


def load_title(title, source="auto", refresh=False):
    title = str(title)
    if source == "uslm":

        import usc_uslm


        pdir = str(required_path("RC_USLM_PARSED"))
        cache = os.path.join(pdir, f"title{title}.uslm{usc_uslm.RELEASE_POINT}.v{PARSER_VERSION}.json")
        if os.path.exists(cache) and not refresh:
            return read_json(cache)
        idx = usc_uslm.build_index(title)
        write_json(cache, idx)
        print(f"[usc] title {title}: {len(idx['order'])} sections from {idx['source']}")
        return idx
    cache = os.path.join(work_directory(), "usc", f"title{title}.v{PARSER_VERSION}.json")
    if os.path.exists(cache) and not refresh:
        return read_json(cache)
    ensure_dirs(usc_directory(), os.path.dirname(cache))
    idx = None
    errors = []
    if source in ("auto", "house"):
        st = house_release_point()
        if st["ok"]:
            rp = st["rp_url"]
            fname = rp.rstrip("/").split("/")[-2:]
            url = f"{rp}/xml_usc{title.zfill(2)}@{fname[-2]}-{fname[-1]}.zip"
            try:
                data = http_get(url, dest=os.path.join(usc_directory(), os.path.basename(url)))
                z = zipfile.ZipFile(io.BytesIO(data))
                xmlname = [n for n in z.namelist() if n.endswith(".xml")][0]
                order, secs = parse_uslm(z.read(xmlname), title)
                if len(order) < 5:
                    raise ValueError("USLM parse produced too few sections")
                idx = {"source": "uscode.house.gov (OLRC) USLM XML", "source_url": url,
                       "section_url_template": house_section_url(title, "{sec}"), "order": order, "sections": secs}
            except Exception as e:
                errors.append(f"house.gov: {e}")
        else:
            errors.append(f"house.gov: {st['why']}")
        if idx is None and source == "house":
            raise SystemExit("house.gov unavailable: " + "; ".join(errors))
    if idx is None:
        url = govinfo_title_url(title)
        dest = os.path.join(usc_directory(), f"govinfo-{GOVINFO_EDITION}-title{title}.htm")
        data = http_get(url, dest=dest, refresh=refresh)
        order, secs = parse_govinfo_html(data.decode("utf-8", "replace"), title)
        idx = {"source": f"GovInfo (GPO) United States Code, {GOVINFO_EDITION} edition, full-title HTML",
               "source_url": url, "section_url_template": govinfo_section_url(title, "{sec}"),
               "fallback_reason": "; ".join(errors), "order": order, "sections": secs}
    write_json(cache, idx)
    print(f"[usc] title {title}: {len(idx['order'])} sections from {idx['source']}")
    return idx


if __name__ == "__main__":
    import sys
    for t in sys.argv[1:]:
        load_title(t)
