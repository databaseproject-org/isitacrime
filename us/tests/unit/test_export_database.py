"""Check export database using example records or a supplied database."""
from us.build.export_database import federal_reserve_url
from us.build.resources import connect


def test_federal_reserve_url_repairs_only_the_malformed_boarddocs_join():
    with connect() as connection:
        actual = connection.execute(f"""
            SELECT {federal_reserve_url('url')}
            FROM (VALUES
                (1, 'frb', 'https://www.federalreserve.govboarddocs/press/test.htm'),
                (2, 'frb', 'https://www.federalreserve.gov/boarddocs/press/test.htm'),
                (3, 'frb', 'https://www.federalreserve.gov/newsevents/'),
                (4, 'other', 'https://www.federalreserve.govboarddocs/press/test.htm'),
                (5, 'frb', NULL)
            ) AS links(position, source_id, url)
            ORDER BY position
        """).fetchall()
    assert actual == [
        ('https://www.federalreserve.gov/boarddocs/press/test.htm',),
        ('https://www.federalreserve.gov/boarddocs/press/test.htm',),
        ('https://www.federalreserve.gov/newsevents/',),
        ('https://www.federalreserve.govboarddocs/press/test.htm',),
        (None,),
    ]


def test_place_contact_filter_keeps_entries_with_rule_items():
    from us.build.privacy import contact_only_places

    with connect() as connection:
        connection.execute("CREATE TABLE places AS SELECT * FROM (VALUES ('directory'), ('rule'), ('other')) t(place_rule_id)")
        connection.execute("CREATE TABLE items AS SELECT 'rule' AS place_rule_id")
        connection.execute("CREATE TABLE contacts AS SELECT * FROM (VALUES ('directory'), ('rule'), ('absent')) t(place_rule_id)")
        assert connection.execute(contact_only_places('places', 'items', 'contacts')).fetchall() == [('directory',)]


def test_place_text_withholds_private_addresses_and_keeps_government_addresses():
    from us.build.privacy import withhold_private_email

    at = '@'
    government_contacts = (f'federal{at}agency.GOV, base{at}unit.mil, '
                           f'state{at}agency.state.ny.us or county{at}place.ca.us')
    inputs = f'Guide: <person+guide{at}example.org>. Mail {government_contacts}. Fake: mail{at}agency.gov.example.'
    expected = f'Guide: <[email withheld]>. Mail {government_contacts}. Fake: [email withheld].'
    assert withhold_private_email(inputs) == expected
    assert withhold_private_email('The normal section title') == 'The normal section title'


def test_read_and_load_identifiers_resolve_and_keep_nulls():
    from us.build.release_lineage import install_id_macros

    with connect() as connection:
        install_id_macros(connection, {'example': 'example-2026-01-01'}, {'tree': 'usc-tree-2026-01-01'})
        assert connection.execute("SELECT public_read_id('example'), public_load_id('tree'), public_load_id(NULL)").fetchone() == (
            'example-2026-01-01', 'usc-tree-2026-01-01', None
        )


def test_legal_reach_reason_keeps_citation():
    from us.build.release_fields import safe_text

    assert safe_text('The statute reaches the rule under 18 U.S.C. 1865.') == (
        'The statute reaches the rule under 18 U.S.C. 1865.'
    )


def test_designation_summary_counts_entries_without_releasing_them():
    from us.build.designation_summary import build_designation_lists

    with connect() as connection:
        connection.execute("ATTACH ':memory:' AS federal_reference")
        connection.execute("ATTACH ':memory:' AS release")
        connection.execute("""
            CREATE TABLE federal_reference.designation_lists AS
            SELECT 'ofac_sdn' AS list_code, 'SDN List' AS list_name, 'Treasury' AS list_publisher,
                   DATE '2026-10-14' AS fetched_date, 'https://sanctionslist.ofac.treas.gov/Home/SdnList' AS list_page_url;
            CREATE TABLE federal_reference.designations AS
            SELECT * FROM (VALUES
              ('ofac_sdn', 'a', 'Individual', ['A','B'], 'Sample Subject'),
              ('ofac_sdn', 'b', 'Individual', ['A','A'], 'Example Subject'),
              ('ofac_sdn', 'c', 'Entity', ['B'], 'Example Organization')
            ) AS entries(list_code,designation_id,entity_type,programs,name);
        """)
        build_designation_lists(connection, 'release')
        types, programs = connection.execute(
            'SELECT entity_type_counts, program_counts FROM release.designation_lists'
        ).fetchone()
        assert types == [{'entity_type': 'Entity', 'n_entries': 1},
                         {'entity_type': 'Individual', 'n_entries': 2}]
        assert programs == [{'program': 'A', 'n_entries': 2}, {'program': 'B', 'n_entries': 2}]
        assert connection.execute('SHOW TABLES FROM release').fetchall() == [('designation_lists',)]
