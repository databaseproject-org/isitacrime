"""Check live guard using example records or a supplied database."""


try:
    from us.build.atomic import own
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import own
import os
from us.build.resources import connect
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from us.build import lib
from us.build import standards_check as sc


def _fixture():
    import duckdb
    base = Path(os.environ.get('TMPDIR') or lib.ROOT / 'scratch') / 'live_guard_test'
    if base.exists():
        shutil.rmtree(base)
    (base / 'live/US').mkdir(parents=True)
    (base / 'copies').mkdir()
    for p in (base / 'live/US/federal_rules.duckdb', base / 'copies/federal_rules.duckdb', base / 'copies/federal_reference.duckdb'):
        c = connect(own(str(p)))
        c.execute('create table nodes (id varchar, kind varchar, parent varchar)')
        c.close()
    return base


class _LiveRoot:
    def __init__(self, root, live_ok=None):
        self.root, self.live_ok = root, live_ok

    def __enter__(self):
        self.old, self.old_ok = lib.LIVE_ROOT, os.environ.pop('LIVE_OK', None)
        lib.LIVE_ROOT = self.root
        if self.live_ok:
            os.environ['LIVE_OK'] = '1'

    def __exit__(self, *a):
        lib.LIVE_ROOT = self.old
        os.environ.pop('LIVE_OK', None)
        if self.old_ok is not None:
            os.environ['LIVE_OK'] = self.old_ok


def test_is_live_and_refuse():
    base = _fixture()
    with _LiveRoot(base / 'live'):
        assert lib.is_live(base / 'live/US/federal_rules.duckdb')
        assert not lib.is_live(base / 'copies/federal_rules.duckdb')
        try:
            lib.refuse_live(base / 'live/US/federal_rules.duckdb')
            raise AssertionError('a live file was not refused')
        except lib.LiveFileRefused:
            pass
        assert lib.refuse_live(base / 'copies/federal_rules.duckdb')
    with _LiveRoot(base / 'live', live_ok=True):
        assert lib.refuse_live(base / 'live/US/federal_rules.duckdb')


def test_standards_check_skips_a_live_default_and_gate_refuses_a_named_live_file():
    base = _fixture()
    with _LiveRoot(base / 'live'):
        chk = sc.Check(dbs={'rules': base / 'live/US/federal_rules.duckdb', 'reference': base / 'copies/federal_reference.duckdb'},
                       root=base, tmp=base / 'tmp', log=False, previous={})
        attached = {r[0] for r in chk.q('select database_name from duckdb_databases()')}
        assert 'rules' not in attached and 'rules' in chk.skipped and 'reference' in attached
        try:
            sc.gate(base / 'live/US/federal_rules.duckdb', base / 'copies/federal_reference.duckdb', log=False)
            raise AssertionError('the gate opened a live rules file')
        except lib.LiveFileRefused:
            pass


def test_connect_store_refuses_a_live_file():
    base = _fixture()
    with _LiveRoot(base / 'live'):
        try:
            lib.connect_store(base / 'live/US/federal_rules.duckdb')
            raise AssertionError('connect_store opened a live file')
        except lib.LiveFileRefused:
            pass
        con = lib.connect_store(base / 'copies/federal_rules.duckdb')
        assert con.execute('select count(*) from nodes').fetchone()[0] == 0
        con.close()
