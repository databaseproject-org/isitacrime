"""Support the historical database interface on DuckDB."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, connect_database, database_path
from us.build.atomic import own
import os
import re
import duckdb
ENFORCEMENT_DB = database_path('RC_ENFORCEMENT_DB')
RULES_DB = database_path('RC_RULES_DB')
REFERENCE_DB = database_path('RC_REFERENCE_DB')
TMP = str(working_root() / 'scratch')
_NOOP_PRAGMA = re.compile('^\\s*pragma\\s+(journal_mode|synchronous|cache_size|temp_store|temp_store_directory|wal_checkpoint|wal_autocheckpoint|foreign_keys|busy_timeout|mmap_size|optimize|locking_mode|page_size)\\b', re.I)
_MASTER = "(select 'table' as type, table_name as name, table_name as tbl_name, sql from duckdb_tables() union all select 'view', view_name, view_name, sql from duckdb_views() where not internal union all select 'index', index_name, table_name, sql from duckdb_indexes())"
_DML = re.compile('^\\s*(insert|update|delete|replace|create|drop|alter)\\b', re.I)

class Row(tuple):

    def __new__(cls, values, names):
        r = super().__new__(cls, values)
        r._names = names
        return r

    def __getitem__(self, k):
        if isinstance(k, str):
            return tuple.__getitem__(self, self._names.index(k))
        return tuple.__getitem__(self, k)

    def keys(self):
        return list(self._names)

def _outside_strings(s, fn):
    parts = re.split("('(?:[^']|'')*')", s)
    return ''.join((p if i % 2 else fn(p) for i, p in enumerate(parts)))

def _split_args(s):
    depth, cur, out, q = (0, '', [], None)
    for ch in s:
        if q:
            cur += ch
            if ch == q:
                q = None
            continue
        if ch in '\'"':
            q = ch
        elif ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
        elif ch == ',' and depth == 0:
            out.append(cur)
            cur = ''
            continue
        cur += ch
    out.append(cur)
    return out

def _rewrite_calls(sql, name, fn):
    out, i, pat = ('', 0, re.compile('\\b' + name + '\\s*\\(', re.I))
    while True:
        m = pat.search(sql, i)
        if not m:
            return out + sql[i:]
        j, depth = (m.end(), 1)
        while j < len(sql) and depth:
            depth += {'(': 1, ')': -1}.get(sql[j], 0)
            j += 1
        args = _split_args(sql[m.end():j - 1])
        rep = fn(args)
        out += sql[i:m.start()] + (rep if rep is not None else sql[m.start():j])
        i = j

def _create_table(sql):
    m = re.match('(\\s*create\\s+(?:temp\\w*\\s+)?table\\s+(?:if\\s+not\\s+exists\\s+)?)("?[\\w.]+"?)\\s*\\((.*)\\)(\\s*;?\\s*)$', sql, re.I | re.S)
    if not m or re.search('\\bas\\s+select\\b', sql, re.I):
        return (sql, [])
    head, table, body, tail = m.groups()
    pre = []
    cols = []
    for part in _split_args(body):
        p = re.sub('--[^\\n]*', '', part).strip()
        if not p:
            continue
        if re.match('(primary\\s+key|unique|foreign\\s+key|check|constraint)\\b', p, re.I):
            cols.append(p)
            continue
        toks = p.split(None, 1)
        name, rest = (toks[0], toks[1] if len(toks) > 1 else '')
        rest = re.sub('\\bautoincrement\\b', '', rest, flags=re.I)
        if re.match('integer\\s+primary\\s+key\\b', rest, re.I):
            seq = f'{table.strip(chr(34))}_{name.strip(chr(34))}_seq'
            pre.append(f'create sequence if not exists {seq}')
            rest = re.sub('^integer\\s+primary\\s+key', f"bigint primary key default nextval('{seq}')", rest, flags=re.I)
        elif not rest or re.match('(not\\s+null|null|default|primary|unique|references|check|collate)\\b', rest, re.I):
            rest = ('varchar ' + rest).strip()
        rest = re.sub('^(int|integer)\\b', 'bigint', rest, flags=re.I)
        rest = re.sub('^(real|float)\\b', 'double', rest, flags=re.I)
        rest = re.sub('\\bcollate\\s+nocase\\b', '', rest, flags=re.I)
        cols.append(f'{name} {rest}'.strip())
    return (f'{head}{table} ({', '.join(cols)}){tail}', pre)

def translate(sql):
    s = sql
    if _NOOP_PRAGMA.match(s):
        return ([], 'select 1')
    s = re.sub('\\bsqlite_master\\b', _MASTER, s, flags=re.I)
    s = re.sub('^\\s*replace\\s+into\\b', 'insert or replace into', s, flags=re.I)
    s = _outside_strings(s, lambda t: re.sub('(?<![\\w.])like(?=\\s)', 'ilike', t, flags=re.I))
    s = re.sub('\\bas\\s+integer\\s*\\)', 'as bigint)', s, flags=re.I)
    s = re.sub("\\bdate\\(\\s*'now'\\s*\\)", "strftime(current_date, '%Y-%m-%d')", s, flags=re.I)
    s = re.sub('\\biif\\s*\\(', 'if(', s, flags=re.I)
    s = _rewrite_calls(s, 'strftime', lambda a: f'strftime(try_cast({a[1].strip()} as timestamp), {a[0].strip()})' if len(a) == 2 and a[0].strip().startswith("'") else None)
    s = _rewrite_calls(s, 'max', lambda a: f'greatest({','.join(a)})' if len(a) >= 2 else None)
    s = _rewrite_calls(s, 'min', lambda a: f'least({','.join(a)})' if len(a) >= 2 else None)
    s = re.sub("(\\battach\\s+(?:database\\s+)?'[^']+\\.sqlite3?'\\s+as\\s+\\w+)(?!\\s*\\()", '\\1 (type sqlite)', s, flags=re.I)
    pre = []
    if re.match('\\s*create\\s+(?:temp\\w*\\s+)?table\\b', s, re.I):
        s, pre = _create_table(s)
    return (pre, s)

class Cursor:

    def __init__(self, conn):
        self._c = conn
        self._res = None
        self.description = None
        self.rowcount = -1
        self.lastrowid = None

    def _wrap(self, rows):
        if self._c.row_factory is None or not self.description:
            return rows
        names = [d[0] for d in self.description]
        return [Row(r, names) for r in rows]

    def execute(self, sql, params=None):
        self._c._run(self, sql, params)
        return self

    def executemany(self, sql, seq):
        self._c._run_many(self, sql, seq)
        return self

    def fetchone(self):
        if self._res is None:
            return None
        r = self._res.fetchone()
        return self._wrap([r])[0] if r is not None else None

    def fetchall(self):
        return self._wrap(self._res.fetchall()) if self._res is not None else []

    def fetchmany(self, n=1000):
        return self._wrap(self._res.fetchmany(n)) if self._res is not None else []

    def __iter__(self):
        while True:
            rows = self.fetchmany(10000)
            if not rows:
                return
            yield from rows

    def close(self):
        self._res = None

class Connection:

    def __init__(self, path, read_only=False):
        self.path = path
        self.row_factory = None
        self.db = connect_database(own(path), read_only=read_only)
        os.makedirs(TMP, exist_ok=True)
        self.db.execute('SET enable_progress_bar=false')
        self.db.execute('SET integer_division=true')
        self.db.execute('SET autoinstall_known_extensions=false')
        if os.path.exists(REFERENCE_DB) and os.path.abspath(path) != os.path.abspath(REFERENCE_DB):
            self.db.execute(f"attach '{REFERENCE_DB}' as federal_reference (read_only)")
        self._tx = False
        self.read_only = read_only

    def _begin(self, sql):
        if not self.read_only and (not self._tx) and _DML.match(sql):
            self.db.execute('begin transaction')
            self._tx = True

    def _run(self, cur, sql, params):
        pre, s = translate(sql)
        if 'type sqlite' in s.lower():
            self.db.execute('LOAD sqlite_scanner')
        self._begin(s)
        for p in pre:
            self.db.execute(p)
        if isinstance(params, dict):
            s = re.sub('(?<![:\\w]):(\\w+)', '$\\1', s)
        try:
            res = self.db.execute(s, params if params else None) if params else self.db.execute(s)
        except duckdb.BinderException as e:
            s2 = self._replace_on_key(s, e)
            res = self.db.execute(s2, params if params else None) if params else self.db.execute(s2)
        cur._res = res
        cur.description = res.description
        cur.rowcount = -1
        if _DML.match(s) and res.description and (len(res.description) == 1) and (res.description[0][0].lower() == 'count'):
            n = res.fetchone()
            cur.rowcount = n[0] if n else 0
            cur._res = None
        return cur

    def _replace_on_key(self, s, err):
        m = re.match('\\s*insert\\s+or\\s+replace\\s+into\\s+("?[\\w.]+"?)\\s*\\(([^)]*)\\)(.*)$', s, re.I | re.S)
        if 'Conflict target' not in str(err) or not m:
            raise err
        table, cols, rest = (m.group(1).strip('"'), [c.strip().strip('"') for c in m.group(2).split(',')], m.group(3))
        pk = self.db.execute("select constraint_column_names from duckdb_constraints() where table_name = ? and constraint_type = 'PRIMARY KEY'", [table]).fetchone()
        if not pk:
            raise err
        upd = ', '.join((f'"{c}" = excluded."{c}"' for c in cols if c not in pk[0])) or f'"{pk[0][0]}" = excluded."{pk[0][0]}"'
        return f'insert into "{table}" ({', '.join((chr(34) + c + chr(34) for c in cols))}){rest.rstrip().rstrip(';')} on conflict ({', '.join(pk[0])}) do update set {upd}'

    def _run_many(self, cur, sql, seq):
        rows = [tuple(r) for r in seq]
        if not rows:
            cur.rowcount = 0
            return cur
        pre, s = translate(sql)
        self._begin(s)
        for p in pre:
            self.db.execute(p)
        m = re.match('\\s*(insert(?:\\s+or\\s+(?:replace|ignore))?\\s+into\\s+[\\w."]+\\s*(?:\\([^)]*\\))?)\\s*values\\s*\\(([?,\\s]+)\\)\\s*;?\\s*$', s, re.I | re.S)
        if m and len(rows) > 50:
            import pyarrow as pa
            n = len(rows[0])

            def col(i):
                vals = [r[i] for r in rows]
                try:
                    return pa.array(vals)
                except (pa.ArrowInvalid, pa.ArrowTypeError):
                    return pa.array([None if v is None else str(v) for v in vals], type=pa.string())
            batch = pa.table({f'c{i}': col(i) for i in range(n)})
            self.db.register('_many_rows', batch)
            try:
                self.db.execute(f'{m.group(1)} select * from _many_rows')
            finally:
                self.db.unregister('_many_rows')
        else:
            self.db.executemany(s, rows)
        cur.rowcount = len(rows)
        return cur

    def cursor(self):
        return Cursor(self)

    def execute(self, sql, params=None):
        return Cursor(self).execute(sql, params)

    def executemany(self, sql, seq):
        return Cursor(self).executemany(sql, seq)

    def executescript(self, script):
        for stmt in _statements(script):
            self.execute(stmt)
        return Cursor(self)

    def commit(self):
        if self._tx:
            self.db.execute('commit')
            self._tx = False

    def rollback(self):
        if self._tx:
            self.db.execute('rollback')
            self._tx = False

    def close(self):
        try:
            self.commit()
        finally:
            self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, et, ev, tb):
        if et is None:
            self.commit()
        else:
            self.rollback()
        return False

    @property
    def total_changes(self):
        return 0

def _statements(script):
    out, cur, q, i, n = ([], [], None, 0, len(script))
    while i < n:
        ch = script[i]
        if q:
            cur.append(ch)
            if ch == q:
                q = None
            i += 1
        elif ch in '\'"':
            q = ch
            cur.append(ch)
            i += 1
        elif script.startswith('--', i):
            j = script.find('\n', i)
            i = n if j < 0 else j
        elif script.startswith('/*', i):
            j = script.find('*/', i + 2)
            i = n if j < 0 else j + 2
            cur.append(' ')
        elif ch == ';':
            if ''.join(cur).strip():
                out.append(''.join(cur))
            cur = []
            i += 1
        else:
            cur.append(ch)
            i += 1
    if ''.join(cur).strip():
        out.append(''.join(cur))
    return out

def connect(path=None, read_only=False, timeout=None):
    return Connection(str(path or ENFORCEMENT_DB), read_only=read_only)

def rules(read_only=True):
    return Connection(RULES_DB, read_only=read_only)
