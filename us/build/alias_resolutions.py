"""Resolve alternate citations using the supplied rules and enforcement records. Return the matched citations and their basis."""

import unicodedata
from collections import defaultdict


FISCAL_SERVICE_ALIAS_SOURCE = 'eCFR agency list (Treasury, short name)'
FISCAL_SERVICE = 'bureau-of-the-fiscal-service'

AGENCY_EXCLUSIONS = {
    ('forest-service', 'fs'),
    ('copyright-royalty-board', 'loc'),
    ('inspector-general-office-agriculture-department', 'inspector general office of'),
    ('office-of-inspector-general-housing-and-urban-development', 'inspector general office of'),
}


PLACE_EXCLUSIONS = {
    ('us:place:blm-albuquerque-district-office', 'albuquerque district'),
    ('us:place:corps-district-albuquerque-district', 'albuquerque district'),
    ('us:place:fws-arrowwood-national-wildlife-refuge', 'arrowwood'),
    ('us:place:fws-arrowwood-wetland-management-district', 'arrowwood'),
    ('us:place:fws-audubon-national-wildlife-refuge', 'audubon'),
    ('us:place:fws-audubon-wetland-management-district', 'audubon'),
    ('us:place:fws-benton-lake-national-wildlife-refuge', 'benton lake'),
    ('us:place:fws-benton-lake-wetland-management-district', 'benton lake'),
    ('us:place:fws-big-stone-national-wildlife-refuge', 'big stone'),
    ('us:place:fws-big-stone-wetland-management-district', 'big stone'),
    ('us:place:fws-blue-ridge-national-wildlife-refuge', 'blue ridge'),
    ('us:place:nps-blri', 'blue ridge'),
    ('us:place:fws-bowdoin-national-wildlife-refuge', 'bowdoin'),
    ('us:place:fws-bowdoin-wetland-management-district', 'bowdoin'),
    ('us:place:nps-cali', 'california'),
    ('us:place:fws-chase-lake-national-wildlife-refuge', 'chase lake'),
    ('us:place:fws-chase-lake-wetland-management-district', 'chase lake'),
    ('us:place:fws-chickasaw-national-wildlife-refuge', 'chickasaw'),
    ('us:place:nps-chic', 'chickasaw'),
    ('us:place:nps-colm', 'colorado'),
    ('us:place:fws-de-soto-national-wildlife-refuge', 'de soto'),
    ('us:place:nps-deso', 'de soto'),
    ('us:place:fws-guam-national-wildlife-refuge', 'guam'),
    ('us:place:fws-iowa-wetland-management-district', 'iowa'),
    ('us:place:fws-j-clark-salyer-national-wildlife-refuge', 'j clark salyer'),
    ('us:place:fws-j-clark-salyer-wetland-management-district', 'j clark salyer'),
    ('us:place:fws-lake-national-wildlife-refuge', 'lake'),
    ('us:place:fws-lake-andes-national-wildlife-refuge', 'lake andes'),
    ('us:place:fws-lake-andes-wetland-management-district', 'lake andes'),
    ('us:place:fws-lewis-and-clark-national-wildlife-refuge', 'lewis and clark'),
    ('us:place:nps-lecl', 'lewis and clark'),
    ('us:place:nps-lewi', 'lewis and clark'),
    ('us:place:fws-long-lake-national-wildlife-refuge', 'long lake'),
    ('us:place:fws-long-lake-wetland-management-district', 'long lake'),
    ('us:place:fws-lostwood-national-wildlife-refuge', 'lostwood'),
    ('us:place:fws-lostwood-wetland-management-district', 'lostwood'),
    ('us:place:fws-michigan-wetland-management-district', 'michigan'),
    ('us:place:fws-minidoka-national-wildlife-refuge', 'minidoka'),
    ('us:place:nps-miin', 'minidoka'),
    ('us:place:fws-minnesota-valley-national-wildlife-refuge', 'minnesota valley'),
    ('us:place:fws-minnesota-valley-wetland-management-district', 'minnesota valley'),
    ('us:place:state-ms', 'miss'),
    ('us:place:nps-miss', 'mississippi'),
    ('us:place:nps-mnrr', 'missouri'),
    ('us:place:nps-natr', 'natchez trace'),
    ('us:place:nps-natt', 'natchez trace'),
    ('us:place:state-or', 'oreg'),
    ('us:place:nps-oreg', 'oregon'),
    ('us:place:fws-pearl-harbor-national-wildlife-refuge', 'pearl harbor'),
    ('us:place:nps-valr', 'pearl harbor'),
    ('us:place:fws-sand-lake-national-wildlife-refuge', 'sand lake'),
    ('us:place:fws-sand-lake-wetland-management-district', 'sand lake'),
    ('us:place:fws-tennessee-national-wildlife-refuge', 'tennessee'),
    ('us:place:fws-tewaukon-national-wildlife-refuge', 'tewaukon'),
    ('us:place:fws-tewaukon-wetland-management-district', 'tewaukon'),
    ('us:place:fws-theodore-roosevelt-national-wildlife-refuge', 'theodore roosevelt'),
    ('us:place:nps-thro', 'theodore roosevelt'),
    ('us:place:fws-tishomingo-national-fish-hatchery', 'tishomingo'),
    ('us:place:fws-tishomingo-national-wildlife-refuge', 'tishomingo'),
    ('us:place:fws-tule-lake-national-wildlife-refuge', 'tule lake'),
    ('us:place:nps-tule', 'tule lake'),
    ('us:place:fws-valley-city-national-fish-hatchery', 'valley city'),
    ('us:place:fws-valley-city-wetland-management-district', 'valley city'),
    ('us:place:fws-waubay-national-wildlife-refuge', 'waubay'),
    ('us:place:fws-waubay-wetland-management-district', 'waubay'),
}


