"""Derive enforcement labels and locator formats from source categories."""

from us.build.release_lineage import literal as lit

ACTIONS = {
    'aphis':'Animal and plant health action','bis':'Export control action','cfpb':'Consumer financial protection action',
    'cftc':'Commodity and derivatives enforcement','cpsc':'Consumer product safety action',
    'dol_whd':'Wage and hour action','ed_clery':'Clery Act proceeding','epa_air':'Clean Air Act action',
    'epa_icis_fec':'Federal environmental enforcement case','epa_rcra':'Hazardous waste action',
    'epa_sdwa':'Drinking water action','fcc':'Communications enforcement action',
    'fda_dd_citations':'Inspection citation','fda_dd_classifications':'Inspection classification',
    'fda_dd_compliance':'Compliance action','fda_dd_refusals':'Import refusal',
    'fdic':'Bank enforcement order','fec_mur':'Election law proceeding','ferc':'Energy enforcement action',
    'fincen':'Financial crimes enforcement action','fmcsa_closed_cases':'Closed motor carrier case',
    'fra':'Railroad safety case','frb':'Federal Reserve enforcement action','fsis':'Food safety enforcement action',
    'fns_fad':'SNAP retailer decision', 'ftc':'Trade regulation enforcement action','msha':'Mine safety enforcement action',
    'nhtsa':'Motor vehicle safety order','noaa':'Marine resource enforcement case',
    'nrc':'Nuclear safety enforcement action','occ':'Bank supervision enforcement action',
    'ofac':'Sanctions enforcement action','osha':'Workplace safety enforcement action',
    'phmsa_hazmat_penalty':'Hazardous materials enforcement case','phmsa_pipeline':'Pipeline safety case',
    'sec_admin_proceedings':'Securities administrative proceeding','sec_litigation':'Securities civil litigation',
    'tsa_enforcement':'Transportation security action','uscg':'Coast Guard deficiency',
}
CATEGORY_TYPES = {
    'consent order':'Consent order','final order':'Final order','civil penalty':'Civil penalty',
    'civil penalty order':'Civil penalty order','citation':'Citation','violation':'Violation',
    'order':'Order','complaint':'Complaint','settlement':'Settlement','dismissal':'Dismissal',
    'inspection':'Inspection','audit':'Audit','warning letter':'Warning letter',
    'notice of violation':'Notice of violation','notice of apparent liability':'Notice of apparent liability',
    'cease and desist order':'Cease and desist order','prohibition order':'Prohibition order',
    'removal and prohibition':'Removal and prohibition','administrative proceeding':'Administrative proceeding',
}
SNAP_CASE_TYPES = {
    'Permanent Disqualification', 'Term Disqualification', 'Civil Money Penalty',
    'Unauthorized Acceptance Fine', 'Denial', 'Withdrawal',
}
NEUTRAL_ACTION_NUMBERS = {
    'msha','epa_air','epa_icis_fec','epa_rcra','epa_sdwa','dol_whd','osha',
    'fmcsa_closed_cases','cpsc','fdic','fec_mur','nrc','phmsa_pipeline','phmsa_hazmat_penalty',
    'nhtsa','sec_admin_proceedings','sec_litigation',
}
DASHED_LOCATOR = r'[A-Za-z]{0,7}[0-9][A-Za-z0-9-]{0,18}(?:[.:/_-][A-Za-z0-9]{1,12}){0,5}'
COURT_LOCATOR = r'(?:[0-9]{1,2}:)?[0-9]{2,4}-(?:cr|cv|mj|mc|po|m|civ|cm|md|ap)-[0-9]{1,8}(?:-[0-9]{1,4})?'


def category_expression(source,raw):
    choices=' '.join(f'WHEN {lit(k)} THEN {lit(v)}' for k,v in ACTIONS.items())
    metrics=' '.join(f'WHEN {lit(k)} THEN {lit(v)}' for k,v in CATEGORY_TYPES.items())
    snap_types = ', '.join(map(lit, sorted(SNAP_CASE_TYPES)))
    return (f"CASE WHEN {source}='fns_fad' AND {raw} IN ({snap_types}) THEN {raw} "
            f"ELSE coalesce(CASE lower(trim({raw})) {metrics} END,"
            f"CASE {source} {choices} ELSE 'Agency action' END) END")




def tiered_actions_query(connection):
    outcomes = connection.execute("""
        SELECT DISTINCT public_action_id(action_id), enforcement_tier
        FROM federal_enforcement.tiered_agency_actions
        WHERE (source_id IN ('ferc', 'ftc')
               AND enforcement_tier IN ('reversed_decision', 'no_sanction_imposed'))
           OR (source_id = 'msha' AND enforcement_tier = 'reversed_decision')
           OR (source_id = 'phmsa_pipeline' AND enforcement_tier = 'unresolved_decision')
        ORDER BY 1, 2
    """).fetchall()
    outcome_rows = "SELECT NULL::VARCHAR AS action_id, NULL::VARCHAR AS outcome_tier WHERE false"
    if outcomes:
        if len({action_id for action_id, _ in outcomes}) != len(outcomes):
            raise ValueError('An action has conflicting enforcement tiers.')
        values = ', '.join(f'({lit(action_id)}, {lit(tier)})' for action_id, tier in outcomes)
        outcome_rows = f'SELECT * FROM (VALUES {values}) AS outcomes(action_id, outcome_tier)'
    return f"""
        WITH reviewed_outcomes AS ({outcome_rows})
        SELECT a.* EXCLUDE (respondent_org),
               coalesce(o.outcome_tier, CASE WHEN coalesce(a.penalty_assessed_usd, 0) > 0
                 OR coalesce(a.penalty_paid_usd, 0) > 0
                 OR (r.penalty_test LIKE '%penalty_proposed%' AND coalesce(a.penalty_proposed_usd, 0) > 0)
                 THEN r.enforcement_tier_with_penalty ELSE r.enforcement_tier END) AS enforcement_tier,
               CASE WHEN o.outcome_tier IS NOT NULL THEN 'R8' ELSE r.tier_rule END AS enforcement_tier_rule,
               r.instrument_key,
               CASE a.is_respondent_individual WHEN true THEN 'individual' WHEN false THEN 'organization'
                 ELSE 'unknown' END AS respondent_type,
               CASE WHEN a.source_id = 'fns_fad' THEN coalesce(s.decision_status, 'unresolved') END AS decision_status,
               s.is_resulting_action_unspecified
        FROM agency_actions a
        LEFT JOIN snap_decision_outcomes s ON a.source_id = 'fns_fad' AND s.action_id = a.action_id
        LEFT JOIN reviewed_outcomes o ON o.action_id = a.action_id
        LEFT JOIN enforcement_tier_rules r ON r.record_table = 'agency_actions' AND r.source_id = a.source_id
          AND r.dataset = a.dataset AND r.enforcement_classification_id = a.enforcement_classification_id
          AND (a.source_id IS DISTINCT FROM 'fns_fad' OR r.record_stage = coalesce(s.decision_status, 'unresolved'))
    """
