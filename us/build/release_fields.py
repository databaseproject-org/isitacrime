"""Translate publication fields and preserve the public record locators."""

import json
from pathlib import Path
import re

from us.build.privacy import withhold_private_email
from us.build.release_lineage import literal, quote

EXEMPT = {('opinions', 'caption'), ('opinions', 'cite_printed')}
SECTION_REVIEW_FINDINGS = {
    '518965938a6546621953ede84cebe5797ce235de3d140ee19aa3c5b466380825': (
        'The review found that 30 CFR 75.400 imposes a conduct rule with a criminal penalty under '
        '30 U.S.C. 820. The earlier enforcement report gave a different classification.'
    ),
    '8202add20b0ce50cb5083feaa0ff0db0a5df1c75d30b8b5a08cc6b1a4f9fafd0': (
        'The review linked the words “as provided in” in 42 U.S.C. 405 to 26 U.S.C. 7213, '
        'which the earlier review materials omitted.'
    ),
}
PROTECTED = {'act_quote', 'term_quote', 'mental_state_quote', 'penalty_quote',
             'conduct_quote', 'basis_quote', 'statute_printed', 'cite_printed',
             'violation_cite_printed', 'letter_cfr_printed', 'letter_usc_printed',
             'bank_city', 'bank_state', 'city', 'firm_country', 'mine_state'}
PRIVATE = re.compile(
    r'(?i)(?:/(?:home|tmp)/|[A-Z]:[\\/](?:Users|Windows)[\\/]|'
    r'(?:^|[\s(])(?:[a-z0-9_.-]+/)+[a-z0-9_.-]+\.(?:py|sh|md|jsonl?|csv|tsv|parquet|duckdb)\b|'
    r'\b(?:sk-[a-z0-9_-]{20,}|ghp_[a-z0-9]{20,}|github_pat_[a-z0-9_]{20,}|'
    r'AKIA[0-9A-Z]{16}|AIza[a-z0-9_-]{30,}|xox[baprs]-[a-z0-9-]{10,})\b|'
    r'-----BEGIN [A-Z ]*PRIVATE KEY-----)'
)
TRACKER = re.compile(r'(?i)(?:\s*\(?\b[A-Z]{2,4}-\d+\b\)?|\s*\([^)]*hand fix \d{4}-\d\d-\d\d[^)]*\))')
INTERNAL_PREFIX = re.compile(r'^\s*(?:(?:hand |manual )?(?:reviewed|fixed|corrected|decided)(?: on)? \d{4}-\d{2}-\d{2}[.: ]+)', re.I)
PRIVATE_ADDRESS = re.compile(
    r'(?i)\b\d{1,6}\s+[\w .-]{2,45}\s+(?:street|avenue|road|boulevard|drive|lane|court|way|st\.|ave\.|rd\.)\b'
)
UNSAFE_FILENAME = re.compile(r'(?i)\b[\w.-]+\.(?:parquet|duckdb|jsonl|py|sh|tsv)\b')
CITATION = re.compile(r'(?i)(?:\b\d{1,2}\s+(?:c\.?f\.?r\.?|u\.?s\.?c\.?)\s*(?:§{1,2}\s*)?[\w.()–-]+|\bus:(?:cfr|usc):[\w.:#-]+)')
NEUTRAL_URL = re.compile(
    r'^https?://(?:[A-Za-z0-9.-]+\.(?:gov|mil)|(?:www\.)?courtlistener\.com)'
    r'(?::\d+)?(?:[/?#]|$)', re.I
)
FRA = 'federal-railroad-administration'
FMCSA = 'federal-motor-carrier-safety-administration'
FSIS = 'food-safety-and-inspection-service'
FDA = 'food-and-drug-administration'
NRC = 'nuclear-regulatory-commission'
OSHA = 'occupational-safety-and-health-administration'
PHMSA = 'pipeline-and-hazardous-materials-safety-administration'
OCC = 'comptroller-of-the-currency'
FRA_VIOLATIONS = {2017: 8068, 2023: 6046, 2024: 4164, 2025: 5124}
FRA_REPORT_URLS = {
    report['fiscal_year']: report['report_url']
    for report in json.loads(Path(__file__).with_name('railroad_reports.json').read_text())
}
FRA_REPORT_LOCATOR_YEARS = {2017, 2023, 2024}
FSIS_Q3_2026 = 'FSIS Quarterly Enforcement Report, Q3 FY2026'
FSIS_ARCHIVE_URLS = {
    2013: ('https://web.archive.org/web/20150425151046id_/http://www.fsis.usda.gov/wps/wcm/connect/'
           'a67f0b27-2666-4251-ae46-8608fd2bb3cc/QER-Q4-FY2013-Tables.pdf?MOD=AJPERES'),
    2014: ('https://web.archive.org/web/20151024033929id_/http://www.fsis.usda.gov/wps/wcm/connect/'
           'ce6f7be9-d132-40bf-b03e-0342ffbe21d2/QER-Q4-FY2014-Tables1-19.pdf?MOD=AJPERES'),
}
OCC_NOTIFICATIONS = {2019: 94, 2020: 48, 2021: 13, 2023: 2, 2024: 47, 2025: 16}
OSHA_TOTAL = 'inspections conducted by federal OSHA (fiscal year)'
OSHA_EARLIER = 'OSHA Commonly Used Statistics'
NRC_PRIOR_COUNTS = {
    2017: 'The 2018 report lists 84 actions for 2017. The 2021 report revises the count to 82, which is used for comparison.',
    2018: 'The 2021 report lists 42 actions for 2018. The 2022 report lists 45, which is used for comparison.',
    2019: 'The 2021 report lists 61 actions for 2019. The 2022 report lists 57, which is used for comparison.',
}
BENCHMARK_TEXT_FIELDS = {
    'unit_notes': ('fiscal_year', 'measure', 'source_title', 'unit_notes'),
    'table_or_page': ('fiscal_year', 'source_title', 'table_or_page'),
    'source_url': ('fiscal_year', 'source_url'),
    'match_why': ('measure', 'match_why'),
}


