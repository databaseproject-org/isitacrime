"""Create database views for federal rules, citations, penalties and offense counts."""


import json
from pathlib import Path

from us.build import reference

JUDGED = {'criminal_exposure': 'exposure', 'conduct_rule': 'conduct_rule', 'mens_rea_category': 'mens_rea',
          'penalty_class_category': 'class', 'misdemeanor_felony': 'class_detail', 'rule_category': 'rule_category'}


LAYERS = ('after_triage', 'current')
MAIN_TABLE_VIEW = {'current': 'sections_main_table', 'after_triage': 'sections_main_table_after_triage'}
WIDE_VIEW = {'current': 'sections_main_table_wide', 'after_triage': 'sections_main_table_wide_after_triage'}
VALUES_VIEW = {'current': 'section_values', 'after_triage': 'section_values_after_triage'}
VALUES_TABLE = {'current': 'facts', 'after_triage': 'facts_after_triage'}

PUBLISHED_LABEL = {'after_triage': 'v7t', 'current': 'v8'}


def _q(c):
    return '"' + c.replace('"', '""') + '"'


FINE_3571E = ('us:usc:12:4636b', 'us:usc:13:305', 'us:usc:16:6811', 'us:usc:18:248', 'us:usc:18:3', 'us:usc:18:373',
              'us:usc:42:2273', 'us:usc:42:7412', 'us:usc:49:11908')


def create_penalty_views(con):


    have = {r[0] for r in con.execute("select table_name from duckdb_tables()").fetchall()}
    if 'penalty_tiers' not in have:
        return

    fact = 'penalty_fact_rungs' in have
    con.execute("""
      create or replace view single_rung_penalty_tiers as
      select t.tier_id, t.statute_id, t.position, t.cite, t.paragraphs, t.act_quote,
             coalesce(g.max_term, s.max_term) as max_term, coalesce(g.max_term_days, s.max_term_days) as max_term_days,
             coalesce(g.is_life_term, s.is_life_term) as is_life_term, coalesce(g.min_term, s.min_term) as min_term,
             coalesce(g.min_term_days, s.min_term_days) as min_term_days, coalesce(g.fine, s.fine) as fine,
             coalesce(g.fine_max_usd, s.fine_max_usd) as fine_max_usd,
             coalesce(coalesce(g.fine, s.fine) = 'under title 18', false) as is_fined_under_title_18,
             coalesce(g.term_basis, s.term_basis) as term_basis, t.term_quote,
             coalesce(o.mental_state, s.mental_state) as mental_state, coalesce(o.alternatives, s.alternatives) as alternatives,
             coalesce(o.further_intent, s.further_intent) as further_intent, coalesce(o.knowledge_of_law, s.knowledge_of_law) as knowledge_of_law,
             coalesce(o.is_also_willful, s.is_also_willful) as is_also_willful, coalesce(o.purpose_required, s.purpose_required) as purpose_required,
             t.mental_state_quote, t.pending, t.lower_rung_of, t.lower_rung_of_tier, coalesce(l.n_steps, 0) as n_steps,
             t.is_hand_corrected, t.reader, t.provenance_kind, t.read_id, t.load_id,
             coalesce(g.offense_class, s.offense_class) as offense_class, coalesce(g.offense_class_rule, s.offense_class_rule) as offense_class_rule,
             coalesce(g.fine_basis, s.fine_basis) as fine_basis, t.offense_id, t.base_grade_id, t.ladder_id
      from penalty_tiers t
      join penalty_sections s on s.statute_id = t.statute_id
      join penalty_offenses o on o.offense_id = t.offense_id
      join penalty_grades g on g.grade_id = t.base_grade_id
      left join penalty_ladders l on l.ladder_id = t.ladder_id""")


    if fact:
        con.execute("""
          create or replace view penalty_tier_rungs as
          select r.tier_id, r.rung_step, r.fact_kind, r.deciding_fact, r.quote, r.rule,
                 case when r.rung_step = 0 then b.max_term else g.max_term end as max_term,
                 case when r.rung_step = 0 then b.max_term_days else g.max_term_days end as max_term_days,
                 case when r.rung_step = 0 then b.min_term else g.min_term end as min_term,
                 case when r.rung_step = 0 then b.fine else g.fine end as fine,
                 case when r.rung_step = 0 then b.offense_class else g.offense_class end as offense_class,
                 case when coalesce(case when r.rung_step = 0 then b.offense_class else g.offense_class end, '') like '%felony' then 'felony'
                      when coalesce(case when r.rung_step = 0 then b.offense_class else g.offense_class end, '') like '%misdemeanor' then 'misdemeanor'
                      when case when r.rung_step = 0 then b.offense_class else g.offense_class end = 'infraction' then 'infraction' end as grade_level,
                 case when r.rung_step = 0 then t.base_grade_id else g.grade_id end as grade_id
          from penalty_fact_rungs r join penalty_tiers t on t.tier_id = r.tier_id
          join single_rung_penalty_tiers b on b.tier_id = r.tier_id
          left join penalty_grades g on g.ladder_id = t.ladder_id and g.grade_kind = 'step' and g.step = r.rung_step""")
        rung_agg = """(select tier_id, arg_min(max_term, coalesce(max_term_days, 0)) as lo_term, arg_max(max_term, coalesce(max_term_days, 0)) as hi_term,
                            min(max_term_days) as lo_days, max(max_term_days) as hi_days,
                            arg_min(offense_class, coalesce(max_term_days, 0)) as lo_class, arg_max(offense_class, coalesce(max_term_days, 0)) as hi_class,
                            string_agg(distinct grade_level, ' or ' order by grade_level) as levels
                     from penalty_tier_rungs group by 1)"""
    else:
        rung_agg = "(select null::varchar tier_id, null::varchar lo_term, null::varchar hi_term, null::integer lo_days, null::integer hi_days, null::varchar lo_class, null::varchar hi_class, null::varchar levels where false)"


    con.execute(f"""
      create or replace view flat_penalty_tiers as
      select f.* replace (
               case when r.tier_id is null then f.max_term when r.lo_term = r.hi_term then r.lo_term else r.lo_term || ' to ' || r.hi_term end as max_term,
               case when r.tier_id is null then f.max_term_days end as max_term_days,
               case when r.tier_id is null then f.offense_class when r.lo_class = r.hi_class then r.lo_class
                    else r.lo_class || ' to ' || r.hi_class end as offense_class),
             r.tier_id is not null as is_fact_keyed,
             coalesce(r.lo_days, f.max_term_days) as max_term_days_low, coalesce(r.hi_days, f.max_term_days) as max_term_days_high,
             case when r.tier_id is not null then r.levels
                  when f.offense_class like '%felony' then 'felony' when f.offense_class like '%misdemeanor' then 'misdemeanor'
                  when f.offense_class = 'infraction' then 'infraction' end as grade_levels
      from single_rung_penalty_tiers f left join {rung_agg} r on r.tier_id = f.tier_id""")


    con.execute("""
      create or replace view penalty_section_ranges as
      with lv as (
        select f.statute_id, f.tier_id, f.max_term_days_low as lo, f.max_term_days_high as hi, unnest(string_split(f.grade_levels, ' or ')) as lvl
        from flat_penalty_tiers f
        union all
        select f.statute_id, f.tier_id, null, s.max_term_days,
               case when s.offense_class like '%felony' then 'felony' when s.offense_class like '%misdemeanor' then 'misdemeanor'
                    when s.offense_class = 'infraction' then 'infraction' end
        from penalty_tiers t join penalty_grades s on s.ladder_id = t.ladder_id and s.grade_kind = 'step' join flat_penalty_tiers f on f.tier_id = t.tier_id)
      select statute_id, min(lo) as max_term_days_low, max(hi) as max_term_days_high,
             string_agg(distinct lvl, ' or ' order by lvl) as grade_levels,
             bool_or(tier_id in (select tier_id from flat_penalty_tiers where is_fact_keyed)) as has_fact_keyed_tiers,
             count(distinct tier_id) as n_tiers
      from lv group by 1""")

    con.execute("""
      create or replace view flat_penalty_steps as
      select t.tier_id, g.step, g.circumstance, g.condition, g.max_term, g.max_term_days, g.is_life_term, g.min_term, g.min_term_days,
             g.fine, g.fine_max_usd, g.quote, g.provenance_kind, g.read_id, g.load_id, g.offense_class, g.fine_basis, g.grade_id, g.ladder_id
      from penalty_tiers t join penalty_grades g on g.ladder_id = t.ladder_id and g.grade_kind = 'step'""")

    con.execute("""
      create or replace view penalty_tier_targets as
      select t.tier_id, x.*
      from penalty_tiers t join penalty_targets x
        on (x.owner_level = 'offense' and x.owner_id = t.offense_id) or (x.owner_level = 'section' and x.owner_id = t.statute_id)""")


    con.execute(f"""
      create or replace view penalty_tier_fines as
      with f as (
        select f.*, regexp_replace(regexp_split_to_array(regexp_replace(coalesce(f.fine, ''), '\\([^)]*\\)', '', 'g'),
                                                         '(?i)organization|corporation|other than an individual')[1], '\\s+', ' ', 'g') as fine_person
        from flat_penalty_tiers f),
      g as (
        select f.*, coalesce(f.fine_max_usd,
                   case when f.fine_basis = 'as read' then
                        list_max(list_transform(regexp_extract_all(f.fine_person, '\\$([0-9][0-9,]*(?:\\.[0-9]+)?)', 1),
                                                x -> cast(replace(x, ',', '') as double)))
                        * case when regexp_matches(f.fine_person, '\\$[0-9,.]+ million') then 1000000 else 1 end end) as fine_stated_usd,
               regexp_matches(coalesce(f.fine, ''), '(?i)each day|per day|for each|per violation|each violation') as is_per_unit,
               coalesce(f.fine, '') ilike '%court-martial%' as is_court_martial
        from f)
      select g.tier_id, g.fine, g.fine_basis, g.offense_class,
             case when regexp_matches(coalesce(g.fine, ''), '(?i)each day|per day|a day') then 'day'
                  when regexp_matches(coalesce(g.fine, ''), '(?i)each violation|per violation|for each') then 'violation' end as fine_per_unit,
             case when g.fine_basis in ('schedule', 'schedule or amount') then s.individual_max_usd end as individual_max_usd,
             case when g.fine_basis in ('schedule', 'schedule or amount') then s.organization_max_usd end as organization_max_usd,
             case when g.fine_basis in ('schedule', 'schedule or amount') then s.individual_max_if_death_usd end as individual_max_if_death_usd,
             case when g.fine_basis in ('schedule', 'schedule or amount') then s.organization_max_if_death_usd end as organization_max_if_death_usd,
             case when g.fine_basis in ('schedule', 'schedule or amount') then s.alternative end as alternative,
             g.fine_stated_usd,
             case when x.statute_id is not null or g.is_per_unit or g.is_court_martial or s.offense_class is null then g.fine_stated_usd
                  else greatest(coalesce(g.fine_stated_usd, 0), s.individual_max_usd) end as fine_3571_individual_usd,
             case when x.statute_id is not null or g.is_per_unit or g.is_court_martial or s.offense_class is null then null
                  else greatest(coalesce(g.fine_stated_usd, 0), s.organization_max_usd) end as fine_3571_organization_usd,
             case when x.statute_id is not null then 'stated amount controls: the law names 18 U.S.C. 3571 and sets its own amount (3571(e))'
                  when s.offense_class is null then 'no class: 3571 not applied'
                  when g.is_court_martial then 'court-martial fine: 3571 not applied'
                  when g.is_per_unit then 'fine per day or per violation: as printed (a total can pass the class amount)'
                  when g.fine_basis in ('schedule', 'schedule or amount') then 'fined under title 18: the 3571 amount for the class'
                  when g.fine_stated_usd is null then 'no amount printed: the 3571 amount for the class'
                  when g.fine_stated_usd < s.individual_max_usd then 'printed amount below the 3571 amount for the class: 3571 amount'
                  else 'printed amount at or above the 3571 amount for the class: printed amount' end as fine_3571_rule
      from g left join penalty_fine_schedules s on s.offense_class = g.offense_class
      left join (select unnest([{', '.join(repr(x) for x in FINE_3571E)}]) as statute_id) x on x.statute_id = g.statute_id""")


    con.execute("""
      create or replace view penalty_tier_limits as
      select limit_id, tier_id, limit_kind, limit_text, covers, quote, quote_from_printed, quote_from_statute_ids, defined_as,
             definition_cites_printed, definition_statute_ids, notes, read, reader, read_date, source_file, provenance_kind, read_id, load_id
      from penalty_limits where not coalesce(is_authorization_restated, false)""")


