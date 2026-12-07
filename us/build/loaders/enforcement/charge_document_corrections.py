"""Apply statute citation corrections keyed to source records."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import require_working_root
import json
import os
import sys
from us.build.loaders.enforcement import database as duck
HERE = os.path.dirname(os.path.abspath(__file__))

def main():
    FIX = json.load(open(required_path('RC_CHARGE_CORRECTIONS'), encoding='utf-8'))
    con = duck.connect()
    cols = {r[0] for r in con.execute("select column_name from duckdb_columns() where table_name = 'charges' and database_name = current_database()").fetchall()}
    done, missing = ([], [])
    for f in FIX:
        key = [f['source_id'], f['source_record_id'], f['seq'], f['statute_printed']]
        ids = [r[0] for r in con.execute('select charge_id from charges where source_id = ? and source_record_id = ? and seq = ? and statute_printed = ?', key).fetchall()]
        if not ids:
            missing.append(key)
            continue
        sets = {k: v for k, v in f['set'].items() if k in cols}
        assert len(sets) == len(f['set']), set(f['set']) - cols
        con.execute(f'update charges set {', '.join((k + ' = ?' for k in sets))} where list_contains(?, charge_id)', list(sets.values()) + [ids])
        done.append({'row': key, 'charge_ids': ids, 'set': sets})
    print(json.dumps({'step': '07g_charge_document_corrections', 'corrected': done, 'not_found': missing}, indent=1))
    sys.exit(1 if missing else 0)
if __name__ == '__main__':
    require_working_root()
    main()
