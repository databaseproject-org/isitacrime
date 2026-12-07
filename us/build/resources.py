"""Open databases and resolve input paths supplied by the caller."""

import os
from pathlib import Path

import duckdb


def connect(*args, config=None, **kwargs):
    root = Path(os.environ.get('RC_ROOT', Path.cwd())).resolve()
    temporary = root / 'scratch'
    temporary.mkdir(parents=True, exist_ok=True)
    settings = dict(config or {})
    settings.update(temp_directory=str(temporary), memory_limit='6GB', max_temp_directory_size='4GB')
    return duckdb.connect(*args, config=settings, **kwargs)


def configured_path(setting):

    value = os.environ.get(setting)
    return Path(value).expanduser() if value else None


def required_path(setting):

    path = configured_path(setting)
    if path is None:
        raise SystemExit(f'Set {setting} to the required path. Historical inputs are not included in this release.')
    return path


def reference_input(setting, folder):
    path = configured_path(setting)
    if path is not None:
        return path
    root = configured_path('RC_REFERENCE_DIR')
    if root is not None:
        return root / folder
    return required_path(setting)