STEM_SQL = """case when length(w) > 4 and suffix(w, 'ies') then left(w, length(w) - 3) || 'y'
                 when length(w) > 5 and suffix(w, 'ing') then left(w, length(w) - 3)
                 when length(w) > 4 and suffix(w, 'ed') then left(w, length(w) - 2)
                 when length(w) > 4 and suffix(w, 'es') and not suffix(w, 'ses') then left(w, length(w) - 2)
                 when length(w) > 3 and suffix(w, 's') and not suffix(w, 'ss') then left(w, length(w) - 1)
                 else w end"""
MACROS = (f"create or replace temp macro rc_stem(w) as ({STEM_SQL})",
          """create or replace temp macro rc_words(h) as list_distinct(list_transform(
               list_filter(regexp_split_to_array(lower(coalesce(h, '')), '[^a-z0-9-]+'), x -> length(trim(x, '-')) > 0),
               x -> rc_stem(trim(x, '-'))))""")

REACH_SQL = """
      with recursive t as (
        select target_id, owner_id, statute_id, role, chapter_cfr_node_ids, issued_under_statute_ids,
               target_kind = 'regulation' or coalesce(instrument_class = 'regulation or general rule', false) as is_reg
        from {targets}
        where target_kind = 'regulation' or instrument_class = 'regulation or general rule'

           or target_id in (select target_id from {routes} where route in ('statute_grant', 'order_place', 'agency_statement', 'chain_rule'))),
      sc as (select unnest(target_ids) as target_id, scope_id from penalty_scopes),
      g as (
        select t.target_id, t.owner_id, t.statute_id, t.role, t.chapter_cfr_node_ids, ss.statute_id as grant_statute_id,
               case when ss.in_scope then 'scope' else 'named apart from the scope' end as grant_from, sc.scope_id, null::varchar as section_number
        from t join sc using (target_id) join penalty_scope_sections ss on ss.scope_id = sc.scope_id
        where t.is_reg
        union all
        select target_id, owner_id, statute_id, role, chapter_cfr_node_ids, unnest(issued_under_statute_ids) as grant_statute_id, 'issued_under', null, null
        from t where t.is_reg and issued_under_statute_ids is not null and target_id not in (select target_id from sc)
        union all


        select t.target_id, t.owner_id, t.statute_id, t.role, t.chapter_cfr_node_ids, r.grant_statute_id, 'general_rulemaking', null, r.section_number
        from t join {routes} r on r.target_id = t.target_id and r.route = 'general_rulemaking'
        union all

        select distinct t.target_id, t.owner_id, t.statute_id, t.role, t.chapter_cfr_node_ids, r.grant_statute_id, 'statute_grant', null::varchar, null::varchar
        from t join {routes} r on r.target_id = t.target_id and r.route = 'statute_grant'
        union all



        select distinct t.target_id, t.owner_id, t.statute_id, t.role, t.chapter_cfr_node_ids, r.grant_statute_id, 'chain_rule', null::varchar, null::varchar
        from t join {routes} r on r.target_id = t.target_id and r.route = 'chain_rule'),
      e0 as (
        select g.* exclude (section_number), e.dst as cfr_section_id, try_cast(json_extract_string(e.attrs, '$.precision_rank') as integer) as precision_rank,
               json_extract_string(e.attrs, '$.precision') as precision, json_extract_string(e.attrs, '$.grant_check.answer') as pair_check,
               cast(json_extract(e.attrs, '$.level') as varchar) as level, s.parent as p1
        from g join edges e on e.kind = 'authorizes' and e.src = g.grant_statute_id
        join nodes s on s.id = e.dst and s.kind = 'cfr_section'
        where g.section_number is null or regexp_extract(e.dst, '^us:cfr:26:[0-9A-Za-z]+[.]([0-9A-Za-z]+)-', 1) = g.section_number),




      pl as (select target_id, cfr_node_id as place_id, grant_statute_id as definition_statute_id, route from {routes}
             where route in ('place_definition', 'order_place', 'agency_statement')),
      pd(target_id, place_id, route, definition_statute_id, id, kind) as (
        select pl.target_id, pl.place_id, pl.route, pl.definition_statute_id, n.id, n.kind from pl join nodes n on n.id = pl.place_id
        union all
        select pd.target_id, pd.place_id, pd.route, pd.definition_statute_id, n.id, n.kind from pd join nodes n on n.parent = pd.id
        where n.kind in ('cfr_subchapter', 'cfr_part', 'cfr_subpart', 'cfr_subject_group', 'cfr_section')),
      pds as (select target_id, id, min(route) as route, min(definition_statute_id) as definition_statute_id from pd
              where kind = 'cfr_section' group by all),
      e1 as (
        select * from e0
        union all
        select t.target_id, t.owner_id, t.statute_id, t.role, t.chapter_cfr_node_ids, pds.definition_statute_id, pds.route, null,
               pds.id, null::integer, null::varchar, null::varchar, null::varchar, s.parent
        from pds join t on t.target_id = pds.target_id join nodes s on s.id = pds.id
        where not exists (select 1 from e0 where e0.target_id = pds.target_id and e0.cfr_section_id = pds.id)),
      cite as (
        select e.dst as cfr_section_id, json_extract_string(e.attrs, '$.precision') as precision,
               cast(json_extract(e.attrs, '$.level') as varchar) as level, count(distinct e.src) as cite_members
        from edges e
        where e.kind = 'authorizes' and try_cast(json_extract_string(e.attrs, '$.precision_rank') as integer) between 4 and 6
          and e.dst in (select cfr_section_id from e1)
        group by all),
      within as (
        select target_id, cfr_section_id, precision, level, count(distinct grant_statute_id) as in_grants
        from e1 where grant_from in ('scope', 'named apart from the scope', 'chain_rule') and precision_rank between 4 and 6 group by all),
      e as (
        select e1.* exclude (level),
               e1.grant_from in ('scope', 'named apart from the scope', 'chain_rule') and e1.precision_rank between 4 and 6 and w.in_grants = c.cite_members as cite_within_grants
        from e1 left join cite c on c.cfr_section_id = e1.cfr_section_id and c.precision = e1.precision and c.level = e1.level
        left join within w on w.target_id = e1.target_id and w.cfr_section_id = e1.cfr_section_id and w.precision = e1.precision and w.level = e1.level),
      a as (
        select e.*,
               list_filter([n1.id, n2.id, n3.id, n4.id, n5.id], x -> x is not null) as up,
               list_filter([n1.kind, n2.kind, n3.kind, n4.kind, n5.kind], x -> x is not null) as up_kind
        from e left join nodes n1 on n1.id = e.p1 left join nodes n2 on n2.id = n1.parent left join nodes n3 on n3.id = n2.parent
               left join nodes n4 on n4.id = n3.parent left join nodes n5 on n5.id = n4.parent),
      b as (
        select a.*, list_filter(a.up, (x, i) -> a.up_kind[i] = 'cfr_part')[1] as cfr_part_id,
               list_filter(a.up, (x, i) -> a.up_kind[i] = 'cfr_subpart')[1] as cfr_subpart_id,
               list_filter(a.up, (x, i) -> a.up_kind[i] in ('cfr_chapter', 'cfr_subtitle')) as chapters
        from a),

      hw as (
        select id, rc_words(json_extract_string(attrs, '$.heading')) as words from nodes
        where id in (select cfr_section_id from b union select cfr_subpart_id from b union select cfr_part_id from b)),


      st as (select owner_id as target_id, why, terms, required_terms, not starts_with(coalesce(words, ''), 'target: []') as own_words from {terms} where owner_kind = 'target'),

      sl as (select target_id, grant_statute_id, min(section_number) as subs from {routes} where route = 'subsection_limit' group by all),
      ssn as (select target_id, grant_statute_id, cfr_node_id,
                     case when bool_or(route = 'subsection_not_issued') then 'not_issued' when bool_or(route = 'subsection_shown') then 'shown'
                          else 'other' end as sub_state
              from {routes} where route in ('subsection_shown', 'subsection_other', 'subsection_not_issued') group by all),
      ncite as (select distinct target_id, grant_statute_id, cfr_node_id from {routes} where route = 'note_cite'),
      nv as (select distinct target_id from {routes} where route = 'not_violation'),
      sgt as (select target_id, grant_statute_id, string_split(coalesce(min(quote), ''), ' ') as terms from {routes}
              where route = 'statute_grant_terms' group by all),
      plt as (select distinct target_id from pl),


      chl as (select target_id, grant_statute_id, list(cfr_node_id) as units from {routes} where route = 'chain_limit' group by all),


      dl as (select target_id, min(section_number) as dkind, min(split_part(quote, ' :: ', 1)) as nouns from {routes} where route = 'document_limit' group by 1),
      dtx as (select id, lower(text) as t from nodes where id in (select cfr_section_id from b where target_id in (select target_id from {routes} where route = 'document_limit'))),
      gt as (select owner_id as grant_statute_id, terms from {terms} where owner_kind = 'grant'),



      nd as (select cfr_section_id, duty_label, duty_label = 'no duty (model read)' as is_from_read from {noduty}),




      aip as (select regexp_extract(cfr_section_id, '^(us:cfr:[^:]+:[^.:]+)', 1) as part_id from {duty_all} group by 1
              having avg(case when duty_label = 'duties on the public' then 1 else 0 end) <= 0.10),
      ug as (select target_id from {unit_targets}),
      rsl as (select distinct src, dst from edges where kind = 'authorizes' and route in ('old_numbering_cite', 'act_section_cite', 'public_law_cite')
              and dst in (select cfr_section_id from nd)),
      f as (
        select b.*, u.answer as unit_check, st.why as subject_why,
               coalesce(nd.is_from_read, false) as nd_from_read,
               case when nd.cfr_section_id is not null and (ug.target_id is not null or rsl.src is not null) then nd.duty_label
                    when nd.duty_label in ('procedure or organization', 'no duty (model read)') and b.grant_from in ('statute_grant', 'chain_rule') and aipj.part_id is not null
                    then 'procedure or organization in an agency-internal part' end as no_duty_broad,
               b.grant_from in ('place_definition', 'order_place', 'agency_statement') or p.place_id is not null as in_place,
               plt.target_id is not null as has_place,
               case when b.grant_from in ('place_definition', 'order_place', 'agency_statement') then b.grant_from else p.route end as place_route,
               sl.subs is not null as sub_limited, (dl.target_id is not null or coalesce(not dc.is_added_to_document_test, false)) as doc_limited, case when coalesce(not dc.is_added_to_document_test, false) then coalesce(dc.is_duty_shown, false) when coalesce(dc.is_added_to_document_test and dc.is_duty_shown, false) then true when dl.target_id is null then true when dl.dkind = 'ban' then coalesce(regexp_matches(dtx.t, '(?:disclos[^.;]{{0,200}}\\b(?:shall not|may not|must not|prohibited|only)\\b)|(?:\\b(?:shall not|may not|must not|no [a-z ]{{0,40}}shall|prohibited|only)\\b[^.;]{{0,200}}disclos)'), false) else coalesce(regexp_matches(dtx.t, '(?:\\b(?:shall|must|required|requires)\\b[^.;]{{0,200}}\\b(?:' || dl.nouns || '))|(?:\\b(?:' || dl.nouns || ')[a-z]*\\b[^.;]{{0,200}}\\b(?:shall|must|required)\\b)'), false) end as doc_ok, coalesce(ss1.sub_state, ss2.sub_state) as sub_state,
               nc.target_id is not null as note_only,
               coalesce(chl.units is not null and not list_has_any(chl.units, list_concat(b.up, [b.cfr_section_id])), false) as chain_out,

               case when list_has_any(j141.act_names, coalesce(x141.act_names, [])) then null else array_to_string(j141.act_names, ' / ') end as other_law,
               coalesce(a150.cfr_node_ids is not null and not list_has_any(a150.cfr_node_ids, list_concat(b.chapters, [b.cfr_part_id]))
                        and not ({r150_exempt} and list_has_any(coalesce(a150.imposing_cfr_node_ids, []), list_concat(b.chapters, [b.cfr_part_id]))), false) as agency_out,
               case when a150.cfr_node_ids is null then null else list_has_any(a150.cfr_node_ids, list_concat(b.chapters, [b.cfr_part_id])) end as agency_in, nv.target_id is not null as not_violation,
               b.grant_from <> 'statute_grant' or coalesce(len(list_intersect(list_distinct(list_concat(hs.words, coalesce(hsp.words, []))), sgt.terms))
                                                         >= case when len(sgt.terms) >= 3 then 2 else 1 end, false) as sg_subject_ok,
               case when st.why is null then null
                    when st.why = 'subject_limited' then
                         list_has_any(list_concat(hs.words, coalesce(hsp.words, []), coalesce(hp.words, [])), st.terms)
                         and (len(coalesce(st.required_terms, [])) = 0
                              or list_has_all(list_concat(hs.words, coalesce(hsp.words, []), coalesce(hp.words, [])), st.required_terms))
                    else list_has_any(hs.words, st.terms) or (not coalesce(st.own_words, false) and list_has_any(hs.words, coalesce(gt.terms, []))) end as is_subject_matched
        from b {unit}
        left join plt on plt.target_id = b.target_id
        left join (select b2.target_id, b2.cfr_section_id, min(pl.place_id) as place_id, min(pl.route) as route
                   from (select distinct target_id, cfr_section_id, up from b where target_id in (select target_id from plt)) b2
                   join pl on pl.target_id = b2.target_id and (list_contains(b2.up, pl.place_id) or pl.place_id = b2.cfr_section_id)
                   group by all) p on p.target_id = b.target_id and p.cfr_section_id = b.cfr_section_id
        left join sl on sl.target_id = b.target_id and sl.grant_statute_id = b.grant_statute_id
        left join chl on chl.target_id = b.target_id and chl.grant_statute_id = b.grant_statute_id and b.grant_from = 'chain_rule'
        left join dl on dl.target_id = b.target_id left join dtx on dtx.id = b.cfr_section_id
        left join ssn ss1 on ss1.target_id = b.target_id and ss1.grant_statute_id = b.grant_statute_id and ss1.cfr_node_id = b.cfr_section_id
        left join ssn ss2 on ss2.target_id = b.target_id and ss2.grant_statute_id = b.grant_statute_id and ss2.cfr_node_id = b.cfr_part_id
        left join ncite nc on nc.target_id = b.target_id and nc.grant_statute_id = b.grant_statute_id and nc.cfr_node_id = b.cfr_part_id
        left join nv on nv.target_id = b.target_id
        left join {act_cites} j141 on j141.grant_statute_id = b.grant_statute_id and j141.cfr_section_id = b.cfr_section_id
        left join {act_pen} x141 on x141.statute_id = b.statute_id
        left join {agency} a150 on a150.target_id = b.target_id
        left join {duty} dc on dc.target_id = b.target_id and dc.cfr_section_id = b.cfr_section_id
        left join sgt on sgt.target_id = b.target_id and sgt.grant_statute_id = b.grant_statute_id
        left join st on st.target_id = b.target_id and not coalesce(dc.is_subject_test_replaced, false)
        left join gt on gt.grant_statute_id = b.grant_statute_id
        left join hw hs on hs.id = b.cfr_section_id left join hw hsp on hsp.id = b.cfr_subpart_id left join hw hp on hp.id = b.cfr_part_id
        left join nd on nd.cfr_section_id = b.cfr_section_id
        left join aip aipj on aipj.part_id = regexp_extract(b.cfr_section_id, '^(us:cfr:[^:]+:[^.:]+)', 1)
        left join ug on ug.target_id = b.target_id and b.grant_from = 'issued_under'
        left join rsl on rsl.src = b.grant_statute_id and rsl.dst = b.cfr_section_id),
      k as (
        select f.*,

               coalesce(f.pair_check = 'yes', false) or coalesce(f.unit_check = 'yes', false) as check_yes,
               coalesce(f.pair_check = 'no', false) or coalesce(f.unit_check = 'no', false) as check_no,
               coalesce(f.precision_rank <= 3, false) and not f.note_only as exact,

               f.sub_limited and coalesce(f.sub_state, '') <> 'shown' and not coalesce(f.unit_check = 'yes', false) as sub_unshown,
               coalesce(f.is_subject_matched, false) as subject_ok, f.doc_limited and not f.doc_ok and not (coalesce(f.pair_check = 'yes', false) or coalesce(f.unit_check = 'yes', false)) as doc_unshown,

               coalesce(f.cite_within_grants, false) and not (f.has_place and not coalesce(f.in_place, false)) as cwg
        from f)
      select k.cfr_section_id, k.target_id, k.owner_id, k.statute_id, k.role, k.grant_statute_id, k.grant_from, k.scope_id, k.cfr_part_id,
             k.precision_rank, k.precision, k.pair_check, k.unit_check, coalesce(k.cite_within_grants, false) as is_cite_within_grants,
             coalesce(k.agency_in, case when k.chapter_cfr_node_ids is null then null else list_has_any(k.chapter_cfr_node_ids, k.chapters) end) as in_agency_chapters,
             case when k.subject_why is null then null else k.subject_ok end as is_subject_matched,
             case when coalesce(k.in_place, false) then 'settled'
                  when k.no_duty_broad is not null then 'excluded'
                  when k.chain_out then 'excluded'
                  when k.not_violation then 'excluded'
                  when k.check_no then 'excluded'
                  when k.sub_limited and k.sub_state = 'not_issued' then 'excluded'
                  when not (k.exact or k.check_yes or k.cwg or k.grant_from = 'general_rulemaking') then 'unsettled'
                  when k.sub_unshown then 'unsettled'
                  when k.doc_unshown then 'unsettled'
                  when not k.sg_subject_ok and not k.check_yes then 'unsettled'
                  when k.subject_why is not null and not k.check_yes and not k.subject_ok then 'unsettled'
                  when k.other_law is not null and not k.check_yes then 'unsettled'
                  when k.agency_out and not k.check_yes then 'unsettled'
                  else 'settled' end as reach_status,
             case when coalesce(k.in_place, false) then 2
                  when k.no_duty_broad is not null then 9
                  when k.chain_out then 9
                  when k.not_violation then 9
                  when k.check_no then 9
                  when k.sub_limited and k.sub_state = 'not_issued' then 9
                  when not (k.exact or k.check_yes or k.cwg or k.grant_from = 'general_rulemaking') then case when k.precision_rank between 4 and 6 then 6 else 7 end
                  when k.sub_unshown then 5
                  when k.doc_unshown then 5
                  when not k.sg_subject_ok and not k.check_yes then 5
                  when k.subject_why is not null and not k.check_yes and not k.subject_ok then 5
                  when k.other_law is not null and not k.check_yes then 5
                  when k.agency_out and not k.check_yes then 5
                  when k.grant_from = 'general_rulemaking' then 2 when k.exact then 1 when k.check_yes then 3 else 4 end as reach_rank,
             case when coalesce(k.in_place, false) then case k.place_route when 'order_place' then 'order in the CFR'
                                                                 when 'agency_statement' then 'agency statement' else 'place definition' end
                  when k.no_duty_broad is not null then case when k.no_duty_broad = 'no duty (model read)'
                       then 'no duty: the section imposes no duty (model read; a broad grant gives it no route)'
                       when k.no_duty_broad = 'procedure or organization in an agency-internal part' and k.nd_from_read
                       then 'no duty: the section imposes no duty (model read) in an agency-internal part'
                       else 'no duty: ' || k.no_duty_broad || ' (duty map; a broad grant gives it no route)' end
                  when k.chain_out then 'outside the subject the chain''s words name (two-step chain)'
                  when k.not_violation then 'false representation about the rules'
                  when k.check_no then 'grant check no'
                  when k.sub_limited and k.sub_state = 'not_issued' then 'agency says not issued under the subsection'
                  when not (k.exact or k.check_yes or k.cwg or k.grant_from = 'general_rulemaking') then
                       case when k.note_only then 'note cite' when k.precision_rank between 4 and 6 then 'broad cite' else 'part line' end
                  when k.sub_unshown then case when k.sub_state = 'other' then 'other subsection cited' else 'subsection not shown' end
                  when k.doc_unshown then 'document duty not shown'
                  when not k.sg_subject_ok and not k.check_yes then 'subject not matched (statute route)'
                  when k.subject_why is not null and not k.check_yes and not k.subject_ok then 'subject not matched (' || k.subject_why || ')'
                  when k.other_law is not null and not k.check_yes then 'other law named (' || k.other_law || ')'
                  when k.agency_out and not k.check_yes then 'outside the named agency''s chapters'
                  when k.grant_from = 'general_rulemaking' then 'general rulemaking'
                  when k.exact and k.grant_from = 'statute_grant' then 'exact cite (statute route)'
                  when k.exact and k.grant_from = 'chain_rule' then 'exact cite (two-step chain)'
                  when k.grant_from = 'chain_rule' and k.cwg then 'broad cite within the grants (two-step chain)' when k.exact then 'exact cite' when k.check_yes then 'grant check yes' else 'broad cite within the grants' end as reach_basis,

             case when regexp_matches(k.owner_id, '!civil(_pointer)?:') then 'civil' else 'criminal' end as penalty_kind,
             k.cfr_subpart_id
      from k"""


