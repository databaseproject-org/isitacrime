"""Define which locators and contact details the exporter retains. Supply transformations for the public downloads."""

import re

EMAIL_ADDRESS = (
    r"(?i)[a-z0-9.!#$%&'*+/=?^`{|}~-]+@[a-z0-9](?:[a-z0-9-]*[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*\.[a-z]{2,}\b"
)
GOVERNMENT_DOMAIN = (
    r"(?:\.(?:gov|mil)|\.(?:al|ak|az|ar|ca|co|ct|de|dc|fl|ga|hi|id|il|in|ia|ks|ky|"
    r"la|me|md|ma|mi|mn|ms|mo|mt|ne|nv|nh|nj|nm|ny|nc|nd|oh|ok|or|pa|ri|sc|sd|"
    r"tn|tx|ut|vt|va|wa|wv|wi|wy|as|gu|mp|pr|vi)\.us)$"
)
_email = re.compile(EMAIL_ADDRESS)
_government_domain = re.compile(GOVERNMENT_DOMAIN)


def government_email(address):
    return bool(_government_domain.search(address.rsplit('@', 1)[-1].lower()))


def withhold_private_email(text):

    return _email.sub(lambda match: match[0] if government_email(match[0]) else '[email withheld]', text)


def contact_only_places(places, items, contact_ids):

    return f"""
        SELECT place.place_rule_id
        FROM {places} AS place
        JOIN {contact_ids} AS contact USING (place_rule_id)
        WHERE NOT EXISTS (
            SELECT 1 FROM {items} AS item WHERE item.place_rule_id = place.place_rule_id
        )
    """


WITHHELD = {
    'federal_enforcement.agency_actions': {'respondent_org'},
    'federal_enforcement.entities': {'entity_name'},
    'federal_enforcement.fra_cases': {'case_no'},
    'federal_reference.designations': {'name'},
}


PRINTED_LOCATORS = {
    'federal_enforcement.agency_actions': {'docket_printed'},
    'federal_enforcement.document_cases': {'docket_printed'},
}
LOCATOR = r'[A-Za-z0-9]{0,8}[0-9][A-Za-z0-9]{0,12}([:./_()-][A-Za-z0-9]{1,16}){0,8}[)]?'
LOCATOR_PROSE = r'(?i)[a-z]{5}|\b(inc|llc|corp|company|ltd)\b|\bv\.'


MSHA_DOCKET = r'(?:KENT|WEVA|WEST|LAKE|SE|CENT|PENN|VA|YORK|ZZZZ)[ -]{0,3}[0-9]{4}[ -]{0,2}[0-9]{1,8}(?:-?[A-Z]{1,3})?'
FDIC_DOCKET_CODE = r'(?:FDIC|CR|HMD)-[0-9]{2,4}(?:-[0-9]{1,6}){1,3}(?:[A-Z]{1,4}(?:&[A-Z]{1,2})?)?'
FDIC_DOCKET = rf'(?i){FDIC_DOCKET_CODE}(?:[;,] *{FDIC_DOCKET_CODE})*'
SEC_FILE_NUMBER = r'(?i)File No\. [0-9]{1,6}(?:- ?[0-9]{1,8})?'
COURT_NUMBER = r'(?:[0-9]{1,2}:)?[0-9]{2,4}-[a-zA-Z]{1,4}-[0-9]{1,8}(?:[-:][A-Za-z0-9]{1,4})*'
COURT_DOCKET = (rf'{COURT_NUMBER}(?: [A-Z]{{1,3}}){{0,2}}'
                rf'(?: \((?:[A-Z]\.){{2,7}}(?:,? [Ff]iled [A-Z][a-z]{{2,8}}\.? [0-9]{{1,2}}, [0-9]{{4}})?\))?')


def locator_predicate(field, dataset=None):

    def matches(pattern):
        return f"regexp_full_match(trim({field}), '{pattern}')"
    generic = f"({matches(LOCATOR)} AND NOT regexp_matches({field}, '{LOCATOR_PROSE}'))"
    clauses = [generic, matches(COURT_DOCKET)]
    if dataset:
        for source, pattern in [('msha', MSHA_DOCKET), ('fdic', FDIC_DOCKET),
                                ('sec_admin_proceedings', SEC_FILE_NUMBER)]:
            clauses.append(f"({dataset}='{source}' AND {matches(pattern)})")
    return '(' + ' OR '.join(clauses) + ')'


FR_CODE = r'[a-z]{0,12}[-:]?[0-9][a-z0-9-]{0,28}(?:[-:./][a-z0-9]{1,16}){0,8}'
FR_AGENCY = (
    r'(?:epa|fda|faa|fcc|fdic|nrc|fws|cms|uscg|dot|ost|fema|noaa|usda|cpsc|cfpb|osha|'
    r'msha|phmsa|nhtsa|sec|sr|fr|ad|rin|cc|cg|cgfr|fsis|opm|ttb|atf|blm|nps|fmcsa|eeoc)'
)
FR_LABEL = r'(?:docket|file|release|project|notice|case|order|rulemaking|document|proceeding|regulation|rin)'
FR_DOCKET = (
    rf'(?i)(?:{FR_CODE}'
    rf'|{FR_LABEL}(?:[ .-]+(?:nos?|number|id)\.?)?[ :.-]+{FR_CODE}'
    rf'|(?:[a-z]{{1,3}} )?{FR_LABEL}[ .-]+(?:nos?|number|id)\.?[ :.-]+'
    rf'(?:[a-z]{{1,8}}[- ]+){{0,4}}[0-9][a-z0-9./-]{{0,30}}'
    rf'|{FR_AGENCY}(?:[-. ]+[a-z]{{1,8}}){{0,4}}[-. :]+[0-9][a-z0-9./-]{{0,30}}'
    rf'|(?:document|fr doc\.|part|appendix|section|annex|supplement)[ .-]+(?:nos?\. )?[a-z]{{0,3}}[0-9][a-z0-9./-]{{0,30}})'
)


COLUMN_NAMES = {
    'federal_enforcement.benchmark_coverages': {'loaded_count': 'n_loaded'},
    'federal_enforcement.tier_benchmark_coverages': {'loaded_count': 'n_loaded'},
    'federal_enforcement.rule_statute_chains': {'scope_id': 'scope_usc_node_id'},
    'federal_enforcement.charge_cites_not_in_rules': {
        'cited_id': 'cited_provision_id', 'successor_ids': 'successor_provision_ids'},
    'federal_enforcement.cited_ids_not_in_rules': {
        'cited_id': 'cited_provision_id', 'successor_ids': 'successor_provision_ids'},
    'federal_rules.federal_crime_counts': {'source': 'law_source'},
    'federal_rules.federal_crime_items': {'source': 'law_source'},
    'federal_rules.federal_crime_sections': {'source': 'law_source'},
    'federal_rules.penalty_chains': {'object_scope_id': 'object_paragraph_id'},
    'federal_rules.reach_subject_terms': {'owner_id': 'owner_usc_node_id'},
    'federal_rules.regulation_stated_penalties': {'cfr_node_ids': 'cfr_part_ids'},
    'federal_reference.agencies': {'node_id': 'legacy_agency_id'},
}
