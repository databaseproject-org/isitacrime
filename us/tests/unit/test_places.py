"""Check places using example records or a supplied database."""


import csv
from us.build.resources import connect, configured_path

import duckdb

from us.build import local_rules, place_matching
from us.build.lib import REFERENCE_DB


PLACED = set(place_matching.SINGLE_BASES) | {'read from the source document'}
MULTI = set(place_matching.MULTI_BASES) | {'several places read from the source document', 'parent entry (several places)'}
BASES = PLACED | MULTI | {'no listed place named'}


LOCAL = "load_id like 'local-rules-read%'"


class Skip(Exception):
    pass


def _db():
    if not REFERENCE_DB.exists():
        raise Skip('reference database not built')
    c = connect(str(REFERENCE_DB), read_only=True)
    if not c.execute("select count(*) from duckdb_tables() where table_name = 'place_aliases'").fetchone()[0]:
        raise Skip('supply a reference database with place aliases')
    return c


def test_alias_and_correction_files():
    folder = configured_path('RC_PLACE_LISTS_DIR')
    if folder is None:
        raise Skip('Set RC_PLACE_LISTS_DIR to run this input check')
    p = folder / 'place_aliases.csv'
    if not p.exists():
        raise Skip('place_aliases.csv not built')
    rows = list(csv.DictReader(open(p, encoding='utf-8')))
    keys = [(r['place_id'], r['alias'], r['alias_kind']) for r in rows]
    assert len(keys) == len(set(keys))
    assert all(r['alias'] and r['alias_kind'] and r['source'] for r in rows)
    folder = configured_path('RC_PLACE_LISTS_DIR')
    if folder is None:
        raise Skip('Set RC_PLACE_LISTS_DIR to run this input check')
    for r in csv.DictReader(open(folder / 'place_corrections.csv', encoding='utf-8')):
        assert r['field'] in ('name', 'kind', 'place_type', 'merge_into') and r['new_value'] and r['source'], r

    folder = configured_path('RC_PLACE_LISTS_DIR')
    if folder is None:
        raise Skip('Set RC_PLACE_LISTS_DIR to run this input check')
    f = folder / 'fws_place_corrections.csv'
    if f.exists():
        rows = list(csv.DictReader(open(f, encoding='utf-8')))
        assert all(r['field'] == 'state' and r['source'] and r['old_value'] != r['new_value'] for r in rows)
        assert len({r['place_id'] for r in rows}) == len(rows)


def test_lock_names_skip_reach_endpoints():

    c = connect()
    c.execute('create schema R')
    c.execute("create table R.places as select * from (values ('us:place:x-lock', 'lock'), ('us:place:x-park', 'park')) t(place_id, kind)")
    c.execute("""create table R.place_aliases as select * from (values ('us:place:x-lock', 'Cordell Hull Lock', 'CFR lock name'),
                 ('us:place:x-park', 'Big Bend National Park', 'name')) t(place_id, alias, alias_kind)""")
    m = place_matching.Matcher(c, 'R')
    assert m.places('Safety Zone; Cumberland River, Cordell Hull Lock, Carthage, TN') == {'us:place:x-lock'}
    assert m.places('Regulated Navigation Area; Cordell Hull Lock and Dam to Mile 300') == set()
    assert m.places('Cumberland River from Cordell Hull Lock') == set()
    assert m.places('waters between the Cordell Hull Lock and Old Hickory') == set()
    assert m.places('Big Bend National Park, TX') == {'us:place:x-park'}


