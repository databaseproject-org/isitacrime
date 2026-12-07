"""Compare supplied legal sources with stored records and write the changed provisions."""


try:
    from us.build.atomic import atomic_call, atomic_write_text, atomic_copy
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_call, atomic_write_text, atomic_copy
import argparse
from us.build.resources import connect, required_path
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from us.build import lib
from . import fingerprints as FP
from . import paths, sources

WORK = paths.UPDATE_WORK
PARSE_NEW = WORK / 'parse_new'


def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


def con_():
    import duckdb
    c = connect()
    t = os.environ.get('TMPDIR') or str(paths.ROOT / 'scratch')
    Path(t).mkdir(parents=True, exist_ok=True)
    c.execute(f"SET temp_directory='{t}'")
    c.execute('SET enable_progress_bar=false')
    return c


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.part')
    atomic_write_text(tmp, json.dumps(obj, indent=1, ensure_ascii=False, default=str))
    os.replace(tmp, path)


def write_rows(rows, table, path):

    path = Path(path)
    tmp = path.with_name(path.name + '.part')
    lib.write_table(rows, table, tmp)
    os.replace(tmp, path)


def stored_parser_version(p):
    with open(p, encoding='utf-8') as f:
        m = re.search(r'"parser_version":\s*(\d+)', f.read(4000))
    return int(m.group(1)) if m else 1


def step_parse(titles=None):

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'fetch'))
    import cfr
    if PARSE_NEW.exists():
        shutil.rmtree(PARSE_NEW)
    PARSE_NEW.mkdir(parents=True)
    cur = sources.current_ecfr_dates()
    todo = []
    for t, (d, p) in sorted(sources.newest_ecfr().items()):
        stored = paths.cfr_parse() / f'cfr_title{t}.json'
        if (titles is None or t not in titles) and stored.exists() and cur.get(t) == d and stored_parser_version(stored) == cfr.PARSER_VERSION:
            try:
                os.link(stored, PARSE_NEW / stored.name)
            except OSError:
                atomic_copy(shutil.copyfile, stored, PARSE_NEW / stored.name)
        else:
            todo.append(t)
    write_json(WORK / 'parse_titles.json', sorted(todo))
    if todo:
        sources.parse_newest(PARSE_NEW, set(todo), log=log)
    log(f'parse: {len(todo)} titles parsed (new file or new parser version), the rest are the stored parse')


def step_usc():
    rp = sources.newest_release()
    FP.ensure_usc_parsed(rp, log=log)
    FP.ensure_usc_parsed(sources.current_release(), log=log)
    log(f'U.S. Code parsed: current {sources.current_release()}, newest {rp}')


def step_plan(stored=None):

    old_rp, new_rp = sources.current_release(), sources.newest_release()
    cur = FP.build(parse_dir=PARSE_NEW, release=new_rp)
    atomic_call(cur.to_parquet, WORK / 'fingerprints_new.parquet', index=False)
    st = pd_read(stored or paths.FINGERPRINTS)
    old = {(k, i): f for k, i, f in zip(st.kind, st.id, st.fingerprint)}
    new = {(k, i): f for k, i, f in zip(cur.kind, cur.id, cur.fingerprint)}
    out = {k: {'changed': [], 'added': [], 'removed': []} for k in FP.KINDS}
    for (k, i), f in new.items():
        if (k, i) not in old:
            out[k]['added'].append(i)
        elif old[(k, i)] != f:
            out[k]['changed'].append(i)
    for (k, i) in old:
        if (k, i) not in new and k in out:
            out[k]['removed'].append(i)
    for k in out:
        for x in out[k]:
            out[k][x].sort()
    sec = out['cfr_section']
    text_changed = set(sec['changed'])
    auth_changed = set(out['cfr_authority']['changed']) - set(sec['added'])

    stat_changed = set(out['statute']['changed']) | set(out['statute']['added']) | set(out['statute']['removed'])
    via = set()
    if stat_changed:
        import duckdb
        c = con_()
        c.execute('create table s (id varchar)')
        c.executemany('insert into s values (?)', [[x] for x in stat_changed])
        files = [str(p) for p in (paths.STAGING_ROOT / 'cfr_tree' / 'edges__authorizes.parquet',
                                  paths.STAGING_ROOT / 'cfr_authority' / 'edges__authority.parquet') if p.exists()]
        if files:
            via = {r[0] for r in c.execute(f"select distinct dst from read_parquet({files}, union_by_name=true) e join s on s.id = e.src").fetchall()}
    titles = sorted({i.split(':')[2] for i in text_changed | auth_changed | via | set(sec['added']) | set(sec['removed'])}, key=int)
    plan = {'ecfr_before': sources.current_ecfr_dates(), 'ecfr_after': {t: d for t, (d, _) in sources.newest_ecfr().items()},
            'release_before': old_rp, 'release_after': new_rp, 'fingerprints': out,
            'sections_text_changed': sorted(text_changed), 'sections_authority_changed': sorted(auth_changed),
            'sections_added': sec['added'], 'sections_removed': sec['removed'], 'sections_via_changed_statutes': sorted(via),
            'titles_to_rerun': titles}
    write_json(WORK / 'plan.json', plan)
    log('plan: ' + ', '.join(f'{k} {len(v)}' for k, v in plan.items() if isinstance(v, list)))
    return plan


