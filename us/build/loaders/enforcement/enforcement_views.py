"""Build views that combine enforcement records and their statutory and regulatory links."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import connect_database, require_working_root
from us.build.atomic import own
import os
import sys
import duckdb
from us.build.loaders.enforcement import database as duck
from us.build.loaders.enforcement import penalty_links as pl
AGENCY_VIEWS = ['agencies', 'agency_aliases', 'agency_parent_links', 'cfr_chapter_agencies', 'agency_site_entries']
OLD_VIEWS = [
    'agency',
    'agency_alias',
    'agency_parent_link',
    'cfr_chapter_agency',
    'agency_site_entry',
    'rule_version',
    'agency_action_one_per_event',
    'agency_action_with_agency_name',
    'rule_enforcement_by_link_level',
    'rule_enforcement_by_section',
    'charge_cite_not_in_rules',
]
TIER = """case when coalesce(a.penalty_assessed_usd, 0) > 0 or coalesce(a.penalty_paid_usd, 0) > 0
                or (r.penalty_test like '%penalty_proposed%' and coalesce(a.penalty_proposed_usd, 0) > 0)
           then r.enforcement_tier_with_penalty else r.enforcement_tier end"""
VIEWS = {
    'rule_versions': 'select * from federal_rules.rule_versions',
    'tiered_agency_actions': f"\nselect a.*, {TIER} as enforcement_tier, r.tier_rule as enforcement_tier_rule, r.instrument_key,\n       case a.is_respondent_individual when true then 'individual' when false then 'organization' else 'unknown' end as respondent_type\nfrom agency_actions a\nleft join enforcement_tier_rules r on r.record_table = 'agency_actions' and r.source_id = a.source_id and r.dataset = a.dataset\n     and r.record_type = a.action_type",
    'named_agency_actions': """select x.*, g.agency_name, g.short_name as agency_short_name
from tiered_agency_actions x left join federal_reference.agencies g using (agency_id)""",
    'event_primary_agency_actions': 'select * from tiered_agency_actions where is_event_primary',
    'tiered_cases': """select c.*, r.enforcement_tier, r.tier_rule as enforcement_tier_rule, c.n_courtlistener_records > 0 as has_courtlistener_record,
       c.n_courtlistener_records = 0 as is_fjc_only
from cases c left join enforcement_tier_rules r on r.record_table = 'cases' and r.record_type = c.case_type""",
    'tiered_documents': """select d.*, k.source_id, r.enforcement_tier, r.tier_rule as enforcement_tier_rule
from documents d left join document_kinds k on k.document_kind = d.document_kind
left join enforcement_tier_rules r on r.record_table = 'documents' and r.record_type = d.document_kind
     and r.record_stage is not distinct from d.stage""",
    'named_agency_coverages': """select c.*, g.agency_name, g.mission_category, g.rollup_group, g.org_type
from agency_coverages c left join federal_reference.agencies g using (agency_id)""",
    'charge_cites_not_in_rules': """
with c as (select c.charge_id, c.cfr_section_id, c.statute_id,
                  coalesce(c.charge_date, case when ci.docket_year is not null then make_date(cast(ci.docket_year as integer), 1, 1) end) as charge_date,
                  case when c.charge_date is not null then c.charge_date_precision when ci.docket_year is not null then 'year' end as charge_date_precision
           from charges c left join cases ci using (case_id))
select c.charge_id, n.id_kind, n.cited_id, n.outcome, n.rule, c.charge_date, c.charge_date_precision, n.removed_date,
       case when n.removed_date is null or c.charge_date is null
                 or (c.charge_date_precision = 'year' and year(n.removed_date) = year(c.charge_date)) then null
            else c.charge_date < n.removed_date end as is_charged_before_removal,
       n.successor_ids, n.applies_through_cfr_section_id
from c join cited_ids_not_in_rules n on n.id_kind = 'cfr_section' and n.cited_id = c.cfr_section_id
union all
select c.charge_id, n.id_kind, n.cited_id, n.outcome, n.rule, c.charge_date, c.charge_date_precision, n.removed_date,
       case when n.removed_date is null or c.charge_date is null
                 or (c.charge_date_precision = 'year' and year(n.removed_date) = year(c.charge_date)) then null
            else c.charge_date < n.removed_date end,
       n.successor_ids, n.applies_through_cfr_section_id
