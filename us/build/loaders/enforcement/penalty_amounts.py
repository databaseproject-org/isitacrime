"""Standardize reported penalties and use the Bureau of Labor Statistics consumer price index to adjust for inflation."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import require_working_root
import os
import sys
import glob
import json
import collections
from us.build.loaders.enforcement import derived as D
from us.build.loaders.enforcement import common as lib
from us.build.loaders.enforcement import paths as paths
DEFS = [
    ('DOL OSHA', 'inspections', 'proposed_and_current', 'initial penalty on the citation', 'current penalty after any informal settlement or contest decision', None),
    ('MSHA', 'violations', 'proposed_assessed_paid', 'proposed penalty in the assessed-violations file', 'current assessment (after any contest decision)', 'amount paid per the assessed-violations file'),
    ('DOL WHD', 'Wage', 'final_only', None, 'civil money penalty assessed (cmp_assd) on the concluded case', None),
    ('EPA', 'ICIS-FE', 'federal_penalty_and_collected', None, 'federal penalty (FED_PENALTY) of the case; excludes the state or local penalty (see epa_case_detail.state_local_penalty) and cost recovery', 'penalty collected (PENALTY_COLLECTED_AMT); can exceed the federal penalty when the collection includes other amounts (939 cases)'),
    ('FRA', 'safety', 'proposed_and_settlement', 'initial penalty (POCA)', 'final assessment or settlement amount', None),
    ('NOAA', 'civil', 'nova_assessed_paid', 'amount in the notice of violation and assessment (NOVA)', 'settlement or final assessed amount where the report gives one', 'amended amount, only where the report says paid in full'),
    ('PHMSA', 'pipeline', 'proposed_assessed_collected', 'proposed civil penalty', 'assessed civil penalty', 'collected civil penalty'),
    ('PHMSA', 'hazmat', 'collected_only', None, None, 'penalty collected on cases closed in the calendar year of the report'),
    ('FMCSA', 'closed', 'final_only', None, 'amount settled (settled_usd) in the closed case', None),
    ('FCC', 'enforcement', 'proposed_and_forfeiture', 'forfeiture proposed in a notice of apparent liability', 'forfeiture ordered', None),
    ('FERC', 'civil', 'final_only', None, 'civil penalty in the order (stipulation and consent agreement)', None),
    ('OFAC', 'civil', 'final_only', None, 'settlement or penalty amount on the year page (the page does not separate settled from assessed)', None),
    ('SEC', 'litigation', 'text_pattern', None, 'first "civil penalty ... $N" in the release text (pattern, not checked release by release; may be an amount sought or one defendant of several)', None),
    ('cftc', 'enforcement', 'final_only', None, 'civil monetary penalty in the first linked document; excludes restitution and disgorgement; list rows that are statements or annual reports were cleared', None),
    ('frb', 'enforcement', 'final_only', None, 'civil money penalty printed in the action name', None),
    ('occ', 'enforcement', 'final_only', None, 'civil money penalty Amount per respondent row; restitution amounts moved to redress_usd', None),
    ('fincen', 'enforcement', 'final_only', None, 'civil money penalty stated as imposed in the order', None),
    ('cfpb', 'actions', 'final_only', None, 'first civil money penalty figure in the page or order; redress excluded', None),
    ('BIS', 'export', 'final_only', None, 'penalty stated in the order text (may include a suspended part)', None),
    ('NHTSA', 'consent', 'final_only', None, 'total civil penalty in the consent order, including any deferred or contingent part', None),
    ('NRC', 'significant enforcement action pages', 'proposed_and_assessed', 'civil penalty proposed in a notice of violation (page text)', 'civil penalty in an order imposing a penalty or a confirmatory order (page text)', None),
    ('FDIC', 'orders.fdic.gov', 'final_only', None, 'sum of the CMP Amount column (civil money penalty per respondent) for the order; restitution is kept in fdic_order.restitution_total, not here', None),
    ('NRC', 'significant', 'final_only', None, 'civil penalty (CP) in the action label', None),
    ('USDA APHIS', 'awa', 'final_only', None, 'penalty stated in the decision or settlement', None),
    ('FSIS', 'administrative civil', 'final_only', None, 'stipulated penalty', 'amount paid where the report gives it'),
]
ROUND5 = [('TSA', 'proposed_and_assessed', [('penalty_proposed', 'penalty proposed in the annual summary (the first number of "proposed/assessed")'), ('penalty_assessed', 'final assessment printed in the summary; null when Pending or a warning'), ('penalty_paid', 'not given by this source (null)')]), ('FEC', 'conciliation_total', [('penalty_assessed', 'civil penalty in the conciliation agreement, summed over distinct amounts per MUR (the API repeats the agreement amount on each respondent); current MURs only'), ('penalty_proposed', 'not given (null)')]), ('ED', 'fine_not_read', [('penalty_assessed', 'fine amounts were not read (determination documents not fetched); null')])]
NOT_SEC_AP = "action_id not like 'sec:ap:%'"

def main():
    con = D.connect()
    m = collections.defaultdict(dict)
    for f in sorted(glob.glob(f'{paths.RAW}/bls/*.json')):
        for s in json.load(open(f))['Results']['series']:
            for x in s['data']:
                if x['period'].startswith('M') and x['period'] != 'M13' and (x['value'] != '-'):
                    m[int(x['year'])][int(x['period'][1:])] = float(x['value'])
    con.execute('create or replace table cpi_annual(year bigint primary key, cpi_u double, months bigint, note varchar)')
    for y in sorted(m):
        if y > 2025:
            continue
        n = len(m[y])
        con.execute('insert into cpi_annual values (?,?,?,?)', [y, round(sum(m[y].values()) / n, 3), n, 'average of the 12 monthly values' if n == 12 else 'average of the %d monthly values published (BLS did not publish October 2025)' % n])
    cpi25 = con.execute('select cpi_u from cpi_annual where year = 2025').fetchone()[0]
    con.execute('create or replace temp table penalty_fix_log(action_id varchar, column_name varchar, old_value double, new_value double, moved_to varchar, reason varchar)')
    con.execute("""insert into penalty_fix_log select action_id, 'penalty_assessed', penalty_assessed, null, 'redress_usd', 'OCC cease-and-desist order requiring restitution: the Amount is money to be repaid to customers, not a penalty'
                   from agency_action where source_label = 'occ' and action_type like '%Restitution%' and penalty_assessed is not null""")
    con.execute("update agency_action set redress_usd = penalty_assessed, penalty_assessed = null where source_label = 'occ' and action_type like '%Restitution%' and penalty_assessed is not null")
    con.execute("""insert into penalty_fix_log select action_id, 'penalty_assessed', penalty_assessed, null, null, 'CFTC list row is a chairman statement or an annual enforcement report, not an order; the figure is a total across other matters'
                   from agency_action where source_label = 'cftc' and (action_type like 'Statement of%' or action_type like 'FY % Division of Enforcement%') and penalty_assessed is not null""")
    con.execute("update agency_action set penalty_assessed = null where source_label = 'cftc' and (action_type like 'Statement of%' or action_type like 'FY % Division of Enforcement%') and penalty_assessed is not null")
    nfix = con.execute('select count(*) from penalty_fix_log').fetchone()[0]
    if nfix:
        lib.move_check_to_out(con, 'penalty_fix_log')
    con.execute('create or replace table penalty_def(source varchar, dataset_prefix varchar, column_name varchar, meaning varchar, penalty_kind varchar)')
    for ag, ds, kind, pr, a, pd in DEFS:
        for col, mean in (('penalty_proposed', pr), ('penalty_assessed', a), ('penalty_paid', pd)):
            con.execute('insert into penalty_def values (?,?,?,?,?)', [ag, ds, col, mean or 'not given by this source (null)', kind])
        con.execute(f'update agency_action set penalty_kind = ? where source_label = ? and dataset like ? and penalty_kind is null and {NOT_SEC_AP}', [kind, ag, ds + '%'])
    for ag, kind, cols in ROUND5:
        for col, mean in cols:
            con.execute('insert into penalty_def values (?,?,?,?,?)', [ag, ag, col, mean, kind])
        con.execute('update agency_action set penalty_kind = ? where source_label = ? and penalty_kind is null', [kind, ag])
    for col, mean in (('penalty_best', 'the most final amount the source gives: penalty_paid when above zero, else penalty_assessed, else penalty_proposed. penalty_best_basis says which'), ('penalty_best_2025usd', 'penalty_best times CPI-U annual average 2025 divided by that of the year of closed_date (opened_date if no closed_date). 2025 uses the 11 months BLS published. Null where the year is before 1950 or unknown'), ('redress_usd', 'money ordered as restitution or refund, not a penalty; never added to penalty columns')):
        con.execute("insert into penalty_def values ('all', '', ?, ?, 'all')", [col, mean])
    con.execute(f"update agency_action set penalty_kind = 'no_money_fields' where penalty_kind is null and {NOT_SEC_AP}")
    con.execute(f"update agency_action set\n        penalty_best = case when penalty_paid > 0 then penalty_paid when penalty_assessed is not null then penalty_assessed else penalty_proposed end,\n        penalty_best_basis = case when penalty_paid > 0 then 'paid' when penalty_assessed is not null then 'assessed' when penalty_proposed is not null then 'proposed' end,\n        penalty_best_year = case when substr(coalesce(closed_date, opened_date), 1, 4) between '1900' and '2030' then cast(substr(coalesce(closed_date, opened_date), 1, 4) as integer) end\n        where (penalty_paid is not null or penalty_assessed is not null or penalty_proposed is not null) and {NOT_SEC_AP}")
    con.execute("""update agency_action set penalty_best_year = case when substr(coalesce(closed_date, opened_date), 1, 4) between '1900' and '2030'
                   then cast(substr(coalesce(closed_date, opened_date), 1, 4) as integer) end where source_label in ('TSA', 'FEC', 'ED')""")
    con.execute("""update agency_action a set penalty_best_2025usd = a.penalty_best * ? / c.cpi_u from cpi_annual c
                   where c.year = a.penalty_best_year and a.penalty_best is not null and a.penalty_best_year between 1950 and 2025""", [cpi25])
    con.execute('update agency_action set penalty_best_2025usd = penalty_best where penalty_best is not null and penalty_best_year > 2025')
    D.method_def(con, 'agency_action.penalty_kind', [('definition', 'code per source describing what penalty_proposed, assessed and paid mean there; the words are in penalty_def')])
    D.method_def(con, 'agency_action.penalty_best', [('definition', 'see penalty_def row penalty_best')])
    con.execute('checkpoint')
    print('fixes logged', nfix, '| cpi 2025', cpi25)
    print(con.execute('select count(*), round(sum(penalty_best) / 1e9, 2), round(sum(penalty_best_2025usd) / 1e9, 2) from agency_action where penalty_best is not null').fetchone())
    print(con.execute('select penalty_kind, count(*) from agency_action group by 1 order by 2 desc').fetchall())
if __name__ == '__main__':
    require_working_root()
    main()