DECISION_SQL = """
      with ens as (select * from {decisions} where action = 'ensure'
                   qualify row_number() over (partition by cfr_node_id, target_id, grant_statute_id order by priority desc) = 1),
      ad as (
        select d.cfr_node_id as cfr_section_id, d.target_id, t.owner_id, t.statute_id, t.role, d.grant_statute_id, 'decision' as grant_from,
               null::varchar as scope_id, d.cfr_part_id, ed.precision_rank, ed.precision, ed.pair_check, null::varchar as unit_check,
               false as is_cite_within_grants, null::boolean as in_agency_chapters, null::boolean as is_subject_matched, d.reach_status,
               coalesce(d.reach_rank, case d.reach_status when 'settled' then 3 when 'unsettled' then 5 else 9 end) as reach_rank, d.reach_basis,
               case when regexp_matches(t.owner_id, '!civil(_pointer)?:') then 'civil' else 'criminal' end as penalty_kind,
               null::varchar as cfr_subpart_id
        from ens d join penalty_targets t on t.target_id = d.target_id
        left join (select src, dst, min(try_cast(json_extract_string(attrs, '$.precision_rank') as integer)) as precision_rank,
                          arg_min(json_extract_string(attrs, '$.precision'), try_cast(json_extract_string(attrs, '$.precision_rank') as integer)) as precision,
                          min(json_extract_string(attrs, '$.grant_check.answer')) as pair_check
                   from edges where kind = 'authorizes' and dst in (select cfr_node_id from ens) group by all) ed
               on ed.src = d.grant_statute_id and ed.dst = d.cfr_node_id
        where not exists (select 1 from reach_engine_rows r where r.target_id = d.target_id and r.cfr_section_id = d.cfr_node_id
                                                              and r.grant_statute_id is not distinct from d.grant_statute_id)),
      dst as (select distinct statute_id from {decisions}),
      r0 as (select *, row_number() over () as rid from (select * from reach_engine_rows where statute_id in (select statute_id from dst)
                                                          union all by name select * from ad)),


      dz as (select * from {decisions} where action in ('set', 'drop', 'ensure', 'keep')),
      dm as (
        select r0.rid, dz.action, dz.reach_status as d_status, dz.reach_rank as d_rank, dz.reach_basis as d_basis, dz.priority, 0 as spec from r0 join dz on dz.statute_id = r0.statute_id and dz.node_level = 'section' and dz.cfr_node_id = r0.cfr_section_id
          where (dz.target_id is null or dz.target_id = r0.target_id) and (dz.grant_statute_id is null or dz.grant_statute_id = r0.grant_statute_id)
                and (dz.grant_from is null or dz.grant_from = r0.grant_from) and (dz.penalty_kind is null or dz.penalty_kind = r0.penalty_kind)
                and (dz.when_status is null or dz.when_status = r0.reach_status or (dz.when_status = 'not settled' and r0.reach_status <> 'settled'))
                and (dz.when_basis is null or r0.reach_basis like dz.when_basis)
        union all
        select r0.rid, dz.action, dz.reach_status as d_status, dz.reach_rank as d_rank, dz.reach_basis as d_basis, dz.priority, 1 as spec from r0 join dz on dz.statute_id = r0.statute_id and dz.node_level = 'other' and dz.cfr_node_id = r0.cfr_subpart_id
          where (dz.target_id is null or dz.target_id = r0.target_id) and (dz.grant_statute_id is null or dz.grant_statute_id = r0.grant_statute_id)
                and (dz.grant_from is null or dz.grant_from = r0.grant_from) and (dz.penalty_kind is null or dz.penalty_kind = r0.penalty_kind)
                and (dz.when_status is null or dz.when_status = r0.reach_status or (dz.when_status = 'not settled' and r0.reach_status <> 'settled'))
                and (dz.when_basis is null or r0.reach_basis like dz.when_basis)
        union all
        select r0.rid, dz.action, dz.reach_status as d_status, dz.reach_rank as d_rank, dz.reach_basis as d_basis, dz.priority, 2 as spec from r0 join dz on dz.statute_id = r0.statute_id and dz.node_level = 'part' and dz.cfr_node_id = r0.cfr_part_id
          where (dz.target_id is null or dz.target_id = r0.target_id) and (dz.grant_statute_id is null or dz.grant_statute_id = r0.grant_statute_id)
                and (dz.grant_from is null or dz.grant_from = r0.grant_from) and (dz.penalty_kind is null or dz.penalty_kind = r0.penalty_kind)
                and (dz.when_status is null or dz.when_status = r0.reach_status or (dz.when_status = 'not settled' and r0.reach_status <> 'settled'))
                and (dz.when_basis is null or r0.reach_basis like dz.when_basis)
        union all
        select r0.rid, dz.action, dz.reach_status as d_status, dz.reach_rank as d_rank, dz.reach_basis as d_basis, dz.priority, 3 as spec from r0 join dz on dz.statute_id = r0.statute_id and dz.node_level = 'all'
          where (dz.target_id is null or dz.target_id = r0.target_id) and (dz.grant_statute_id is null or dz.grant_statute_id = r0.grant_statute_id)
                and (dz.grant_from is null or dz.grant_from = r0.grant_from) and (dz.penalty_kind is null or dz.penalty_kind = r0.penalty_kind)
                and (dz.when_status is null or dz.when_status = r0.reach_status or (dz.when_status = 'not settled' and r0.reach_status <> 'settled'))
                and (dz.when_basis is null or r0.reach_basis like dz.when_basis)),
      best as (select * from dm qualify row_number() over (partition by rid order by priority desc, spec) = 1),




      capd as (select dz.statute_id, dz.cfr_node_id as cfr_section_id, dz.target_id, k.pk as penalty_kind, dz.reach_status as c_status, dz.reach_basis as c_basis,
                      dz.priority, case dz.reach_status when 'settled' then 3 when 'unsettled' then 2 else 1 end as c_ord
               from dz cross join (select unnest(['criminal', 'civil']) as pk) k
               where dz.node_level = 'section' and dz.action in ('set', 'ensure') and dz.when_status is null and dz.when_basis is null
                 and dz.reach_status is not null and (dz.penalty_kind is null or dz.penalty_kind = k.pk)),

      capr as (select r0.rid, capd.c_status, capd.c_basis, capd.c_ord from r0 join capd
                 on capd.statute_id = r0.statute_id and capd.cfr_section_id = r0.cfr_section_id and capd.penalty_kind = r0.penalty_kind
                and (capd.target_id is null or capd.target_id = r0.target_id)
               qualify row_number() over (partition by r0.rid order by capd.priority desc, capd.c_ord desc) = 1),
      r1 as (
        select r0.* replace (
                 case when best.action in ('set', 'ensure') then best.d_status
                      when best.rid is null and cap.c_ord < case r0.reach_status when 'settled' then 3 when 'unsettled' then 2 else 1 end then cap.c_status
                      else r0.reach_status end as reach_status,
                 case when best.action in ('set', 'ensure') and best.d_status <> r0.reach_status then coalesce(best.d_rank,
                      case best.d_status when 'settled' then 3 when 'unsettled' then 5 else 9 end)
                      when best.rid is null and cap.c_ord < case r0.reach_status when 'settled' then 3 when 'unsettled' then 2 else 1 end
                      then case cap.c_status when 'unsettled' then greatest(r0.reach_rank, 5) else 9 end
                      else r0.reach_rank end as reach_rank,

                 case when best.action in ('set', 'ensure') and best.d_status <> r0.reach_status then best.d_basis
                      when best.rid is null and cap.c_ord < case r0.reach_status when 'settled' then 3 when 'unsettled' then 2 else 1 end
                      then cap.c_basis || ' (the decision on this section holds the route)'
                      else r0.reach_basis end as reach_basis)
        from r0 left join best on best.rid = r0.rid
        left join capr cap on cap.rid = r0.rid
        where coalesce(best.action, '') <> 'drop')
      select cfr_section_id, target_id, owner_id, statute_id, role, grant_statute_id, grant_from, scope_id, cfr_part_id, precision_rank, precision, pair_check, unit_check, is_cite_within_grants, in_agency_chapters, is_subject_matched, reach_status, reach_rank, reach_basis, penalty_kind from reach_engine_rows where statute_id not in (select statute_id from dst)
      union all
      select cfr_section_id, target_id, owner_id, statute_id, role, grant_statute_id, grant_from, scope_id, cfr_part_id, precision_rank, precision, pair_check, unit_check, is_cite_within_grants, in_agency_chapters, is_subject_matched, reach_status, reach_rank, reach_basis, penalty_kind from r1"""


