"""Parse U.S. Code XML and emit sections and source notes."""


from us.build.resources import required_path
try:
    from us.build.atomic import atomic_open
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_open

import os as _os
_RC_ROOT = _os.environ.get("RC_ROOT") or _os.getcwd()
import sys as _sys
_US = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
for _s in ('fetch', 'statutes', 'cites'):
    _sys.path.insert(0, _os.path.join(_US, _s))

import hashlib
import os
import re
import zipfile

from lxml import etree


def xml_dir():
    return str(required_path("USLM_XML_DIR"))


def _release():
    import json as _json
    folder = os.environ.get("USLM_XML_DIR")
    p = os.path.join(folder, "release_point.json") if folder else None
    d = _json.load(open(p)) if p and os.path.exists(p) else {}
    rp = os.environ.get("RC_USLM_RELEASE") or d.get("release_point") or "119-120"
    date = d.get("release_date") if d.get("release_point") == rp else None

    return rp, date or {"119-120": "2026-10-07", "119-136": "2026-10-22", "119-138": "2026-11-03", "119-142": "2026-11-10"}.get(rp, "")


RELEASE_POINT, RELEASE_DATE = _release()
ZIP_PATH = os.environ.get("USLM_ZIP", "")
ZIP_SHA256 = "6841df5f01672401b8201cdcaa759958452bbc936e666e1066e5532b12171fee" if RELEASE_POINT == "119-120" else ""
ZIP_URL = "https://uscode.house.gov/download/releasepoints/us/pl/%s/%s/xml_uscAll@%s.zip" % (*RELEASE_POINT.split("-"), RELEASE_POINT)
NS = "{http://xml.house.gov/schemas/uslm/1.0}"
LEVELS = {"subsection", "paragraph", "subparagraph", "clause", "subclause", "item", "subitem", "subsubitem"}
TEXT = {"chapeau", "content", "continuation", "proviso"}
BLOCK = {"p", "quotedContent", "table", "section", "subsection", "paragraph", "subparagraph", "clause", "subclause", "item",
         "subitem", "subsubitem", "chapeau", "content", "continuation", "proviso", "heading", "num", "note", "notes",
         "sourceCredit", "tr", "td", "th", "thead", "tbody", "tfoot", "level", "toc", "layout", "row", "column", "signature"}
STRUCT = ("title", "subtitle", "chapter", "subchapter", "part", "subpart", "division", "subdivision")


def ln(el):
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def _indent(el):
    m = re.search(r"\bindent(\d+)", el.get("class") or "")
    return int(m.group(1)) if m else 0


