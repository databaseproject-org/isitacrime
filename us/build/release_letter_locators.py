"""Link warning letters to their row in the dated Food and Drug Administration listing."""

from csv import DictReader


def install_letter_locators(connection, listing):
    if not listing.is_file():
        raise ValueError('Supply the warning letter locators for the snapshot.')
    connection.execute('''
        CREATE TEMP TABLE warning_letter_locators (
            letter_id BIGINT PRIMARY KEY,
            source_digest VARCHAR NOT NULL,
            report_row BIGINT UNIQUE NOT NULL CHECK (report_row > 1)
        )
    ''')
    with listing.open(newline='') as handle:
        rows = [
            (row['letter_id'], row['source_digest'], row['report_row'])
            for row in DictReader(handle, delimiter='\t')
        ]
    connection.executemany('INSERT INTO warning_letter_locators VALUES (?, ?, ?)', rows)
    bad = connection.execute('''
        SELECT count(*)
        FROM federal_enforcement.fda_warning_letters l
        FULL JOIN warning_letter_locators r USING (letter_id)
        WHERE l.letter_id IS NULL OR r.letter_id IS NULL
            OR sha256(l.letter_key_printed) IS DISTINCT FROM r.source_digest
    ''').fetchone()[0]
    if bad:
        raise ValueError(f'The warning letter locators differ from {bad:,} snapshot records.')