R150_IMPOSING_EXEMPTION = False

RESERVED_SQL = """select n.id from nodes n where n.kind = 'cfr_section' and json_extract_string(n.attrs, '$.heading') ilike '%[Reserved]%'
                    and coalesce(trim(n.text), '') = ''
                    and not exists (select 1 from nodes ch where ch.parent = n.id and ch.kind <> 'rule_version' and coalesce(trim(ch.text), '') <> '')"""


DUTY_FILTER = True
DUTY_FROM_READ = False

STATUTE_GRANT_DUTY = True
READ_LINK_CHECKS = True
NO_DUTY_BASIS = 'the section imposes no duty (model read)'


ENGINE_SETTLED_BASES = ('exact cite', 'exact cite (statute route)', 'exact cite (two-step chain)', 'grant check yes', 'broad cite within the grants',
                        'broad cite within the grants (two-step chain)', 'place definition', 'order in the CFR', 'agency statement', 'general rulemaking')
HELD_AGAINST_READ = 'held against the read: '
DISPUTED_BASIS = ('disputed: the prohibition read answered no or unclear on this script-made link on a section with a duty; '
                  'neither settled nor excluded until a close check decides it')
REACH_CHUNKS = 32
REACH_OWN_SLICE = ('us:usc:42:7413',)


