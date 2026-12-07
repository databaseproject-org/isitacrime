"""Read government documents and indexes and return excerpts around signature lines."""

import re


TITLE_CORE = (r"(?:Park\s+)?Superintendent|Site\s+Manager|Unit\s+Manager|Forest\s+Supervisor|Grassland\s+Supervisor|"
              r"District\s+Ranger|Regional\s+Forester|Area\s+Ranger|State\s+Director|District\s+Manager|"
              r"Field\s+(?:Office\s+)?Manager|(?:National\s+)?Monument\s+Manager|Area\s+Manager|"
              r"Resource\s+Area\s+Manager|NCA\s+Manager|Conservation\s+Area\s+Manager|Program\s+Manager|Manager")


TITLE = r"(?:(?:Acting|Deputy|Interim|Assistant|Associate|General|Supervisory)\s+)*(?:" + TITLE_CORE + r")"


NAMEW = r"(?:[A-Z][a-zA-Z'’\-]+\.?|[A-Z]\.|Mc[A-Z][a-z]+|de|van|von|del|La|St\.)"


NAME = NAMEW + r"(?:[ \t]+" + NAMEW + r"){1,4}"


MONTHS = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"


DATE = (r"(?:" + MONTHS + r"\s+\d{1,2},?\s+\d{4}|\d{1,2}(?:st|nd|rd|th)?\s+(?:day\s+of\s+)?" + MONTHS + r",?\s+\d{4}|"
        r"\d{1,2}/\d{1,2}/\d{2,4}|\d{4}\.\d{2}\.\d{2}|\d{1,2}-\d{1,2}-\d{2,4})")


BAD_NAME = re.compile(r"\b(National|Park|Service|Forest|Order|Department|Bureau|Compendium|Superintendent|Date|Approved|"
                      r"Signed|Field|Office|District|Monument|Recreation|Area|United|States|Agriculture|Interior|Page|"
                      r"Digitally|Chief|Ranger|Regional|Supervisor|Signature|File|Acting|Director|Manager|Land|Management|"
                      r"County|River|Lake|Canyon|Valley|Mountain|Wilderness|Contact|Phone|Email|Exhibit|The|This|For|By|"
                      r"Of|And|Educational|Fee|Waiver|Historic|Historical|Site|Memorial|Battlefield|Trail|Seashore|"
                      r"Lakeshore|Preserve|Parkway|Scenic|Grassland|Grasslands)\b")


def good_name(n):
    n = n.strip(" ,.;:")
    if len(n) < 5 or len(n) > 45 or BAD_NAME.search(n):
        return None
    if len(n.split()) < 2:
        return None
    return n


def clean_title(t):
    return ' '.join(t.split()).strip(' ,.;:')


def park_script(t):
    lines = [l.strip() for l in t.split('\n')]
    flat = '\n'.join(lines)
    res = []

    for m in re.finditer(r"Digit(?:i)?ally\s+signed\s+by\s*:?\s*(" + NAME + r")\s*\n?(?:[A-Z .'\-]*\n)?\s*Date:\s*(\d{4}\.\d{2}\.\d{2})", flat):
        res.append(('digital signature stamp', m.group(1), None, m.group(2), m.group(0)))

    for m in re.finditer(r"(?:Approved|APPROVED|Updated and Approved|Signed)(?:\s+by)?\s*:?\s*(?:\(Signature on File\)\s*)?"
                         r"(?:Date:\s*(" + DATE + r")\s*)?(?:By\s+)?(?:/s/\s*(?:[A-Z]\.\s?[A-Za-z]+\s+)?)?"
                         r"(?:(" + DATE + r")\s+)?(" + NAME + r")\s*,\s*(" + TITLE + r"(?:\s*\((?:acting|Acting|A)\))?)"
                         r"(?:,\s*[A-Z][A-Za-z ]{2,40}?(?:Group of Parks|Group))?"
                         r"(?:[,;\s\-–(]*(?:\((?:signature|signed|original)[^)]{0,30}\))?[,;\s\-–(]*(?:Date:|on)?\s*(" + DATE + r"))?", flat):
        res.append(('approval line', m.group(3), m.group(4), m.group(5) or m.group(2) or m.group(1), m.group(0)))
    for m in re.finditer(r"(?:Approved|APPROVED)\s*:?\s*\n(?:/s/\s*)?(" + NAME + r")\s*,\s*(" + TITLE + r")(?:[,\s]*(" + DATE + r"))?", flat):
        res.append(('approval line', m.group(1), m.group(2), m.group(3), m.group(0)))
    for m in re.finditer(r"/s/\s*(" + NAME + r")\s*,?\s*\n?\s*(" + TITLE + r")(?:[,\s]*(" + DATE + r"))?", flat):
        res.append(('/s/ signature line', m.group(1), m.group(2), m.group(3), m.group(0)))
    out = []
    for where, n, ti, dt, q in res:
        n = good_name(n or '')
        if n:
            out.append({'where': where, 'name': n, 'title': clean_title(ti) if ti else None, 'date': dt, 'quote': ' '.join(q.split())[:200]})
    return out