def benchmark_unit_notes(agency, year, measure, title, original):
    if agency == OCC and year in OCC_NOTIFICATIONS:
        return (f'Fiscal year. The total includes {OCC_NOTIFICATIONS[year]} notifications under 12 U.S.C. 1829. '
                'The series shown skips fiscal 2022.')
    if agency == FMCSA and year == 2015:
        return ('The workbook covers cases closed through June 19, 2015, part of the fiscal year. '
                'Later summary counts are available through the agency’s Analysis and Information portal.')
    if agency == FRA and title and title.startswith('FRA Fiscal Year '):
        note = 'Fiscal year. The annual report counts civil penalty cases closed.'
        if year in FRA_VIOLATIONS:
            note += (' Dollars are the final penalty assessments or settlements in closed cases. '
                     f'The report counts {FRA_VIOLATIONS[year]:,} violations in those cases.')
        return note
    if agency == FDA and title and title.startswith('FDA Enforcement Statistics Summary'):
        return 'Fiscal year as reported in the FDA enforcement statistics summary.'
    if agency == FSIS and title and title.startswith('FSIS Quarterly Enforcement Report'):
        if title.startswith(FSIS_Q3_2026):
            return 'First three quarters of the fiscal year, October 2025 through June 2026.'
        note = 'Fiscal year. The fourth-quarter report gives the cumulative fiscal-year figures.'
        if year in (2013, 2014):
            note = 'Fiscal year. The report is available through the Internet Archive.'
            if measure.startswith('administrative enforcement actions initiated'):
                note += (' The 2013 and 2014 reports give a single total. The 2015 report first names notices '
                         'of intended enforcement, suspensions and withholdings as parts of that total.')
        return note
    if agency == NRC and title and ('Calendar Year 2018' in title or 'Calendar Year 2021' in title):
        note = ('Calendar year. Escalated actions include notices of violation at severity levels I through III '
                'or with a white, yellow or red finding, civil penalties and orders.')
        if year in NRC_PRIOR_COUNTS and measure.endswith('reading in an earlier or later report'):
            note += ' ' + NRC_PRIOR_COUNTS[year]
        if measure.startswith('escalated actions involving civil penalties'):
            note += (' The count adds notices and orders with civil penalties to orders imposing civil penalties '
                     'in Table 2. Dollars are proposed civil penalties from Table 4.')
        return note
    if agency == OSHA and title == OSHA_EARLIER:
        return ('The Commonly Used Statistics page lists 34,696 inspections. The fiscal 2024 and current enforcement '
                'summaries list 34,625, which is used for comparison.')
    if agency == OSHA and title and title.startswith(('OSHA Enforcement Summary', 'OSHA Current Enforcement Summary')):
        return ('Federal OSHA inspections by fiscal year. The comparison uses the latest summary that covers '
                'each year. Earlier summaries give the same counts for fiscal 2017 and 2018.')
    return original