from c join statute_id_respellings m on m.printed_statute_id = c.statute_id
join cited_ids_not_in_rules n on n.id_kind = 'statute' and n.cited_id = m.statute_id""",
    'charge_cfr_successors': """
with c as (select c.charge_id, c.cfr_section_id, c.cfr_paragraph,
                  coalesce(c.charge_date, case when ci.docket_year is not null then make_date(cast(ci.docket_year as integer), 1, 1) end) as charge_date
           from charges c left join cases ci using (case_id)
           where c.cfr_section_id in (select cfr_section_id from cfr_cite_successors)),
h as (select c.charge_id, c.cfr_section_id, c.cfr_paragraph, c.charge_date, t.*,
             t.old_paragraph is not null and c.cfr_paragraph is not null and starts_with(c.cfr_paragraph, t.old_paragraph) as is_paragraph_match
      from c join cfr_cite_successors t using (cfr_section_id)
      where (c.charge_date is null and t.is_last_change)
         or (c.charge_date is not null and (t.applies_after_date is null or c.charge_date > t.applies_after_date)
             and (t.applies_through_date is null or c.charge_date <= t.applies_through_date)))
select charge_id, cfr_section_id, cfr_paragraph, charge_date, change_date, change_document_number, change_fr_document_id, change_kind,
       successor_status, old_paragraph, new_cfr_section_id, current_cfr_section_id, chain_outcome, is_paragraph_match, cfr_successor_id
from h
qualify not (bool_or(is_paragraph_match) over (partition by charge_id) and old_paragraph is not null and not is_paragraph_match)""",
    'link_level_rule_enforcement_counts': """select cfr_section_id, link_level, link_basis, source_id, count(*) as n_charges, count(distinct action_id) as n_actions
from charges where cfr_section_id is not null group by 1, 2, 3, 4""",
    'section_rule_enforcement_counts': """select r.cfr_section_id, r.source_id, r.n_charges, r.n_actions, cov.first_year, cov.last_year
from (select cfr_section_id, source_id, count(*) as n_charges, count(distinct action_id) as n_actions from charges
      where cfr_section_id is not null and link_level in ('section', 'paragraph') group by 1, 2) r
left join (select source_id, min(calendar_year) as first_year, max(calendar_year) as last_year from source_coverage_years where status = 'data'
           group by 1) cov using (source_id)""",
}
NEEDS = {'charge_cites_not_in_rules': {'cited_ids_not_in_rules', 'statute_id_respellings'}, 'charge_cfr_successors': {'cfr_cite_successors'}, 'section_rule_enforcement_counts': {'source_coverage_years'}, 'named_agency_coverages': {'agency_coverages'}}

def main():
    db = pl.env_db() or duck.ENFORCEMENT_DB
    con = connect_database(own(db))
    con.execute(f"attach '{duck.REFERENCE_DB}' as federal_reference (read_only)")
    con.execute(f"attach '{duck.RULES_DB}' as federal_rules (read_only)")
    have = {r[0] for r in con.execute('select table_name from duckdb_tables() where database_name = current_database()').fetchall()}
    for v in OLD_VIEWS:
        con.execute(f'drop view if exists {v}')
    for v in AGENCY_VIEWS:
        con.execute(f'create or replace view {v} as select * from federal_reference.{v}')
    for v, sql in VIEWS.items():
        if not NEEDS.get(v, set()) <= have:
            print(f'{v} left out: no {sorted(NEEDS[v] - have)} table yet (07a, 19 and 76 make them)')
            continue
        if v in have:
            con.execute(f'drop table {v}')
        con.execute(f'create or replace view {v} as {sql}')
    con.commit()
    print('views', [r[0] for r in con.execute('select view_name from duckdb_views() where database_name = current_database() and not internal order by 1').fetchall()])
if __name__ == '__main__':
    require_working_root()
    main()
