"""Write or copy files so that readers see a complete replacement."""


import builtins
import contextlib
import inspect
import io
import os
import shutil
import stat
import tempfile
import weakref

_mask = os.umask(0)
os.umask(_mask)
_PATH_KW = ('path', 'path_or_buf', 'where', 'fname', 'file', 'filename', 'excel_writer')


def _is_path(p):
    return isinstance(p, (str, os.PathLike)) and not isinstance(p, bytes)


def _plain(p):

    if not _is_path(p):
        return True
    s = os.fspath(p)
    if s in ('-', '') or s.startswith('/dev/') or s.startswith('/proc/'):
        return True
    try:
        return not stat.S_ISREG(os.stat(s).st_mode)
    except FileNotFoundError:
        return False
    except OSError:
        return True


def _tmp(path):
    d, b = os.path.split(os.path.abspath(os.fspath(path)))
    fd, t = tempfile.mkstemp(prefix='.', suffix='.' + b, dir=d)
    os.close(fd)
    return t


def _finish(tmp, path):

    p = os.fspath(path)
    try:
        st = os.stat(p)
        os.chmod(tmp, stat.S_IMODE(st.st_mode))
        try:
            os.chown(tmp, st.st_uid, st.st_gid)
        except (PermissionError, AttributeError):
            pass
    except FileNotFoundError:
        os.chmod(tmp, 0o666 & ~_mask)
    os.replace(tmp, p)


def own(path):
    if _plain(path):
        return path
    p = os.fspath(path)
    try:
        st = os.stat(p)
    except FileNotFoundError:
        return path
    if st.st_nlink > 1:
        t = _tmp(p)
        shutil.copy2(p, t)
        _finish(t, p)
    return path


def _rename_on_close(f, tmp, path):


    ref = weakref.ref(f)
    cls_close = type(f).close
    done = []

    def close():
        obj = ref()
        if obj is not None:
            cls_close(obj)
        if not done:
            done.append(1)
            _finish(tmp, path)

    def discard():
        if not done:
            done.append(1)
            obj = ref()
            try:
                if obj is not None:
                    cls_close(obj)
            finally:
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(tmp)

    f.close = close
    f._atomic_discard = discard
    return f


def _exit(self, et, ev, tb):
    if et is not None and hasattr(self, '_atomic_discard'):
        self._atomic_discard()
    else:
        self.close()
    return False


class _AtomicFileIO(io.FileIO):
    __exit__ = _exit


class _AtomicBufferedWriter(io.BufferedWriter):
    __exit__ = _exit


class _AtomicTextIOWrapper(io.TextIOWrapper):
    __exit__ = _exit


_SUBCLASSES = {}


def _with_exit(f):


    cls = type(f)
    if cls in (_AtomicFileIO, _AtomicBufferedWriter, _AtomicTextIOWrapper) or cls.__module__ in ('_io', 'io'):
        return f
    sub = _SUBCLASSES.get(cls)
    if sub is None:
        sub = _SUBCLASSES[cls] = type('Atomic' + cls.__name__, (cls,), {'__exit__': _exit, '__module__': __name__})
    try:
        f.__class__ = sub
    except TypeError:
        pass
    return f


_TEXT_KW = ('encoding', 'errors', 'newline')


def _open_new(tmp, mode, args, kw, opener):

    text = 'b' not in mode
    bmode = mode.replace('t', '') + ('' if 'b' in mode else 'b')
    if opener is builtins.open or opener is io.open:
        b = inspect.signature(open).bind(tmp, mode, *args, **kw).arguments
        buffering = b.get('buffering', -1)
        if b.get('opener') is not None or b.get('closefd', True) is not True:
            return opener(tmp, mode, *args, **kw)
        line = text and buffering == 1
        if text and buffering == 0:
            raise ValueError("can't have unbuffered text I/O")
        raw = _AtomicFileIO(tmp, bmode.replace('b', ''))
        if not text and buffering == 0:
            return raw
        size = buffering if buffering > 1 else io.DEFAULT_BUFFER_SIZE
        buf = (_AtomicBufferedWriter if not text else io.BufferedWriter)(raw, size)
        if not text:
            return buf
        t = _AtomicTextIOWrapper(buf, encoding=b.get('encoding'), errors=b.get('errors'), newline=b.get('newline'), line_buffering=line)
        t.mode = mode
        return t
    if text:
        try:
            b = inspect.signature(opener).bind(tmp, mode, *args, **kw).arguments
        except (TypeError, ValueError):
            b = None
        if b is not None:
            tkw = {k: b.pop(k) for k in _TEXT_KW if k in b}
            b.pop('mode', None)
            first = next(iter(b))
            rest = {k: v for k, v in b.items() if k != first}
            binary = opener(b[first], bmode, **rest)
            return _AtomicTextIOWrapper(binary, encoding=tkw.get('encoding'), errors=tkw.get('errors'), newline=tkw.get('newline'))
    return _with_exit(opener(tmp, mode, *args, **kw))


def atomic_open(file, mode='r', *args, opener=open, **kw):
    if _plain(file) or not any(c in mode for c in 'wxa+'):
        return opener(file, mode, *args, **kw)
    if 'a' in mode or '+' in mode:
        own(file)
        return opener(file, mode, *args, **kw)
    tmp = _tmp(file)
    if 'x' in mode:
        if os.path.exists(os.fspath(file)):
            os.unlink(tmp)
            raise FileExistsError(f'atomic_open: {file} exists')
        mode = mode.replace('x', 'w')
    try:
        f = _open_new(tmp, mode, args, kw, opener)
    except BaseException:
        os.unlink(tmp)
        raise
    return _rename_on_close(f, tmp, os.fspath(file))


@contextlib.contextmanager
def atomic_path(path):
    if _plain(path):
        yield path
        return
    t = _tmp(path)
    os.unlink(t)
    try:
        yield t
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(t)
        raise
    if os.path.isdir(t):
        raise IsADirectoryError(f'atomic_path: the writer made a folder at {t}; write {path} directly')
    _finish(t, path)


def atomic_call(fn, *args, **kw):
    for k in _PATH_KW:
        if k in kw and not _plain(kw[k]):
            with atomic_path(kw[k]) as t:
                kw = dict(kw, **{k: t})
                return fn(*args, **kw)


    i = 0 if args and _is_path(args[0]) else 1 if len(args) > 1 and _is_path(args[1]) else None
    if i is not None and not _plain(args[i]):
        with atomic_path(args[i]) as t:
            return fn(*args[:i], t, *args[i + 1:], **kw)
    return fn(*args, **kw)


def atomic_write_text(path, data, *args, **kw):
    with atomic_open(path, 'w', *args, **kw) as f:
        return f.write(data)


def atomic_write_bytes(path, data):
    with atomic_open(path, 'wb') as f:
        return f.write(data)


def atomic_copy(fn, src, dst, *args, **kw):
    d = os.fspath(dst)
    if os.path.isdir(d):
        d = os.path.join(d, os.path.basename(os.fspath(src)))
    with atomic_path(d) as t:
        fn(src, t, *args, **kw)
    return d
