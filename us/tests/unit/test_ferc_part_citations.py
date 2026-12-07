"""Check that complete and incomplete Commission citations are distinguished in the export."""

from us.build.export_database import check_ferc_part_citations
from us.build.resources import connect


def check_citation(value, complete):
    with connect(':memory:') as database:
        database.execute('CREATE TABLE charges (charge_id INTEGER, source_id VARCHAR)')
        database.execute('CREATE TABLE ferc_cite_bases (cite_text VARCHAR)')
        database.execute('INSERT INTO ferc_cite_bases VALUES (?)', [value])
        catalog = database.execute('SELECT current_database()').fetchone()[0]
        try:
            check_ferc_part_citations(database, catalog)
        except ValueError as error:
            assert not complete and str(error).startswith('ferc_cite_bases:'), (value, error)
        else:
            assert complete, value
        assert database.execute('SELECT cite_text FROM ferc_cite_bases').fetchone()[0] == value


def test_complete_part_citations():
    for abbreviation in ('CFR', 'C.F.R.', 'C F R', 'C. F. R.'):
        for space in (' ', '\u00a0', '\u202f', '\u2003', '\t', '\n'):
            check_citation(f'18{space}{abbreviation}{space}Part{space}35', complete=True)
    check_citation('18 C\u00a0F\u202fR Part\u200935', complete=True)


def test_incomplete_part_citations():
    for abbreviation in ('CFR', 'C.F.R.', 'C F R', 'C. F. R.'):
        for space in (' ', '\u00a0', '\u202f', '\u2003', '\t', '\n'):
            check_citation(f'18{space}{abbreviation}{space}Part', complete=False)
    check_citation('18 C\u00a0F\u202fR Part', complete=False)


def test_missing_part_beside_complete_citation():
    with connect(':memory:') as database:
        database.execute('CREATE TABLE charges (charge_id INTEGER, source_id VARCHAR, cites VARCHAR[])')
        database.execute('INSERT INTO charges VALUES (1, ?, ?)',
                         ['ferc', ['18 CFR Part 35', 'See 18 C F R\u00a0Part.']])
        catalog = database.execute('SELECT current_database()').fetchone()[0]
        try:
            check_ferc_part_citations(database, catalog)
        except ValueError as error:
            assert str(error).startswith('charges:'), error
        else:
            raise AssertionError('The incomplete citation inside the list passed.')
