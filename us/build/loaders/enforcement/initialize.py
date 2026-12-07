"""Initialize the enforcement database from the national federal case index."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, connect_database, require_working_root
import os as _os
_RC_ROOT = str(working_root())
import os as _os
import sys as _sys
from us.build.loaders.enforcement import database as duck
import os
import json
import datetime
from us.build.loaders.enforcement import common as lib

def main():
    if not lib.FOUND or os.path.exists(lib.FOUND):
        raise SystemExit('Set RC_ENFORCEMENT_DB to a new working database path.')
    con = duck.connect(lib.FOUND)
    con.executescript(open(os.path.join(os.path.dirname(__file__), 'schema.sql')).read())
    con.executescript(open(os.path.join(os.path.dirname(__file__), 'schema_msha_epa_fmcsa.sql')).read())
    con.execute('create table build_log (build_number integer, built_at timestamp, what_changed varchar, row_counts json, job varchar, seconds double, details json)')
    con.execute(f"attach '{lib.UNIV}' as u (read_only)")
    con.execute('insert into case_index by name select * from u.case_index')
    con.execute('insert into case_source select * from u.provenance')
    con.execute('insert into case_number_scheme select * from u.numbering')
    con.execute("""insert into civil_cases_us_party select c.*, ci.case_uid from u.civil_us c
  left join case_index ci on ci.court=c.court and ci.office=c.office and ci.case_type='cv' and ci.year=c.docket_year and ci.num=c.num""")
    con.commit()
    con.execute('detach database u')
    import duckdb as _duckdb
    _rules = connect_database(lib.STORE, read_only=True)
    _build = _rules.execute('select built_at from build_log order by build_number desc limit 1').fetchone()
    _rules.close()
    meta = {'built': datetime.datetime.now().isoformat(timespec='seconds'), 'rules_database_read': f'Federal rules snapshot dated {_build[0]:%Y-%m-%d}', 'case_universe_file': 'Federal case index snapshot'}
    con.executemany('insert into database_notes values (?,?)', meta.items())
    con.commit()
    for t in ('case_index', 'case_source', 'case_number_scheme', 'civil_cases_us_party'):
        print(t, con.execute(f'select count(*) from {t}').fetchone()[0])
    print('civil_cases_us_party without case_uid', con.execute('select count(*) from civil_cases_us_party where case_uid is null').fetchone()[0])
if __name__ == '__main__':
    require_working_root()
    main()
