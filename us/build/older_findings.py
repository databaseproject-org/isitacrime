"""Check archived findings against available official evidence."""

import re

INCORPORATION_SUPPORT = """
EXISTS (
    SELECT 1 FROM verified_incorporations AS official
    WHERE official.cfr_section_id = finding.cfr_section_id
      AND official.standard_id = finding.standard_id
)
"""


def incorporation_excerpt(text, designation):
    if not text or not designation or len(re.sub(r'[^\w]','',designation))<4:
        return None
    terms=re.findall(r'[A-Za-z0-9]+',designation)
    pattern=r'(?<![A-Za-z0-9])'+r'[^A-Za-z0-9]{0,12}'.join(map(re.escape,terms))+r'(?![A-Za-z0-9])'
    match=re.search(pattern,text,re.I)
    if not match:
        return None
    start=max(0,text.rfind('\n',0,match.start())+1,match.start()-145)
    end=text.find('\n',match.end(),match.end()+165)
    return text[start:end if end>=0 else match.end()+165].strip()


def prepare_incorporation_evidence(connection):
    connection.create_function('official_incorporation_excerpt',incorporation_excerpt,
        ['VARCHAR','VARCHAR'],'VARCHAR',null_handling='special')
    connection.execute("""
        CREATE TEMP TABLE verified_incorporations AS
        WITH sources AS (
          SELECT incorporation.cfr_section_id, incorporation.standard_id,
                 official_incorporation_excerpt(rule.text, standard.designation_printed) AS evidence
          FROM federal_rules.cfr_incorporations AS incorporation
          JOIN federal_rules.nodes AS rule ON rule.id = incorporation.cfr_section_id
          JOIN federal_rules.incorporated_standards AS standard USING (standard_id)
          WHERE incorporation.read_id = 'incorporation-reads-2026-10-17'
        )
        SELECT cfr_section_id, standard_id, any_value(evidence) AS evidence
        FROM sources WHERE evidence IS NOT NULL GROUP BY 1,2
    """)


AGENCY_SUPPORT = r"""
EXISTS (
    SELECT 1 FROM federal_rules.nodes AS law
    WHERE law.id = coalesce(finding.statute_id, finding.cfr_section_id)
      AND contains(
        regexp_replace(lower(law.text), '\s+', ' ', 'g'),
        nullif(regexp_replace(lower(trim(finding.basis_quote)), '\s+', ' ', 'g'), '')
      )
)
"""

PLACE_SUPPORT = """
EXISTS (
    SELECT 1 FROM federal_reference.place_rules AS rule
    WHERE rule.place_rule_id = finding.place_rule_id
      AND rule.source_url IS NOT NULL AND length(rule.text)>0
      AND contains(lower(rule.text),nullif(lower(trim(finding.evidence)),''))
)
"""

AGENCY_READS = ('agency-structure-check-2026-11-08',
                'agency-structure-second-check-2026-11-08',
                'agency-structure-branch-rule-2026-11-08')


def projection(table):
    if table == 'cfr_incorporations':
        return "CASE WHEN read_id='incorporation-reads-2026-10-17' THEN NOT " + INCORPORATION_SUPPORT + ' END'
    if table == 'agency_structure_checks':
        return f"CASE WHEN read_id IN {AGENCY_READS!r} THEN NOT " + AGENCY_SUPPORT + ' END'
    if table == 'place_rule_types':
        return "CASE WHEN read_id='places-tree-orders-2026-10-16' THEN NOT " + PLACE_SUPPORT + ' END'
    return None
