"""Resolve caller-provided enforcement inputs and working outputs."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root
import os
ROOT = str(working_root())
COMPONENT = f'{ROOT}/US/enforcement/agency_actions'
RAW = os.environ.get('RC_AGENCY_RECORDS') or f'{COMPONENT}/raw'
LOAD_STATS = f'{COMPONENT}/work/load_stats'
LOGS = f'{COMPONENT}/work/logs'
QUERIES = f'{COMPONENT}/work/queries'
DOCS = f'{COMPONENT}/docs'
CODE_MAPS = os.environ.get('RC_CITATION_MAPS') or f'{DOCS}/code_maps'
SCOPING = f'{COMPONENT}/docs/scoping'
OUT = f'{COMPONENT}/out'
SOURCE_REGISTER = f'{COMPONENT}/out/source_register'
READ_PLAN = f'{COMPONENT}/out/read_plan'
CHECKS = os.environ.get('RC_CHECKS_DIR') or f'{COMPONENT}/out/checks'
CASELAW = os.environ.get('RC_CASELAW_INPUTS') or f'{ROOT}/US/enforcement/caselaw'
AGENCY_FACTS = os.environ.get('RC_AGENCY_FACTS') or f'{ROOT}/US/rules/build/staging/agencies'
CASELOAD = os.environ.get('RC_CASELOAD_INPUTS') or f'{ROOT}/US/enforcement/caseload'
CFR_AMENDMENTS = os.environ.get('RC_CFR_AMENDMENTS') or f'{ROOT}/US/rules/cfr/amendments/out'
USLM_XML = os.environ.get('RC_USLM') or f'{ROOT}/US/rules/usc/raw/uslm_xml'
