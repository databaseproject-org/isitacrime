"""Read source listings and fetch the federal legal documents selected for update."""


try:
    from us.build.atomic import atomic_open, atomic_write_text, atomic_write_bytes
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_open, atomic_write_text, atomic_write_bytes
import argparse
import datetime
import glob
import gzip
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from . import paths

UA = 'isitacrime.org research (contact: data@isitacrime.org)'
ECFR = 'https://www.ecfr.gov/api/versioner/v1'
OLRC_PAGE = 'https://uscode.house.gov/download.html'
OLRC_ZIP = 'https://uscode.house.gov/download/releasepoints/us/pl/{a}/{b}/xml_usc{nn}@{rp}.zip'
CFR_TITLES = [t for t in range(1, 51) if t != 35]
USC_TITLES = [t for t in range(1, 55) if t != 53]
MIN_INTERVAL = 1.0
_last = [0.0]


def http_get(url, timeout=300, tries=4):

    err = None
    for a in range(tries):
        w = MIN_INTERVAL - (time.time() - _last[0])
        if w > 0:
            time.sleep(w)
        _last[0] = time.time()
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Encoding': 'gzip'})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                b = r.read()
                if r.headers.get('Content-Encoding') == 'gzip':
                    b = gzip.decompress(b)
                return b
        except urllib.error.HTTPError as e:
            if 400 <= e.code < 500:
                raise
            err = e
        except Exception as e:
            err = e
        time.sleep(5 * (a + 1))
    raise err


def atomic_write(dest, data):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + '.part')
    atomic_write_bytes(tmp, data)
    os.replace(tmp, dest)


def ecfr_files():

    out = {}
    for p in glob.glob(str(paths.ecfr_raw() / 'title-*-*.xml')):
        m = re.match(r'title-(\d+)-(\d{4}-\d\d-\d\d)\.xml$', os.path.basename(p))
        if m and os.path.getsize(p) > 0:
            out.setdefault(int(m.group(1)), {})[m.group(2)] = Path(p)
    return out


def current_ecfr_dates():

    out = {}
    for p in glob.glob(str(paths.cfr_parse() / 'cfr_title*.json')):
        t = int(re.search(r'cfr_title(\d+)\.json$', p).group(1))
        with open(p, encoding='utf-8') as f:
            head = f.read(4000)
        m = re.search(r'"ecfr_date":\s*"([0-9-]+)"', head)
        if m:
            out[t] = m.group(1)
    return out


def newest_ecfr():

    return {t: max(d.items()) for t, d in ecfr_files().items()}


def current_release():
    p = paths.uslm_xml() / 'release_point.json'
    return json.load(open(p))['release_point'] if p.exists() else '119-120'


def releases_on_disk():
    rps = {}
    for p in glob.glob(str(paths.uslm_xml() / 'usc*@*.xml')):
        m = re.match(r'usc(\d\d)@(\d+-\d+)\.xml$', os.path.basename(p))
        if m:
            rps.setdefault(m.group(2), set()).add(int(m.group(1)))
    if glob.glob(str(paths.uslm_xml() / 'usc[0-9][0-9].xml')):
        rps.setdefault('119-120', set()).update(int(os.path.basename(p)[3:5]) for p in glob.glob(str(paths.uslm_xml() / 'usc[0-9][0-9].xml')))
    return rps


def rp_key(rp):
    a, b = rp.split('-')
    return int(a), int(b)


def newest_release():

    full = [rp for rp, ts in releases_on_disk().items() if set(USC_TITLES) <= ts]
    return max(full, key=rp_key) if full else current_release()


def olrc_release_point(page=None):

    if page is None:
        page = http_get(OLRC_PAGE)
    html = page.decode('utf-8', 'replace') if isinstance(page, bytes) else page
    rps = set(re.findall(r'xml_usc\d\d@(\d+-\d+)\.zip', html)) | set(re.findall(r'xml_uscAll@(\d+-\d+)\.zip', html))
    if not rps:
        raise SystemExit('could not find a release point on ' + OLRC_PAGE)
    return max(rps, key=rp_key)


