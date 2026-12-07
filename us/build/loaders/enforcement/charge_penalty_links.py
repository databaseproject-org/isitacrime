"""Link charges to statutes and penalty provisions using the federal rules database."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, connect_database, require_working_root
from us.build.atomic import own as _rc_own
import collections
import json
import os
import sys
import time
import duckdb
ROOT = str(working_root())
from us.build.loaders.enforcement import database as duck
from us.build.loaders.enforcement import penalty_links as pl
from us.build.lib import usc_section_id
DB = pl.env_db() or duck.ENFORCEMENT_DB
RULES = os.environ.get('RC_RULES_DB') or duck.RULES_DB
WRAPPERS = ('us:usc:18:2', 'us:usc:18:371', 'us:usc:18:1349', 'us:usc:21:846', 'us:usc:21:963')
OWN_TIER_WRAPPERS = ('us:usc:18:371',)
WRAPPER_RECORD_SOURCES = ('fjc_criminal',)
FORFEITURE = ('us:usc:18:981', 'us:usc:18:982', 'us:usc:21:853', 'us:usc:28:2461')
T0 = time.time()
NO_ROUTE = """not (c.subject_kind = 'agency_action' and a.enforcement_tier is not null and a.enforcement_tier <> 'criminal')
      and not (c.source_id = 'doj_press_releases' and coalesce(c.stage, '') = 'release_civil')
      and coalesce(c.statute_method, '') not like 'mine_act_section_to_usc%'
      and not (c.source_id = 'dol_whd' and c.statute_method = 'act_column')"""

def q(s):
    return "'" + s.replace("'", "''") + "'"

def charge_statute_sql():
    wl = ','.join((q(x) for x in WRAPPERS))
    fl = ','.join((q(x) for x in FORFEITURE))
    return f"\nselect c.charge_id, m.statute_id,\n       case when m.statute_id in ({wl}) then 'wrapper' when m.statute_id in ({fl}) then 'forfeiture' else 'conduct' end as role,\n       'as_charged:' || m.how as method\nfrom charges c join statute_id_respellings m on m.printed_statute_id = c.statute_id\nunion all\nselect c.charge_id, k.penalty_statute_id, 'penalty', 'penalty_map:' || k.match_basis\nfrom charges c join statute_id_respellings m on m.printed_statute_id = c.statute_id\njoin statute_key_penalties k on k.statute_id = m.statute_id and k.statute_sub is not distinct from c.statute_sub\nleft join tiered_agency_actions a on a.action_id = c.action_id\nwhere {NO_ROUTE}\nunion all\nselect c.charge_id, r.penalty_statute_id, 'regulation', 'penalty_map:regulation_' || r.reach_status\nfrom charges c join rule_penalty_sections r on r.cfr_section_id = c.cfr_section_id\nunion all\nselect distinct w.charge_id, k.penalty_statute_id, 'penalty', 'penalty_map:wrapper_object_offense'\nfrom charge_wrapper_objects w join statute_key_penalties k on k.statute_id = w.object_statute_id and k.statute_sub is not distinct from w.object_statute_sub\nwhere w.wrapper_statute_id not in ({','.join((q(x) for x in OWN_TIER_WRAPPERS))})"

def charge_penalty_tier_sql():
    return f"\nselect c.charge_id, k.tier_id, split_part(k.tier_id, '!', 1) as penalty_statute_id, k.route, k.match_basis, k.n_candidates,\n       cast(null as varchar) as reach_status\nfrom charges c join statute_id_respellings m on m.printed_statute_id = c.statute_id\njoin statute_key_tiers k on k.statute_id = m.statute_id and k.statute_sub is not distinct from c.statute_sub\nleft join tiered_agency_actions a on a.action_id = c.action_id\nwhere {NO_ROUTE}\nunion all\nselect c.charge_id, t.tier_id, split_part(t.tier_id, '!', 1), 'regulation', 'regulation_target', t.n_candidates, t.reach_status\nfrom charges c join rule_penalty_tiers t on t.cfr_section_id = c.cfr_section_id\nunion all\nselect w.charge_id, k.tier_id, split_part(k.tier_id, '!', 1), 'wrapper_object', 'object_' || k.match_basis, k.n_candidates, cast(null as varchar)\nfrom (select distinct charge_id, wrapper_statute_id, object_statute_id, object_statute_sub from charge_wrapper_objects where object_charge_id is not null) w\njoin statute_key_tiers k on k.statute_id = w.object_statute_id and k.statute_sub is not distinct from w.object_statute_sub\nwhere w.wrapper_statute_id not in ({','.join((q(x) for x in OWN_TIER_WRAPPERS))})\nunion all\nselect x.charge_id,\n       case when c.offense_level = 'felony' then 'us:usc:18:371!tier:2' when c.offense_level in ('misdemeanor (Class A)', 'petty') then 'us:usc:18:371!tier:1'\n            when o.is_felony then 'us:usc:18:371!tier:2' else 'us:usc:18:371!tier:1' end,\n       'us:usc:18:371', 'as_charged', case when c.offense_level is not null then 'own_section_offense_level' else 'own_section_object_class' end,\n       1, cast(null as varchar)\nfrom (select distinct charge_id from charge_wrapper_objects where wrapper_statute_id = 'us:usc:18:371') x join charges c on c.charge_id = x.charge_id\nleft join (select charge_id, bool_or(is_object_felony) is_felony from charge_wrapper_objects where wrapper_statute_id = 'us:usc:18:371' group by 1) o\n  on o.charge_id = x.charge_id\nwhere c.offense_level is not null or o.is_felony is not null"

def build_wrapper_objects(con, R):
    have_chains = pl.has_relation(con, R, 'penalty_chains')
    try:
        con.execute(f'select grade_levels from {R}.flat_penalty_tiers limit 0')
        GL = 't.grade_levels'
    except duckdb.Error:
        GL = "case when t.offense_class like '%felony' then 'felony' when t.offense_class like '%misdemeanor' then 'misdemeanor' when t.offense_class = 'infraction' then 'infraction' end"
    dom = f"select c.statute_id as wrapper_id, m.statute_id as member_id from {R}.penalty_chains c join {R}.penalty_scope_sections m\n               on m.scope_id = c.object_scope_id and m.in_scope where c.chain_kind = 'object_offense'" if have_chains else 'select null::varchar as wrapper_id, null::varchar as member_id where false'
    anyof = f"select statute_id from {R}.penalty_chains where chain_kind = 'object_offense' and object_scope_id is null" if have_chains else "select unnest(['us:usc:18:2', 'us:usc:18:371'])"
    wl = ','.join((q(x) for x in WRAPPERS))
    xl = ','.join((q(x) for x in tuple(WRAPPERS) + tuple(FORFEITURE)))
    srcs = ','.join((q(x) for x in WRAPPER_RECORD_SOURCES))
    con.execute(f'create or replace temp table _wc as\n        select c.charge_id, c.source_id, c.source_record_id, c.stage, m.statute_id wrapper_statute_id\n        from charges c join statute_id_respellings m on m.printed_statute_id = c.statute_id\n        left join tiered_agency_actions a on a.action_id = c.action_id\n        where m.statute_id in ({wl}) and {NO_ROUTE}')
    con.execute(f'create or replace temp table _oc as\n        select c.charge_id, c.source_id, c.source_record_id, c.stage, m.statute_id, c.statute_sub\n        from charges c join statute_id_respellings m on m.printed_statute_id = c.statute_id\n        where c.source_id in ({srcs}) and m.statute_id not in ({xl})\n          and exists (select 1 from statute_key_penalties k where k.statute_id = m.statute_id and k.statute_sub is not distinct from c.statute_sub)\n          and c.source_record_id in (select source_record_id from _wc where source_id in ({srcs}))')
    con.execute(f"create or replace temp table _fel as\n        with kt as (select k.statute_id, k.statute_sub, {GL} as offense_class from statute_key_tiers k join {R}.flat_penalty_tiers t on t.tier_id = k.tier_id),\n             kp as (select k.statute_id, k.statute_sub, {GL} as offense_class from statute_key_penalties k join {R}.flat_penalty_tiers t on t.statute_id = k.penalty_statute_id\n                    where not exists (select 1 from statute_key_tiers x where x.statute_id = k.statute_id and x.statute_sub is not distinct from k.statute_sub))\n        select statute_id, statute_sub,\n               case when bool_or(offense_class = 'felony') then true when bool_and(offense_class in ('misdemeanor', 'infraction')) then false end is_felony\n        from (select * from kt union all select * from kp) group by 1, 2")
    con.execute(f"create or replace table charge_wrapper_objects as\n        with hits as (\n          select w.charge_id, w.wrapper_statute_id, o.charge_id object_charge_id, o.statute_id object_statute_id, o.statute_sub object_statute_sub,\n                 o.stage = w.stage is_same_stage, f.is_felony is_object_felony\n          from _wc w join _oc o on o.source_id = w.source_id and o.source_record_id = w.source_record_id and o.charge_id <> w.charge_id\n          left join _fel f on f.statute_id = o.statute_id and f.statute_sub is not distinct from o.statute_sub\n          where w.source_id in ({srcs})\n            and (w.wrapper_statute_id in ({anyof}) or o.statute_id in (select d.member_id from ({dom}) d where d.wrapper_id = w.wrapper_statute_id)))\n        select charge_id, wrapper_statute_id, object_charge_id, object_statute_id, object_statute_sub, is_same_stage, is_object_felony,\n               'the same defendant record names the object offense' note from hits\n        union all\n        select w.charge_id, w.wrapper_statute_id, null, null, null, null, null,\n               case when w.source_id in ({srcs}) then 'no object offense in the same defendant record: unlinked'\n                    else 'not a defendant record (one record per defendant: the FJC criminal file only): unlinked' end\n        from _wc w where w.charge_id not in (select charge_id from hits)\n        order by 1, 3")
    for t in ('_wc', '_oc', '_fel'):
        con.execute(f'drop table {t}')

def build_rungs(con, R):
    if not pl.has_relation(con, R, 'penalty_tier_rungs'):
        con.execute('create or replace table tier_rungs (tier_id varchar, rung_step integer, grade_id varchar, max_term varchar, offense_class varchar, grade_level varchar, fact_kind varchar, deciding_fact varchar, rung_paragraph varchar)')
    else:
        con.execute(f"create or replace table tier_rungs as\n            with r as (select r.tier_id, r.rung_step, r.grade_id, r.max_term, r.offense_class, r.grade_level, r.fact_kind, r.deciding_fact,\n                              nullif(case when r.rung_step = 0 then regexp_extract(f.cite, '((?:\\([0-9A-Za-z]+\\))+)$', 1)\n                                          else regexp_extract(r.deciding_fact, '^((?:\\([0-9A-Za-z]+\\))+):', 1) end, '') as p\n                       from {R}.penalty_tier_rungs r left join {R}.flat_penalty_tiers f on f.tier_id = r.tier_id),\n                 ok as (select tier_id from r group by 1 having count(p) = count(*) and count(distinct p) = count(*))\n            select r.tier_id, r.rung_step, r.grade_id, r.max_term, r.offense_class, r.grade_level, r.fact_kind, r.deciding_fact,\n                   case when r.tier_id in (select tier_id from ok) then r.p end as rung_paragraph\n            from r order by r.tier_id, r.rung_step")
    replace_with_view(con, 'charge_penalty_rungs', """
      with c as (
        select p.charge_id, p.tier_id, p.route,
               case when ch.source_id = 'fjc_criminal' and ch.offense_level = 'felony' then 'felony'
                    when ch.source_id = 'fjc_criminal' and ch.offense_level in ('misdemeanor (Class A)', 'petty') then 'misdemeanor' end as record_grade,


               case when p.route = 'as_charged' and ch.statute_sub is not null
                    then case when ch.statute_sub like '(ab)%' then '(b)' || substr(ch.statute_sub, 5)
                              when ch.statute_sub like '(%' then ch.statute_sub
                              else regexp_replace(ch.statute_sub, '([a-z]+|[0-9]+|[A-Z]+)', '(\\1)', 'g') end end as record_sub
        from charge_penalty_tiers p join charges ch on ch.charge_id = p.charge_id
        where p.tier_id in (select tier_id from tier_rungs)),
      s as (


        select c.charge_id, c.tier_id, c.route, r.rung_step,
               case when starts_with(c.record_sub, r.rung_paragraph) then 'in' when starts_with(r.rung_paragraph, c.record_sub) then 'above' end as how
        from c join tier_rungs r on r.tier_id = c.tier_id
        where r.rung_paragraph is not null and c.record_sub is not null
          and (starts_with(c.record_sub, r.rung_paragraph) or starts_with(r.rung_paragraph, c.record_sub))),
      sk as (
        select charge_id, tier_id, route, case when count(*) filter (where how = 'in') > 0 then 'in' else 'above' end as how,
               list(rung_step) filter (where how = 'in') as steps_in, list(rung_step) as steps_any
        from s group by all),
      m0 as (
        select c.*, r.rung_step, r.grade_id, r.max_term, r.offense_class, r.grade_level, r.deciding_fact, sk.how as sub_how
        from c join tier_rungs r on r.tier_id = c.tier_id
        left join sk on sk.charge_id = c.charge_id and sk.tier_id = c.tier_id and sk.route = c.route
        where sk.charge_id is null or (sk.how = 'in' and list_contains(sk.steps_in, r.rung_step))
           or (sk.how = 'above' and list_contains(sk.steps_any, r.rung_step))),
      m as (
        select m0.*, count(*) filter (where grade_level = record_grade) over (partition by charge_id, tier_id, route) as n_match,
               count(*) over (partition by charge_id, tier_id, route) as n_sub
        from m0)
      select charge_id, tier_id, route, rung_step, grade_id, max_term, offense_class, grade_level, deciding_fact, record_grade,
             case when sub_how is not null and (n_sub = 1 or n_match = 1)
                       then 'settled by the subsection the record names' || case when n_sub > 1 then ' and the grade of the count (FJC)' else '' end
                  when sub_how is not null and (record_grade is null or n_match = 0 or n_match = n_sub)
                       then 'narrowed by the subsection the record names: several rungs lie in it'
                  when sub_how is not null then 'narrowed by the subsection the record names and the grade of the count (FJC)'
                  when record_grade is null then 'unsettled: the record gives no felony or misdemeanor grade (no source prints the value or amount)'
                  when n_match = 0 then 'unsettled: no rung has the grade the record gives'
                  when n_match = 1 then 'settled by the grade of the count (FJC)'
                  else 'narrowed by the grade of the count (FJC): several rungs have it' end as rung_basis,
             cast(case when record_grade is null or n_match = 0 then n_sub else n_match end as integer) as n_candidates
      from m
      where record_grade is null or n_match = 0 or grade_level = record_grade""")

def replace_with_view(con, name, sql):
    if con.execute("select count(*) from duckdb_tables() where database_name = current_database() and schema_name = 'main' and table_name = ?", [name]).fetchone()[0]:
        con.execute(f'drop table {name}')
    con.execute(f'drop view if exists {name[:-1]}')
    con.execute(f'create or replace view {name} as {sql}')

def log(*a):
    print('%5.0fs' % (time.time() - T0), *a, flush=True)

def key(sid):
    if not sid.startswith('us:usc:'):
        return (sid, 'kept')
    _, _, t, s = sid.split(':', 3)
    if ':' in s:
        return (sid, 'unit')
    try:
        new = usc_section_id(f'{t} U.S.C. {s}')[0]
        return (new, 'same' if new == sid else 'rekeyed')
    except ValueError:
        return (sid, 'unparsed')

def main():
    con = connect_database(_rc_own(DB), config={'threads': int(os.environ.get('RC_THREADS', '4'))})
    con.execute(f"attach '{duck.REFERENCE_DB}' as federal_reference (read_only)")
    con.execute(f"attach '{RULES}' as federal_rules (read_only)")
    R = 'federal_rules'
    if not pl.has_relation(con, R, 'regulation_reaches'):
        raise SystemExit('the rules database has no table regulation_reaches: nothing changed')
    if not con.execute("select count(*) from duckdb_views() where database_name = current_database() and view_name = 'tiered_agency_actions'").fetchone()[0]:
        raise SystemExit('no view tiered_agency_actions: run enforcement_views.py (it defines the tier view the civil-record rule reads) first')
    rb = con.execute(f'select max(build_number) from {R}.build_log').fetchone()[0]
    log('enforcement', DB, '| rules', RULES, 'build', rb)
    ids = [r[0] for r in con.execute("select distinct statute_id from charges where statute_id is not null and statute_id <> ''").fetchall()]
    con.execute('create or replace table statute_id_respellings(printed_statute_id varchar primary key, statute_id varchar, how varchar)')
    con.executemany('insert into statute_id_respellings values (?,?,?)', [(i, *key(i)) for i in ids])
    con.execute('drop table if exists statute_id_respelling')
    scope_src = pl.build_statute_punished_by(con, R, rb)
    pl_owners = con.execute('select count(*) from (select owner_id from spb group by 1 having count(distinct (penalty_section, owner_level)) > 1)').fetchone()[0]
    if pl_owners:
        raise SystemExit(f'{pl_owners} penalty owners with two penalty sections or levels: penalty_owners would lose one')
    con.execute("""create or replace table penalty_owners as
                   select owner_id, min(owner_level) owner_level, min(penalty_section) penalty_statute_id from spb group by 1 order by 1""")
    con.execute("""create or replace table statute_punishing_sections as
                   select conduct_section conduct_statute_id, conduct_subsection, owner_id, target_id, match_basis, scope_id, scope_rule, quote
                   from spb order by conduct_section, penalty_section, target_id""")
    con.execute('drop table if exists statute_punished_by')
    log('statute_punishing_sections', con.execute('select match_basis, count(*), count(distinct conduct_statute_id) from statute_punishing_sections group by 1 order by 1').fetchall(), '| scopes from', scope_src)
    if pl.penalty_kind_of(con, R) and pl.has_relation(con, R, 'civil_penalties'):
        pl.build_statute_punished_by(con, R, rb, kind='civil')
        con.execute(f'create or replace table statute_civil_penalty_sections as\n                       select s.conduct_section conduct_statute_id, s.conduct_subsection, s.owner_id civil_owner_id, s.target_id,\n                              coalesce(p.penalty_statute_id, s.penalty_section) penalty_statute_id, s.match_basis, s.scope_id, s.quote\n                       from cspb s left join {R}.civil_penalty_pointers p on p.civil_pointer_id = s.owner_id\n                       order by 1, 3, 4')
        con.execute(f"create or replace table rule_civil_penalties as\n                       with r as (select v.cfr_section_id, v.owner_id, min(case v.reach_status when 'settled' then 1 when 'unsettled' then 2 else 3 end) best\n                                  from {R}.regulation_reaches v where v.role = 'conduct' and v.penalty_kind = 'civil' and v.reach_status <> 'excluded'\n                                  group by 1, 2)\n                       select r.cfr_section_id, r.owner_id civil_owner_id, case best when 1 then 'settled' when 2 then 'unsettled' else 'disputed' end reach_status,\n                              count(*) over (partition by r.cfr_section_id) n_candidates\n                       from r order by 1, 2")
        log('civil lookups', con.execute('select count(*), count(distinct conduct_statute_id) from statute_civil_penalty_sections').fetchone(), con.execute('select reach_status, count(*) from rule_civil_penalties group by 1 order by 1').fetchall())
    reg_src = pl.build_regulation_reach(con, R, rb)
    replace_with_view(con, 'rule_statute_chains', pl.regulation_reach_sql(R, pl.penalty_kind_of(con, R)))
    log('rule_statute_chains (view)', con.execute('select reach_status, is_in_agency_chapters, count(*) from rr group by 1, 2 order by 1, 2').fetchall(), '| from', reg_src)
    kind = dict(con.execute(f'select statute_id, kind from {R}.penalty_sections').fetchall())
    tiers, by_sec, by_off = pl.load_tier_paths(con, R)
    ms = dict(con.execute(f'select tier_id, mental_state from {R}.flat_penalty_tiers').fetchall())

    def needs_ms(ts):
        ts = list(ts)
        return bool(ts) and all((ms.get(t) not in (None, 'none stated', "can't tell from the pack") for t in ts))
    reach = collections.defaultdict(list)
    for cs, csub, ps, olev, oid, tid, basis in con.execute("""select s.conduct_statute_id, s.conduct_subsection, o.penalty_statute_id, o.owner_level, s.owner_id, s.target_id, s.match_basis
               from statute_punishing_sections s join penalty_owners o using (owner_id)""").fetchall():
        reach[cs].append((ps, olev, oid, pl.labels(csub) if csub else [], basis))
    w = set(WRAPPERS) | set(FORFEITURE)
    keys = con.execute("""select distinct m.statute_id, coalesce(c.statute_sub, '') from charges c join statute_id_respellings m on m.printed_statute_id = c.statute_id
                          where c.statute_id is not null and c.statute_id <> ''""").fetchall()
    pen_rows, tier_rows = ([], [])
    stats = collections.Counter()
    chains = collections.defaultdict(list)
    if pl.has_relation(con, R, 'penalty_chains'):
        for s_, ps_, tids in con.execute(f"select statute_id, penalty_statute_id, tier_ids from {R}.penalty_chains\n                                            where chain_kind in ('cited_by_prohibition', 'term_used_by_prohibition')").fetchall():
            chains[s_].append((ps_, list(tids or [])))
    for s, sub in keys:
        if s in w and s not in OWN_TIER_WRAPPERS:
            continue
        cpath = pl.charge_path(sub)
        if kind.get(s) == 'penalty section':
            own = by_sec.get(s, [])
            if cpath:
                near = [t for t in own if not tiers[t][2] or any((pl.path_compatible(cpath, p) for p in tiers[t][2]))]
                hit = [t for t in near if tiers[t][2]] or (near if len(own) == 1 else [])
                if not near:
                    stats['own_subsection_outside_tiers'] += 1
                    continue
                pen_rows.append((s, sub, s, 'own_section', needs_ms(near)))
                for t in hit:
                    tier_rows.append((s, sub, t, 'as_charged', 'own_section_subsection', len(hit)))
                stats['own_subsection_settled' if hit else 'own_subsection_unsettled'] += 1
                continue
            pen_rows.append((s, sub, s, 'own_section', needs_ms(own)))
            if len(own) == 1:
                tier_rows.append((s, sub, own[0], 'as_charged', 'own_section_single_tier', 1))
                stats['own_single_tier'] += 1
            else:
                stats['own_no_subsection'] += 1
            continue
        best = {}
        settled = {}
        ps_tiers = collections.defaultdict(set)
        for ps, olev, oid, tpath, basis in reach.get(s, []):
            if cpath and tpath and (not pl.path_compatible(cpath, tpath)):
                continue
            if ps not in best or pl.SCOPE_RANK[basis] < pl.SCOPE_RANK[best[ps]]:
                best[ps] = basis
            ps_tiers[ps].update(by_off.get(oid, []) if olev == 'offense' else by_sec.get(oid, []))
            if basis != 'named_section':
                continue
            tb = 'reach_named_subsection' if tpath and cpath else 'reach_named_section'
            for t in by_off.get(oid, []) if olev == 'offense' else by_sec.get(oid, []):
                if t not in settled or tb == 'reach_named_subsection':
                    settled[t] = tb
        for ps, basis in best.items():
            pen_rows.append((s, sub, ps, basis, needs_ms(ps_tiers[ps])))
        n = len(settled)
        for t, tb in settled.items():
            tier_rows.append((s, sub, t, 'reach', tb, n))
        if not best and chains.get(s):
            cps = collections.defaultdict(set)
            for ps, tids in chains[s]:
                cps[ps].update(tids)
            for ps, tids in cps.items():
                pen_rows.append((s, sub, ps, 'two_step_chain', needs_ms(tids)))
            alltids = sorted({t for ts_ in cps.values() for t in ts_})
            for t in alltids:
                tier_rows.append((s, sub, t, 'chain', 'two_step_chain', len(alltids)))
            stats['two_step_chain'] += 1
            continue
        stats['reach_linked' if best else 'no_penalty_found'] += 1
    log('keys', len(keys), dict(stats), 'penalty pairs', len(pen_rows), 'tier pairs', len(tier_rows))
    con.execute("""create or replace temp table _skp(statute_id varchar not null, statute_sub varchar, penalty_statute_id varchar not null,
                   match_basis varchar not null, is_mental_state_needed boolean)""")
    con.executemany('insert into _skp values (?,?,?,?,?)', [(s, sub or None, *rest) for s, sub, *rest in pen_rows])
    con.execute("""create or replace temp table _skt(statute_id varchar not null, statute_sub varchar, tier_id varchar not null,
                   route varchar not null, match_basis varchar not null, n_candidates integer, is_mental_state_needed boolean)""")
    con.executemany('insert into _skt values (?,?,?,?,?,?,?)', [(s, sub or None, t, route, mb, n, needs_ms([t])) for s, sub, t, route, mb, n in tier_rows])
    con.execute('create or replace table statute_key_penalties as select * from _skp order by statute_id, statute_sub, penalty_statute_id')
    con.execute('create or replace table statute_key_tiers as select * from _skt order by statute_id, statute_sub, tier_id')
    for old in ('statute_key_penalty', 'statute_key_tier', 'rule_penalty_section', 'rule_penalty_tier'):
        con.execute(f'drop table if exists {old}')
    con.execute("""create or replace temp table _rps as
                   select cfr_section_id, penalty_statute_id, arg_min(reach_status, case reach_status when 'settled' then 1 when 'unsettled' then 2 when 'disputed' then 3 else 4 end) reach_status
                   from rr where reach_status <> 'excluded' and is_in_agency_chapters is not false group by 1, 2""")
    con.execute(f'create or replace temp table owner_tier as\n                   select offense_id owner_id, tier_id from {R}.penalty_tiers union all select statute_id, tier_id from {R}.penalty_tiers')
    con.execute("""create or replace table rule_penalty_tiers as
                   with t as (select r.cfr_section_id, o.tier_id, arg_min(r.reach_status, case r.reach_status when 'settled' then 1 when 'unsettled' then 2 when 'disputed' then 3 else 4 end) reach_status
                              from rr r join owner_tier o on o.owner_id = r.owner_id
                              where r.reach_status <> 'excluded' and r.is_in_agency_chapters is not false group by 1, 2)
                   select cfr_section_id, tier_id, reach_status, cast(count(*) over (partition by cfr_section_id) as integer) n_candidates
                   from t order by 1, 2""")
    VIEW_RPS = """select cfr_section_id, split_part(tier_id, '!', 1) as penalty_statute_id, arg_min(reach_status, case reach_status when 'settled' then 1 when 'unsettled' then 2 when 'disputed' then 3 else 4 end) as reach_status
                   from rule_penalty_tiers group by 1, 2"""
    diff = con.execute(f'select (select count(*) from (select * from _rps except select * from ({VIEW_RPS}))), (select count(*) from (select * from ({VIEW_RPS}) except select * from _rps))').fetchone()
    if any(diff):
        raise SystemExit(f'rule_penalty_sections differs from the summary of rule_penalty_tiers {diff}: a reach with no tier; keep it as a table')
    if con.execute("select count(*) from duckdb_tables() where database_name = current_database() and table_name = 'rule_penalty_sections'").fetchone()[0]:
        con.execute('drop table rule_penalty_sections')
    con.execute(f'create or replace view rule_penalty_sections as {VIEW_RPS}')
    log('lookup tables', {t: con.execute(f'select count(*) from {t}').fetchone()[0] for t in ('statute_key_penalties', 'statute_key_tiers', 'rule_penalty_sections', 'rule_penalty_tiers')})
    build_wrapper_objects(con, R)
    log('charge_wrapper_objects', con.execute("""select wrapper_statute_id, count(distinct charge_id), count(distinct charge_id) filter (where object_charge_id is not null),
                                                  count(*) filter (where object_charge_id is not null) from charge_wrapper_objects group by 1 order by 1""").fetchall())
    replace_with_view(con, 'charge_statutes', charge_statute_sql())
    replace_with_view(con, 'charge_penalty_tiers', charge_penalty_tier_sql())
    build_rungs(con, R)
    con.execute("""delete from method_definitions where table_name in ('charge_statutes.method', 'charge_penalty_tiers.match_basis', 'charge_penalty_rungs.rung_basis',
                   'statute_punishing_sections.match_basis', 'rule_statute_chains.reach_status')""")
    md = [
        ('charge_statute.method', 'as_charged:<same|rekeyed|kept|unparsed|unit>', 'the section the charge cites, as respelled by the statute spelling rules (statute_id_respellings.how); unit: a Code unit id (a span of sections read as the chapter or subchapter holding both ends), kept as the rules database spells it'),
        ('charge_statute.method', 'penalty_map:(none for MSHA citations)', 'an MSHA charge (statute_method mine_act_section_to_usc) gets no penalty row through its statute column: the column is the Mine Act section of a civil citation (104(a) = 30 U.S.C. 814), and the 30 U.S.C. 820 criminal route needs a willfulness the citation does not record; its regulation row is kept'),
        ('charge_statute.method', 'penalty_map:(none for Wage and Hour act-column findings)', 'a Wage and Hour row whose statute column names the act of a civil enforcement finding (source_id dol_whd, statute_method act_column: FLSA, MSPA, CWHSSA, CCPA and the rest) gets no penalty row: the criminal tiers of those acts (29 U.S.C. 216(a), 29 U.S.C. 1851, 40 U.S.C. 3708 ...) need a willful or knowing violation the finding does not record'),
        ('charge_statute.method', 'penalty_map:own_section', 'the charged section is a penalty section of the penalty map: it sets its own punishment (when the charge cites a subsection, a tier of the section covers it; a subsection outside every tier, such as a civil penalty subsection, gets no link)'),
        ('charge_statute.method', 'penalty_map:named_section', 'a tier of this penalty section names the charged section as conduct (penalty_targets, role conduct)'),
        ('charge_statute.method', 'penalty_map:act_member', 'a tier of this penalty section reaches "this Act" (or the like), and the charged section is in that Act'),
        ('charge_statute.method', 'penalty_map:unit_member', 'a tier of this penalty section reaches a Code unit ("this chapter"), and the charged section is in it'),
        ('charge_statute.method', 'penalty_map:title_member', "a tier of this penalty section reaches a whole title, and the charged section is in it (only with the linking layer's scope decisions)"),
        ('charge_statute.method', 'penalty_map:regulation_settled', 'the charge cites a CFR section a regulation target of this penalty section reaches through a settled authority link (rule_statute_chains)'),
        ('charge_statute.method', 'penalty_map:regulation_unsettled', 'as regulation_settled, through a broad authority link (range, et seq., chapter) no check has settled'),
        ('charge_statute.method', 'penalty_map:(none for civil records)', 'an agency action whose enforcement_tier is not criminal (enforcement_tier_rules) or a DOJ release about a civil case (stage release_civil) records no criminal charge: it gets no penalty row and no tier row through the charged section, to a criminal tier. The action classification comes from the enforcement classification table. The stage comes from the Department of Justice release record.'),
        ('charge_penalty_tier.match_basis', 'own_section_subsection', "the charged section is a penalty section; the subsection the charge cites agrees with the tier's paragraphs"),
        ('charge_penalty_tier.match_basis', 'own_section_single_tier', 'the charged section is a penalty section with one tier'),
        ('charge_penalty_tier.match_basis', 'reach_named_subsection', 'the tier names the charged section and subsection as conduct, and the charge cites that subsection'),
        ('charge_penalty_tier.match_basis', 'reach_named_section', 'the tier names the charged section as conduct'),
        ('charge_statute.method', 'penalty_map:two_step_chain', 'the charged section defines or grounds a violation (adulterated, misbranded, a new drug) and a prohibition the penalty map reaches uses it in its own words: the penalty section of that prohibition (rules penalty_chains)'),
        ('charge_statute.method', 'penalty_map:wrapper_object_offense', "a wrapper charge (attempt or conspiracy, aiding or causing) punished as its object offense, where the same defendant record names the object offense: the object offense's penalty section (charge_wrapper_objects)"),
        ('charge_penalty_tier.match_basis', 'two_step_chain', 'the tiers of the penalty owner of the prohibition that uses the charged section (rules penalty_chains)'),
        ('charge_penalty_rungs.rung_basis', 'settled by the grade of the count (FJC)', "a fact-keyed tier (rules penalty_fact_rungs): the one rung whose grade (felony or misdemeanor) is the FJC grade of the count using the count grade in the Federal Judicial Center’s criminal case data and the grades in the federal rules download"),
        ('charge_penalty_rungs.rung_basis', 'narrowed by the grade of the count (FJC): several rungs have it', 'the rungs of that grade stay candidates'),
        ('charge_penalty_rungs.rung_basis', 'unsettled: the record gives no felony or misdemeanor grade (no source prints the value or amount)', 'every rung a candidate; never the lowest by default'),
        ('charge_penalty_rungs.rung_basis', 'unsettled: no rung has the grade the record gives', 'every rung a candidate'),
        ('charge_penalty_tier.match_basis', 'own_section_offense_level', "18 U.S.C. 371: tier 2 (five years) when the source grades the conspiracy count a felony, tier 1 (the misdemeanor object's maximum) when it grades it a misdemeanor or petty offense (FJC offense level; the statute: the punishment follows the object offense's grade)"),
        ('charge_penalty_tier.match_basis', 'own_section_object_class', "18 U.S.C. 371: tier 2 (five years) when an object offense the same defendant record names is a felony, tier 1 (the misdemeanor's maximum) when every one is a misdemeanor or infraction"),
        ('charge_penalty_tier.match_basis', 'object_own_section_subsection', 'wrapper charge: a tier of the object offense, settled by the object charge as own_section_subsection'),
        ('charge_penalty_tier.match_basis', 'object_own_section_single_tier', 'wrapper charge: the single tier of the object offense'),
        ('charge_penalty_tier.match_basis', 'object_reach_named_subsection', 'wrapper charge: a tier of the object offense, settled by the object charge as reach_named_subsection'),
        ('charge_penalty_tier.match_basis', 'object_reach_named_section', 'wrapper charge: a tier of the object offense, settled by the object charge as reach_named_section'),
        ('charge_penalty_tier.match_basis', 'object_two_step_chain', 'wrapper charge: a tier the object charge reaches through a two-step chain'),
        ('charge_penalty_tier.match_basis', 'regulation_target', "the charge cites a CFR section one of the tier's regulation targets reaches (reach_status says how firmly)"),
        ('statute_punished_by.match_basis', 'named_section', 'the target names the section'),
        ('statute_punished_by.match_basis', 'act_member', 'the target reaches an Act the section belongs to'),
        ('statute_punished_by.match_basis', 'unit_member', 'the target reaches a Code unit the section is in'),
        ('statute_punished_by.match_basis', 'title_member', 'the target reaches a whole title'),
        ('rule_statute_chain.reach_status', 'settled', 'the target names its grant statute, and the authority link has precision rank 1 to 3 or a grant check said yes'),
        ('rule_statute_chain.reach_status', 'unsettled', 'broad authority link (range, et seq., chapter, part line) that no check settled, a check said unclear, or the grant comes from a scope ("this chapter", "this Act") the linking layer has not decided'),
        ('rule_statute_chain.reach_status', 'disputed', 'a script-made link the prohibition read answered no or unclear on, on a section with a duty; neither settled nor excluded until a close check decides it'),
        ('rule_statute_chain.reach_status', 'excluded', 'a grant check said the part is not issued under the grant; not used for charges'),
    ]
    md = [(t.replace('charge_statute.', 'charge_statutes.').replace('charge_penalty_tier.', 'charge_penalty_tiers.').replace('statute_punished_by.', 'statute_punishing_sections.').replace('rule_statute_chain.', 'rule_statute_chains.'), m, d) for t, m, d in md]
    con.executemany('insert into method_definitions values (?,?,?)', md)
    con.execute("delete from database_notes where key in ('penalty_links_rules_build', 'penalty_links_scopes', 'penalty_links_regulation_route', 'penalty_links_storage')")
    con.executemany('insert into database_notes values (?,?)', [('penalty_links_rules_build', 'Charge and penalty links, case relevance and agency coverage use the supplied federal rules snapshot.'), ('penalty_links_scopes', scope_src), ('penalty_links_regulation_route', reg_src), ('penalty_links_storage', 'charge_statutes, charge_penalty_tiers and charge_branches are views over charges and the lookup tables statute_id_respellings, statute_key_penalties, statute_key_tiers, rule_penalty_sections and rule_penalty_tiers (charge_penalty_links.py); rule_statute_chains is a view over the rules database (attach the federal rules snapshot as federal_rules); charge_wrapper_objects is a table (one row per wrapper charge and object offense of the same defendant record)')])
    con.commit()
    out = {'rules_build': rb, 'scopes': scope_src, 'regulation_route': reg_src, 'keys': dict(stats), 'charge_statutes': con.execute('select role, method, count(*), count(distinct charge_id) from charge_statutes group by 1, 2 order by 1, 2').fetchall(), 'charge_penalty_tiers': con.execute('select route, match_basis, count(*), count(distinct charge_id) from charge_penalty_tiers group by 1, 2 order by 1, 2').fetchall()}
    print(json.dumps(out, indent=1, default=str))
    con.close()
    log('done')
if __name__ == '__main__':
    require_working_root()
    main()
