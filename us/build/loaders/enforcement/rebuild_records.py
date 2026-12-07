"""Build agency actions and court charges from staged federal enforcement records."""

import argparse
import os
import subprocess
import sys

from us.build.loaders.enforcement.settings import connect_database, database_path, require_working_root

PACKAGE = 'us.build.loaders.enforcement'

STEPS = (
    ('initialize',),
    ('fjc_charges',),
    ('wyoming_federal_cases',),
    ('opinion_charges',),
    ('justice_releases',),
    ('document_agencies',),
    ('msha',),
    ('epa',),
    ('fmcsa_violations',),
    ('ofac',),
    ('bis',),
    ('cpsc',),
    ('parsed_actions', 'sec', 'aphis', 'cftc', 'fincen', 'cfpb', 'frb', 'occ', 'ftc', 'fda_citations',
     'fda_classifications', 'fda_compliance', 'fda_refusals', 'phmsa_pipeline', 'phmsa_hazmat_penalty'),
    ('cftc_release_types',),
    ('phmsa_pipeline',),
    ('fda_warning_letters',),
    ('fra',),
    ('ferc',),
    ('noaa',),
    ('phmsa_hazmat',),
    ('noaa_earlier_reports',),
    ('coast_guard',),
    ('fsis',),
    ('fmcsa_case_summary',),
    ('osha',),
    ('parsed_actions', 'fdic_orders', 'nrc_prints'),
    ('parsed_actions', 'nrc_adams_search', 'fec_mur', 'tsa_enforcement', 'ed_clery'),
    ('parsed_actions', 'fmcsa_closed_cases'),
    ('clery_citations',),
    ('fec_tsa_clery',),
    ('nhtsa_consent_orders',),
    ('archive_records',),
    ('parsed_actions', 'fcc', 'nrc'),
    ('epa_part_violations', 'parse'),
    ('epa_part_violations', 'load'),
    ('drinking_water',),
    ('wage_and_hour',),
    ('sec_administrative',),
    ('respondent_entities',),
    ('penalty_amounts',),
    ('action_case_links',),
    ('event_groups',),
    ('magistrate_case_links',),
    ('source_register', 'build'),
    ('source_coverage',),
    ('agency_identifiers',),
    ('table_shapes',),
    ('opinions_and_caseload',),
    ('fjc_caseload_corrections',),
    ('record_corrections',),
    ('penalty_deduplication',),
    ('justice_caseload',),
    ('justice_caseload', '--cites'),
    ('settle_citations',),
    ('resolve_citations',),
    ('charge_document_corrections',),
    ('cfr_citation_successors',),
    ('cfr_part_resolutions',),
    ('document_tiers',),
    ('charge_doubts',),
    ('charge_link_levels',),
    ('citation_crosswalks',),
    ('enforcement_views',),
    ('charge_penalty_links',),
    ('charge_branches',),
    ('case_relevance',),
    ('charge_paragraphs',),
    ('rule_enforcement_counts',),
    ('case_count_checks',),
    ('source_register', 'refresh'),
    ('agency_coverage',),
    ('enforcement_benchmarks',),
    ('check_opinion_links',),
    ('enforcement_views',),
    ('table_shapes',),
)

AFTER = {
    'document_agencies': (
        """update charge set case_uid = null, case_link_method = 'future_year_docket_dropped'
           where source = 'fjc_criminal' and case_uid is not null
             and case_uid not in (select case_uid from case_index)""",
    ),
    'nrc': (
        """delete from charge where source in ('agency:fcc', 'agency:nrc') and statute_method = 'no_cite'""",
    ),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--list', action='store_true', help='List the ordered steps.')
    args = parser.parse_args()
    if args.list:
        for step in STEPS:
            print(' '.join(step))
        return
    root = require_working_root()
    component = root / 'US/enforcement/agency_actions'
    for folder in ('work/load_stats', 'out/checks', 'out/read_plan', 'docs/code_maps'):
        (component / folder).mkdir(parents=True, exist_ok=True)
    for step in STEPS:
        module, *arguments = step
        env = dict(os.environ)
        if 'nrc_adams_search' in arguments:
            env['AS_OF'] = '2026-10-27'
        subprocess.run([sys.executable, '-m', f'{PACKAGE}.{module}', *arguments], check=True, env=env)
        statements = AFTER.get(arguments[-1] if arguments else module, ())
        if statements:
            with connect_database(database_path('RC_ENFORCEMENT_DB')) as db:
                for statement in statements:
                    db.execute(statement)


if __name__ == '__main__':
    main()
