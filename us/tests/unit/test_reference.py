"""Check reference using example records or a supplied database."""


import duckdb
from us.build.resources import connect

from us.build import plain_values, reference
from us.build.lib import ENFORCEMENT_DB, REFERENCE_DB, RULES_DB, TMP


class Skip(Exception):
    pass


def _con(path):
    if not path.exists() or not REFERENCE_DB.exists():
        raise Skip(f'{path.name} not built')
    c = connect(str(path), read_only=True)
    c.execute(f"SET temp_directory='{TMP}'")
    if path != REFERENCE_DB:
        reference.attach(c)
    return c


def test_reference_lists_hold_the_rows_they_replaced():
    c = _con(REFERENCE_DB)


    n = dict(c.execute("""select 'places', count(*) from places where json_extract_string(details, '$.added_from_official_list') is null
                          and json_extract_string(details, '$.added_as_unit') is null union all select 'place_rules', count(*) from place_rules
                          union all select 'restriction_types', count(*) from restriction_types union all select 'activities', count(*) from activities
                          union all select 'agencies_of_the_agency_table', count(*) from agencies where in_agency_table_build""").fetchall())
    assert n == {'places': 1125, 'place_rules': 76099, 'restriction_types': 3983, 'activities': 100, 'agencies_of_the_agency_table': 298}, n


def test_agency_chain_and_parents_resolve():
    c = _con(REFERENCE_DB)
    assert c.execute("select count(*) from agencies where parent_agency_id is not null and parent_agency_id not in (select agency_id from agencies)").fetchone()[0] == 0
    assert c.execute("select count(*) from agency_parents where agency_id not in (select agency_id from agencies)").fetchone()[0] == 0
    assert c.execute("select count(*) from agency_aliases where agency_id not in (select agency_id from agencies)").fetchone()[0] == 0
    assert c.execute("select count(*) from cfr_chapter_agencies where agency_id not in (select agency_id from agencies)").fetchone()[0] == 0
    assert c.execute("select count(*) from agencies where chain[1] <> agency_id or len(chain) <> level").fetchone()[0] == 0


def test_no_orphan_place_ids():
    c = _con(REFERENCE_DB)
    assert c.execute("select count(*) from place_rule_places where place_id not in (select place_id from places)").fetchone()[0] == 0
    assert c.execute("select count(*) from place_rule_types where place_rule_id not in (select place_rule_id from place_rules)").fetchone()[0] == 0
    assert c.execute("select count(*) from place_rule_types where restriction_type_id not in (select restriction_type_id from restriction_types)").fetchone()[0] == 0
    assert c.execute("select count(*) from activity_matches where activity_id not in (select activity_id from activities)").fetchone()[0] == 0
    assert c.execute("select count(*) from places where managing_agency_id is not null and managing_agency_id not in (select agency_id from agencies)").fetchone()[0] == 0


def test_rules_ids_resolve_in_the_reference_database():
    c = _con(RULES_DB)
    R = reference.ALIAS
    assert c.execute(f"select count(*) from nodes where kind in ('agency', 'place', 'place_entry', 'restriction_type', 'activity')").fetchone()[0] == 0

    assert c.execute("select count(*) from edges where not (starts_with(src, 'us:cfr:') or starts_with(src, 'us:usc:')) "
                     "or not (starts_with(dst, 'us:cfr:') or starts_with(dst, 'us:usc:'))").fetchone()[0] == 0
    key = 'place_rule_id' if c.execute(f"select count(*) from duckdb_columns() where database_name = '{R}' and table_name = 'place_rules' and column_name = 'place_rule_id'").fetchone()[0] else 'entry_id'
    for q in (f"select count(*) from section_agencies where agency_id not in (select agency_id from {R}.agencies)",
              f"select count(*) from place_rule_sections where place_rule_id not in (select {key} from {R}.place_rules)",
              f"select count(*) from restriction_type_sections where restriction_type_id not in (select restriction_type_id from {R}.restriction_types)",
              f"select count(*) from fingerprints where place_rule_id not in (select {key} from {R}.place_rules)"):
        assert c.execute(q).fetchone()[0] == 0, q

    assert not c.execute("select count(*) from duckdb_views() where database_name = current_database() and view_name in "
                         "('agency', 'agency_alias', 'cfr_chapter_agency', 'agency_parent_link', 'agency_site_entry')").fetchone()[0]
    flag = next(x for x in ('is_in_rules_database', 'in_rules_database') if c.execute(
        f"select count(*) from duckdb_columns() where database_name = '{R}' and table_name = 'cfr_chapter_agencies' and column_name = '{x}'").fetchone()[0])
    assert c.execute(f"select count(*) from {R}.cfr_chapter_agencies where {flag}").fetchone()[0] == 487


def test_enforcement_agency_views_and_ids():
    c = _con(ENFORCEMENT_DB)
    R = reference.ALIAS


    assert c.execute("select count(*) from agencies").fetchone()[0] == c.execute(f"select count(*) from {R}.agencies").fetchone()[0]
    assert c.execute("select count(*) from agencies where in_agency_table_build").fetchone()[0] == 298
    assert c.execute("select count(*) from agency_aliases").fetchone()[0] == c.execute(f"select count(*) from {R}.agency_aliases").fetchone()[0]
    for v in ('agency_parent_links', 'cfr_chapter_agencies'):
        assert c.execute(f"select count(*) from {v}").fetchone()[0] == c.execute(f"select count(*) from {R}.{v}").fetchone()[0], v
    assert c.execute(f"select count(*) from agency_actions where agency_id is not null and agency_id not in (select agency_id from {R}.agencies)").fetchone()[0] == 0
    cols = {r[0] for r in c.execute("select column_name from duckdb_columns() where table_name = 'agency_actions' and database_name = current_database()").fetchall()}
    assert 'agency' not in cols and 'source_id' in cols

    assert not c.execute(f"select count(*) from duckdb_views() where database_name = '{R}' and view_name in "
                         "('agency', 'agency_alias', 'agency_parent_link', 'cfr_chapter_agency', 'agency_site_entry', 'agency_hierarchy', "
                         "'agency_merges', 'designation_entity')").fetchone()[0]


def test_no_version_codes_in_code_columns():
    for path in (RULES_DB, REFERENCE_DB):
        c = _con(path)
        assert plain_values.check(c) == [], path.name
