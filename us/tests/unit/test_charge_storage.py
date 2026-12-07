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