def pd_read(p):
    import pandas as pd
    return pd.read_parquet(p)


def load_plan():
    return json.load(open(WORK / 'plan.json'))


def step_text(staging=None):


    S = Path(staging or paths.STAGING_ROOT)
    plan = load_plan()
    rp = plan['release_after']
    env = dict(os.environ, RC_STAGING=str(S), RC_USLM_RELEASE=rp, RC_CFR_PARSE=str(PARSE_NEW))
    repo = str(Path(__file__).resolve().parents[3])
    out = {}
    before = WORK / 'cfr_history_before'
    if before.exists():
        shutil.rmtree(before)
    before.mkdir(parents=True)
    for f in ('edges__history.parquet', 'build_info.json'):
        if (S / 'cfr_history' / f).exists():
            atomic_copy(shutil.copyfile, S / 'cfr_history' / f, before / f)
    for mod, args in (('us.build.loaders.hierarchy', []), ('us.build.loaders.cfr_tree', ['--staging', str(S), '--fetch-pages']),
                      ('us.build.loaders.usc_tree', ['--staging', str(S), '--release', rp]),
                      ('us.build.loaders.cfr_history', ['--staging', str(S), '--diagnostics', str(WORK / 'cfr_history_diagnostics'),
                                                     '--review-against', str(before)])):
        log(f'text: {mod}')
        r = subprocess.run([sys.executable, '-m', mod, *args], env=env, cwd=repo, capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(f'{mod} failed:\n' + r.stderr[-3000:])
        out[mod] = r.stdout.strip()[-1500:]
    write_json(WORK / 'text_summary.json', out)
    cfr_history_review(S)


def cfr_history_review(staging):

    p = Path(staging) / 'cfr_history' / 'review.json'
    if not p.exists():
        log('cfr_history review: no review.json (the loader did not run with --review-against)')
        return None
    rv = json.load(open(p))
    write_json(WORK / 'cfr_history_review.json', rv)
    log('REVIEW cfr_history (' + rv['compared_with'] + '): ' + ', '.join(f'{k} {v}' for k, v in rv['counts'].items()))
    for c in rv['unresolved_typo_cites'][:30]:
        log(f"  unresolved typo cite: {c['cite']} ({len(c['sections'])} sections, e.g. {c['sections'][0]}): {c['reason']}")
    for n in rv['partial_notes'][:30]:
        log(f'  note not fully parsed: {n[:200]}')
    for n in rv['range_notes_unresolved'][:30]:
        log(f'  range note applied to no section: {n[:200]}')
    for s_ in rv['sections_lost_all_links'][:50]:
        log(f'  section with text lost all history links: {s_}')
    log('The comparison lists additions, removals and revisions.')
    return rv


def step_promote(dry=False):


    plan = load_plan()
    old_dates, new_dates = plan['ecfr_before'], plan['ecfr_after']
    old_rp, new_rp = plan['release_before'], plan['release_after']
    moves = []
    files = sources.ecfr_files()
    old_ecfr = [files[int(t)][d] for t, d in old_dates.items() if int(t) in files and d in files[int(t)] and new_dates.get(t, new_dates.get(int(t))) != d]
    if old_ecfr:
        day = max(d for t, d in old_dates.items())
        arch = required_path('RC_CFR_ARCHIVE') / f'{day} eCFR snapshot'
        pack(arch, 'ecfr.tar.zst', old_ecfr, paths.ecfr_raw())
        pack(arch, 'ecfr_title_parse.tar.zst', sorted(paths.cfr_parse().glob('cfr_title*.json')), paths.cfr_parse())
        readme(arch, f'eCFR snapshot of {day}', f'The eCFR full XML of the {len(old_ecfr)} titles the federal rules database was built from until the incremental update '
               f'of {time.strftime("%Y-%m-%d")} (`ecfr.tar.zst`, from `the supplied eCFR title XML`), and the parse made from them (`ecfr_title_parse.tar.zst`, '
               'from `the supplied eCFR title parses`, parser version 1, which left out table text). Unpack with '
               '`zstd -dc ecfr.tar.zst | tar -xf -`. `SHA256SUMS` lists each archive; what replaced it: `inputs not included in this release`.')
        moves.append(('ecfr', len(old_ecfr), str(arch)))
    if old_rp != new_rp:
        ux = sorted(paths.uslm_xml().glob('usc[0-9][0-9].xml')) if old_rp == '119-120' else sorted(paths.uslm_xml().glob(f'usc*@{old_rp}.xml'))
        up = sorted(paths.uslm_parsed().glob(f'title*.uslm{old_rp}.v4.json'))
        date = {'119-120': '2026-10-07'}.get(old_rp, time.strftime('%Y-%m-%d'))
        arch = required_path('RC_USC_ARCHIVE') / f'{date} U.S. Code release point {old_rp}'
        pack(arch, 'uslm_xml.tar.zst', ux, paths.uslm_xml())
        pack(arch, 'uslm_parsed.tar.zst', up, paths.uslm_parsed())
        readme(arch, f'U.S. Code release point {old_rp}', f'The Office of the Law Revision Counsel release point {old_rp} the federal rules database read until the '
               f'incremental update of {time.strftime("%Y-%m-%d")}: the USLM XML of {len(ux)} titles (`uslm_xml.tar.zst`, from `the supplied OLRC title XML`) '
               f'and their parse (`uslm_parsed.tar.zst`, from `the supplied U.S. Code title parses`). Unpack with `zstd -dc <file> | tar -xf -`. '
               '`SHA256SUMS` lists each archive.')
        moves.append(('uslm', len(ux), str(arch)))
    if dry:
        return moves

    for p in old_ecfr:
        p.unlink()
    for t in sorted(PARSE_NEW.glob('cfr_title*.json')):
        dest = paths.cfr_parse() / t.name
        tmp = dest.with_name(dest.name + '.part')
        atomic_copy(shutil.copyfile, t, tmp)
        os.replace(tmp, dest)
    if old_rp != new_rp:
        for p in ux + up:
            p.unlink()
        write_json(paths.uslm_xml() / 'release_point.json', {'release_point': new_rp, 'release_date': {'119-136': '2026-10-22', '119-138': '2026-11-03', '119-142': '2026-11-10'}.get(new_rp, ''),
                                                           'source': sources.OLRC_PAGE, 'marked_current': time.strftime('%Y-%m-%d')})
    write_json(WORK / 'promote_summary.json', {'archived': moves})
    log('promote: ' + json.dumps(moves))
    return moves


def pack(arch, name, files, base):

    import hashlib
    arch.mkdir(parents=True, exist_ok=True)
    dest = arch / name
    if not dest.exists():
        lst = WORK / (name + '.list')
        atomic_write_text(lst, '\n'.join(str(Path(f).relative_to(base)) for f in files) + '\n')
        tmp = dest.with_name(dest.name + '.part')
        subprocess.run(f"tar -C '{base}' -cf - -T '{lst}' | zstd -q -T6 -12 -o '{tmp}'", shell=True, check=True)
        os.replace(tmp, dest)
    listed = subprocess.run(f"zstd -dc '{dest}' | tar -tf -", shell=True, check=True, capture_output=True, text=True).stdout.split()
    want = sorted(str(Path(f).relative_to(base)) for f in files)
    if sorted(listed) != want:
        raise SystemExit(f'{dest}: archive lists {len(listed)} files, expected {len(want)}')
    h = hashlib.sha256()
    with open(dest, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    sums = arch / 'SHA256SUMS'
    lines = [l for l in (sums.read_text().splitlines() if sums.exists() else []) if not l.endswith('  ' + name)]
    atomic_write_text(sums, '\n'.join(lines + [f'{h.hexdigest()}  {name}']) + '\n')


def readme(arch, title, text):
    atomic_write_text(arch / 'README.md', f'# {title}\n\n{text}\n')


REVIEW_TXT = lib.BUILD / 'review_list.txt'
REVIEW_JSON = lib.BUILD / 'review_list.json'


def step_review(new_db=None, old_db=None, staging=None, n=40):


    import duckdb
    from lxml import etree
    from us.build.lib import usc_section_id
    from us.build.loaders.usc_ranges import is_range
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'fetch'))
    import cfr
    S = Path(staging or paths.STAGING_ROOT)
    new_db = Path(new_db or lib.RULES_DB)
    old_db = Path(old_db) if old_db else required_path('RC_PREVIOUS_RULES_DB')
    c = connect()
    c.execute(f"attach '{new_db}' as n (read_only)")
    has_old = old_db.exists()
    if has_old:
        c.execute(f"attach '{old_db}' as o (read_only)")
    out = {}

    def rows(sql):
        return [list(r) for r in c.execute(sql).fetchall()]

    chk = """select p.id, f.value, json_extract_string(p.attrs,'$.address_check'), json_extract_string(p.attrs,'$.page_address_not_taken')
             from {d}.nodes p left join {d}.facts f on f.node = p.id and f.field = 'address' and f.item = ''
             where p.kind = 'paragraph' and json_extract_string(p.attrs,'$.address_check') is not null"""
    new_chk = rows(chk.format(d='n'))
    old_keys = {(r[0], r[2]) for r in rows(chk.format(d='o'))} if has_old else set()
    out['address_check_new'] = [r for r in new_chk if (r[0], r[2]) not in old_keys]
    info_f = S / 'cfr_tree' / 'build_info.json'
    info = json.load(open(info_f)) if info_f.exists() else {}
    flat_q = """select distinct json_extract_string(attrs,'$.section') from {d}.nodes where kind = 'paragraph'
                and json_extract_string(attrs,'$.structure') = 'flat'"""
    old_flat = {r[0] for r in rows(flat_q.format(d='o'))} if has_old else set()
    flat = info.get('sections_flat_after_supplement', [])
    out['flat_sections'] = [[s_, s_ not in old_flat] for s_ in flat]
    out['pages_failed'] = info.get('pages_failed', []) + [[s_, '', 'not fetched (run the text step with --fetch-pages)'] for s_ in info.get('pages_missing', [])]
    out['titles_lagging'] = [[t, d['snapshot'], d['up_to_date_as_of']] for t, d in sorted(info.get('title_dates', {}).items(), key=lambda kv: int(kv[0]))
                             if d.get('up_to_date_as_of') and d['up_to_date_as_of'] < d['snapshot']]
    stub = "coalesce(json_extract_string(attrs,'$.stub'),'') = 'true'"
    new_stub = rows(f"select kind, id from n.nodes where {stub}")
    old_stub = {r[1] for r in rows(f"select kind, id from o.nodes where {stub}")} if has_old else set()
    out['stubs_new'] = [r for r in new_stub if r[1] not in old_stub]
    sid_q = "select id from {d}.nodes where kind = 'statute' and id like 'us:usc:%'"
    new_ids = {r[0] for r in rows(sid_q.format(d='n'))}
    old_ids = {r[0] for r in rows(sid_q.format(d='o'))} if has_old else set()
    out['range_placeholders_new'] = sorted(i for i in new_ids - old_ids if is_range(i.split(':', 3)[3]))
    bad = []
    for i in sorted(new_ids - old_ids):
        _, _, t, sec = i.split(':', 3)
        if is_range(sec):
            continue
        try:
            usc_section_id(f'{t} U.S.C. {sec}')
        except ValueError:
            bad.append(i)
    out['statute_ids_unparsed_new'] = bad
    parsed = json.load(open(WORK / 'parse_titles.json')) if (WORK / 'parse_titles.json').exists() else []
    warn = {}
    for t in parsed:
        meta_f = PARSE_NEW / f'cfr_title{t}.json'
        if not meta_f.exists():
            continue
        with open(meta_f, encoding='utf-8') as fh:
            m = re.search(r'"xml_path":\s*"([^"]+)"', fh.read(4000))
        if not m:
            continue
        xml = Path(m.group(1)) if Path(m.group(1)).is_absolute() else paths.ecfr_raw() / Path(m.group(1)).name
        for div8 in etree.parse(str(xml)).iter('DIV8'):
            for tag in cfr.dropped_tags(div8):
                w = warn.setdefault(tag, {'count': 0, 'example': f"{t} CFR {div8.get('N')}", 'known': tag in cfr.DROPPED_KNOWN})
                w['count'] += 1
    out['parser_dropped_elements'] = warn
    hist = WORK / 'cfr_history_review.json'
    out['cfr_history'] = json.load(open(hist)).get('counts', {}) if hist.exists() else None
    heads = [('address_check_new', 'paragraphs newly given address_check (page address refused)'),
             ('flat_sections', 'sections still flat after the page supplement ([id, new])'),
             ('pages_failed', 'eCFR pages that returned an error or were not fetched'),
             ('titles_lagging', 'titles whose up_to_date_as_of lags the snapshot ([title, snapshot, up to date as of])'),
             ('stubs_new', 'new stub nodes (cited, no text)'),
             ('range_placeholders_new', 'new U.S. Code range placeholders'),
             ('statute_ids_unparsed_new', 'new statute ids the canonical key cannot parse')]
    lines = [f'Review list, {time.strftime("%Y-%m-%d %H:%M")}: {new_db} against {old_db if has_old else "(no previous database)"}', '']
    for k, h in heads:
        v = out[k]
        if k == 'flat_sections':
            lines.append(f'{h}: {len(v)} ({sum(1 for x in v if x[1])} new)')
        else:
            lines.append(f'{h}: {len(v)}')
        for x in v[:n]:
            lines.append('  ' + ' | '.join(str(y) for y in (x if isinstance(x, list) else [x])))
        if len(v) > n:
            lines.append(f'  ... {len(v) - n} more in {REVIEW_JSON.name}')
    newtags = {k: v for k, v in warn.items() if not v['known']}
    lines.append(f'parser: element types inside sections not read, in the {len(parsed)} titles parsed this refresh: {len(warn)} '
                 f'({len(newtags)} not in fetch/cfr.py DROPPED_KNOWN)')
    for k, v in sorted(warn.items(), key=lambda kv: -kv[1]['count']):
        lines.append(f"  {'NEW ' if not v['known'] else ''}{k}: {v['count']} (e.g. {v['example']})")
    if out['cfr_history'] is not None:
        lines.append('CFR history (details: ' + str(hist) + '): ' + ', '.join(f'{k} {v}' for k, v in out['cfr_history'].items()))
    text = '\n'.join(lines)
    REVIEW_TXT.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(REVIEW_TXT, text + '\n')
    write_json(REVIEW_JSON, out)
    print(text)
    return out


STEPS = {'parse': step_parse, 'usc': step_usc, 'plan': step_plan, 'text': step_text, 'promote': step_promote, 'review': step_review}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('step', choices=list(STEPS))
    ap.add_argument('--staging', default=None)
    a = ap.parse_args(argv)
    WORK.mkdir(parents=True, exist_ok=True)
    if a.step == 'text':
        step_text(a.staging)
    else:
        STEPS[a.step]()
    return 0


if __name__ == '__main__':
    sys.exit(main())
