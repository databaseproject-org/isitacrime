"""Check that rule development code does not use the scoring inputs."""


import hashlib
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
FROZEN = HERE.parent / 'frozen_test.json'
ALLOWED = {(HERE / 'score.py').resolve(), (HERE / 'guard.py').resolve()}
TEST_HASH = '24a54c0f114c4de23b5fe1e8f18974d65b47b14cd796bf520163d17170eeb7ae'


_B = 'blind' + '_v7'
FORBIDDEN = [
    (re.compile(_B + r'[^\n]*(?:/results|reveal|merged|_scored)'), 'blind_v7 label or result file'),
    (re.compile(r'main' + r'_test|count' + r'_test'), 'TEST id list from the frozen split'),
    (re.compile(r'frozen' + r'_test'), 'the frozen split file (use us.tests.scoring.guard.dev_ids / assert_not_test)'),
]
LABEL_NAMES = re.compile(r'merged_pack|reveal_results|main_scored|count_scored|merged\.json')


class TestLeak(RuntimeError):
    __test__ = False


def _load():
    d = json.loads(FROZEN.read_text())
    test = sorted(set(d['main_test']) | set(d['count_test']))
    dev = sorted(set(d['main_dev']) | set(d['count_dev']))
    return d, test, dev


def test_hash():
    d, _, _ = _load()
    return hashlib.sha256(json.dumps([sorted(d['main_test']), sorted(d['count_test'])]).encode()).hexdigest()


def _norm(x):
    x = str(x).strip()
    m = re.match(r'^[a-z-]+:cfr:(\d+):([^#!]+)', x)
    if m:
        return f'{m.group(1)} CFR {m.group(2)}'
    return re.sub(r'\s+', ' ', x)


def test_ids():
    return set(_load()[1])


def dev_ids():
    return set(_load()[2])


def assert_not_test(ids, who=''):

    bad = sorted({_norm(i) for i in ids} & test_ids())
    if bad:
        raise TestLeak(f'{who or "caller"} touched {len(bad)} frozen TEST section(s), e.g. {bad[:5]}. '
                       'TEST is for us.tests.scoring.score only; use DEV ids (us.tests.scoring.guard.dev_ids()).')
    return True


def scan(repo=REPO):
    hits = []
    for p in sorted(Path(repo).rglob('*')):
        if p.suffix not in ('.py', '.sh') or not p.is_file():
            continue
        if any(part in ('.git', '__pycache__', 'node_modules') for part in p.parts):
            continue
        if p.resolve() in ALLOWED:
            continue
        try:
            lines = p.read_text(errors='replace').splitlines()
        except OSError:
            continue
        text = '\n'.join(lines)
        if _B in text:
            for n, line in enumerate(lines, 1):
                if LABEL_NAMES.search(line):
                    hits.append((str(p.relative_to(repo)), n, 'blind_v7 label file name', line.strip()[:120]))
                    break
        for n, line in enumerate(lines, 1):
            for rx, why in FORBIDDEN:
                if rx.search(line):
                    hits.append((str(p.relative_to(repo)), n, why, line.strip()[:120]))
                    break
    return hits


PRIVATE_ARTIFACTS = ('recall_sample.json', 'recall_packet.json', 'recall_settled.json',
                     'recall_score.json', 'recall_keys')


def assert_private_key_isolated(repo, input_folders=(), key=None):

    roots = tuple(Path(folder).resolve() for folder in (repo, *input_folders))
    path = key or os.environ.get('RC_PRIVATE_RECALL_KEY')
    if path:
        private = Path(path).resolve()
        if any(private == folder or folder in private.parents or private in folder.parents for folder in roots):
            raise TestLeak('Keep the private recall key in a separate directory from the checkout and build inputs.')
    for folder in roots:
        for name in PRIVATE_ARTIFACTS:
            hits = (p for p in folder.rglob(name) if not ('.git' in p.parts or '__pycache__' in p.parts))
            if next(hits, None) is not None:
                raise TestLeak('A private recall artifact is in the source checkout or build inputs.')


def run_guard(repo=REPO, quiet=False):

    problems = []
    try:
        _load()
        if test_hash() != TEST_HASH:
            problems.append(f'{FROZEN.name} has changed since it was frozen (hash {test_hash()[:12]}, pinned {TEST_HASH[:12]})')
    except Exception as e:
        problems.append(f'cannot read {FROZEN.name}: {e}')
    try:
        assert_private_key_isolated(repo)
    except TestLeak as error:
        problems.append(str(error))
    for f, n, why, text in scan(repo):
        problems.append(f'{f}:{n}: {why}: {text}')
    if problems and not quiet:
        print('Rule development must use the development examples. The scoring set is reserved for evaluation.', file=sys.stderr)
        for p in problems:
            print('  ' + p, file=sys.stderr)
        print('Fix: tune and adopt rules on DEV only (guard.dev_ids()), call guard.assert_not_test(ids) before reading '
              'a section, and leave blind labels to score.py.', file=sys.stderr)
    return problems


def main():
    if run_guard():
        sys.exit(1)
    print(f'Answer-key isolation passed for {REPO.name}.')


if __name__ == '__main__':
    main()
