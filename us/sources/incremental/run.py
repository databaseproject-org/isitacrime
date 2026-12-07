"""Plan or run updates from supplied federal source files and report which records will change."""


try:
    from us.build.atomic import atomic_write_text
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_write_text
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from . import deps, paths, sources, update
from us.build import lib

REPO = Path(__file__).resolve().parents[3]


def plan_report(plan, n=8):
    fp = plan['fingerprints']
    out = ['INCREMENTAL PLAN',
           f"eCFR: database {summ_dates(plan['ecfr_before'])}; newest on disk {summ_dates(plan['ecfr_after'])}",
           f"U.S. Code release point: database {plan['release_before']}; newest on disk {plan['release_after']}", '',
           'fingerprints   kind           changed   added   removed']
    for k in ('cfr_section', 'cfr_authority', 'statute', 'place_entry'):
        out.append(f"               {k:<14} {len(fp[k]['changed']):>7}   {len(fp[k]['added']):>5}   {len(fp[k]['removed']):>7}")
    total = sum(len(v) for k in fp for v in fp[k].values())
    out.append(f'total ids changed, added or removed: {total}')
    out.append('')

    def line(label, xs):
        xs = sorted(xs)
        return f"  {label:<46}{len(xs):>7}  " + ', '.join(xs[:n]) + (f', ... (+{len(xs) - n})' if len(xs) > n else '')
    secs = set(plan['sections_text_changed']) | set(plan['sections_added'])
    out += ['affected', line('sections with new text', plan['sections_text_changed']), line('sections added', plan['sections_added']),
            line('sections removed', plan['sections_removed']), line('sections whose authority line changed', plan['sections_authority_changed']),
            line('U.S. Code sections changed or added', fp['statute']['changed'] + fp['statute']['added']),
            line('sections reached through a changed statute', plan['sections_via_changed_statutes']),
            line('titles with a change', plan['titles_to_rerun'])]
    pe = deps.place_entries_citing(secs | set(plan['sections_removed']) | set(plan['sections_authority_changed']))
    out.append(f"  place entries citing an affected section        {len(pe):>7}")
    out.append('')
    out.append('PLAN: nothing changed; nothing to rerun.' if total == 0 else
               'steps: ' + ' -> '.join(name for name, _, _ in deps.STEPS))
    return '\n'.join(out), total


def summ_dates(d):
    vals = sorted(set(d.values()))
    return ', '.join(vals) if len(vals) <= 3 else f'{vals[0]} to {vals[-1]}'


def make(target, *args):
    r = subprocess.run(['make', target, *args], cwd=str(REPO))
    if r.returncode:
        raise SystemExit(f'make {target} failed')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--fetch', action='store_true', default=os.environ.get('FETCH') == '1')
    ap.add_argument('--report', default=None)
    ap.add_argument('--from', dest='start', default=None, help='first step to run (RUN=1)')
    ap.add_argument('--to', dest='stop', default=None, help='last step to run (RUN=1)')
    a = ap.parse_args(argv)
    paths.UPDATE_WORK.mkdir(parents=True, exist_ok=True)
    names = [s[0] for s in deps.STEPS]
    first = names.index(a.start) if a.start else 0
    last = names.index(a.stop) if a.stop else len(names) - 1
    if a.dry_run:
        if a.fetch:
            sources.fetch(run=True)
        update.step_parse()
        update.step_usc()
        plan = update.step_plan()
        text, total = plan_report(plan)
        print(text)
        if a.report:
            atomic_write_text(Path(a.report), text + '\n')
        return 0
    for name in names[first:last + 1]:
        print(f'== {name}', flush=True)
        if name == 'fetch':
            if a.fetch:
                sources.fetch(run=True)
            continue
        if name == 'parse':
            update.step_parse()
        elif name == 'usc':
            update.step_usc()
        elif name == 'plan':
            plan = update.step_plan()
            text, total = plan_report(plan)
            print(text)
            atomic_write_text(paths.UPDATE_WORK / 'plan.txt', text + '\n')
            if total == 0:
                print('nothing changed; stopping')
                return 0
        elif name == 'text':
            update.step_text()
        elif name == 'store':
            make('assemble', f'STAGING={lib.STAGING_DIR}', f'RULES_OUT={lib.RULES_DB}',
                 f'REFERENCE_OUT={lib.REFERENCE_DB}')
        elif name == 'compare':
            r = subprocess.run([sys.executable, '-m', 'us.build.compare_builds'], cwd=str(REPO))
            if r.returncode:
                raise SystemExit('us.build.compare_builds failed')
        elif name == 'promote':
            update.step_promote()
        elif name == 'fingerprints':
            make('fingerprints')
        elif name == 'review':
            update.step_review()
    return 0


if __name__ == '__main__':
    sys.exit(main())