PLACE_REPLACEMENTS = {
    ('us:place:state-ms', 'miss'): ('Mississippi Sound, Miss.', 'other name'),
}


def normalize(alias):
    value = unicodedata.normalize('NFKC', alias).casefold().replace('&', ' and ').replace('+', ' plus ')
    return ' '.join(''.join(char if char.isalnum() else ' ' for char in value).split())


def agency_aliases(rows):
    for agency_id, alias, source in rows:
        key = agency_id, normalize(alias)
        if key in AGENCY_EXCLUSIONS:
            continue
        if key == (FISCAL_SERVICE, 'fs'):
            source = FISCAL_SERVICE_ALIAS_SOURCE
        yield agency_id, alias, source


def place_aliases(rows):
    seen = set()
    for place_id, alias, kind, source in rows:
        key = place_id, normalize(alias)
        if key in PLACE_EXCLUSIONS:
            if key not in PLACE_REPLACEMENTS:
                continue
            alias, kind = PLACE_REPLACEMENTS[key]
        identity = place_id, alias, kind
        if identity not in seen:
            seen.add(identity)
            yield place_id, alias, kind, source


def collisions(aliases, names):

    names_by_alias = defaultdict(set)
    for entity_id, name in names:
        names_by_alias[normalize(name)].add(entity_id)
    by_alias = defaultdict(set)
    for entity_id, alias in aliases:
        by_alias[normalize(alias)].add(entity_id)
    return {
        alias: sorted(ids | names_by_alias[alias])
        for alias, ids in by_alias.items()
        if len(ids | names_by_alias[alias]) > 1
    }


def check(con, schema):
    for kind, entities, name in (
        ('agency', 'agencies', 'agency_name'),
        ('place', 'places', 'name'),
    ):
        aliases = con.execute(f'select {kind}_id, alias from {schema}.{kind}_aliases').fetchall()
        names = con.execute(f'select {kind}_id, {name} from {schema}.{entities}').fetchall()
        bad = collisions(aliases, names)
        if bad:
            raise ValueError(f'{kind} alias collisions: {bad}')