def reach_slice(i):

    own = ', '.join(f"'{s}'" for s in REACH_OWN_SLICE)
    if i < REACH_CHUNKS:
        return f"hash(statute_id) % {REACH_CHUNKS} = {i} and statute_id not in ({own})"
    return f"statute_id = '{REACH_OWN_SLICE[i - REACH_CHUNKS]}'"

PRECISION_STANDINS = {
    'targets': 'penalty_targets',
    'act_cites': '(select null::varchar as grant_statute_id, null::varchar as cfr_section_id, null::varchar[] as act_names where false)',
    'act_pen': '(select null::varchar as statute_id, null::varchar[] as act_names where false)',
    'agency': '(select null::varchar as target_id, null::varchar[] as cfr_node_ids, null::varchar[] as imposing_cfr_node_ids where false)',
    'duty': ('(select null::varchar as target_id, null::varchar as cfr_section_id, null::boolean as is_duty_shown, null::boolean as is_subject_test_replaced, '
             'null::boolean as is_added_to_document_test where false)'),
    'decisions': ('(select null::varchar as statute_id, null::varchar as target_id, null::varchar as grant_statute_id, '
                  'null::varchar as grant_from, null::varchar as penalty_kind, null::varchar as cfr_node_id, null::varchar as node_level, null::varchar as cfr_part_id, '
                  'null::varchar as when_status, null::varchar as when_basis, null::varchar as action, null::varchar as reach_status, null::integer as reach_rank, '
                  'null::varchar as reach_basis, null::integer as priority where false)')}
PRECISION_TABLES = {'act_cites': 'act_heading_cites', 'act_pen': 'act_penalty_names', 'agency': 'target_agency_limits', 'duty': 'reach_duty_checks',
                    'decisions': 'reach_decisions'}


def create_linking_views(con):


    have = {r[0] for r in con.execute("select table_name from duckdb_tables()").fetchall()}
    if not {'penalty_scopes', 'penalty_scope_sections', 'penalty_targets'} <= have:
        return
    unit = ('left join grant_unit_checks u on u.target_id = b.target_id and u.cfr_part_id = b.cfr_part_id' if 'grant_unit_checks' in have
            else 'left join (select null::varchar target_id, null::varchar cfr_part_id, null::varchar answer) u on false')

    routes = 'reach_routes' if 'reach_routes' in have else \
        "(select null::varchar target_id, null::varchar route, null::varchar grant_statute_id, null::varchar cfr_node_id, null::varchar section_number where false)"
    terms = 'reach_subject_terms' if 'reach_subject_terms' in have else \
        "(select null::varchar owner_kind, null::varchar owner_id, null::varchar why, null::varchar[] terms, null::varchar[] required_terms where false)"
    for m in MACROS:
        con.execute(m)
    con.execute("drop view if exists regulation_reach")

    prec = {k: (v if v in have else PRECISION_STANDINS[k]) for k, v in PRECISION_TABLES.items()}


    noduty = ("(select cfr_section_id, duty_label from cfr_section_duties where duty_label in "
              "('procedure or organization', 'grant or program criteria', 'empty'))" if 'cfr_section_duties' in have and DUTY_FILTER else
              "(select null::varchar cfr_section_id, null::varchar duty_label where false)")


    if DUTY_FILTER and DUTY_FROM_READ and 'prohibition_sections' in have:
        noduty = ("(select cfr_section_id, 'no duty (model read)' as duty_label from prohibition_sections where not has_conduct "
                  "union all " + noduty[1:-1].replace("where duty_label in", "where cfr_section_id not in (select cfr_section_id from prohibition_sections) and duty_label in") + ")"
                  if 'cfr_section_duties' in have else
                  "(select cfr_section_id, 'no duty (model read)' as duty_label from prohibition_sections where not has_conduct)")

    duty_all = ("(select cfr_section_id, duty_label from cfr_section_duties)" if 'cfr_section_duties' in have and DUTY_FILTER and STATUTE_GRANT_DUTY else
                "(select null::varchar cfr_section_id, null::varchar duty_label where false)")

    if DUTY_FILTER and STATUTE_GRANT_DUTY and DUTY_FROM_READ and 'prohibition_sections' in have:
        duty_all = ("(select cfr_section_id, case when has_conduct then 'duties on the public' else 'no duty (model read)' end as duty_label "
                    "from prohibition_sections" + (" union all select cfr_section_id, duty_label from cfr_section_duties "
                    "where cfr_section_id not in (select cfr_section_id from prohibition_sections))" if 'cfr_section_duties' in have else ")"))
    unit_targets = ("(select target_id from penalty_targets where issued_under_rule like '%the unit the civil read names%')"
                    if 'issued_under_rule' in {r[0] for r in con.execute("select column_name from duckdb_columns() where table_name = 'penalty_targets'").fetchall()}
                    else "(select null::varchar target_id where false)")
    fmt = lambda tg: REACH_SQL.format(unit=unit, routes=routes, terms=terms, targets=tg, r150_exempt='true' if R150_IMPOSING_EXEMPTION else 'false',
                                      noduty=noduty, duty_all=duty_all, unit_targets=unit_targets, **prec)
    import os as _os
    tmp = con.execute("select current_setting('temp_directory')").fetchone()[0] or '.'
    _os.makedirs(tmp, exist_ok=True)
    files = []
    for i in reversed(range(REACH_CHUNKS + len(REACH_OWN_SLICE))):
        f = _os.path.join(tmp, f'reach_engine_rows_{_os.getpid()}_{i}.parquet')
        con.execute(f"copy (select * from ({fmt(f'(select * from penalty_targets where {reach_slice(i)})')}) r) to '{f}' (format parquet)")
        files.append(f)

    dfiles = []
    for i, f in zip(reversed(range(len(files))), files):
        con.execute(f"create or replace temp view reach_engine_rows as select * from read_parquet('{f}')")
        dec_i = f"(select * from {prec['decisions']} where {reach_slice(i)})"
        g = _os.path.join(tmp, f'regulation_reaches_{_os.getpid()}_{i}.parquet')
        con.execute(f"copy (select * from ({DECISION_SQL.format(decisions=dec_i)}) r) to '{g}' (format parquet)")
        dfiles.append(g)


    con.execute(f"""create or replace table regulation_reaches as
        select r.* exclude (pair_check) replace (case when rs.id is not null and r.reach_status <> 'excluded' then 'excluded' else r.reach_status end as reach_status,
                            case when rs.id is not null and r.reach_status <> 'excluded' then 9 else r.reach_rank end as reach_rank,
                            case when rs.id is not null and r.reach_status <> 'excluded' then r.reach_basis || '; [Reserved] section with no text'
                                 else r.reach_basis end as reach_basis),
               case r.pair_check when 'yes' then true when 'no' then false end as is_pair_check_yes
        from read_parquet({dfiles!r}) r left join ({RESERVED_SQL}) rs on rs.id = r.cfr_section_id
        order by r.cfr_section_id, r.target_id, r.grant_statute_id""")
    con.execute("drop view reach_engine_rows")
    for f in files + dfiles:
        _os.remove(f)


    if 'prohibition_route_answers' in have and READ_LINK_CHECKS:
        con.execute(f"""create or replace table regulation_reaches as
            with lc as (select cfr_section_id, statute_id, penalty_kind,
                               case when bool_or(link_check = 'kept') then 'kept' when bool_or(link_check = 'disputed') then 'disputed'
                                    else 'no duty' end as link_check
                        from prohibition_route_answers where link_check is not null and statute_id is not null group by all),


                 hd as (select distinct statute_id, reach_basis from reach_decisions
                        where action in ('set', 'ensure') and reach_status = 'settled' and reach_basis is not null
                          and reach_basis not in {ENGINE_SETTLED_BASES!r}),

                 hk as (select distinct cfr_node_id as cfr_section_id, statute_id, penalty_kind from reach_decisions
                        where node_level = 'section' and action in ('set', 'ensure') and reach_status = 'settled'
                          and starts_with(reach_basis, '{HELD_AGAINST_READ}')),
                 ra as (select distinct cfr_node_id as cfr_section_id, statute_id, target_id, grant_statute_id, penalty_kind
                        from reach_decisions where priority = 71
                          and action = 'ensure' and reach_status = 'settled' and node_level = 'section'
                          and target_id is not null and grant_statute_id is not null
                          and when_status is null and when_basis is null),
                 rx as (select r.*, hd.statute_id is not null or hk.statute_id is not null or ra.target_id is not null as is_held,
                               lc.link_check from regulation_reaches r
                        left join lc on lc.cfr_section_id = r.cfr_section_id and lc.statute_id = r.statute_id and lc.penalty_kind = r.penalty_kind
                        left join hd on hd.statute_id = r.statute_id and hd.reach_basis = r.reach_basis
                        left join hk on hk.cfr_section_id = r.cfr_section_id and hk.statute_id = r.statute_id
                                    and (hk.penalty_kind is null or hk.penalty_kind = r.penalty_kind)
                        left join ra on ra.cfr_section_id = r.cfr_section_id and ra.statute_id = r.statute_id
                                    and ra.target_id = r.target_id and ra.grant_statute_id = r.grant_statute_id
                                    and (ra.penalty_kind is null or ra.penalty_kind = r.penalty_kind))
            select r.* exclude (is_held, link_check) replace (
                case when r.reach_status <> 'settled' or r.link_check is null or r.link_check = 'kept' or r.is_held then r.reach_status
                     when r.link_check = 'no duty' then 'excluded' else 'disputed' end as reach_status,
                case when r.reach_status <> 'settled' or r.link_check is null or r.link_check = 'kept' or r.is_held then r.reach_rank
                     when r.link_check = 'no duty' then 9 else 8 end as reach_rank,
                case when r.reach_status <> 'settled' or r.link_check is null or r.link_check = 'kept' or r.is_held then r.reach_basis
                     when r.link_check = 'no duty' then '{NO_DUTY_BASIS}'
                     else '{DISPUTED_BASIS}' end as reach_basis)
            from rx r
            order by r.cfr_section_id, r.target_id, r.grant_statute_id""")
        create_prohibition_views(con)

    if {'table_sources', 'column_sources'} <= have:
        con.execute("delete from table_sources where table_name = 'regulation_reaches'")
        con.execute("""insert into table_sources values ('regulation_reaches', 'script', null, null, false,
                       'derived each build from penalty_targets, penalty_scopes, penalty_scope_sections, grant_unit_checks and the authorizes edges; '
                       'stored for lookups by CFR section, which the enforcement database reads (us/build/views.py create_linking_views)')""")
        con.execute("delete from column_sources where table_name = 'regulation_reaches'")
        con.execute("""insert into column_sources (table_name, column_name, provenance_kind, read_id, load_id, note)
                       select 'regulation_reaches', column_name, 'script', null, null, 'derived (us/build/views.py create_linking_views)'
                       from duckdb_columns() where database_name = current_database() and table_name = 'regulation_reaches'""")


