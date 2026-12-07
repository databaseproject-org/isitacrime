"""Resolve input and output paths for federal source updates."""


from us.build.resources import configured_path, required_path
import os
from pathlib import Path

from us.build import lib

ROOT = lib.ROOT
STAGING_ROOT = lib.STAGING_DIR
STAGING = Path(os.environ.get('RC_INCR_STAGING', STAGING_ROOT / 'change_tracking'))
FINGERPRINTS = STAGING / 'fingerprints.parquet'
AI_CACHE = STAGING / 'ai_cache.parquet'
CORE_STAGING = STAGING_ROOT / 'sections_and_statutes'
PLACES_STAGING = STAGING_ROOT / 'places'
CORRECTIONS_STAGING = STAGING_ROOT / 'corrections'

UPDATE_WORK = configured_path('RC_UPDATE_WORK') or ROOT / 'scratch' / 'incremental'
COLD_STAGE = configured_path('RC_COLD_STAGE')
MAIN_TABLE = configured_path('RC_HISTORICAL_MAIN_TABLE')
REGISTRY = Path(__file__).resolve().parents[1] / 'registry'


def ecfr_raw():
    return required_path('RC_CFR_RAW') / 'ecfr'


def cfr_parse():
    return required_path('RC_CFR_PARSE')


def uslm_xml():
    return required_path('USLM_XML_DIR')


def uslm_parsed():
    return required_path('RC_USLM_PARSED')


def rel(p):
    p = str(p)
    r = str(ROOT) + '/'
    return p[len(r):] if p.startswith(r) else p
