"""Check alias resolutions using example records or a supplied database."""
from us.build import alias_resolutions as aliases


def test_agency_abbreviations_keep_the_right_scope():
    rows = [
        ('forest-service', 'FS', 'eCFR'),
        ('bureau-of-the-fiscal-service', 'FS', 'eCFR'),
        ('library-of-congress', 'LOC', 'eCFR'),
        ('copyright-royalty-board', 'LOC', 'Federal Register'),
        ('inspector-general-office-agriculture-department', 'Inspector General, Office of', 'eCFR'),
        ('inspector-general-office-agriculture-department', 'Office of Inspector General, Department of Agriculture', 'eCFR'),
    ]
    assert list(aliases.agency_aliases(rows)) == [
        ('bureau-of-the-fiscal-service', 'FS', aliases.FISCAL_SERVICE_ALIAS_SOURCE),
        rows[2], rows[5],
    ]


def test_place_abbreviation_keeps_unit_code_and_qualified_state():
    rows = [
        ('us:place:nps-miss', 'MISS', 'NPS unit code', 'Park Service'),
        ('us:place:state-ms', 'Miss.', 'older abbreviation', 'CFR heading'),
        ('us:place:state-ms', 'Mississippi', 'state name', 'official list'),
        ('us:place:nps-miss', 'Mississippi', 'short name', 'Park Service'),
    ]
    assert list(aliases.place_aliases(rows)) == [
        rows[0], ('us:place:state-ms', 'Mississippi Sound, Miss.', 'other name', 'CFR heading'), rows[2],
    ]


def test_collisions_compare_aliases_with_official_names():
    assert aliases.collisions(
        [('trail', 'Vellin & Draik'), ('park', 'Vellin and Draik'), ('other', 'Île')],
        [('refuge', 'Vellin and Draik'), ('unrelated', 'Ile')],
    ) == {'vellin and draik': ['park', 'refuge', 'trail']}
