"""Correct caseload statistics for Federal Judicial Center statute codes."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import require_working_root
import json
import os
import sys
from us.build.loaders.enforcement import database as duck
HERE = os.path.dirname(os.path.abspath(__file__))

def main():
    FIX = json.load(open(required_path('RC_FJC_CODE_CORRECTIONS'), encoding='utf-8'))
    con = duck.connect()
    moved = {}
    for f in FIX:
        a, b = (f['from_statute_id'], f['to_statute_id'])
        n = con.execute("select count(*), coalesce(sum(value), 0) from statute_caseloads where source_id = 'fjc_criminal' and statute_id = ? and measure = 'charged'", [a]).fetchone()
        rows = con.execute("select count(*) from statute_caseloads where source_id = 'fjc_criminal' and statute_id = ?", [a]).fetchone()[0]
        if rows == 0:
            moved[a] = {'to': b, 'rows': 0, 'charged': 0}
            continue
        con.execute("""create or replace temp table mv as
        select ? as statute_id, source_id, measure, fiscal_year, sum(value) as value,
               max(case when statute_id = ? then statute_printed end) as statute_printed
        from statute_caseloads where source_id = 'fjc_criminal' and statute_id in (?, ?) group by source_id, measure, fiscal_year""", [b, b, a, b])
        con.execute("delete from statute_caseloads where source_id = 'fjc_criminal' and statute_id in (?, ?)", [a, b])
        cols = [r[0] for r in con.execute("select column_name from duckdb_columns() where table_name = 'statute_caseloads' and database_name = current_database() order by column_index").fetchall()]
        sel = ', '.join(cols)
        con.execute(f'insert into statute_caseloads ({', '.join(cols)}) select {sel} from mv')
        con.commit()
        moved[a] = {'to': b, 'rows': rows, 'charged': n[1], 'strings': f['strings']}
    con.close()
    print(json.dumps({'step': '97c_fjc_code_map_fix', 'moved': moved}, indent=1, default=float))
    sys.exit(0)
if __name__ == '__main__':
    require_working_root()
    main()
