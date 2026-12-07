"""Check reference records for missing or inconsistent identifiers and relationships."""


from us.build.resources import required_path
import csv
import json
import os
from pathlib import Path

from us.build.lib import ROOT

FILES = ('standard_access_checks.csv', 'standard_prices.csv', 'incorporation_checks.csv')
PRICE_READ = 'standard-prices-2026-11-25'
CHECK_READ = 'incorporation-check-2026-11-25'
TABLES = ('standard_access_checks', 'standard_prices', 'standard_incorporation_checks')
ACCESS = ('confirmed_paid', 'confirmed_free', 'not_confirmed')
READS = [
    {'read_id': PRICE_READ, 'what_it_read': "the publisher's own web page of each of the 50 standards incorporated by the most crime rules: the "
     'list price, the edition priced and whether it is the incorporated edition, or why no price could be read; publisher sites only, no '
     'sign-ups, logins or purchases', 'model': 'Claude Sonnet (version not recorded)', 'interface': None,
     'effort': 'not recorded', 'read_date': '2026-11-25', 'prompt_file': 'not recorded',
     'pack_builder': 'inputs not included in this release', 'scope': '50 standards',
     'answers_file': 'standard_prices.csv', 'grade_files': None,
     'grade_results': 'not graded; every price row carries the URL it was read from and the printed words',
     'notes': 'ASME member prices and NFPA prices come from the publisher records.'},
    {'read_id': CHECK_READ, 'what_it_read': '30 incorporation links on crime rules drawn at random (seed 20261125): does the regulation '
     'require, adopt or apply the named standard, and is it mandatory, optional or informational', 'model':
     'two Claude Sonnet keyers (blind), Claude Opus on splits (version not recorded)', 'interface': None, 'effort': 'not recorded',
     'read_date': '2026-11-25', 'prompt_file': 'inputs not included in this release',
     'pack_builder': 'inputs not included in this release', 'scope': '30 links of the 6,080 on crime rules as of 11/24/26',
     'answers_file': 'incorporation_checks.csv', 'grade_files': None,
     'grade_results': 'The initial answers agreed on 27 of 30 links. A further reading settled the other three.', 'notes': None},
]


def _rows(name):
    with open(required_path('RC_STANDARDS_DIR') / name, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def _n(v):
    return v if v not in ('', None) else None


def load(con, R):

    acc = _rows('standard_access_checks.csv')
    bad = [r for r in acc if r['access_status'] not in ACCESS]
    if bad:
        raise SystemExit(f'standard_access_checks: access_status outside {ACCESS}: {bad[:3]}')
    con.execute(f"""create or replace table {R}.standard_access_checks (standard_id varchar primary key, access_status varchar, status_basis varchar,
                    source_url varchar, checked_date date, provenance_kind varchar, read_id varchar, load_id varchar)""")
    con.executemany(f"insert into {R}.standard_access_checks values (?, ?, ?, ?, ?, ?, ?, ?)",
                    [[r['standard_id'], r['access_status'], r['status_basis'], _n(r['source_url']), _n(r['checked_date']),
                      'model read' if _n(r['read_id']) else 'script', _n(r['read_id']), None if _n(r['read_id']) else 'standard-lists']
                     for r in acc])
    pr = _rows('standard_prices.csv')
    con.execute(f"""create or replace table {R}.standard_prices (standard_id varchar primary key, read_status varchar, price_usd double,
                    price_kind varchar, edition_priced varchar, is_incorporated_edition boolean, format varchar, source_url varchar,
                    read_date date, price_quote varchar, note varchar, provenance_kind varchar, read_id varchar)""")
    con.executemany(f"insert into {R}.standard_prices values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [[r['standard_id'], r['read_status'], float(r['price_usd']) if _n(r['price_usd']) else None, _n(r['price_kind']),
                      _n(r['edition_priced']), {'True': True, 'False': False}.get(r['is_incorporated_edition']), _n(r['format']),
                      _n(r['source_url']), r['read_date'], _n(r['price_quote']), _n(r['note']), 'model read', r['read_id']] for r in pr])
    ch = _rows('incorporation_checks.csv')
    con.execute(f"""create or replace table {R}.standard_incorporation_checks (cfr_section_id varchar, standard_id varchar, link_routes varchar[],
                    is_incorporated boolean, binding varchar, quote varchar, key_basis varchar, provenance_kind varchar, read_id varchar,
                    primary key (cfr_section_id, standard_id))""")
    con.executemany(f"insert into {R}.standard_incorporation_checks values (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [[r['cfr_section_id'], r['standard_id'], json.loads(r['link_routes']), {'yes': True, 'no': False}.get(r['incorporates']), _n(r['binding']),
                      _n(r['quote']), r['key_basis'], 'model read', r['read_id']] for r in ch])
    return {t: con.execute(f'select count(*) from {R}.{t}').fetchone()[0] for t in TABLES}


def resolve(path):

    folder = os.environ.get('RC_STANDARDS_DIR')
    if folder and Path(path).name in FILES:
        return str(Path(folder) / Path(path).name)
    return path


def files():
    return [required_path('RC_STANDARDS_DIR') / f for f in FILES]