PROHIBITION_VIEWS = {


    'prohibition_section_reaches': f"""
        with st as (select cfr_section_id, penalty_kind, bool_or(reach_status = 'settled') as is_settled, bool_or(reach_status = 'disputed') as is_disputed
                    from regulation_reaches where role = 'conduct' and reach_status in ('settled', 'disputed') group by all),
             live as (select cfr_section_id, statute_id, penalty_kind from regulation_reaches where role = 'conduct'
                      group by all having bool_and(reach_status = 'excluded')),
             yesl as (select distinct a.cfr_section_id, a.statute_id, a.penalty_kind from prohibition_route_answers a
                      where a.asked_as = 'open' and a.is_reached
                        and not exists (select 1 from live x where x.cfr_section_id = a.cfr_section_id and x.statute_id = a.statute_id
                                                              and x.penalty_kind = a.penalty_kind)),
             yes as (select distinct cfr_section_id, penalty_kind from yesl)
        select s.cfr_section_id, s.has_conduct, s.n_counted_items, s.n_acts, s.read_id,
               s.has_conduct and coalesce(s.n_counted_items, 0) > 0 as is_duty_counted,
               not coalesce(json_extract(n.attrs, '$.stub')::boolean, false) as is_in_force,
               case when cs.is_settled then 'settled route' when cy.cfr_section_id is not null then 'read yes'
                    when cs.is_disputed then 'disputed only' end as criminal_reach,
               case when vs.is_settled then 'settled route' when vy.cfr_section_id is not null then 'read yes'
                    when vs.is_disputed then 'disputed only' end as civil_reach,
               s.duty_kind_provisional, s.duty_kind_basis
        from prohibition_sections s
        left join nodes n on n.id = s.cfr_section_id
        left join st cs on cs.cfr_section_id = s.cfr_section_id and cs.penalty_kind = 'criminal'
        left join st vs on vs.cfr_section_id = s.cfr_section_id and vs.penalty_kind = 'civil'
        left join yes cy on cy.cfr_section_id = s.cfr_section_id and cy.penalty_kind = 'criminal'
        left join yes vy on vy.cfr_section_id = s.cfr_section_id and vy.penalty_kind = 'civil'""",


    'prohibition_counts': """
        with r as (select *, coalesce(criminal_reach in ('settled route', 'read yes'), false) as is_criminal,
                          coalesce(civil_reach in ('settled route', 'read yes'), false) as is_civil
                   from prohibition_section_reaches where has_conduct),
             f as (select * from r where not is_in_force),
             r1 as (select * from r where is_in_force),
             g as (select 'sections with a duty' as reach_group, 1 as sort_order, * from r1
                   union all select 'criminal', 2, * from r1 where is_criminal
                   union all select 'civil', 3, * from r1 where is_civil
                   union all select 'both', 4, * from r1 where is_criminal and is_civil
                   union all select 'criminal or civil', 5, * from r1 where is_criminal or is_civil
                   union all select 'neither', 6, * from r1 where not is_criminal and not is_civil
                   union all select 'criminal: disputed links only', 7, * from r1 where criminal_reach = 'disputed only'
                   union all select 'civil: disputed links only', 8, * from r1 where civil_reach = 'disputed only'
                   union all select 'former rules (not in force): criminal', 9, * from f where is_criminal
                   union all select 'former rules (not in force): civil', 10, * from f where is_civil
                   union all select 'rules whose penalty is stated only in the regulation (Presidio Trust)', 11, * from r1
                   where not is_criminal and regexp_extract(cfr_section_id, '^(us:cfr:[0-9]+:[^.]+)[.]', 1)
                         in (select unnest(cfr_node_ids) from regulation_stated_penalties))
        select reach_group, count(*) as n_sections, sum(n_counted_items) as n_paragraph_items, sum(n_acts) as n_acts
        from g group by reach_group, sort_order order by sort_order""",


    'crime_rule_duty_kinds': """
        with r as (select * from prohibition_section_reaches
                   where has_conduct and is_in_force and criminal_reach in ('settled route', 'read yes'))
        select duty_kind, count(*) as n_sections, sum(n_counted_items) as n_paragraph_items, sum(n_acts) as n_acts from (
            select case when coalesce(n_counted_items, 0) > 0 then 'holds a counted duty item'
                        else coalesce(duty_kind_provisional || ' (provisional script call)', 'no counted item, not called') end as duty_kind,
                   n_counted_items, n_acts from r) group by 1 order by 2 desc""",

    'disputed_links': """
        select r.cfr_section_id, r.statute_id, r.penalty_kind, count(*) as n_reach_rows, any_value(a.reason) as reader_reason,
               any_value(a.is_reached) as is_reader_reached, any_value(a.read_id) as read_id, any_value(s.sample_result) as sample_result
        from regulation_reaches r
        join prohibition_route_answers a on a.cfr_section_id = r.cfr_section_id and a.statute_id = r.statute_id
                                        and a.penalty_kind = r.penalty_kind and a.link_check = 'disputed'
        left join prohibition_link_sample_checks s on s.cfr_section_id = r.cfr_section_id and s.statute_id = r.statute_id
                                                  and s.penalty_kind = r.penalty_kind
        where r.reach_status = 'disputed' group by r.cfr_section_id, r.statute_id, r.penalty_kind""",
}


MS_ORDER = ('none stated', 'negligent', 'reckless', 'knowing', 'intentional', 'willful', 'malicious', 'corrupt')
_MS_RANK = 'case {c} ' + ' '.join(f"when '{m}' then {i}" for i, m in enumerate(MS_ORDER)) + ' else 99 end'


TIER_REACH_ADD = {'us:usc:21:333!tier:1': 'us:usc:21:333!tier:2'}
READ_YES_DROP_TIERS = ('us:usc:21:333!tier:3', 'us:usc:21:333!tier:5')
RECORD_HEADING_RX = '(?i)record|report|return|entr(y|ies)|invoice|form|account|book|document|inventor|statement|file|filing|register'
FIRST_VIOLATION_SQL = """
    select tier_id,
           case when regexp_matches(coalesce(act_quote, '') || ' ' || coalesce(mental_state_quote, ''), '(?i)imminent danger')
                     then 'knowing endangerment'
                when regexp_matches(coalesce(act_quote, ''), '(?i)(caused? death|causes? the death|causes? death|results? in (the )?death|death results|resulting in (the )?death|if death results|bodily injury results|results? in (serious )?bodily injury|resulting in (serious )?bodily injury|(causes|caused|causing) (serious )?bodily injury)')
                     then 'a result (death or injury)'
                when regexp_matches(coalesce(act_quote, '') || ' ' || coalesce(cite, ''), '(?i)(after (a|one or more) prior conviction|second or subsequent|subsequent (offense|conviction)|previously (been )?convicted)')
                     then 'a prior conviction'
                when further_intent is not null or purpose_required is not null then 'a further intent or purpose'
           end as extra_element,
           coalesce(further_intent, purpose_required) as further_intent_or_purpose
    from flat_penalty_tiers"""


KNOWLEDGE_GRADED = ('us:usc:16:668dd', 'us:usc:21:333')