def test_every_place_rule_says_how_its_place_was_set():
    c = _db()
    assert c.execute('select count(*) from place_rule_places where place_id not in (select place_id from places)').fetchone()[0] == 0
    bases = dict(c.execute(f"select place_basis, count(*) from place_rules where not ({LOCAL}) group by 1").fetchall())
    assert set(bases) <= BASES, bases
    local = c.execute(f"""select place_basis, min(n), max(n) from (select p.place_basis, (select count(*) from place_rule_places l where l.place_rule_id = p.place_rule_id) n
                          from place_rules p where {LOCAL}) group by 1""").fetchall()
    for b, lo, hi in local:
        assert b in local_rules.LOCAL_BASES, b
        want_lo, want_hi = local_rules.LOCAL_BASES[b]
        assert lo >= want_lo and (want_hi is None or hi <= want_hi), (b, lo, hi)
    assert c.execute(f"select count(*) from (select p.*, (select case when count(*) = 1 then min(l.place_id) end from place_rule_places l where l.place_rule_id = p.place_rule_id) as place_id from place_rules p where not ({LOCAL})) where (place_id is null) = (place_basis in ({', '.join("'" + b.replace("'", "''") + "'" for b in PLACED)}))").fetchone()[0] == 0

    assert c.execute(f"select count(*) from (select p.*, (select case when count(*) = 1 then min(l.place_id) end from place_rule_places l where l.place_rule_id = p.place_rule_id) as place_id from place_rules p where not ({LOCAL})) where source_id = 'nps_compendia' and fetched_date is not null and place_id is null").fetchone()[0] == 0
    assert c.execute('select count(*) from place_rules where source_id is null and read_id is null').fetchone()[0] == 0


def test_folded_duplicates_and_stub_links_resolve():
    c = _db()
    assert c.execute("select count(*) from id_changes where id_kind like 'place_rule%' and old_id in (select place_rule_id from place_rules)").fetchone()[0] == 0
    assert c.execute("select count(*) from id_changes where id_kind = 'place_rule' and new_id not in (select place_rule_id from place_rules)").fetchone()[0] == 0
    assert c.execute('select count(*) from place_rule_types where place_rule_id not in (select place_rule_id from place_rules)').fetchone()[0] == 0
    assert c.execute("select count(*) from activity_matches where place_rule_id not in (select place_rule_id from place_rules)").fetchone()[0] == 0


def test_aliases_and_state_members_resolve():
    c = _db()
    assert c.execute('select count(*) from place_aliases where place_id not in (select place_id from places)').fetchone()[0] == 0
    assert c.execute("select count(*) from (select unnest(member_place_ids) x from places where place_category = 'state') where x not in (select place_id from places)").fetchone()[0] == 0
    assert c.execute("select count(*) from places where name <> trim(regexp_replace(name, '\\s+', ' ', 'g'))").fetchone()[0] == 0


def test_designations_left_place_rules():
    c = _db()
    if not c.execute("select count(*) from duckdb_tables() where table_name = 'designations'").fetchone()[0]:
        raise Skip('no designations table')
    mech = ', '.join(repr(m) for m in place_matching.DESIGNATION_MECHANISMS)
    assert c.execute(f"select count(*) from place_rules where json_extract_string(details, '$.cols.mechanism_id') in ({mech})").fetchone()[0] == 0
    assert c.execute("select count(*) from place_rules where place_rule_id in (select old_id from id_changes where id_kind = 'place_rule to designation')").fetchone()[0] == 0
    assert c.execute('select count(*), count(distinct designation_id) from designations').fetchone() == (25539, 25539)
    assert {r[0] for r in c.execute('select distinct confidence from designation_entities').fetchall()} <= set(place_matching.ENTITY_CONFIDENCE)
    assert c.execute('select count(*) from designation_entities where designation_id not in (select designation_id from designations)').fetchone()[0] == 0


def test_place_rule_places():
    c = _db()
    if not c.execute("select count(*) from duckdb_tables() where table_name = 'place_rule_places'").fetchone()[0]:
        raise Skip('supply a reference database with place-to-rule links')

    assert c.execute('select count(*) from place_rule_places where place_id not in (select place_id from places)').fetchone()[0] == 0
    assert c.execute('select count(*) from place_rule_places where place_rule_id not in (select place_rule_id from place_rules)').fetchone()[0] == 0
    assert c.execute('select count(*) from place_rule_places where link_basis is null or link_source is null').fetchone()[0] == 0

    assert c.execute("""select count(*) from (select p.*, (select case when count(*) = 1 then min(l.place_id) end from place_rule_places l where l.place_rule_id = p.place_rule_id) as place_id from place_rules p) p where place_id is not null and
                        (select count(*) from place_rule_places l where l.place_rule_id = p.place_rule_id) <> 1""").fetchone()[0] == 0
    assert c.execute("""select count(*) from (select p.*, (select case when count(*) = 1 then min(l.place_id) end from place_rule_places l where l.place_rule_id = p.place_rule_id) as place_id from place_rules p) p where place_id is not null and not exists
                        (select 1 from place_rule_places l where l.place_rule_id = p.place_rule_id and l.place_id = p.place_id)""").fetchone()[0] == 0
    assert c.execute("""select count(*) from (select p.*, (select case when count(*) = 1 then min(l.place_id) end from place_rule_places l where l.place_rule_id = p.place_rule_id) as place_id from place_rules p) p where place_id is null and
                        (select count(*) from place_rule_places l where l.place_rule_id = p.place_rule_id) = 1""").fetchone()[0] == 0
    multi = ', '.join("'" + b.replace("'", "''") + "'" for b in MULTI)
    assert c.execute(f"""select count(*) from (select p.*, (select case when count(*) = 1 then min(l.place_id) end from place_rule_places l where l.place_rule_id = p.place_rule_id) as place_id from place_rules p where not ({LOCAL})) p where (place_basis in ({multi})) <>
                        ((select count(*) from place_rule_places l where l.place_rule_id = p.place_rule_id) > 1)""").fetchone()[0] == 0

    assert c.execute("select count(*) from place_rule_places where link_source like 'reviewed links%' and matched_text is null").fetchone()[0] == 0

    assert c.execute(f"select count(*) from (select p.*, (select case when count(*) = 1 then min(l.place_id) end from place_rule_places l where l.place_rule_id = p.place_rule_id) as place_id from place_rules p) where place_basis = 'nationwide' and place_id is distinct from '{place_matching.NATION}'").fetchone()[0] == 0


def test_place_units():
    folder = configured_path('RC_PLACE_LISTS_DIR')
    if folder is None:
        raise Skip('Set RC_PLACE_LISTS_DIR to run this input check')
    p = folder / 'place_units.csv'
    if not p.exists():
        raise Skip('place_units.csv not built')
    rows = list(csv.DictReader(open(p, encoding='utf-8')))
    assert len({r['place_id'] for r in rows}) == len(rows)
    assert all(r['name'] and r['kind'] and r['place_type'] and r['source'] for r in rows)
    assert all(r['source_url'] for r in rows if r['place_id'] != place_matching.NATION)
    c = _db()
    if not c.execute("select count(*) from places where place_id = ?", [place_matching.NATION]).fetchone()[0]:
        raise Skip('supply a reference database with place units')
    got = {r[0] for r in c.execute("select place_id from places where json_extract_string(details, '$.added_as_unit') = 'true'").fetchall()}
    assert got == {r['place_id'] for r in rows}
    assert c.execute("""select count(*) from places where managing_agency_id is not null and managing_agency_id not in (select agency_id from agencies)""").fetchone()[0] == 0

    assert c.execute("select count(*) from (select lower(alias) from place_aliases where alias_kind = 'unit name' group by 1 having count(distinct place_id) > 1)").fetchone()[0] == 0
