"""Discover and run the unit checks. Print the outcomes and return a failing status if any check fails."""

import importlib
import os
import sys
import traceback
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
sys.path.insert(0, str(HERE))

if os.environ.get('LIVE_OK') != '1':
    for _v in ('RC_RULES_DB', 'RC_REFERENCE_DB', 'RC_ENFORCEMENT_DB'):
        if not os.environ.get(_v):
            os.environ[_v] = f'/nonexistent/{_v.lower()}.duckdb'
            print(f'note: {_v} not set. Supply a database copy to run its checks')
def run_tests():
    external = {'test_cite_resolution': 'cite_resolution.py', 'test_enforcement': 'lib.py'}
    ef = Path(os.environ.get('RC_EF') or '/nonexistent/enforcement-loaders')
    mods = sys.argv[1:] or sorted(p.stem for p in HERE.glob('test_*.py'))
    fails = skips = passes = 0
    for name in mods:
        if name in external and not (ef / external[name]).is_file():
            print(f'skip  {name}: requires the original enforcement loaders')
            skips += 1
            continue
        m = importlib.import_module(name)
        for t in [k for k in vars(m) if k.startswith('test_')]:
            try:
                getattr(m, t)()
                passes += 1
                print(f'pass  {name}.{t}')
            except Exception as e:
                if type(e).__name__ == 'Skip' or '/nonexistent/rc_' in str(e):
                    skips += 1
                    print(f'skip  {name}.{t}: {e}')
                else:
                    fails += 1
                    print(f'FAIL  {name}.{t}: {type(e).__name__}: {e}')
                    traceback.print_exc(limit=1)
    print(f'{passes} passed, {fails} failed, {skips} skipped')
    return 1 if fails else 0


if __name__ == '__main__':
    scratch = Path(os.environ.get('TMPDIR') or Path(os.environ.get('RC_ROOT', Path.cwd())) / 'scratch').resolve()
    scratch.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='unit-', dir=scratch) as fixtures:
        os.environ['TMPDIR'] = fixtures
        sys.exit(run_tests())