def norm(s):

    s = (s or "").replace("\u00ad", "").replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
    s = re.sub(r"(§§?)\s+(?=[0-9\[])", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


def xml_path(title, release_point=None):

    rp = release_point or RELEASE_POINT
    p = os.path.join(xml_dir(), f"usc{int(title):02d}@{rp}.xml")
    if os.path.exists(p) or rp != "119-120":
        return p
    return os.path.join(xml_dir(), f"usc{int(title):02d}.xml")


def ensure_xml(title):
    p = xml_path(title)
    if not os.path.exists(p):
        if not ZIP_PATH:
            raise FileNotFoundError(f"{p}: U.S. Code release point {RELEASE_POINT} not downloaded (run `make fetch FETCH=1`)")
        os.makedirs(xml_dir(), exist_ok=True)
        if _sha(ZIP_PATH) != ZIP_SHA256:
            raise RuntimeError(f"{ZIP_PATH}: SHA-256 does not match release point {RELEASE_POINT}")
        with zipfile.ZipFile(ZIP_PATH) as z:
            data = z.read(os.path.basename(p))
        if os.path.islink(p):
            os.unlink(p)
        with atomic_open(p, "wb") as f:
            f.write(data)
    return p


def house_section_url(title, sec):
    return f"https://uscode.house.gov/view.xhtml?req=granuleid:USC-prelim-title{title}-section{sec}&num=0&edition=prelim"


def sec_number(ident, title):

    parts = [re.sub(rf"^/us/usc/t{title}/s", "", x) for x in ident.split()]
    parts = [x.replace("–", "-") for x in parts]
    parts = [x.replace("...", "_to_") for x in parts]
    return ",_".join(parts)


def inline_text(el, skip_blocks=True):

    out = [el.text or ""]
    for c in el:
        t = ln(c)
        if t == "note" or (skip_blocks and t in ("p", "quotedContent", "table")):
            out.append(c.tail or "")
            continue
        out.append(inline_text(c, skip_blocks))
        out.append(c.tail or "")
    return "".join(out)


def block_text(el):

    out = [el.text or ""]
    for c in el:
        sep = " " if ln(c) in BLOCK else ""
        out.append(sep + block_text(c) + sep)
        out.append(c.tail or "")
    return "".join(out)


class _Walk:
    def __init__(self):
        self.paras, self.ppath, self.pending = [], [], ""

    def emit(self, text, path):
        t = norm(text)
        if not t:
            return
        if self.pending:
            t = self.pending + ("" if self.pending.endswith(("\u2014", "--")) else " ") + t
            self.pending = ""
        self.paras.append(t)
        self.ppath.append(path)

    def text_el(self, el, path):

        run = [el.text or ""]
        for c in el:
            t = ln(c)
            if t in ("p", "quotedContent", "table") or t in LEVELS or t in TEXT:
                self.emit("".join(run), path)
                run = []
                if t == "p" or t in TEXT:
                    self.text_el(c, path)
                elif t == "table":
                    self.table(c, path)
                else:
                    self.generic(c, path)
                run.append(c.tail or "")
            elif t == "note":
                run.append(c.tail or "")
            else:
                run.append(inline_text(c, skip_blocks=False))
                run.append(c.tail or "")
        self.emit("".join(run), path)

    def table(self, el, path):
        for cell in el.iter(NS + "td", "{http://www.w3.org/1999/xhtml}td"):
            self.emit(inline_text(cell, skip_blocks=False), path)

    def generic(self, el, path):


        for c in el:
            t = ln(c)
            if t in ("num",):
                self.pending = (self.pending + norm(inline_text(c))).strip()
            elif t == "heading":
                h = norm(inline_text(c))
                if h:
                    self.pending = ""
            elif t in TEXT or t == "p":
                self.text_el(c, path)
            elif t == "table":
                self.table(c, path)
            elif t in ("note", "notes", "sourceCredit"):
                continue
            elif len(c):
                self.generic(c, path)
            else:
                self.emit(inline_text(c), path)

        if el.text and el.text.strip() and not len(el):
            self.emit(el.text, path)

    def level(self, el, path):
        num = el.find(NS + "num")
        head = el.find(NS + "heading")
        val = (num.get("value") if num is not None else "") or ""
        cpath = path + (f"({val})" if val else "")
        ntxt = norm(inline_text(num)) if num is not None else ""
        htxt = norm(inline_text(head, skip_blocks=False)) if head is not None else ""
        if htxt and htxt.endswith(("\u2014", "--")):

            self.pending = (self.pending + ntxt).strip() + " " + htxt
            first = next((c for c in el if ln(c) not in ("num", "heading")), None)
            if first is not None and _indent(first) > _indent(el):

                p, self.pending = self.pending, ""
                self.paras.append(p)
                self.ppath.append(cpath)
        elif htxt:
            self.pending = ""
        else:
            self.pending = (self.pending + ntxt).strip()
        self.body(el, cpath)

    def body(self, el, path):
        for c in el:
            t = ln(c)
            if t in ("num", "heading", "notes", "sourceCredit", "note", "toc", "layout"):
                continue
            if t in LEVELS:
                self.level(c, path)
            elif t in TEXT or t == "p":
                self.text_el(c, path)
            elif t == "table":
                self.table(c, path)
            elif t == "quotedContent":
                self.generic(c, path)
            elif t:
                self.generic(c, path)


def struct_path(sec, title):
    comps = []
    for a in reversed(list(sec.iterancestors())):
        t = ln(a)
        if t in STRUCT and t != "title":
            n = a.find(NS + "num")
            txt = norm(inline_text(n)) if n is not None else ""
            txt = re.sub(r"[—–\-.:]+$", "", txt).strip()
            if txt:
                comps.append(txt)
    return f"/{int(title):02d}0" + "".join("/" + c for c in comps)


def parse(xml_file, title):
    title = str(title)
    order, sections = [], {}
    tree = etree.parse(xml_file)
    for sec in tree.getroot().iter(NS + "section"):
        ident = sec.get("identifier") or ""
        if not ident.startswith(f"/us/usc/t{title}/s"):
            continue
        if any(ln(a) in ("quotedContent", "notes", "note") for a in sec.iterancestors()):
            continue
        n = sec_number(ident, title)
        num = sec.find(NS + "num")
        head = sec.find(NS + "heading")
        heading = norm((inline_text(num) if num is not None else "") + " " + (inline_text(head, skip_blocks=False) if head is not None else ""))
        w = _Walk()
        w.body(sec, "")
        notes = []
        for c in sec:
            if ln(c) in ("sourceCredit", "notes"):
                notes.append(block_text(c))
        for fn in sec.iter(NS + "note"):
            if fn.get("type") == "footnote" and not any(ln(a) == "notes" for a in fn.iterancestors()):
                notes.append(block_text(fn))
        status = ""
        ms = re.search(r"\b(Repealed|Transferred|Omitted|Renumbered|Reserved)\b", heading)
        if not w.paras:
            if ms:
                status = ms.group(1).lower()
            elif (sec.get("status") or "") in ("repealed", "transferred", "omitted", "renumbered", "reserved"):
                status = sec.get("status")
            notes.insert(0, heading)
        itempath = struct_path(sec, title) + f"/Sec. {n}"
        chap = re.search(r"/CHAPTER ([^/]+)/", itempath + "/")
        sub = re.search(r"/SUBCHAPTER ([^/]+)/", itempath + "/")
        pk = re.match(r"^(.*/PART [^/]+)/", itempath + "/")
        if n in sections:
            continue
        order.append(n)
        sections[n] = {"heading": heading, "status": status, "ppath": w.ppath,
                       "part_key": pk.group(1) if pk else "",
                       "chapter": chap.group(1).strip() if chap else "",
                       "subchapter": sub.group(1).strip() if sub else "",
                       "paras": w.paras, "notes": norm(" ".join(notes))[:400000], "itempath": itempath}
    return order, sections


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_index(title):
    title = str(title)
    p = ensure_xml(title)
    order, secs = parse(p, title)
    if len(order) < 5:
        raise ValueError(f"USLM parse of title {title} produced too few sections")
    return {"source": f"uscode.house.gov (OLRC) USLM XML, release point {RELEASE_POINT} (current through Pub. L. {RELEASE_POINT}, {RELEASE_DATE})",
            "source_url": f"{ZIP_URL.rsplit('/', 1)[0]}/xml_usc{int(title):02d}@{RELEASE_POINT}.zip", "release_zip_url": ZIP_URL,
            "release_zip_sha256": ZIP_SHA256, "release_point": RELEASE_POINT, "release_date": RELEASE_DATE,
            "xml_path": p, "xml_sha256": _sha(p),
            "section_url_template": house_section_url(title, "{sec}"), "order": order, "sections": secs}


def raw_text(title):

    p = ensure_xml(title)
    root = etree.parse(p).getroot()
    for fn in list(root.iter(NS + "note")):
        if fn.get("type") == "footnote":
            parent, tail = fn.getparent(), fn.tail or ""
            prev = fn.getprevious()
            if prev is not None:
                prev.tail = (prev.tail or "") + tail
            else:
                parent.text = (parent.text or "") + tail
            parent.remove(fn)
    return norm(block_text(root))


def cmp_text(s):


    s = re.sub(r"(\([0-9A-Za-z]{1,6}\))\s+(?=\([0-9A-Za-z]{1,6}\))", r"\1", s)
    return re.sub(r"\u2014\s+", "\u2014", s)


if __name__ == "__main__":
    import sys
    for t in sys.argv[1:]:
        o, s = parse(ensure_xml(t), t)
        print(t, len(o))