def benchmark_table_or_page(agency, year, title, original):
    if agency == FMCSA and year == 2015:
        return 'All rows in the fiscal 2015 closed-case workbook.'
    if agency == PHMSA and title and title.startswith('PHMSA hazmat annual civil penalty report'):
        return f'{year} annual civil penalty report, page 1, opening paragraph on cases, tickets and fines collected.'
    if agency == FRA and year in FRA_REPORT_LOCATOR_YEARS:
        locator = ('Summary 2, Total number of cases closed in FY 2017' if year == 2017 else
                   'Section D (IV.D), Summary 2, Number of cases closed')
        return locator + '. The link goes to the Federal Railroad Administration’s website.'
    if agency in {FDA, FSIS, NRC, OSHA} and original:
        locator = re.fullmatch(r'[\w./-]+\.(?:pdf|txt), ((?:[Tt]able|page) .+)', original)
        if locator:
            original = locator[1].removesuffix(' (read from the rendered page)')
        if agency == FSIS and title and title.startswith(FSIS_Q3_2026):
            return original.replace('sum of the four quarters', 'sum of the first three quarters')
    return original


def benchmark_source_url(agency, year, original, *, include_archive=False):
    if agency == FRA and year in FRA_REPORT_LOCATOR_YEARS and original:
        if original.split(' ', 1)[0].rstrip('/') == 'https://railroads.dot.gov':
            return FRA_REPORT_URLS[year]
    if agency == FRA and original and original.startswith('https://railroads.dot.gov/ ('):
        return 'https://railroads.dot.gov/'
    if agency == FSIS and original and original == FSIS_ARCHIVE_URLS.get(year):
        return original
    hosts = r'(?:[a-z0-9-]+\.)+(?:gov|mil)'
    if include_archive:
        hosts += r'|web\.archive\.org'
    if original and re.fullmatch(rf'https://(?:{hosts})(?:[/?#][^\s<>"\\]*)?', original, re.I):
        return original
    return None


def benchmark_match_why(agency, measure, original):
    if agency == OSHA and measure == OSHA_TOTAL:
        return ('The benchmark counts all federal OSHA inspections. The downloaded records count inspections with '
                'a citation in the covered period, with opening dates from July 1, 2021. The records include '
                '4,445 California and 2,698 Washington inspections among the 36,400 opened in 2022. Both states run '
                'their own plans. The records don’t establish which inspections were under state plans. Of 192,800 '
                'records, 63,858 have no opening date and fall outside the yearly counts.')
    return original


BENCHMARK_TEXT_FUNCTIONS = {
    'unit_notes': benchmark_unit_notes,
    'table_or_page': benchmark_table_or_page,
    'source_url': lambda agency, year, url: benchmark_source_url(agency, year, url),
    'match_why': benchmark_match_why,
}


def safe_text(text):
    if text is None:
        return None
    text = PRIVATE.sub('[reference withheld]', text)
    text = UNSAFE_FILENAME.sub('[reference withheld]', text)
    text = INTERNAL_PREFIX.sub('', TRACKER.sub('', text))
    return withhold_private_email(text).strip() or None


def public_review_description(text):
    text = safe_text(text)
    if text is None:
        return None
    text = re.sub(r'(?i)\b(?:rules |enforcement |reference )?build[ _]?[0-9]+\b', 'a prior snapshot', text)
    return re.sub(r'(?i)\bversion [0-9]+[a-z]?\b', 'the rule analysis', text)


