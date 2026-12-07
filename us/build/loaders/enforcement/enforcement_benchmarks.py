"""Compare enforcement counts with published agency and court totals."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, connect_database, database_path, require_working_root
from us.build.atomic import own
from us.build.release_fields import (
    benchmark_match_why, benchmark_source_url, benchmark_table_or_page, benchmark_unit_notes,
)
import argparse
import json
import os
import sys
from pathlib import Path
import duckdb
ROOT = str(working_root())
HERE = Path(__file__).resolve().parent
DB = database_path('RC_ENFORCEMENT_DB')
REF = database_path('RC_REFERENCE_DB')
from us.build.loaders.enforcement import paths as paths
ROWS = Path(paths.COMPONENT) / 'work' / 'coverage_benchmarks' / 'benchmark_rows.jsonl'
COURTS = 'administrative-office-of-united-states-courts'

def d(col):
    return col

def fy(col):
    return f'(year({d(col)}) + case when month({d(col)}) >= 10 then 1 else 0 end)'

def cy(col):
    return f'year({d(col)})'

def aa(agency, where='1=1', year=None, count='count(*)'):
    year = year or fy('opened_date')
    return f"select {year} as fy, {count} as n from tiered_agency_actions where agency_id = '{agency}' and {where} group by 1"
SEC_ID = 'securities-and-exchange-commission'
SEC_LR = aa(SEC_ID, "action_id like 'sec:lr:%'")

def sec_ap(cat=None):
    cond = f" and p.sec_category = '{cat}'" if cat else ''
    return f"select {fy('a.opened_date')} as fy, count(*) as n from agency_actions a join sec_admin_proceedings p on p.action_id = a.action_id where a.agency_id = '{SEC_ID}' and a.action_id like 'sec:ap:%'{cond} group by 1"
SEC_STANDALONE = f'select fy, sum(n) as n from ({SEC_LR} union all {sec_ap('standalone')}) group by 1'
SEC_TOTAL = f'select fy, sum(n) as n from ({SEC_LR} union all {sec_ap()}) group by 1'
CASES_CR = "select docket_year as fy, count(*) as n from cases where case_type = 'cr' group by 1"
CASES_CR_CHARGED = "select ci.docket_year as fy, count(distinct ci.case_id) as n from cases ci where ci.case_type = 'cr' and exists (select 1 from charges c where c.case_id = ci.case_id) group by 1"
DEFENDANTS_CR = "select ci.docket_year as fy, count(distinct c.party_key) as n from charges c join cases ci using (case_id) where ci.case_type = 'cr' and c.source_id = 'fjc_criminal' group by 1"
PO = "select docket_year as fy, count(*) as n from cases where case_type = 'po' group by 1"
PO_CHARGED = "select ci.docket_year as fy, count(distinct ci.case_id) as n from cases ci where ci.case_type = 'po' and exists (select 1 from charges c where c.case_id = ci.case_id) group by 1"
MJ_CHARGED = "select ci.docket_year as fy, count(distinct ci.case_id) as n from cases ci where ci.case_type = 'mj' and exists (select 1 from charges c where c.case_id = ci.case_id) group by 1"
TAX_CASES = "select ci.docket_year as fy, count(distinct ci.case_id) as n from charges c join cases ci using (case_id) where c.statute_id like 'us:usc:26:%' and try_cast(split_part(c.statute_id, ':', 4) as integer) between 7201 and 7217 group by 1"
ICIS = "dataset like 'ICIS-FE%'"
MATCHES = [
    (COURTS, 'criminal cases commenced (filed) in U.S. district courts', 'cases in the case index with docket type cr', 'existence', 'criminal court', True, 'docket year', 'cr dockets by the year in the docket number; the courts count by fiscal year', CASES_CR),
    (COURTS, 'criminal cases commenced (filed) in U.S. district courts', 'cr cases with at least one charge loaded', 'charges', 'criminal court', True, 'docket year', 'charges come from the Federal Judicial Center file (statute level)', CASES_CR_CHARGED),
    (COURTS, 'criminal defendants commenced (filed) in U.S. district courts', 'defendants with a charge loaded, cr cases', 'charges', 'criminal court', True, 'docket year', 'distinct defendants (party_key) in the Federal Judicial Center file on cr cases', DEFENDANTS_CR),
    (COURTS, 'felony defendants commenced (original proceedings)', 'defendants with a charge loaded, cr cases', 'charges', 'criminal court', True, 'docket year', 'cr cases hold some misdemeanor defendants; the court count is felony only', DEFENDANTS_CR),
    (COURTS, 'petty offense defendants disposed of by U.S. magistrate judges', 'cases in the case index with docket type po', 'existence', 'criminal court', True, 'docket year', 'po dockets opened; the courts count defendants disposed', PO),
    (COURTS, 'petty offense defendants disposed of by U.S. magistrate judges', 'po cases with at least one charge loaded', 'charges', 'criminal court', True, 'docket year', 'charges for petty offenses exist only for a handful of cases', PO_CHARGED),
    (COURTS, 'class A misdemeanor defendants disposed of by U.S. magistrate judges', 'mj cases with at least one charge loaded', 'charges', 'criminal court', True, 'docket year', 'loose: mj dockets also hold complaints and warrants, so mj cases without charges are not missing misdemeanors; shown only to size the charged mj cases against the court count', MJ_CHARGED),
    ('united-states-sentencing-commission', 'individuals sentenced in federal felony and Class A misdemeanor cases (Sentencing Commission)', 'defendants with a charge loaded, cr cases', 'charges', 'criminal court', True, 'docket year', 'defendants by docket year of the case, sentencing year in the Commission count', DEFENDANTS_CR),
    ('internal-revenue-service', 'indictments and informations (IRS CI investigations)', 'court cases with a charge under 26 U.S.C. 7201 to 7217', 'charges', 'criminal court', True, 'docket year', 'National Firearms Act sections 5801 to 5872 left out; IRS-CI also covers Title 18 and Title 31 crimes', TAX_CASES),
    ('justice-department', 'indictments obtained by DOJ Tax Division prosecutors', 'court cases with a charge under 26 U.S.C. 7201 to 7217', 'charges', 'criminal court', True, 'docket year', 'all tax prosecutions, including those the U.S. Attorneys handle alone', TAX_CASES),
    ('justice-department', 'convictions obtained by DOJ Tax Division prosecutors', 'court cases with a charge under 26 U.S.C. 7201 to 7217', 'charges', 'criminal court', True, 'docket year', 'all tax prosecutions, filed cases not convictions', TAX_CASES),
    ('environmental-protection-agency', 'administrative compliance orders concluded (EPA)', 'EPA ICIS-FE&C administrative orders by close date', 'existence', 'administrative order', True, 'fiscal year', 'ICIS-FE&C administrative (formal) cases without a penalty; closed_date', aa('environmental-protection-agency', f"{ICIS} and enforcement_tier = 'administrative_order'", fy('closed_date'))),
    ('environmental-protection-agency', 'final administrative penalty orders (EPA)', 'EPA ICIS-FE&C administrative penalty cases by close date', 'existence', 'administrative penalty', True, 'fiscal year', 'closed_date', aa('environmental-protection-agency', f"{ICIS} and enforcement_tier = 'administrative_penalty'", fy('closed_date'))),
    ('environmental-protection-agency', 'civil judicial enforcement cases concluded (EPA)', 'EPA ICIS-FE&C judicial cases by close date', 'existence', 'civil court', True, 'fiscal year', 'closed_date', aa('environmental-protection-agency', f"{ICIS} and enforcement_tier = 'civil_judicial'", fy('closed_date'))),
    ('environmental-protection-agency', 'civil enforcement case conclusions, all types (EPA)', 'EPA ICIS-FE&C cases of all three tiers by close date', 'existence', None, True, 'fiscal year', 'sum of the three EPA rows above; kept out of the tier roll-up so nothing counts twice', aa('environmental-protection-agency', ICIS, fy('closed_date'))),
    ('mine-safety-and-health-administration', 'citations and orders issued (not vacated), all mining', 'MSHA violation rows by issue date', 'existence', 'administrative penalty', True, 'fiscal year', 'all four MSHA tiers (penalty, order, inspection finding, warning); the source was consulted on October 16, 2026. Later citations may still be vacated', aa('mine-safety-and-health-administration')),
    ('foreign-assets-control-office', 'OFAC civil penalties, settlements and findings of violation (calendar year)', 'OFAC year-page rows', 'existence', 'administrative penalty', True, 'calendar year', 'one row per listed action', aa('foreign-assets-control-office', '1=1', cy('opened_date'))),
    ('securities-and-exchange-commission', 'standalone enforcement actions filed (civil actions plus standalone administrative proceedings)', 'SEC litigation release rows only (the layer before the administrative proceedings were loaded)', 'existence', None, True, 'fiscal year', 'litigation releases by opened date; shown beside the next row to give the before and after', SEC_LR),
    ('securities-and-exchange-commission', 'standalone enforcement actions filed (civil actions plus standalone administrative proceedings)', 'SEC litigation releases plus standalone administrative proceedings', 'existence', None, True, 'fiscal year', 'administrative proceedings by order date, one row per file number, category standalone (sec_admin_proceeding.sec_category); mixed civil and administrative, so kept out of the tier roll-up', SEC_STANDALONE),
    ('securities-and-exchange-commission', 'total enforcement actions filed (standalone plus follow-on plus delinquent filings)', 'SEC litigation release rows only (the layer before the administrative proceedings were loaded)', 'existence', None, True, 'fiscal year', 'litigation releases by opened date', SEC_LR),
    ('securities-and-exchange-commission', 'total enforcement actions filed (standalone plus follow-on plus delinquent filings)', 'SEC litigation releases plus every administrative proceeding with an institution order', 'existence', None, True, 'fiscal year', 'litigation releases plus administrative proceedings of the three categories', SEC_TOTAL),
    ('securities-and-exchange-commission', 'follow-on administrative proceedings filed', 'SEC administrative proceedings of category follow_on', 'existence', 'administrative order', True, 'fiscal year', 'bars and suspensions that follow an injunction, conviction or other order, classified by rule from the order text', sec_ap('follow_on')),
    ('securities-and-exchange-commission', 'delinquent filing proceedings filed', 'SEC administrative proceedings of category delinquent_filings', 'existence', 'administrative order', True, 'fiscal year', 'Section 12(j) proceedings for failure to file periodic reports', sec_ap('delinquent_filings')),
    ('commodity-futures-trading-commission', 'enforcement actions filed (new administrative, civil injunctive and similar cases)', 'CFTC rows of the three action tiers', 'existence', None, True, 'fiscal year', 'administrative_order, administrative_penalty, civil_judicial by opened date', aa('commodity-futures-trading-commission', "enforcement_tier in ('administrative_order', 'administrative_penalty', 'civil_judicial')")),
    ('federal-trade-commission', 'complaints filed in federal district court (FTC)', 'FTC civil judicial rows', 'existence', 'civil court', True, 'fiscal year', 'case pages by opened date', aa('federal-trade-commission', "enforcement_tier = 'civil_judicial'")),
    ('nuclear-regulatory-commission', 'escalated enforcement actions (NRC, calendar year)', 'NRC rows, one per event', 'existence', None, True, 'calendar year', 'significant-action pages and lists, one row per event', aa('nuclear-regulatory-commission', '1=1', cy('opened_date'), 'count(distinct coalesce(event_id, action_id))')),
    ('federal-energy-regulatory-commission', 'settlements approved by the Commission (FERC Office of Enforcement)', 'FERC civil penalty action rows', 'existence', None, True, 'fiscal year', 'by opened date', aa('federal-energy-regulatory-commission')),
    ('comptroller-of-the-currency', 'formal enforcement actions published (OCC, includes 12 USC 1829 notifications)', 'OCC enforcement action rows', 'existence', None, True, 'fiscal year', 'by opened date; the OCC total includes 12 USC 1829 notifications', aa('comptroller-of-the-currency')),
    ('federal-reserve-system', 'formal enforcement actions completed (Federal Reserve)', 'Federal Reserve enforcement action rows', 'existence', None, True, 'calendar year', 'by opened date', aa('federal-reserve-system', '1=1', cy('opened_date'))),
    ('federal-deposit-insurance-corporation', 'enforcement actions initiated by the FDIC (risk management plus consumer protection, formal and informal)', 'FDIC order rows', 'existence', None, True, 'calendar year', 'public orders database by opened date', aa('federal-deposit-insurance-corporation', '1=1', cy('opened_date'))),
    ('federal-motor-carrier-safety-administration', 'enforcement cases closed (rows in the published fiscal-year workbook)', 'FMCSA closed-case rows', 'existence', 'administrative penalty', False, 'fiscal year', 'tie-out: our rows are this workbook', 'select fiscal_year as fy, count(*) as n from fmcsa_cases group by 1'),
    ('pipeline-and-hazardous-materials-safety-administration', 'hazmat civil penalty cases (annual civil penalty report)', 'PHMSA hazmat report cases', 'existence', 'administrative penalty', False, 'report year', 'tie-out: our rows are parsed from these reports', "select report_year as fy, count(distinct case_number) as n from phmsa_hazmat_cases where case_kind = 'case' group by 1"),
    ('federal-railroad-administration', 'railroad safety civil penalty cases closed (annual enforcement report)', 'FRA closed civil penalty cases', 'existence', 'administrative penalty', False, 'fiscal year', 'tie-out: our rows are parsed from these reports', 'select fiscal_year as fy, count(*) as n from fra_cases group by 1'),
    ('occupational-safety-and-health-administration', 'inspections conducted by federal OSHA (fiscal year)', 'OSHA inspections with at least one citation, by opened date', 'existence', None, True, 'fiscal year', 'inspections with a citation in the loaded violation window, from 2021-07-01; includes states with their own plans; 63,858 loaded rows have no opened date (inspection opened before the window) and fall in no year', aa('occupational-safety-and-health-administration')),
    ('food-and-drug-administration', 'warning letters issued (FDA enforcement statistics summary)', 'FDA Data Dashboard compliance actions, warning letters, by opened date', 'existence', None, True, 'fiscal year', 'the Data Dashboard and the summary are both FDA data', aa('food-and-drug-administration', "dataset = 'compliance_actions' and action_type = 'Warning Letter'")),
    ('food-and-drug-administration', 'injunctions (FDA enforcement statistics summary)', 'FDA Data Dashboard compliance actions, injunctions, by opened date', 'existence', 'civil court', True, 'fiscal year', 'the Data Dashboard and the summary are both FDA data', aa('food-and-drug-administration', "dataset = 'compliance_actions' and action_type = 'Injunction'")),
    ('food-and-drug-administration', 'seizures (FDA enforcement statistics summary)', 'FDA Data Dashboard compliance actions, seizures, by opened date', 'existence', 'civil court', True, 'fiscal year', 'the Data Dashboard and the summary are both FDA data', aa('food-and-drug-administration', "dataset = 'compliance_actions' and action_type = 'Seizure'")),
    ('nuclear-regulatory-commission', 'escalated notices of violation without civil penalty (NRC, calendar year)', 'NRC rows of tier warning, one per event', 'existence', None, True, 'calendar year', 'our warning-tier rows are every notice-type row we hold', aa('nuclear-regulatory-commission', "enforcement_tier = 'warning'", cy('opened_date'), 'count(distinct coalesce(event_id, action_id))')),
    ('nuclear-regulatory-commission', 'escalated actions involving civil penalties (NRC, calendar year)', 'NRC rows of tier administrative_penalty, one per event', 'existence', None, True, 'calendar year', 'actions with a penalty in the page or the issuance letter', aa('nuclear-regulatory-commission', "enforcement_tier = 'administrative_penalty'", cy('opened_date'), 'count(distinct coalesce(event_id, action_id))')),
    ('nuclear-regulatory-commission', 'orders without civil penalty (NRC, calendar year)', 'NRC rows of tier administrative_order, one per event', 'existence', None, True, 'calendar year', 'may include orders that carry a penalty', aa('nuclear-regulatory-commission', "enforcement_tier = 'administrative_order'", cy('opened_date'), 'count(distinct coalesce(event_id, action_id))')),
    ('food-safety-and-inspection-service', 'administrative enforcement actions initiated (FSIS; notices of intended enforcement, suspensions and withholdings)', 'FSIS administrative action rows (Tables 8 to 10), by opened date', 'existence', None, False, 'fiscal year', 'tie-out: our rows are Tables 8 to 10 of these reports', aa('food-safety-and-inspection-service', "dataset like 'administrative enforcement actions%'")),
    ('food-safety-and-inspection-service', 'notices of warning issued (FSIS OIEA)', 'FSIS notice of warning rows (Table 20b), by notice date', 'existence', None, False, 'fiscal year', 'tie-out: our rows are Table 20b of these reports', aa('food-safety-and-inspection-service', "dataset like 'notices of warning%'")),
    ('food-safety-and-inspection-service', 'prohibited activity notices issued (FSIS)', 'FSIS prohibited activity notice rows (Table 6b), by notice date', 'existence', None, False, 'fiscal year', 'tie-out: our rows are Table 6b of these reports', aa('food-safety-and-inspection-service', "dataset like 'prohibited activity%'")),
]
NOT_IN_ROLLUP = {'criminal defendants commenced (filed) in U.S. district courts', 'felony defendants commenced (original proceedings)', 'individuals sentenced in federal felony and Class A misdemeanor cases (Sentencing Commission)', 'petty offense defendants commenced (original proceedings, district court dockets)', 'class A misdemeanor defendants disposed of by U.S. magistrate judges', 'indictments and informations (IRS CI investigations)', 'indictments obtained by DOJ Tax Division prosecutors', 'convictions obtained by DOJ Tax Division prosecutors'}
BENCH_COLS = [
    'agency_id',
    'fiscal_year',
    'year_basis',
    'measure',
    'measure_group',
    'count',
    'dollars',
    'unit_notes',
    'definition_quoted',
    'source_title',
    'source_url',
    'table_or_page',
    'date_retrieved',
    'comparable_to',
    'match_quality',
    'match_why',
    'reading',
]

def q(s):
    return "'" + str(s).replace("'", "''") + "'"

def build(db, rows_path):
    con = connect_database(own(db))
    con.execute(f"ATTACH '{REF}' AS federal_reference (READ_ONLY)")
    rows = [json.loads(l) for l in open(rows_path) if l.strip()]
    for v in ('enforcement_coverage_by_tier', 'enforcement_coverage', 'enforcement_coverage_loaded', 'tier_benchmark_coverages', 'benchmark_coverages', 'benchmark_loaded_counts'):
        con.execute(f'drop view if exists {v}')
    for t in ('enforcement_coverage_match', 'enforcement_coverage_matches', 'enforcement_benchmarks'):
        con.execute(f'drop table if exists {t}')
    con.execute("""create table enforcement_benchmarks (
        benchmark_id varchar primary key, agency_id varchar, fiscal_year bigint, year_basis varchar, measure varchar, measure_group varchar,
        n_benchmark bigint, benchmark_usd double, unit_notes varchar, definition_quoted varchar, source_title varchar, source_url varchar, table_or_page varchar,
        retrieved_date date, comparable_to varchar, match_quality varchar, match_why varchar, reading varchar)""")
    seen = set()
    for i, r in enumerate(rows):
        agency, year, measure = r['agency_id'], int(r['fiscal_year']), r['measure']
        title = r.get('source_title')
        r['unit_notes'] = benchmark_unit_notes(agency, year, measure, title, r.get('unit_notes'))
        r['table_or_page'] = benchmark_table_or_page(agency, year, title, r.get('table_or_page'))
        r['source_url'] = benchmark_source_url(agency, year, r.get('source_url'), include_archive=True)
        r['match_why'] = benchmark_match_why(agency, measure, r.get('match_why'))
        bid = f'{agency}:{r['fiscal_year']}:{i:04d}'
        assert bid not in seen
        seen.add(bid)
        con.execute('insert into enforcement_benchmarks values (' + ','.join(['?'] * 18) + ')', [bid] + [r.get(c) or None if c == 'reading' else r.get(c) for c in BENCH_COLS])
    con.execute("""create table enforcement_coverage_matches (
        match_id varchar primary key, agency_id varchar, measure varchar, loaded_measure varchar, loaded_measure_kind varchar, rollup_tier varchar,
        is_independent boolean, loaded_year_basis varchar, is_in_rollup boolean, note varchar, loaded_sql varchar)""")
    for i, (ag, meas, layer, kind, tier, indep, basis, note, sql) in enumerate(MATCHES, 1):
        con.execute('insert into enforcement_coverage_matches values (?,?,?,?,?,?,?,?,?,?,?)', [f'match_{i:02d}', ag, meas, layer, kind, tier, indep, basis, tier is not None and meas not in NOT_IN_ROLLUP, note, sql])
    union = '\nunion all\n'.join((f'select {q(f'match_{i:02d}')} as match_id, fy as fiscal_year, n as loaded_count from ({m[8]}) where fy is not null' for i, m in enumerate(MATCHES, 1)))
    con.execute('create view benchmark_loaded_counts as\n' + union)
    con.execute("""create view benchmark_coverages as
        select b.benchmark_id, b.agency_id, b.fiscal_year, b.measure, m.loaded_measure, m.loaded_measure_kind, m.rollup_tier, m.is_in_rollup,
               b.n_benchmark, coalesce(l.loaded_count, 0) as loaded_count,
               round(100.0 * coalesce(l.loaded_count, 0) / nullif(b.n_benchmark, 0), 1) as coverage_pct,
               case when m.is_independent then b.match_quality else 'tie-out' end as match_quality, b.match_quality as benchmark_match_quality,
               b.year_basis as benchmark_year_basis, m.loaded_year_basis, m.is_independent, b.match_why, m.note as loaded_note, b.source_url
        from enforcement_benchmarks b join enforcement_coverage_matches m on m.agency_id = b.agency_id and m.measure = b.measure
        left join benchmark_loaded_counts l on l.match_id = m.match_id and l.fiscal_year = b.fiscal_year""")
    con.execute("""create view tier_benchmark_coverages as
        with c as (select * from benchmark_coverages where is_in_rollup and is_independent and n_benchmark > 0)
        select 'same definition only' as basis, rollup_tier, loaded_measure_kind, fiscal_year, count(*) as n_measures, sum(n_benchmark) as n_benchmark,
               sum(loaded_count) as loaded_count, round(100.0 * sum(loaded_count) / sum(n_benchmark), 1) as coverage_pct
        from c where match_quality = 'same definition' group by all
        union all
        select 'same definition and close', rollup_tier, loaded_measure_kind, fiscal_year, count(*), sum(n_benchmark), sum(loaded_count),
               round(100.0 * sum(loaded_count) / sum(n_benchmark), 1)
        from c where match_quality in ('same definition', 'close') group by all""")
    n = {t: con.execute(f'select count(*) from {t}').fetchone()[0] for t in ('enforcement_benchmarks', 'enforcement_coverage_matches', 'benchmark_coverages', 'tier_benchmark_coverages')}
    con.close()
    return n
REPORT = None
SR_COLS = [
    'source_id',
    'agency_or_court',
    'what_it_is',
    'access_route',
    'access_url',
    'date_pulled',
    'period_first',
    'period_last',
    'actions_loaded',
    'charges_loaded',
    'link_cfr_pct',
    'link_statute_pct',
    'link_paragraph_pct',
    'enforcement_kind',
    'status',
    'gaps_left',
    'why',
    'deeper_route',
    'deeper_how',
    'scope_note_path',
    'db_charge_source',
    'db_source_label',
    'counts_refreshed',
    'agency_id',
    'agency_id_role',
]

def sr(source_id, who, what, route, url, p1, p2, kind, status, gaps, why, deeper, how, agency):
    return dict(source_id=source_id, agency_or_court=who, what_it_is=what, access_route=route, access_url=url, date_pulled='2026-10-28', period_first=p1, period_last=p2, actions_loaded=0, charges_loaded=0, link_cfr_pct=None, link_statute_pct=None, link_paragraph_pct=None, enforcement_kind=kind, status=status, gaps_left=gaps, why=why, deeper_route=deeper, deeper_how=how, scope_note_path=REPORT, db_charge_source=None, db_source_label=None, counts_refreshed='2026-10-28', agency_id=agency, agency_id_role='enforcing')
REGISTER_ROWS = [
    sr('irs', 'Internal Revenue Service (Treasury)', 'IRS enforcement as the database reaches it: aggregates from the Data Book and the Criminal Investigation annual report (benchmark rows only), and tax prosecutions in the court data (charges under 26 U.S.C. 7201 to 7217, kept apart from National Firearms Act sections 5801 to 5872). No IRS case-level file exists for download. Civil tax penalties are civil and never counted as crimes.', 'bulk files (xlsx, xls) and PDFs, see the sub-rows', 'https://www.irs.gov/statistics/soi-tax-stats-irs-data-book', '2015', '2025', 'civil (penalties) and criminal (investigations, referrals)', 'aggregates only', 'No case-level rows and no Internal Revenue Code section in any IRS file; tax prosecutions are reached only through the court data.', 'IRS publishes totals by program and by penalty type, not cases.', 'case-level tax prosecutions', 'PACER dockets and the Federal Judicial Center file (already the source of the court charges); a FOIA to IRS Criminal Investigation or DOJ Tax Division for case lists', 'internal-revenue-service'),
    sr('irs_databook_ci_program', 'Internal Revenue Service (Treasury)', 'IRS Data Book table 3-10 (table 26 in 2024, 18 in 2018): Criminal Investigation program by status or disposition: investigations initiated and completed, referrals for prosecution, indictments and informations, convictions, sentenced, incarcerated; total and three program columns; one workbook per fiscal year', 'bulk file, one xlsx (2019 on) or xls (before) per year', 'https://www.irs.gov/statistics/soi-tax-stats-criminal-investigation-program-by-status-or-disposition-irs-data-book-table-3-10', '2015', '2025', 'criminal (counts)', 'aggregates only', 'Counts only, no statute; the program columns overlap Title 18 and Title 31 crimes.', 'US government publication; irs.gov robots.txt has no rule against /pub/irs-soi/. Entered as enforcement_benchmarks rows.', 'statute-level counts', 'none published', 'internal-revenue-service'),
    sr('irs_databook_civil_penalties', 'Internal Revenue Service (Treasury)', 'IRS Data Book table 4-2 (table 28 in 2024, 17 in 2018): civil penalties assessed and abated by type of tax and type of penalty (about 110 rows a year; money in thousands of dollars); the first Civil penalties total row is entered as a benchmark; the penalty types sit in the workbooks', 'bulk file, one xlsx (2019 on) or xls (before) per year, 1995 to 2025', 'https://www.irs.gov/statistics/soi-tax-stats-civil-penalties-assessed-and-abated-by-type-of-tax-and-type-of-penalty-irs-data-book-table-4-2', '1995', '2025', 'civil (penalties)', 'aggregates only', 'No Internal Revenue Code section in the sheet. Any map from penalty type to section (6651, 6662, 6663, 6656, 6672 ...) would be our mapping and is not loaded. The FY2025 dollar total is about 15 times the FY2024 total in the sheet as published; flagged, not corrected.', 'Automated assessments, not cases.', 'penalty type to IRC section map', 'build by hand from the penalty names; mark as our mapping', 'internal-revenue-service'),
    sr('irs_ci_annual_report', 'Internal Revenue Service Criminal Investigation', 'IRS-CI annual report FY2025 (Publication 3583): statistics and narrative cases; program tables for FY2023 to FY2025 (employment tax, non-filer, return preparer, refund, tax schemes, corporate fraud, money laundering, narcotics ...)', 'PDF', 'https://www.irs.gov/pub/irs-pdf/p3583.pdf', '2023', '2025', 'criminal (counts)', 'aggregates only', 'Earlier annual reports were not read (the reports list is https://www.irs.gov/compliance/criminal-investigation/irs-criminal-investigation-annual-reports); no statute cites.', 'Program-level counts entered as benchmark rows.', 'earlier years', 'download the earlier annual report PDFs from the list page', 'internal-revenue-service'),
    sr('doj_tax_division_budget', 'Department of Justice, Tax Division', 'Indictments and convictions obtained by Tax Division prosecutors, as stated in the Tax Division sections of DOJ congressional budget documents (FY2015, 2017, 2018, 2019, 2021 found)', 'PDF budget documents', 'https://www.justice.gov/jmd/file/820916/dl (FY2017 budget, the FY2015 figures) and the four others listed in enforcement_benchmarks', '2015', '2021', 'criminal (counts)', 'aggregates only', 'FY2016, FY2020 and FY2022 to FY2025 not found in the documents read; Tax Division prosecutors only, not tax prosecutions the U.S. Attorneys handle alone.', 'Entered as benchmark rows.', 'later years', 'later DOJ budget documents', 'justice-department'),
    sr('tigta_investigation_highlights', 'Treasury Inspector General for Tax Administration', 'Investigation Highlights listing on data.gov (dataset last updated 2025-02-11); the only resource is an HTML page, not a data file', 'HTML page', 'https://catalog.data.gov/dataset/investigation-highlights', None, '2025', 'investigations of IRS personnel and threats (not taxpayer enforcement)', 'no file', 'No downloadable data; not taxpayer enforcement.', 'Not loaded.', None, None, 'internal-revenue-service'),
    sr('us_tax_court', 'United States Tax Court', 'Reports and statistics page and the DAWSON public docket search: opinions and orders searchable one at a time (search results capped at 5,000); no bulk download or petition counts found', 'web search tool', 'https://www.ustaxcourt.gov/reports_and_statistics.html', None, None, 'civil (tax disputes; not penalties imposed by the court)', 'no file', 'No bulk file found.', 'Tax Court cases are disputes with the IRS, not IRS enforcement actions.', 'opinions', 'DAWSON search by hand', 'tax-court'),
    sr('irs_foia_reading_room', 'Internal Revenue Service (Treasury)', 'IRS FOIA reading room: the address https://www.irs.gov/privacy-disclosure/irs-freedom-of-information-reading-room returned 404 (10/28/26); no release of enforcement cases was identified', 'web page', 'https://www.irs.gov/privacy-disclosure/irs-freedom-of-information-reading-room', None, None, 'n/a', 'not found', 'Page not found at the address tried.', 'Not loaded.', 'case lists', 'a new FOIA to IRS Criminal Investigation or the DOJ Tax Division', 'internal-revenue-service'),
    sr('uscourts_judicial_business', 'Administrative Office of the U.S. Courts', 'Judicial Business tables D (defendants), D (cases), D-1 and D-1A (defendants by level of offense), D-3 and D-3A (felony defendants by offense), M-1 and M-2 (class A misdemeanor and petty offense defendants disposed of by magistrate judges), FY2015 to FY2025; one xlsx per table and year (FY2015 and FY2016 from PDF)', 'bulk files (xlsx, pdf)', 'https://www.uscourts.gov/data-news/reports/statistical-reports/judicial-business-united-states-courts', '2015', '2025', 'criminal (counts)', 'aggregates only', 'Cases and defendants are totals by district, no charges. Central Violations Bureau tickets are inside Table M-2 only as petty offense defendants disposed.', 'Entered as benchmark rows; used to measure court coverage.', 'charges for petty offense and magistrate cases', 'PACER at the per-page fee; the Central Violations Bureau request filed 10/17/26; FOIA', 'administrative-office-of-united-states-courts'),
]

def add_register_rows(db):
    con = connect_database(own(db))
    ids = [r['source_id'] for r in REGISTER_ROWS]
    pub = {
        'agency_or_court': 'agency_name',
        'date_pulled': 'pulled_date',
        'period_first': 'period_first_date',
        'period_last': 'period_last_date',
        'actions_loaded': 'n_actions_loaded',
        'charges_loaded': 'n_charges_loaded',
        'db_charge_source': 'charge_source_printed',
        'db_source_label': 'action_source_label',
        'counts_refreshed': 'counts_refreshed_at',
    }
    con.execute('delete from sources where source_id in (' + ','.join((q(i) for i in ids)) + ')')
    for r in REGISTER_ROWS:
        row = {pub.get(c, c): r[c] for c in SR_COLS}
        for k in ('period_first_date', 'period_last_date'):
            v = row[k]
            row[k + '_precision'] = None if not v else 'year' if len(v) == 4 else 'month' if len(v) == 7 else 'day'
            row[k] = None if not v else v + ('-01-01' if len(v) == 4 else '-01' if len(v) == 7 else '')
        cols = list(row)
        con.execute('insert into sources (' + ','.join(cols) + ') values (' + ','.join(['?'] * len(cols)) + ')', [row[c] for c in cols])
    con.close()

def add_register_and_log(db, counts, seconds, job='enforcement-benchmarks', note=None):
    add_register_rows(db)
    con = connect_database(own(db))
    con.execute('delete from build_log where job = ?', [job])
    n = con.execute('select coalesce(max(build_number), 0) + 1 from build_log').fetchone()[0]
    rc = {t: con.execute(f'select count(*) from {t}').fetchone()[0] for t in ('enforcement_benchmarks', 'enforcement_coverage_matches', 'benchmark_coverages', 'tier_benchmark_coverages', 'sources', 'agency_actions')}
    con.execute('insert into build_log values (?,?,?,?,?,?,?)', [
        n,
        __import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        note or 'Coverage benchmark job of 2026-10-28: tables enforcement_benchmarks and enforcement_coverage_match, views enforcement_coverage_loaded, enforcement_coverage and enforcement_coverage_by_tier; nine source_register rows (IRS and its sub-sources, DOJ Tax Division, Tax Court, U.S. Courts Judicial Business). No row of any other table changed.',
        json.dumps(rc),
        job,
        int(seconds),
        json.dumps(counts),
    ])
    con.close()
    return n
if __name__ == '__main__':
    require_working_root()
    ap = argparse.ArgumentParser()
    ap.add_argument('--db', default=DB)
    ap.add_argument('--rows', default=str(ROWS))
    ap.add_argument('--log', action='store_true', help='also add the source_register rows and a build_log row')
    ap.add_argument('--job', default='enforcement-benchmarks', help='job name recorded in build_log')
    ap.add_argument('--note', default=None, help='what_changed text for the build_log row')
    a = ap.parse_args()
    import time
    t0 = time.time()
    counts = build(a.db, a.rows)
    print(counts)
    add_register_rows(a.db)
    if '--log' in sys.argv or os.environ.get('COVERAGE_LOG'):
        print('build_log row', add_register_and_log(a.db, counts, time.time() - t0, a.job, a.note))
