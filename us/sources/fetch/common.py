"""Provide file and request helpers for retrieving public federal legal sources."""

from us.build.resources import configured_path, required_path
try:
    from us.build.atomic import atomic_open
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_open

import os as _os
_RC_ROOT = _os.environ.get("RC_ROOT") or _os.getcwd()
import sys as _sys
_US = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
for _s in ('fetch', 'statutes', 'cites'):
    _sys.path.insert(0, _os.path.join(_US, _s))

import hashlib
import json
import os
from pathlib import Path
import re
import time
import urllib.request
import urllib.error
import gzip

def raw_directory():
    return str(required_path('RC_CFR_RAW'))


def work_directory():
    return str(configured_path('RC_PIPELINE_WORK') or Path(_RC_ROOT) / 'scratch' / 'source-work')


UA = "isitacrime.org research (contact: data@isitacrime.org)"
_last = [0.0]
MIN_INTERVAL = 1.0


def ensure_dirs(*dirs):
    for d in dirs:
        os.makedirs(d, exist_ok=True)


def http_get(url, dest=None, refresh=False, accept=None, timeout=120):

    if dest and os.path.exists(dest) and not refresh and os.path.getsize(dest) > 0:
        with open(dest, "rb") as f:
            return f.read()
    wait = MIN_INTERVAL - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    headers = {"User-Agent": UA, "Accept-Encoding": "gzip"}
    if accept:
        headers["Accept"] = accept
    req = urllib.request.Request(url, headers=headers)
    last_err = None
    for attempt in range(3):
        try:
            _last[0] = time.time()
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    data = gzip.decompress(data)
                break
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (404, 400, 403):
                raise
            time.sleep(2 + attempt * 3)
        except Exception as e:
            last_err = e
            time.sleep(2 + attempt * 3)
    else:
        raise last_err
    if dest:
        ensure_dirs(os.path.dirname(dest))
        guard_write(dest)
        with atomic_open(dest, "wb") as f:
            f.write(data)
    return data


FROZEN = tuple(os.path.realpath(path) for path in os.environ.get('RC_FROZEN_INPUTS', '').split(os.pathsep) if path)


def guard_write(path):

    def frozen(target):
        resolved = Path(os.path.realpath(target))
        archived = any(part.casefold() in {'archive', '_archive'} for part in resolved.parts)
        legacy_snapshot = any(re.fullmatch(r'all_titles_v[235]', part) for part in resolved.parts)
        return archived or legacy_snapshot or any(resolved.is_relative_to(parent) for parent in FROZEN)

    if os.path.islink(path) and frozen(path):
        os.unlink(path)
    if frozen(path):
        raise RuntimeError(f"refusing to write into a frozen input directory: {path}")


def write_json(path, obj):
    ensure_dirs(os.path.dirname(path))
    guard_write(path)
    with atomic_open(path, "w") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)


def read_json(path):
    with open(path) as f:
        return json.load(f)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