NEGLIGENCE_GRADED = ('us:usc:15:5408', 'us:usc:16:3373', 'us:usc:18:755', 'us:usc:25:3073', 'us:usc:33:1319')
CRIME_RULE_TIERS_SQL = """
    with crim as (select cfr_section_id, n_counted_items, n_acts from prohibition_section_reaches
                  where has_conduct and is_in_force and criminal_reach in ('settled route', 'read yes')),
         yesl as (select distinct cfr_section_id, statute_id from prohibition_route_answers
                  where asked_as = 'open' and is_reached and penalty_kind = 'criminal'),
         st0 as (select r.cfr_section_id, t.tier_id, r.statute_id, bool_or(r.reach_status = 'settled') as is_settled
                 from regulation_reaches r
                 join penalty_tier_targets t on t.target_id = r.target_id
                 where r.role = 'conduct' and r.penalty_kind = 'criminal' and r.cfr_section_id in (select cfr_section_id from crim)
                   and (r.reach_status = 'settled' or (r.reach_status <> 'excluded' and (r.cfr_section_id, r.statute_id) in (select * from yesl)))
                   and not (t.tier_id = 'us:usc:42:7413!tier:1'
                            and coalesce(try_cast(regexp_extract(r.grant_statute_id, '^us:usc:42:(75[2-9][0-9])[A-Za-z]?$', 1) as integer), 0)
                                between 7521 and 7590)
                 group by all),
         st1 as (select * from st0
                 union all select s.cfr_section_id, a.add_tier, s.statute_id, s.is_settled from st0 s
                 join (select unnest(map_keys(m)) as tier_id, unnest(map_values(m)) as add_tier
                       from (select MAP """ + "{" + ", ".join(f"'{k}': '{v}'" for k, v in TIER_REACH_ADD.items()) + "}" + """ as m)) a using (tier_id)),
         rec as (select distinct cfr_section_id from prohibition_items
                 where is_counted and regexp_matches(coalesce(quote, ''), '""" + RECORD_HEADING_RX + """')),
         st as (select s.cfr_section_id, s.tier_id, s.statute_id from st1 s left join rec on rec.cfr_section_id = s.cfr_section_id
                group by all having bool_or(s.is_settled)
                    or not (list_contains(""" + "[" + ", ".join(f"'{x}'" for x in READ_YES_DROP_TIERS) + "]" + """, s.tier_id)
                            or (s.statute_id = 'us:usc:26:5603' and bool_and(rec.cfr_section_id is null)))),
         low as (select distinct st.cfr_section_id, t.statute_id, t.mental_state as low_state, null::bigint as low_term
                 from st join flat_penalty_tiers t using (tier_id)
                 where t.mental_state = 'none stated' and t.max_term_days is not null and t.further_intent is null
                   and t.purpose_required is null
                   and t.statute_id in (""" + ", ".join(f"'{x}'" for x in KNOWLEDGE_GRADED) + """)
                 union all
                 select distinct st.cfr_section_id, t.statute_id, t.mental_state, t.max_term_days
                 from st join flat_penalty_tiers t using (tier_id)
                 join (select statute_id, min(max_term_days) as low_term from flat_penalty_tiers group by 1) m
                   on m.statute_id = t.statute_id and m.low_term = t.max_term_days
                 where t.mental_state = 'negligent' and t.further_intent is null and t.purpose_required is null
                   and t.statute_id in (""" + ", ".join(f"'{x}'" for x in NEGLIGENCE_GRADED) + """))
    select st.cfr_section_id, list(distinct st.statute_id order by st.statute_id) as penalty_statute_ids,
           max(struct_pack(t := case when f.is_life_term then 99999999 else coalesce(f.max_term_days, -1) end, c := f.offense_class)).c as offense_class,
           max(f.max_term_days) as max_term_days, coalesce(bool_or(f.is_life_term), false) as is_life_term,
           (max(struct_pack(t := case when f.is_life_term then 99999999 else coalesce(f.max_term_days, -1) end, c := f.offense_class))
               filter (where fv.extra_element is null and (low.statute_id is null or (f.mental_state = low.low_state and (low.low_term is null or f.max_term_days = low.low_term))))).c as class_first_violation,
           max(f.max_term_days) filter (where fv.extra_element is null and (low.statute_id is null or (f.mental_state = low.low_state and (low.low_term is null or f.max_term_days = low.low_term))))
               as max_term_days_first_violation,
           case when count(*) filter (where fv.extra_element is null) = 0 then
                'no plain first-violation tier: every reaching tier needs ' || string_agg(distinct fv.extra_element, '; ' order by fv.extra_element) end
               as first_violation_note,
           arg_min(f.ms, """ + _MS_RANK.format(c='f.ms') + """) as mental_state,
           list(distinct f.ms order by f.ms) as mental_states,

           max(struct_pack(l := case when f.is_life_term then 1 else 0 end, t := coalesce(f.max_term_days_high, f.max_term_days, -1),
                           fi := coalesce(f.fine_max_usd, -1), id := f.tier_id)).id as top_tier_id,
           max(sp.max_step_days) as top_step_max_term_days
    from st left join (select tier_id, max(max_term_days) as max_step_days from flat_penalty_steps
                       where circumstance = 'prior conviction' group by 1) sp on sp.tier_id = st.tier_id
    join (select *, case when (further_intent is not null or purpose_required is not null)
                                  and """ + _MS_RANK.format(c='mental_state') + """ not between 4 and 7 then 'intentional'
                                 else mental_state end as ms
                  from flat_penalty_tiers) f on f.tier_id = st.tier_id
    join (""" + FIRST_VIOLATION_SQL + """) fv on fv.tier_id = st.tier_id
    left join low on low.cfr_section_id = st.cfr_section_id and low.statute_id = f.statute_id
    group by st.cfr_section_id"""


POINTER_SKIP = ('us:usc:18:924', 'us:usc:18:929', 'us:usc:18:1956', 'us:usc:18:1957', 'us:usc:18:1961', 'us:usc:18:1962', 'us:usc:18:1963',
                'us:usc:18:2332b', 'us:usc:18:2339A', 'us:usc:18:1864', 'us:usc:18:2516', 'us:usc:18:3592', 'us:usc:18:1952')
SECTION_PART_SQL = """
    with recursive up(cfr_section_id, id, kind, parent, depth) as (
        select id, id, kind, parent, 0 from nodes where kind = 'cfr_section'
                                       and not exists (select 1 from nodes p where p.kind = 'cfr_part'
                                                       and p.id = regexp_extract(nodes.id, '^(us:cfr:[0-9]+:[^.]+)[.]', 1))
        union all select up.cfr_section_id, n.id, n.kind, n.parent, up.depth + 1 from up join nodes n on n.id = up.parent
        where up.kind <> 'cfr_part' and up.depth < 6)
    select cfr_section_id, id as cfr_part_id from up where kind = 'cfr_part'"""


REVIEWED_STATUTE_PENALTY_LINKS = """
    with owners as (
        select 'us:usc:26:5861' as statute_id, 'us:usc:26:5871' as penalty_statute_id,
               '26 U.S.C. 5871 applies to every violation of chapter 53' as link_basis
        union all
        select distinct c.statute_id, ss.statute_id,
               'same penalties as the object offense; all object-offense conditions remain required'
        from penalty_chains c join penalty_scope_sections ss on ss.scope_id = c.object_scope_id and ss.in_scope
        where c.chain_kind = 'object_offense'
          and c.statute_id in ('us:usc:18:1349', 'us:usc:21:846', 'us:usc:21:963')
          and ss.statute_id <> c.statute_id),
    punishments as (
        select t.statute_id as penalty_statute_id, t.tier_id, 0 as step, t.offense_class,
               t.max_term_days, t.is_life_term, t.term_quote as penalty_quote, t.act_quote as condition
        from flat_penalty_tiers t where t.offense_class is not null
        union all
        select t.statute_id, p.tier_id, p.step, p.offense_class,
               p.max_term_days, p.is_life_term, p.quote, p.condition
        from flat_penalty_steps p join flat_penalty_tiers t using (tier_id)
        where p.offense_class is not null)
    select o.statute_id, p.*, o.link_basis from owners o join punishments p using (penalty_statute_id)
"""
REVIEWED_STATUTE_PENALTY_SUMMARY = """
    select statute_id, list(distinct penalty_statute_id order by penalty_statute_id) as penalty_statute_ids,
           first(offense_class order by is_life_term desc, max_term_days desc nulls last, tier_id, step) as offense_class,
           first(max_term_days order by is_life_term desc, max_term_days desc nulls last, tier_id, step) as max_term_days,
           bool_or(is_life_term) as is_life_term,
           first(tier_id order by is_life_term desc, max_term_days desc nulls last, tier_id, step) as top_tier_id,
           first(step order by is_life_term desc, max_term_days desc nulls last, tier_id, step) as top_step
    from reviewed_statute_penalty_links group by statute_id
"""
FEDERAL_CRIME_VIEWS = {
    'reviewed_statute_penalty_links': REVIEWED_STATUTE_PENALTY_LINKS,
    'reviewed_statute_penalty_summaries': REVIEWED_STATUTE_PENALTY_SUMMARY,
    'penalty_tier_first_violations': FIRST_VIOLATION_SQL,
    'federal_crime_sections': """
        with crim as (select cfr_section_id, n_counted_items, n_acts from prohibition_section_reaches
                      where has_conduct and is_in_force and criminal_reach in ('settled route', 'read yes')),
             t as (""" + CRIME_RULE_TIERS_SQL + """),
             ui as (select statute_id, count(*) as n_items, sum(n_acts) as n_acts,
                           arg_min(mental_state, """ + _MS_RANK.format(c='mental_state') + """) as mental_state,
                           list(distinct mental_state order by mental_state) as mental_states,
                           max(case regexp_extract(lower(coalesce(max_prison_printed, '')), 'class ([a-e]) felony', 1)
                                    when '' then null else 'Class ' || upper(regexp_extract(lower(max_prison_printed), 'class ([a-e]) felony', 1)) || ' felony' end)
                               as class_printed
                    from statute_crime_items where is_counted group by statute_id)
        select 'CFR' as source, null::varchar as statute_id, c.cfr_section_id,
               cast(split_part(c.cfr_section_id, ':', 3) as integer) as title_number, coalesce(pp.cfr_part_id, regexp_extract(c.cfr_section_id, '^(us:cfr:[0-9]+:[^.]+)[.]', 1)) as cfr_part_id, a.agency_id,
               c.n_counted_items as n_items, c.n_acts, null::bigint as n_crimes_baker,
               t.offense_class, t.max_term_days, coalesce(t.is_life_term, false) as is_life_term, t.mental_state, t.mental_states,
               t.penalty_statute_ids, t.top_tier_id, t.top_step_max_term_days,
               case when t.offense_class is not null then 'reaching tiers' end as offense_class_basis,
               t.class_first_violation, t.max_term_days_first_violation, t.first_violation_note
        from crim c left join t using (cfr_section_id) left join section_agencies a on a.cfr_node_id = c.cfr_section_id
        left join (""" + SECTION_PART_SQL + """) pp on pp.cfr_section_id = c.cfr_section_id
        union all
        select 'USC', s.statute_id, null, cast(split_part(s.statute_id, ':', 3) as integer), null, null,
               ui.n_items, ui.n_acts, s.n_crimes_baker, coalesce(s.offense_class, ui.class_printed, pc.offense_class, rp.offense_class),
               case when s.offense_class is null and rp.offense_class is not null then rp.max_term_days
                    when s.max_prison_months < 9999 then s.max_prison_months * 30 end,
               case when s.offense_class is null and rp.offense_class is not null then rp.is_life_term
                    else coalesce(s.max_prison_months >= 9999, false) end,
               ui.mental_state, ui.mental_states, coalesce(rp.penalty_statute_ids, [s.statute_id]), rp.top_tier_id, null::integer,
               case when s.offense_class is not null then 'the crime read'
                    when ui.class_printed is not null then 'class printed in the law'
                    when pc.offense_class is not null then 'penalty pointer followed (tiers whose targets name this section)'
                    when rp.offense_class is not null then 'reviewed statutory penalty link; highest possible term, subject to the underlying conditions' end,
               null::varchar, null::integer, case when rp.offense_class is not null then 'Highest possible class; the applicable offense and penalty conditions remain required' else 'U.S. Code sections carry one class (the highest term the crime read found); not graded by first violation' end
        from statute_crime_sections s join ui using (statute_id)
        left join (select k.target_statute_id as statute_id,
                          arg_max(f.offense_class, case when f.is_life_term then 99999999 else coalesce(f.max_term_days, -1) end) as offense_class
                   from penalty_targets k join penalty_tier_targets tt on tt.target_id = k.target_id
                   join flat_penalty_tiers f on f.tier_id = tt.tier_id
                   where k.role = 'conduct' and k.target_kind = 'statute' and k.target_statute_id is not null and f.offense_class is not null
                     and not list_contains(""" + "[" + ", ".join(repr(x) for x in POINTER_SKIP) + "]" + """, f.statute_id)
                   group by 1) pc on pc.statute_id = s.statute_id
        left join reviewed_statute_penalty_summaries rp on rp.statute_id = s.statute_id
        where s.creates_crime = 'yes'""",
    'federal_crime_items': """
        select 'CFR' as source, null::varchar as statute_id, i.cfr_section_id, null::integer as item_number, i.paragraph_printed, i.paragraph_id,
               i.quote as conduct_quote, s.title_number, s.agency_id, s.offense_class, s.mental_state
        from prohibition_items i join federal_crime_sections s on s.source = 'CFR' and s.cfr_section_id = i.cfr_section_id
        where i.is_counted
        union all
        select 'USC', i.statute_id, null, i.item_number, i.paragraph_printed, null, i.conduct_quote,
               cast(split_part(i.statute_id, ':', 3) as integer), null, coalesce(i.offense_class, rp.offense_class), i.mental_state
        from statute_crime_items i join statute_crime_sections s using (statute_id)
        left join reviewed_statute_penalty_summaries rp using (statute_id) where i.is_counted and s.creates_crime = 'yes'""",
    'federal_crime_counts': """
        select reach_group, sort_order, source, n_sections, n_paragraph_items, n_acts, n_crimes_baker from (
            select 'federal crimes (U.S. Code and regulations)' as reach_group, 1 as sort_order, 'USC and CFR' as source, count(*) as n_sections,
                   sum(n_items) as n_paragraph_items, sum(n_acts) as n_acts, null::bigint as n_crimes_baker from federal_crime_sections
            union all select 'U.S. Code: sections that define a crime', 2, 'USC', count(*), sum(n_items), sum(n_acts), null
                      from federal_crime_sections where source = 'USC'
            union all select 'regulations: crime rules (the criminal line of prohibition_counts)', 3, 'CFR', count(*), sum(n_items), sum(n_acts), null
                      from federal_crime_sections where source = 'CFR'
            union all select 'U.S. Code: crimes counted Baker''s way (Heritage Foundation, Count the Code; shown apart)', 4, 'USC', count(*), null, null,
                      sum(n_crimes_baker) from federal_crime_sections where source = 'USC') order by sort_order""",
}


