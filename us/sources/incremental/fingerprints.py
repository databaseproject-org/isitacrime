"""Read federal legal sources and store text fingerprints used to detect changes."""


try:
    from us.build.atomic import atomic_call
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_call
import argparse
import datetime
import glob
import json
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

from us.build import lib
from . import paths

COLS = ['jurisdiction', 'id', 'kind', 'fingerprint', 'source_file', 'source_date']
KINDS = ('cfr_section', 'cfr_authority', 'statute', 'place_entry')
AMEND_LINK = re.compile(r'\s*Link to an amendment published at \d+ FR \d+, [A-Z][a-z]+\.? \d{1,2}, \d{4}\.?')


def _mdate(p):
    try:
        return datetime.date.fromtimestamp(Path(p).stat().st_mtime).isoformat()
    except OSError:
        return ''


def section_text(sec):
    return '\n'.join((p.get('text') or '') for p in sec.get('paras', []))


def authority_text(sec):

    return '\n'.join(f"{a.get('level', '')}: {AMEND_LINK.sub('', a.get('text') or '').strip()}" for a in sec.get('authority') or [])


def parse_files(parse_dir=None):
    d = Path(parse_dir or paths.cfr_parse())
    return sorted(glob.glob(str(d / 'cfr_title*.json')), key=lambda f: int(re.search(r'title(\d+)', f).group(1)))


def iter_cfr_sections(parse_dir=None):

    for f in parse_files(parse_dir):
        t = re.search(r'title(\d+)', f).group(1)
        with open(f, encoding='utf-8') as fh:
            d = json.load(fh)
        for s in d['sections']:
            yield t, s, f


def _cfr_file_rows(f):
    t = re.search(r'title(\d+)', f).group(1)
    with open(f, encoding='utf-8') as fh:
        d = json.load(fh)

    src = (d.get('meta') or {}).get('xml_path') or paths.rel(f)
    src = paths.rel(src) if str(src).startswith('/') else src


    m = re.search(r'/raw/cfr/ecfr/(title-[^/]+[.]xml)$', str(src))
    if str(src).startswith('/') and m:
        src = m.group(1)
    rows, day = [], _mdate(f)
    for s in d['sections']:
        i = lib.cfr_id(f"{t} CFR {s['n']}")
        rows.append(('us', i, 'cfr_section', lib.fingerprint(section_text(s)), src, day))
        rows.append(('us', i, 'cfr_authority', lib.fingerprint(authority_text(s)), src, day))
    return rows


def cfr_rows(parse_dir=None):
    with ProcessPoolExecutor(max_workers=int(os.environ.get('RC_WORKERS', '6'))) as ex:
        return [dict(zip(COLS, r)) for rows in ex.map(_cfr_file_rows, parse_files(parse_dir)) for r in rows]


_via = re.compile(r'\s*\[.*?\]\s*$')


def statute_id(cite):

    return lib.usc_id(_via.sub('', cite))


def ensure_usc_parsed(release, log=print):

    import subprocess
    todo = [t for t in range(1, 55) if t != 53 and not (paths.uslm_parsed() / f'title{t}.uslm{release}.v4.json').exists()]
    if not todo:
        return 0
    env = dict(os.environ, RC_USLM_RELEASE=release, RC_USLM_PARSED=str(paths.uslm_parsed()), USLM_XML_DIR=str(paths.uslm_xml()))
    script = Path(__file__).resolve().with_name('usc_parse.py')
    procs = []
    n = int(os.environ.get('RC_WORKERS', '6'))
    for k in range(n):
        ts = [str(t) for t in todo[k::n]]
        if ts:
            procs.append(subprocess.Popen([sys.executable, '-I', str(script), *ts], env=env, stdout=subprocess.DEVNULL))
    bad = [p for p in procs if p.wait() != 0]
    if bad:
        raise SystemExit(f'U.S. Code parse of release {release} failed in {len(bad)} worker(s)')
    log(f'  parsed {len(todo)} U.S. Code titles of release {release}')
    return len(todo)


def _usc_file_rows(args):
    f, title = args
    with open(f, encoding='utf-8') as fh:
        d = json.load(fh)

    rp = d.get('release_point') or '119-120'
    xml = paths.uslm_xml() / f'usc{int(title):02d}@{rp}.xml'
    if not xml.exists() and rp == '119-120':
        xml = paths.uslm_xml() / f'usc{int(title):02d}.xml'
    rows, src, day = [], paths.rel(xml), _mdate(f)
    if src.startswith('/'):
        src = xml.name
    for sec, s in d['sections'].items():
        try:
            i = lib.usc_id(f'{title} U.S.C. {sec}')
        except ValueError:
            continue
        text = '\n'.join([s.get('status') or '', s.get('heading') or ''] + [str(p) for p in s.get('paras') or []])
        rows.append(('us', i, 'statute', lib.fingerprint(text), src, day))
    return rows


def statute_rows(release=None):
    release = release or _current_release()
    files = [(str(paths.uslm_parsed() / f'title{t}.uslm{release}.v4.json'), t) for t in range(1, 55) if t != 53]
    files = [x for x in files if os.path.exists(x[0])]
    seen, out = set(), []
    with ProcessPoolExecutor(max_workers=int(os.environ.get('RC_WORKERS', '6'))) as ex:
        for rows in ex.map(_usc_file_rows, files):
            for r in rows:
                if r[1] not in seen:
                    seen.add(r[1])
                    out.append(dict(zip(COLS, r)))
    return out


def _current_release():
    p = paths.uslm_xml() / 'release_point.json'
    return json.load(open(p))['release_point'] if p.exists() else '119-120'


def entry_records():

    for f in sorted(glob.glob(str(paths.PLACES_STAGING / 'nodes__place_entries_*.parquet'))):
        n = pd.read_parquet(f, columns=['id', 'text', 'parent'])
        for i, t, p in zip(n['id'], n['text'], n['parent']):

            yield dict(id=i, text=t if isinstance(t, str) else '', source_file=Path(f).name, place=p or '',
                       path=f)


def entry_rows():
    day = {}
    out = []
    for e in entry_records():
        d = day.setdefault(e['source_file'], _mdate(e['path']))
        out.append(dict(jurisdiction='us', id=e['id'], kind='place_entry', fingerprint=lib.fingerprint(e['text']),
                        source_file=e['source_file'], source_date=d))
    return out


def build(kinds=KINDS, parse_dir=None, release=None):
    rows = []
    if 'cfr_section' in kinds or 'cfr_authority' in kinds:
        rows += [r for r in cfr_rows(parse_dir) if r['kind'] in kinds]
    if 'statute' in kinds:
        rows += statute_rows(release)
    if 'place_entry' in kinds:
        rows += entry_rows()
    return pd.DataFrame(rows, columns=COLS)


def write(df, path=None):
    path = Path(path or paths.FINGERPRINTS)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.part')
    atomic_call(df.to_parquet, tmp, compression='zstd', index=False)
    os.replace(tmp, path)
    return path


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--parse', default=None, help='parse folder (default: the stored parse)')
    ap.add_argument('--release', default=None, help='U.S. Code release point (default: the one the database reads)')
    ap.add_argument('--out', default=None)
    a = ap.parse_args(argv)
    ensure_usc_parsed(a.release or _current_release())
    out = build(parse_dir=a.parse, release=a.release)
    dup = int(out.duplicated(['kind', 'id']).sum())
    if dup:
        raise SystemExit(f'{dup} duplicate (kind, id) pairs')
    p = write(out, a.out)
    print(out.groupby('kind').size().to_string())
    print('wrote', p)
    return 0


if __name__ == '__main__':
    sys.exit(main())
