"""Share database updates and method definitions across enforcement loaders."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import connect_database
from us.build.atomic import own
import os
import sys
import time
import duckdb
from us.build.loaders.enforcement import database as duck
T0 = time.time()

def log(*a):
    print('%5.0fs' % (time.time() - T0), *a, flush=True)

def db_path():
    a = b = duck.ENFORCEMENT_DB
    if a and b and (os.path.realpath(a) != os.path.realpath(b)):
        raise SystemExit('FOUND_DB and RC_ENFORCEMENT_DB name different files; set both to the same copy')
    return a or b or duck.ENFORCEMENT_DB

def connect(rules=False):
    con = connect_database(own(db_path()))
    con.execute(f'set threads = {int(os.environ.get('RC_THREADS', '4'))}')
    con.execute('set preserve_insertion_order = false')
    if rules:
        con.execute(f"attach '{duck.RULES_DB}' as federal_rules (read_only)")
    return con

def tables(con):
    return {r[0] for r in con.execute('select table_name from duckdb_tables() where database_name = current_database()').fetchall()}

def method_def(con, table_name, rows):
    t = 'method_definitions' if 'method_definitions' in tables(con) else 'method_def'
    con.execute(f'delete from {t} where table_name = ?', [table_name])
    con.executemany(f'insert into {t} (table_name, method, meaning) values (?, ?, ?)', [(table_name, m, x) for m, x in rows])

def temp_table(con, name, columns, rows):
    import pyarrow as pa
    cols = list(zip(*rows)) if rows else [[] for _ in columns]
    tbl = pa.table({c: list(v) for (c, _), v in zip(columns, cols)}, schema=pa.schema([(c, {'text': pa.string(), 'int': pa.int64(), 'real': pa.float64()}[t]) for c, t in columns]))
    con.register('_arrow_in', tbl)
    con.execute(f'create or replace temp table {name} as select * from _arrow_in')
    con.unregister('_arrow_in')