def fetch(run=True, log=print):
    titles = json.loads(http_get(f'{ECFR}/titles.json'))['titles']
    have = ecfr_files()
    todo = []
    for t in titles:
        if t.get('reserved'):
            continue

        n, d, amended = int(t['number']), t['up_to_date_as_of'], t.get('latest_amended_on') or t['up_to_date_as_of']
        newest = max(have.get(n, {}) or [''])
        if not newest or amended > newest:
            todo.append((n, d))
    log(f'eCFR: {len(todo)} title files to fetch' + (f' ({", ".join(f"{n}@{d}" for n, d in todo[:10])}{" ..." if len(todo) > 10 else ""})' if todo else ''))
    for n, d in todo:
        if run:
            data = http_get(f'{ECFR}/full/{d}/title-{n}.xml')
            atomic_write(paths.ecfr_raw() / f'title-{n}-{d}.xml', data)
            log(f'  eCFR title {n} {d}: {len(data) / 1e6:.1f} MB')
    rp = olrc_release_point()
    on_disk = releases_on_disk().get(rp, set())
    missing = [t for t in USC_TITLES if t not in on_disk]
    log(f'U.S. Code: release point {rp} (database reads {current_release()}); {len(missing)} title files to fetch')
    a, b = rp.split('-')
    for t in missing:
        if run:
            z = zipfile.ZipFile(io.BytesIO(http_get(OLRC_ZIP.format(a=a, b=b, nn=f'{t:02d}', rp=rp))))
            xml = [m for m in z.namelist() if m.lower().endswith('.xml')]
            if len(xml) != 1:
                raise SystemExit(f'title {t} zip holds {len(xml)} XML files')
            atomic_write(paths.uslm_xml() / f'usc{t:02d}@{rp}.xml', z.read(xml[0]))
            log(f'  U.S. Code title {t} {rp}')
    if run:
        atomic_write_text(paths.uslm_xml() / 'release_points_seen.json', json.dumps(
            {'release_point': rp, 'checked': datetime.date.today().isoformat(), 'source': OLRC_PAGE}, indent=1))
    return todo, (rp, missing)


def parse_title(xml_path, date, title):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'fetch'))
    import cfr
    from cfr import sha256
    secs = cfr.parse_title(str(xml_path))
    meta = {'title': str(title), 'ecfr_date': date, 'parser_version': cfr.PARSER_VERSION, 'xml_path': paths.rel(xml_path),
            'xml_sha256': sha256(str(xml_path)), 'source_url': f'{ECFR}/full/{date}/title-{title}.xml', 'n_sections': len(secs)}
    return {'meta': meta, 'sections': secs}


def parse_newest(out_dir, titles=None, which='newest', log=print):

    from concurrent.futures import ProcessPoolExecutor
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    src = newest_ecfr() if which == 'newest' else {t: (d, ecfr_files()[t][d]) for t, d in current_ecfr_dates().items()}
    jobs = [(t, d, p) for t, (d, p) in sorted(src.items()) if titles is None or t in titles]
    with ProcessPoolExecutor(max_workers=int(os.environ.get('RC_WORKERS', '6'))) as ex:
        for t, n in ex.map(_parse_one, [(t, d, str(p), str(out_dir)) for t, d, p in jobs]):
            log(f'  parsed title {t}: {n} sections')
    return [t for t, _, _ in jobs]


def _parse_one(args):
    t, d, p, out_dir = args
    obj = parse_title(p, d, t)
    dest = Path(out_dir) / f'cfr_title{t}.json'
    tmp = dest.with_suffix('.json.part')
    with atomic_open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)
    os.replace(tmp, dest)
    return t, len(obj['sections'])


def fr_citations(xml_paths, cites):


    from lxml import etree
    from us.build import lib
    want = {c: re.compile(r'\b' + re.escape(c).replace(r'\ ', r'\s+') + r'\b') for c in cites}
    out = {c: [] for c in cites}
    for p in xml_paths:
        t = re.search(r'title-(\d+)-', os.path.basename(str(p))).group(1)
        for _, d in etree.iterparse(str(p), tag='DIV8'):
            if d.get('TYPE') == 'SECTION':
                note = ' '.join(' '.join(c.itertext()) for c in d.iter('CITA'))
                for c, rx in want.items():
                    if rx.search(note):
                        out[c].append((lib.cfr_id(f"{t} CFR {d.get('N')}"), re.sub(r'\s+', ' ', note).strip()[:300]))
            d.clear()
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('what', choices=['plan', 'fetch', 'parse', 'fr'])
    ap.add_argument('--titles', default='')
    ap.add_argument('--cite', action='append', default=[], help='fr: a Federal Register cite such as "91 FR 68462" (repeat)')
    a = ap.parse_args(argv)
    if a.what == 'fr':
        ts = [int(x) for x in a.titles.split(',') if x] or None
        files = [p for t, (d, p) in sorted(newest_ecfr().items()) if ts is None or t in ts]
        for c, hits in fr_citations(files, a.cite).items():
            print(f'{c}: {len(hits)} section(s)' + ''.join(f'\n  {i}  {n}' for i, n in hits[:20]) + (f'\n  ... (+{len(hits) - 20})' if len(hits) > 20 else ''))
        return 0
    if a.what in ('plan', 'fetch'):
        fetch(run=a.what == 'fetch')
        if a.what == 'plan':
            print('Nothing was fetched (plan). `make fetch FETCH=1` fetches.')
    else:
        ts = [int(x) for x in a.titles.split(',') if x] or None
        parse_newest(paths.UPDATE_WORK / 'parse_new', ts)
    return 0


if __name__ == '__main__':
    sys.exit(main())
