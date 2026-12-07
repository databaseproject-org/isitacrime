"""Check atomic using example records or a supplied database."""

import gzip
import json
import os
import shutil
import tempfile

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from us.build.atomic import atomic_call, atomic_copy, atomic_open, atomic_path, atomic_write_text, own


def _pair(d, name, data=b'old\n'):
    a, b = os.path.join(d, name), os.path.join(d, 'link_' + name)
    with open(a, 'wb') as f:
        f.write(data)
    os.chmod(a, 0o640)
    os.link(a, b)
    return a, b


def _tmpdir():
    t = os.environ.get('TMPDIR') or tempfile.gettempdir()
    return tempfile.mkdtemp(prefix='test_atomic_', dir=t)


def test_open_write_and_json_dump_without_close_leave_the_link():
    d = _tmpdir()
    try:
        a, b = _pair(d, 'x.json')
        json.dump({'k': 1}, atomic_open(a, 'w'))
        assert json.load(open(a)) == {'k': 1} and open(b, 'rb').read() == b'old\n'
        assert oct(os.stat(a).st_mode & 0o777) == oct(0o640)
        with atomic_open(a, 'w') as f:
            f.write('two')
        assert open(a).read() == 'two' and open(b, 'rb').read() == b'old\n'
        assert not [x for x in os.listdir(d) if x.startswith('.')]
    finally:
        shutil.rmtree(d)


def test_append_gets_its_own_copy_first():
    d = _tmpdir()
    try:
        a, b = _pair(d, 'log.txt')
        with atomic_open(a, 'a') as f:
            f.write('more\n')
        assert open(a).read() == 'old\nmore\n' and open(b).read() == 'old\n'
        assert os.stat(a).st_nlink == 1
    finally:
        shutil.rmtree(d)


def test_handles_kept_only_through_a_method():


    import csv
    d = _tmpdir()
    try:
        a, b = _pair(d, 'one.txt')
        atomic_open(a, 'w').write('text')
        assert open(a).read() == 'text' and open(b, 'rb').read() == b'old\n'
        a, b = _pair(d, 'two.csv')
        w = csv.writer(atomic_open(a, 'w', newline=''))
        w.writerow(['x', 'y'])
        w.writerow([1, 2])
        del w
        assert open(a, newline='').read() == 'x,y\r\n1,2\r\n' and open(b, 'rb').read() == b'old\n'
        assert not [x for x in os.listdir(d) if x.startswith('.')]
    finally:
        shutil.rmtree(d)


def test_pandas_pyarrow_gzip_copy_and_path():
    d = _tmpdir()
    try:
        a, b = _pair(d, 't.csv.gz')
        atomic_call(pd.DataFrame({'x': [1, 2]}).to_csv, a, index=False)
        assert pd.read_csv(a).x.tolist() == [1, 2] and open(b, 'rb').read() == b'old\n'
        a, b = _pair(d, 't.parquet')
        atomic_call(pq.write_table, pa.table({'x': [3]}), a)
        assert pq.read_table(a).column('x').to_pylist() == [3] and open(b, 'rb').read() == b'old\n'
        a, b = _pair(d, 'z.gz')
        with atomic_open(a, 'wt', opener=gzip.open) as f:
            f.write('zipped')
        assert gzip.open(a, 'rt').read() == 'zipped' and open(b, 'rb').read() == b'old\n'
        a, b = _pair(d, 'c.txt')
        src = os.path.join(d, 'src.txt')
        open(src, 'w').write('copied')
        atomic_copy(shutil.copy2, src, a)
        assert open(a).read() == 'copied' and open(b, 'rb').read() == b'old\n'
        a, b = _pair(d, 'p.txt')
        atomic_write_text(a, 'text')
        assert open(a).read() == 'text' and open(b, 'rb').read() == b'old\n'
        a, b = _pair(d, 'q.parquet')
        with atomic_path(a) as t:
            assert not os.path.exists(t)
            pq.write_table(pa.table({'y': [1]}), t)
        assert pq.read_table(a).column('y').to_pylist() == [1] and open(b, 'rb').read() == b'old\n'
        assert atomic_call(pd.DataFrame({'x': [1]}).to_csv, index=False).startswith('x')
        a, b = _pair(d, 'db.duckdb')
        own(a)
        assert os.stat(a).st_nlink == 1 and os.stat(b).st_nlink == 1
    finally:
        shutil.rmtree(d)


def test_a_with_block_that_raises_keeps_the_old_file():


    d = _tmpdir()
    try:
        cases = [('t.txt', 'w', {}), ('t.json', 'w', {'encoding': 'utf-8', 'newline': ''}), ('b.bin', 'wb', {}),
                 ('u.bin', 'wb', {'buffering': 0}), ('g.txt.gz', 'wt', {'encoding': 'utf-8', 'newline': '', 'opener': gzip.open}),
                 ('h.txt.gz', 'wt', {'encoding': 'utf-8', 'compresslevel': 6, 'opener': gzip.open}), ('g.bin.gz', 'wb', {'opener': gzip.open})]
        for name, mode, kw in cases:
            a, b = _pair(d, name)
            data = 'partial' if 'b' not in mode else b'partial'
            try:
                with atomic_open(a, mode, **kw) as f:
                    f.write(data)
                    raise RuntimeError('halfway')
            except RuntimeError:
                pass
            else:
                raise AssertionError('the exception was swallowed')
            assert open(a, 'rb').read() == b'old\n' and open(b, 'rb').read() == b'old\n', name
            assert os.stat(a).st_nlink == 2, name
            assert not [x for x in os.listdir(d) if x.startswith('.')], name
            with atomic_open(a, mode, **kw) as f:
                f.write(data)
            got = gzip.open(a, 'rb').read() if name.endswith('.gz') else open(a, 'rb').read()
            assert got == b'partial' and open(b, 'rb').read() == b'old\n', name
    finally:
        shutil.rmtree(d)


def test_method_only_handles_still_install_after_the_fix():

    d = _tmpdir()
    try:
        for i, kw in enumerate(({}, {'encoding': 'utf-8', 'newline': ''}, {'opener': gzip.open})):
            a, b = _pair(d, f'm{i}.txt.gz' if kw.get('opener') else f'm{i}.txt')
            w = atomic_open(a, 'wt' if kw.get('opener') else 'w', **kw).write
            w('one'); w('two')
            del w
            got = gzip.open(a, 'rt').read() if kw.get('opener') else open(a).read()
            assert got == 'onetwo' and open(b, 'rb').read() == b'old\n'
            assert not [x for x in os.listdir(d) if x.startswith('.')]
        a, b = _pair(d, 'x.txt')
        f = atomic_open(a, 'w'); f.write('mode'); assert f.mode == 'w'; f.close()
        assert open(a).read() == 'mode'
    finally:
        shutil.rmtree(d)


def test_exclusive_mode():
    d = _tmpdir()
    try:
        a, _ = _pair(d, 'e.txt')
        try:
            atomic_open(a, 'x')
            raise AssertionError('x mode opened an existing file')
        except FileExistsError:
            pass
        n = os.path.join(d, 'new.txt')
        with atomic_open(n, 'x') as f:
            f.write('new')
        assert open(n).read() == 'new' and not [x for x in os.listdir(d) if x.startswith('.')]
    finally:
        shutil.rmtree(d)
