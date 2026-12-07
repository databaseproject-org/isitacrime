"""Keep both the source action identifiers and numeric join keys local to one download."""

from us.build.release_lineage import quote


def charge_links(connection):
    return connection.execute('''
        SELECT count(*),count(action_id),count(document_id),count(case_id),
               bit_xor(hash(charge_id,action_id,document_id,case_id))
        FROM charges
    ''').fetchone()


def share_action_keys(connection):
    columns = [row[0] for row in connection.execute('DESCRIBE charges').fetchall()]
    before = charge_links(connection)
    action_columns = [row[0] for row in connection.execute('DESCRIBE agency_actions').fetchall()]
    action_before = connection.execute('SELECT count(*),bit_xor(hash(action_id,source_id,source_record_locator)) FROM agency_actions').fetchone()
    connection.execute('BEGIN')
    try:
        connection.execute('ALTER TABLE agency_actions ADD COLUMN action_number INTEGER')
        connection.execute('UPDATE agency_actions SET action_number=CAST(rowid+1 AS INTEGER)')
        connection.execute('''
            CREATE TABLE charge_records AS
            SELECT c.* EXCLUDE (action_id), a.action_number, c.action_id
            FROM charges c LEFT JOIN agency_actions a USING (action_id)
        ''')
        connection.execute('DROP TABLE charges')
        charge_projection = ', '.join(quote(col) for col in columns)
        connection.execute(f'''
            CREATE VIEW charges AS
            SELECT {charge_projection}
            FROM charge_records
        ''')
        connection.execute('ALTER TABLE agency_actions RENAME TO agency_action_records')
        projected = ', '.join(quote(col) for col in action_columns + ['action_number'])
        connection.execute(f'CREATE VIEW agency_actions AS SELECT {projected} FROM agency_action_records')
        action_after=connection.execute('SELECT count(*),bit_xor(hash(action_id,source_id,source_record_locator)) FROM agency_actions').fetchone()
        after=charge_links(connection)
        if before!=after or action_before!=action_after:
            raise ValueError('The shared record identifiers changed actions or charge links.')
        connection.execute('COMMIT')
    except Exception:
        connection.execute('ROLLBACK')
        raise
    return after
