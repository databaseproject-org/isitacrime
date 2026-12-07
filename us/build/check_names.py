"""Check the filenames in a download and print any naming violations."""

import argparse
import os
from pathlib import Path

from us.build.export_database import SOURCE_FILES
from us.build.standards_check import Check, qi, sq
from us.build.validate_export import database_file, inventory

CLASSES = {'name_outside_dictionary', 'version_label'}


def check(repository, export, working_root):
    scratch = Path(os.environ.get('TMPDIR') or working_root / 'scratch').resolve()
    audit = Check(dbs={}, root=repository, tmp=scratch, log=False)
    try:
        files = inventory(export)
        for filename in SOURCE_FILES:
            database = filename.removeprefix('federal_')
            with database_file(export, filename, files, scratch) as (path, _):
                audit.q(f'ATTACH {sq(path)} AS source (READ_ONLY)')
                audit.q(f"ATTACH ':memory:' AS {qi(database)}")
                for (table,) in audit.q('SHOW TABLES FROM source'):
                    audit.q(f'CREATE TABLE {qi(database)}.{qi(table)} AS SELECT * FROM source.{qi(table)} LIMIT 1000')
                    columns = {r[0]: r[1] for r in audit.q(f'DESCRIBE source.{qi(table)}')}
                    audit._profile_table(database, table, columns)
                audit.q('DETACH source')
        audit.check_types()
        audit.check_names()
        audit.check_version_values()
        audit.check_tree()
        return [row for row in audit.rows if row['class'] in CLASSES]
    finally:
        audit.con.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--export', type=Path, required=True)
    args = parser.parse_args()
    root = Path(os.environ.get('RC_ROOT', Path.cwd())).resolve()
    repository = Path(__file__).resolve().parents[2]
    findings = check(repository, args.export.resolve(), root)
    for row in findings:
        print(row['class'], row['store'], row['table_name'], row['column_name'], row['detail'], sep='\t')
    print(f'{len(findings)} version-label and naming-dictionary findings')
    return bool(findings)


if __name__ == '__main__':
    raise SystemExit(main())
