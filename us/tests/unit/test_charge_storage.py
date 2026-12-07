"""Check that shared action keys preserve the public charge identifiers."""

from us.build.charge_storage import share_action_keys
from us.build.resources import connect


def test_charge_and_action_identifiers_survive_storage_projection():
    with connect() as connection:
        connection.execute("""
            CREATE TABLE agency_actions AS
            SELECT 'msha:violation:808' AS action_id,
                   'msha' AS source_id, '808' AS source_record_locator
            UNION ALL SELECT 'fixture', 'epa_air', '9';
            CREATE TABLE charges AS
            SELECT 1 AS charge_id,action_id,'document'::VARCHAR AS document_id,'case'::VARCHAR AS case_id
            FROM agency_actions WHERE source_id='msha'
            UNION ALL SELECT 2,'fixture',NULL,NULL
            UNION ALL SELECT 3,NULL,NULL,NULL
        """)
        original = connection.execute('SELECT * FROM charges ORDER BY charge_id').fetchall()
        assert share_action_keys(connection)[:2] == (3,2)
        assert connection.execute('SELECT * FROM charges ORDER BY charge_id').fetchall() == original
        assert connection.execute('SELECT count(action_id) FROM agency_action_records').fetchone() == (2,)


def test_carry_forward_action_numbers():
    with connect(':memory:') as database:
        database.execute('CREATE TABLE previous_actions (action_id VARCHAR, action_number INTEGER)')
        database.execute("INSERT INTO previous_actions VALUES ('kept', 9), ('removed', 28)")
        database.execute('CREATE TABLE agency_actions (action_id VARCHAR, source_id VARCHAR, source_record_locator VARCHAR)')
        database.execute("INSERT INTO agency_actions VALUES ('new-2', 'agency', 'z'), ('kept', 'agency', 'y'), ('new-1', 'agency', 'x')")
        database.execute('CREATE TABLE charges (charge_id INTEGER, action_id VARCHAR, document_id VARCHAR, case_id VARCHAR)')
        database.execute("INSERT INTO charges VALUES (1, 'kept', NULL, NULL), (2, 'new-2', NULL, NULL), (3, NULL, 'doc', 'case')")
        share_action_keys(database, 'previous_actions')
        assert database.execute('SELECT action_id, action_number FROM agency_action_records ORDER BY action_id').fetchall() == [
            ('kept', 9), ('new-1', 29), ('new-2', 30),
        ]
        assert database.execute('SELECT charge_id, action_number FROM charge_records ORDER BY charge_id').fetchall() == [
            (1, 9), (2, 30), (3, None),
        ]