CIVIL_SECTION_VIEWS = {
    'civil_penalty_amount_bounds': r"""
        select a.civil_penalty_id, a.rung, a.condition, a.amount_basis, a.max_usd, a.min_usd, a.max_amount_printed,
               case when a.max_usd is not null then 'stated maximum'
                    when regexp_matches(coalesce(a.max_amount_printed, '') || ' ' || coalesce(a.quote, ''), '(?i)\bthe (greater|larger|higher)\b|\bgreater of\b|\btwice\b|\b(three|two|ten) times\b')
                         then 'no fixed cap (the greater of a figure and a measure, or a multiple)'
                    when regexp_matches(coalesce(a.max_amount_printed, '') || ' ' || coalesce(a.quote, ''), '(?i)\blesser\b|whichever is less')
                         then 'at most the lesser of a figure and a measure'
                    when regexp_matches(coalesce(a.quote, ''), '(?i)\bat least\b|\bminimum\b|\bnot less than\b') then 'minimum only'
                    else 'formula or not stated' end as bound_kind,
               coalesce(a.max_usd,
                        case when regexp_matches(coalesce(a.max_amount_printed, '') || ' ' || coalesce(a.quote, ''), '(?i)\blesser\b|whichever is less')
                              and not regexp_matches(coalesce(a.max_amount_printed, '') || ' ' || coalesce(a.quote, ''), '(?i)\bgreater\b')
                             then cast(replace(regexp_extract(coalesce(a.max_amount_printed, '') || ' ' || coalesce(a.quote, ''), '\$([0-9][0-9,]*)', 1), ',', '') as double) end) as ceiling_usd
        from civil_penalty_amounts a""",
    'section_civil_penalties': """
        with civ as (select cfr_section_id from prohibition_section_reaches
                     where has_conduct and is_in_force and civil_reach in ('settled route', 'read yes')),
             yesl as (select distinct cfr_section_id, statute_id from prohibition_route_answers
                      where asked_as = 'open' and is_reached and penalty_kind = 'civil'),
             rr as (select distinct r.cfr_section_id, r.target_id from regulation_reaches r
                    where r.role = 'conduct' and r.penalty_kind = 'civil' and r.cfr_section_id in (select cfr_section_id from civ)
                      and (r.reach_status = 'settled' or (r.reach_status <> 'excluded' and (r.cfr_section_id, r.statute_id) in (select * from yesl)))),
             own as (select rr.cfr_section_id, t.owner_level, t.owner_id, rr.target_id from rr join penalty_targets t using (target_id)),
             pen as (select cfr_section_id, owner_id as civil_penalty_id, 'own target' as reach_via, target_id from own where owner_level = 'civil penalty'
                     union all
                     select o.cfr_section_id, c.civil_penalty_id, 'through a civil pointer (' || p.civil_pointer_id || ')', o.target_id
                     from own o join civil_penalty_pointers p on p.civil_pointer_id = o.owner_id
                     join civil_penalties c on c.statute_id = p.penalty_statute_id
                      and (coalesce(p.penalty_subsection, '') = '' or strpos(c.cite, p.penalty_subsection) > 0)
                     union all


                     select o.cfr_section_id, x.owner_id, 'through a civil pointer to a prohibition (' || p.civil_pointer_id || ')', o.target_id
                     from own o join civil_penalty_pointers p on p.civil_pointer_id = o.owner_id
                     join penalty_targets x on x.target_statute_id = p.penalty_statute_id and x.owner_level = 'civil penalty' and x.role = 'conduct'
                     where not exists (select 1 from civil_penalties c where c.statute_id = p.penalty_statute_id))
        select pen.cfr_section_id, pen.civil_penalty_id, c.statute_id, c.cite, c.imposed_by, c.imposing_officials,
               min(pen.reach_via) as reach_via, list(distinct pen.target_id order by pen.target_id) as target_ids
        from pen join civil_penalties c using (civil_penalty_id) group by all""",
    'section_civil_summaries': """
        with p as (select * from section_civil_penalties),
             b as (select p.cfr_section_id, x.amount_basis, max(x.ceiling_usd) as max_usd,
                          bool_or(x.bound_kind like 'no fixed cap%') as has_uncapped
                   from p join civil_penalty_amount_bounds x using (civil_penalty_id) group by all)
        select p.cfr_section_id,
               case when bool_or(p.imposed_by = 'either') or (bool_or(p.imposed_by = 'agency assessment') and bool_or(p.imposed_by = 'civil action'))
                         then 'either'
                    when bool_or(p.imposed_by = 'agency assessment') then 'agency assessment'
                    when bool_or(p.imposed_by = 'civil action') then 'civil action' else 'not stated' end as civil_imposed_by,
               count(distinct p.civil_penalty_id) as n_civil_penalties, list(distinct p.civil_penalty_id order by p.civil_penalty_id) as civil_penalty_ids,
               list(distinct p.statute_id order by p.statute_id) as civil_statute_ids,
               any_value(b1.max_usd) as max_usd_per_violation, coalesce(any_value(b1.has_uncapped), false) as is_uncapped_per_violation,
               any_value(b2.max_usd) as max_usd_per_day, coalesce(any_value(b2.has_uncapped), false) as is_uncapped_per_day,
               any_value(b3.max_usd) as max_usd_per_violation_per_day, coalesce(any_value(b3.has_uncapped), false) as is_uncapped_per_violation_per_day,
               any_value(b4.max_usd) as max_usd_total, coalesce(any_value(b4.has_uncapped), false) as is_uncapped_total,
               any_value(b5.max_usd) as max_usd_as_printed, coalesce(any_value(b5.has_uncapped), false) as is_uncapped_as_printed
        from p
        left join b b1 on b1.cfr_section_id = p.cfr_section_id and b1.amount_basis = 'per violation'
        left join b b2 on b2.cfr_section_id = p.cfr_section_id and b2.amount_basis = 'per day'
        left join b b3 on b3.cfr_section_id = p.cfr_section_id and b3.amount_basis = 'per violation per day'
        left join b b4 on b4.cfr_section_id = p.cfr_section_id and b4.amount_basis = 'total'
        left join b b5 on b5.cfr_section_id = p.cfr_section_id and b5.amount_basis = 'as printed'
        group by p.cfr_section_id""",
}


PROHIBITION_COUNTS_TAIL = """        select reach_group, count(*) as n_sections, sum(n_counted_items) as n_paragraph_items, sum(n_acts) as n_acts
        from g group by reach_group, sort_order order by sort_order"""
PROHIBITION_COUNTS_COMBINED_TAIL = """        select reach_group, n_sections, n_paragraph_items, n_acts from (
            select reach_group, sort_order, count(*) as n_sections, sum(n_counted_items) as n_paragraph_items, sum(n_acts) as n_acts
            from g group by reach_group, sort_order
            union all select 'U.S. Code: sections that define a crime (statute crimes, not regulations)', 12, count(*), sum(n_items), sum(n_acts)
                      from federal_crime_sections where source = 'USC'
            union all select 'federal crimes: U.S. Code and regulations (criminal line plus U.S. Code)', 13, count(*), sum(n_items), sum(n_acts)
                      from federal_crime_sections) order by sort_order"""


def create_prohibition_views(con):


    have = {r[0] for r in con.execute("select table_name from duckdb_tables() where database_name = current_database()").fetchall()}
    both = {'statute_crime_sections', 'statute_crime_items'} <= have
    for name, sql in PROHIBITION_VIEWS.items():
        if name == 'prohibition_counts' and both:
            sql = sql.replace(PROHIBITION_COUNTS_TAIL, PROHIBITION_COUNTS_COMBINED_TAIL)
        con.execute(f"create or replace view {name} as {sql}")
        if name == 'prohibition_section_reaches' and both:
            for fname, fsql in FEDERAL_CRIME_VIEWS.items():
                con.execute(f"create or replace view {fname} as {fsql}")
        if name == 'prohibition_section_reaches' and {'civil_penalties', 'civil_penalty_amounts', 'civil_penalty_pointers'} <= have:
            for cname, csql in CIVIL_SECTION_VIEWS.items():
                con.execute(f"create or replace view {cname} as {csql}")


RETIRED_COMPAT_VIEWS = ('section_agency', 'penalty_tiers_flat', 'regulation_reach')
COMPAT_VIEWS = {}
_RETIRED_COMPAT_SQL = {
    'section_agency': "select cfr_node_id as node, agency_id, basis from section_agencies",
    'penalty_tiers_flat': "select * rename (statute_id as statute_node) from flat_penalty_tiers",
    'regulation_reach': """select target_id, owner_id, statute_id as statute_node, role, grant_statute_id as grant_statute, grant_from, scope_id,
                                  cfr_section_id as cfr_section, cfr_part_id as cfr_part, precision_rank, precision, pair_check, unit_check,
                                  is_cite_within_grants as cite_within_grants, in_agency_chapters, reach_status from regulation_reaches""",
}


def create_compat_views(con):

    for name in RETIRED_COMPAT_VIEWS:
        con.execute(f'drop view if exists {name}')


def create_views(con, main_columns=None):


    create_penalty_views(con)
    create_linking_views(con)
    create_compat_views(con)


def load_main_columns(path):
    return json.load(open(path))
