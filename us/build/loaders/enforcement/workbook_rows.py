"""Read rows from agency workbooks."""
from pathlib import Path
from us.build.resources import configured_path, required_path
import zipfile
import re
import xml.etree.ElementTree as ET
NS = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'

def _col(ref):
    n = 0
    for ch in re.match('[A-Z]+', ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1

def sheet_names(path):
    with zipfile.ZipFile(path) as z:
        wb = ET.fromstring(z.read('xl/workbook.xml'))
        return [s.get('name') for s in wb.iter(NS + 'sheet')]

def rows(path, sheet_index=0):
    with zipfile.ZipFile(path) as z:
        ss = []
        if 'xl/sharedStrings.xml' in z.namelist():
            for si in ET.fromstring(z.read('xl/sharedStrings.xml')).iter(NS + 'si'):
                ss.append(''.join((t.text or '' for t in si.iter(NS + 't'))))
        names = sorted([n for n in z.namelist() if re.match('xl/worksheets/sheet\\d+\\.xml$', n)], key=lambda n: int(re.search('(\\d+)\\.xml', n).group(1)))
        with z.open(names[sheet_index]) as fh:
            for _, el in ET.iterparse(fh):
                if el.tag == NS + 'row':
                    out = []
                    for c in el.findall(NS + 'c'):
                        i = _col(c.get('r'))
                        while len(out) <= i:
                            out.append(None)
                        t = c.get('t')
                        v = c.find(NS + 'v')
                        if t == 's' and v is not None:
                            out[i] = ss[int(v.text)]
                        elif t == 'inlineStr':
                            out[i] = ''.join((x.text or '' for x in c.iter(NS + 't')))
                        elif v is not None:
                            out[i] = v.text
                    yield out
                    el.clear()
