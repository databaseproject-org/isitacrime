"""Load optional tabulations of public workbooks and archived agency reports."""

import csv

from us.build.loaders.enforcement import common as lib
from us.build.loaders.enforcement.settings import require_working_root
from us.build.resources import configured_path


def rows(path):
    with path.open(newline='', encoding='utf-8-sig') as handle:
        return list(csv.DictReader(handle, delimiter='\t' if path.suffix == '.tsv' else ','))


def n(value, convert=float):
    return convert(value) if value not in (None, '') else None


def load_closed_cases(con, records):
    con.execute('''CREATE OR REPLACE TABLE fmcsa_case(
        action_id TEXT, fiscal_year INTEGER, case_number TEXT, dot_number TEXT,
        carrier TEXT, city TEXT, state TEXT, country TEXT, close_date TEXT, subject_type TEXT,
        settled_usd REAL, sections_as_printed TEXT, n_sections INTEGER, n_cfr_cites INTEGER,
        n_other_cites INTEGER, invalid_dot_flag INTEGER, workbook TEXT, sheet_row INTEGER)''')
    if records:
        con.executemany('INSERT INTO fmcsa_case VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', [
            (r['action_id'], int(r['fiscal_year']), r['case_number'], r['dot_number'] or None,
             r['carrier'], r['city'], r['state'], r['country'], r['close_date'], r['subject_type'],
             n(r['settled_usd']), r['sections_as_printed'], int(r['n_sections']), int(r['n_cfr_cites']),
             int(r['n_other_cites']), n(r['invalid_dot_flag'], int), r['workbook'], int(r['sheet_row']))
            for r in records
        ])


def load_archived_editions(con, records):
    con.execute('''CREATE OR REPLACE TABLE archive_file(
        series TEXT, local_file TEXT, original_url TEXT, capture_timestamp TEXT,
        archive_url TEXT, sha256 TEXT, bytes INTEGER, loaded TEXT)''')
    if records:
        con.executemany('INSERT INTO archive_file VALUES (?,?,?,?,?,?,?,?)', [
            (r['series'], r['edition'], r['original_url'], r['capture_timestamp'],
             r['archive_url'], r['sha256'], int(r['bytes']),
             {'true': 'yes', 'false': 'held', '': None}[r['is_loaded'].strip().lower()])
            for r in records
        ])


def main():
    closed_cases = configured_path('RC_FMCSA_CASES')
    archive_index = configured_path('RC_ENFORCEMENT_ARCHIVE_INDEX')
    if closed_cases is None and archive_index is None:
        print('No public workbook tabulation or archived edition index supplied.')
        return
    with lib.found().db as con:
        con.execute('BEGIN TRANSACTION')
        if closed_cases is not None:
            records = rows(closed_cases)
            load_closed_cases(con, records)
            print(f'{len(records)} closed case records')
        if archive_index is not None:
            records = rows(archive_index)
            load_archived_editions(con, records)
            print(f'{len(records)} archived report editions')
        con.commit()


if __name__ == '__main__':
    require_working_root()
    main()
