"""Resolve enforcement inputs and open the working databases."""

import os
from pathlib import Path

import duckdb

from us.build.resources import configured_path, required_path


def working_root():
    return (configured_path('RC_ROOT') or Path.cwd()).resolve()


def require_working_root():
    root = required_path('RC_ROOT').resolve()
    if not root.is_dir():
        raise SystemExit('Set RC_ROOT to an existing working directory.')
    return root


def database_path(setting):
    path = configured_path(setting)
    return str(path.resolve()) if path is not None else ''


def connect_database(database=':memory:', *, read_only=False, config=None):
    require_working_root()
    if not database:
        raise SystemExit('Supply the database path through the release settings.')
    temporary = working_root() / 'scratch'
    temporary.mkdir(parents=True, exist_ok=True)
    settings = dict(config or {})
    settings.update(temp_directory=str(temporary), memory_limit='4GB', max_temp_directory_size='2GB',
                    autoinstall_known_extensions=False, autoload_known_extensions=False)
    return duckdb.connect(str(database), read_only=read_only, config=settings)


def input_folder(setting, fallback):
    path = configured_path(setting)
    return str(path.resolve()) if path is not None else str(fallback)