def legal_locator(text):
    if text is None:
        return None
    citations = list(dict.fromkeys(match[0] for match in CITATION.finditer(text)))
    return '; '.join(citations) or None


def public_locator(text):
    if text is None or not (match := NEUTRAL_URL.match(text)):
        return None
    if re.fullmatch(r'https?://[A-Za-z0-9.-]+\.(?:gov|mil)/?', text, re.I):
        return text
    if re.match(r'^https?://(?:www\.)?courtlistener\.com/opinion/\d+/', text, re.I):
        return re.match(r'^https?://(?:www\.)?courtlistener\.com/opinion/\d+/', text, re.I)[0]
    return match[0].rstrip('/?#') + '/'


def install_text_functions(c):
    c.create_function('public_text', safe_text, ['VARCHAR'],'VARCHAR',null_handling='special')
    c.create_function('public_review_description', public_review_description, ['VARCHAR'], 'VARCHAR', null_handling='special')
    c.create_function('public_locator', public_locator, ['VARCHAR'], 'VARCHAR', null_handling='special')
    c.create_function('legal_locator', legal_locator, ['VARCHAR'], 'VARCHAR', null_handling='special')
    for field, function in BENCHMARK_TEXT_FUNCTIONS.items():
        types = ['VARCHAR', *('BIGINT' if name == 'fiscal_year' else 'VARCHAR'
                              for name in BENCHMARK_TEXT_FIELDS[field])]
        c.create_function('benchmark_' + field, function, types, 'VARCHAR', null_handling='special')


def transform(name, column, dtype, types, database, transform_kind):
    field = quote(column)
    if (name == 'enforcement_benchmarks' and column in BENCHMARK_TEXT_FIELDS
            or name == 'benchmark_coverages' and column in {'source_url', 'match_why'}):
        args = ', '.join(quote(name) for name in ('agency_id', *BENCHMARK_TEXT_FIELDS[column]))
        return f'benchmark_{column}({args})'
    if (name,column)==('agency_structure_checks','basis_quote'):
        return f'public_text({field})'
    if (name,column) in EXEMPT or column in PROTECTED:
        return field
    if transform_kind == 'omit':
        return f'NULL::{dtype}'
    if transform_kind == 'identifier':
        return field
    if transform_kind == 'legal locator':
        return f'legal_locator({field})'
    if transform_kind == 'official locator':
        return f"CASE WHEN regexp_matches({field}, '^https?://[A-Za-z0-9.-]+[.](gov|mil)(/|$)') THEN {field} END"
    if transform_kind == 'public locator':
        if dtype == 'VARCHAR[]':
            return f'list_filter(list_transform({field}, lambda entry: public_locator(entry)), lambda entry: entry IS NOT NULL)'
        return f'public_locator({field})'
    if database == 'federal_rules' and (name, column) == ('section_reviews', 'finding'):
        alternatives = ' '.join(
            f'WHEN {literal(digest)} THEN {literal(text)}' for digest, text in SECTION_REVIEW_FINDINGS.items()
        )
        return f'CASE sha256({field}) {alternatives} ELSE public_review_description({field}) END'
    if database == 'federal_rules' and (name, column) == ('section_reviews', 'notes'):
        prefix = "'^Build [0-9]+ snapshot: '"
        return (f"CASE WHEN subject_id='us:cfr:30:75.400' AND regexp_matches({field}, {prefix}) "
                f"THEN regexp_replace({field}, {prefix}, '') ELSE public_text({field}) END")
    if (name,column) in {
        ('section_reviews','question'),('section_reviews','finding'),('section_reviews','decision'),
        ('method_definitions','meaning'),('source_summaries','gaps_left'),('source_summaries','deeper_route')
    }:
        return f'public_review_description({field})'
    if name == 'rule_statute_chains' and transform_kind == 'text':
        return f"regexp_replace({field}, '(?i)[A-Z]{{2,4}}-[0-9]+', '', 'g')"
    if transform_kind == 'text':
        if database == 'federal_enforcement':
            return field
        if dtype == 'VARCHAR[]':
            return f'list_filter(list_transform({field}, lambda entry: public_text(entry)), lambda entry: entry IS NOT NULL)'
        return f'public_text({field})'
    return field
