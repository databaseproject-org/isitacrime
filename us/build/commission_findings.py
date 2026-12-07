"""Correct two civil penalty rows split across report pages."""

from us.build.release_lineage import quote

EARLY_DOCKET = 'IN17-7-000'
LATE_DOCKET = 'IN20-5-000'
EARLY_FINDING_END = 'alleged violations.'
LATE_FINDING_START = 'On June 28, 2024, the Commission approved'
LATE_SANCTION_START = 'Civil penalty in the'
REPORT_FIELDS = {
    'IN17-7-000': (
        '2021-01-28',
        '3b8d5fd705eefb3b0a695e523e649a640db36eaae4bce1fa4199ac7d51e14dc0',
        '93e91255423f780f8382e6bd2256077dc8597cae6b803f01bbea4660c469465b',
    ),
    'IN20-5-000': (
        '2024-06-28',
        '999c7a3f5904d61c85cb7e7702dd62f937d034303669038efa97d5803bb759b0',
        '12cc38c7f2a62f350392042826dc6c366954c22e1cade4411168f832d3178ab8',
    ),
}


def split_findings(early_finding, early_sanctions, late_finding, late_sanctions):
    first, boundary, next_finding = early_finding.partition(' ' + LATE_FINDING_START)
    sanctions, next_sanctions = early_sanctions.rsplit(' ' + LATE_SANCTION_START, 1)
    if (
        not boundary or not first.endswith(EARLY_FINDING_END)
        or not late_finding.startswith('C.F.R. § 1c.2')
        or next_sanctions or not late_sanctions.startswith('amount of $1,500,000;')
    ):
        raise ValueError('The two report rows no longer match the checked page boundary.')
    return (
        (first, sanctions),
        (LATE_FINDING_START + next_finding + ' ' + late_finding,
         LATE_SANCTION_START + ' ' + late_sanctions),
    )


def install_commission_findings(connection):
    connection.execute('''
        CREATE TEMP TABLE commission_findings(
            docket VARCHAR PRIMARY KEY,
            findings_text VARCHAR,
            sanctions_text VARCHAR,
            civil_penalty_usd DOUBLE,
            disgorgement_text_total_usd DOUBLE
        )
    ''')
    rows = connection.execute('''
        SELECT docket, order_date::VARCHAR, findings_text, sanctions_text,
               sha256(findings_text), sha256(sanctions_text)
        FROM federal_enforcement.ferc_actions
        WHERE docket IN (?, ?)
    ''', [EARLY_DOCKET, LATE_DOCKET]).fetchall()
    if {docket: (date, fh, sh) for docket, date, _, _, fh, sh in rows} != REPORT_FIELDS:
        return False
    by_docket = {docket: (finding, sanctions) for docket, _, finding, sanctions, _, _ in rows}
    early, late = split_findings(*by_docket[EARLY_DOCKET], *by_docket[LATE_DOCKET])
    connection.executemany(
        'INSERT INTO commission_findings VALUES (?, ?, ?, ?, ?)',
        [(EARLY_DOCKET, *early, 550000, None), (LATE_DOCKET, *late, 1500000, 372297.85)],
    )
    return True


def commission_projection(column, relation):
    field = quote(column)
    target = {
        'findings_text': 'findings_text',
        'sanctions_text': 'sanctions_text',
        'civil_penalty_text_total_usd': 'civil_penalty_usd',
        'civil_penalty_usd': 'civil_penalty_usd',
        'disgorgement_text_total_usd': 'disgorgement_text_total_usd',
    }.get(column)
    if target:
        return f"""CASE WHEN EXISTS (SELECT 1 FROM commission_findings f WHERE f.docket={relation}.docket)
            THEN (SELECT {target} FROM commission_findings f WHERE f.docket={relation}.docket)
            ELSE {field} END"""
    if column == 'has_cfr_named':
        return f"""CASE WHEN EXISTS
            (SELECT 1 FROM commission_findings f WHERE f.docket={relation}.docket AND f.docket='{EARLY_DOCKET}')
            THEN false ELSE {field} END"""
    return None


def commission_charge_wording(relation, original):
    return f"""coalesce((
        SELECT left(f.sanctions_text, 300) FROM commission_findings f
        WHERE {relation}.action_id='ferc:civil_penalty:' || f.docket
    ), {original})"""


def commission_action_amounts(column, relation):
    values = {
        'penalty_assessed_usd': 'f.civil_penalty_usd',
        'penalty_best_usd': 'f.civil_penalty_usd',
        'penalty_best_basis': "'assessed'",
        'penalty_best_year': '2024',
        'penalty_best_in_2025_usd': """f.civil_penalty_usd *
            (SELECT cpi_u FROM federal_enforcement.cpi_annual_averages WHERE calendar_year=2025) /
            (SELECT cpi_u FROM federal_enforcement.cpi_annual_averages WHERE calendar_year=2024)""",
    }
    if column not in values:
        return None
    return f"""CASE WHEN {relation}.action_id='ferc:civil_penalty:{LATE_DOCKET}'
                       AND EXISTS (SELECT 1 FROM commission_findings WHERE docket='{LATE_DOCKET}')
        THEN (SELECT {values[column]} FROM commission_findings f WHERE f.docket='{LATE_DOCKET}')
        ELSE {quote(column)} END"""


def unrelated_charge():
    return f"""(charge_id=9799735 AND EXISTS (
        SELECT 1 FROM commission_findings f WHERE f.docket='{EARLY_DOCKET}'
    ))"""
