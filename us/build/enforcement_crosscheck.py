"""Compare enforcement rows with published agency totals. Write coverage checks and comparisons."""


import argparse, json, os, sys
from us.build.resources import connect
import duckdb

CRIM_SOURCES_NOTE = "tier criminal (cases, documents, agency actions); LIONS usao_matter as its own groups, with or without a tier"

REASONS = [
    "1 cite unresolved", "2 removed or renumbered", "3 charged under a statute with no CFR link",
    "4 no duty (read's call)", "5 section not read", "6 disputed links only", "7 unsettled routes only",
    "8 excluded routes only", "9 duty but no criminal route",

]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rules", required=True)
    ap.add_argument("--reference", required=True)
    ap.add_argument("--enforcement", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--gate-min-share", type=float, default=None)
    ap.add_argument("--gate-baseline", default=None)
    ap.add_argument("--gate-max-drop", type=float, default=0.02)
    ap.add_argument("--gate-groups", default="criminal tier,all criminal")
    ap.add_argument("--skip-civil", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    c = connect(a.enforcement, read_only=True)
    c.execute(f"ATTACH '{a.reference}' AS federal_reference (READ_ONLY)")
    c.execute(f"ATTACH '{a.rules}' AS federal_rules (READ_ONLY)")
    c.execute("SET preserve_insertion_order=false")
    c = Logged(c)
    summary = {"population": CRIM_SOURCES_NOTE}
    rb = c.sql("select build_number, built_at from federal_rules.build_log order by build_number desc limit 1").fetchone()
    summary["rules_build"] = [rb[0], str(rb[1])]
    try:
        summary["enforcement_penalty_links_rules_build"] = c.sql(
            "select value from database_notes where key='penalty_links_rules_build'").fetchall()
    except Exception as e:
        summary["enforcement_penalty_links_rules_build"] = str(e)[:200]


    psr_cols = {r[0] for r in c.sql("""select column_name from duckdb_columns() where database_name = 'federal_rules'
                                         and table_name = 'prohibition_section_reaches'""").fetchall()}
    in_force = "and coalesce(p.is_in_force, true)" if "is_in_force" in psr_cols else ""
    in_force_ss = "and coalesce(is_in_force, true)" if "is_in_force" in psr_cols else ""
    summary["headline_excludes_former_rules"] = bool(in_force)
    c.execute(f"""
    create temp table sec_status as
    with rr as (
      select cfr_section_id, penalty_kind,
             bool_or(reach_status='settled') s, bool_or(reach_status='disputed') d,
             bool_or(reach_status='unsettled') u, bool_or(reach_status='excluded') x, count(*) n
      from federal_rules.regulation_reaches where role='conduct' group by all)
    select n.id cfr_section_id,
           coalesce(json_extract(n.attrs,'$.stub')::boolean, false) is_stub,
           length(coalesce(n.text,''))>0 has_text,
           p.cfr_section_id is not null in_read, p.has_conduct, p.criminal_reach, p.civil_reach,
           coalesce(p.has_conduct and p.criminal_reach in ('settled route','read yes') {in_force}, false) is_criminal_counted,
           coalesce(p.has_conduct and p.civil_reach in ('settled route','read yes') {in_force}, false) is_civil_counted,
           cr.s cr_settled, cr.d cr_disputed, cr.u cr_unsettled, cr.x cr_excluded,
           vr.s cv_settled, vr.d cv_disputed, vr.u cv_unsettled, vr.x cv_excluded,
           d.duty_label,
           exists (select 1 from federal_rules.regulation_stated_penalties rsp
                   where list_contains(rsp.cfr_node_ids, regexp_extract(n.id, '^(us:cfr:[0-9]+:[0-9A-Za-z-]+)\\.', 1))
                      or rsp.cfr_section_id = n.id) as has_stated_penalty
    from federal_rules.nodes n
    left join federal_rules.prohibition_section_reaches p on p.cfr_section_id=n.id
    left join rr cr on cr.cfr_section_id=n.id and cr.penalty_kind='criminal'
    left join rr vr on vr.cfr_section_id=n.id and vr.penalty_kind='civil'
    left join federal_rules.cfr_section_duties d on d.cfr_section_id=n.id
    where n.kind='cfr_section' and n.id in (select distinct cfr_section_id from charges where cfr_section_id is not null)
    """)

    c.execute("""
    create temp table stub_succ as
    select s.old_cfr_section_id cfr_section_id,
           arg_min(cs.current_cfr_section_id, cs.current_cfr_section_id) filter (where cs.current_cfr_section_id is not null) successor_id,
           bool_or(cs.current_cfr_section_id is not null) has_successor
    from federal_rules.cfr_section_successors s
    left join federal_rules.cfr_section_current_successors cs using (cfr_successor_id)
    where s.old_cfr_section_id in (select cfr_section_id from sec_status where is_stub)
    group by 1""")

    c.execute("""create temp table reg_statutes as
        select distinct statute_id from federal_rules.regulation_reaches where penalty_kind='criminal' and role='conduct'""")
    c.execute("""create temp table sec_statute as
        select distinct cfr_section_id, statute_id from federal_rules.regulation_reaches
        where penalty_kind='criminal' and role='conduct'
          and cfr_section_id in (select cfr_section_id from sec_status)""")

    c.execute("""create temp table sec_agency as
        select cfr_node_id cfr_section_id, string_agg(distinct agency_id, '; ' order by agency_id) agency_ids
        from federal_rules.section_agencies where cfr_node_id in (select cfr_section_id from sec_status) group by 1""")


    base = """select charge_id, subject_kind, case_id, action_id, document_id, source_id, cfr_section_id, cfr_method,
             cfr_printed, cfr_part_id, statute_id, statute_printed, offense_level
      from charges where (cfr_section_id is not null or cfr_method in ('part_only','title_not_in_cfr'))"""
    c.execute(f"""create temp table crim as
    select ch.*, tc.enforcement_tier tier, null::varchar document_kind
      from ({base} and subject_kind='case') ch join tiered_cases tc using (case_id)
      where tc.enforcement_tier='criminal'
    union all
    select ch.*, td.enforcement_tier, td.document_kind
      from ({base} and subject_kind='document') ch join tiered_documents td using (document_id)
      where td.enforcement_tier='criminal' or td.document_kind='usao_matter'
    union all
    select ch.*, ta.enforcement_tier, null
      from ({base} and subject_kind='agency_action') ch
      join (select action_id, enforcement_tier from tiered_agency_actions
            where action_id in (select action_id from charges where subject_kind='agency_action' and
                  (cfr_section_id is not null or cfr_method in ('part_only','title_not_in_cfr')))) ta using (action_id)
      where ta.enforcement_tier='criminal'""")
    c.execute("""alter table crim add column grp varchar""")
    c.execute("""update crim set grp = case when document_kind='usao_matter' then 'LIONS matter' else 'criminal tier' end""")

    c.execute("""alter table crim add column lions_case boolean""")
    c.execute("""update crim set lions_case = case_id is not null,
                 grp = 'LIONS matter (' || case when tier='criminal' then 'criminal tier' else 'no tier' end || '), '
                       || case when case_id is not null then 'tied to a court case' else 'not tied' end where grp like 'LIONS%'""")


    c.execute("""create temp table crim_rec as
        select distinct subject_kind, coalesce(case_id, document_id, action_id) rec from crim""")
    c.execute("""create temp table rec_stat as
        with rs as (select ch.charge_id, ch.subject_kind, coalesce(ch.case_id, ch.document_id, ch.action_id) rec,
                           ch.statute_id, ch.statute_sub
                    from charges ch where ch.statute_id is not null and ch.subject_kind in ('case','document','agency_action')
                      and coalesce(ch.case_id, ch.document_id, ch.action_id) in (select rec from crim_rec))
        select rs.subject_kind, rs.rec, m.statute_id from rs join statute_id_respellings m on m.printed_statute_id=rs.statute_id
        union
        select rs.subject_kind, rs.rec, k.penalty_statute_id from rs
          join statute_id_respellings m on m.printed_statute_id=rs.statute_id
          join statute_key_penalties k on k.statute_id=m.statute_id and k.statute_sub is not distinct from rs.statute_sub
        union
        select rs.subject_kind, rs.rec, k.penalty_statute_id from rs join charge_wrapper_objects w on w.charge_id=rs.charge_id
          join statute_key_penalties k on k.statute_id=w.object_statute_id and k.statute_sub is not distinct from w.object_statute_sub""")
    c.execute("""create temp table crim_stat as
        select x.charge_id, r.statute_id from crim x join rec_stat r
          on r.subject_kind=x.subject_kind and r.rec=coalesce(x.case_id, x.document_id, x.action_id)""")
    c.execute("""create temp table crim_stat_flags as
        select charge_id,
               bool_or(statute_id in (select statute_id from reg_statutes)) any_reg,
               count(*) n
        from crim_stat group by 1""")
    c.execute("""create temp table crim_stat_this as
        select distinct cs.charge_id from crim_stat cs join crim using (charge_id)
        join sec_statute ss on ss.cfr_section_id=crim.cfr_section_id and ss.statute_id=cs.statute_id""")

    lines_setup(c, in_force_ss)
    classify(c, "crim", "criminal")
    c.execute("create temp table crim_c as select * from cls_criminal")
    write_side(c, a.out, "criminal", "crim_c", summary)

    if not a.skip_civil:
        civil_side(c, a.out, summary)

    with open(os.path.join(a.out, "summary.json"), "w") as f:
        json.dump(summary, f, indent=1, default=str)

    rc = 0
    groups = summary["criminal"]["groups"]
    share = groups["criminal tier"]["share_charges_counted"]
    gate = {"groups": {}, "held": True}
    if a.gate_min_share is not None and share < a.gate_min_share:
        print(f"GATE FAIL: share of criminal-tier charges on counted sections {share:.4f} < {a.gate_min_share}")
        gate["held"] = False
    if a.gate_baseline:
        bg = json.load(open(a.gate_baseline))["criminal"]["groups"]
        for g in [x.strip() for x in a.gate_groups.split(",") if x.strip()]:
            now = groups.get(g, {}).get("share_charges_counted")
            base = bg.get(g, {}).get("share_charges_counted")
            if now is None or base is None:
                gate["groups"][g] = {"now": now, "baseline": base, "gated": False, "why": "no baseline for this group: this build sets it"}
                print(f"gate: group {g!r} has no baseline share (now {now}); not gated")
                continue
            ok = now >= base - a.gate_max_drop
            gate["groups"][g] = {"now": now, "baseline": base, "gated": True, "held": ok}
            print(f"gate: {g}: {base:.4f} -> {now:.4f} ({'held' if ok else 'FAIL'}, allowed drop {a.gate_max_drop})")
            if not ok:
                print(f"GATE FAIL: share of group {g!r} fell from {base:.4f} to {now:.4f}")
                gate["held"] = False
    summary["gate"] = gate
    with open(os.path.join(a.out, "summary.json"), "w") as f:
        json.dump(summary, f, indent=1, default=str)
    rc = 0 if gate["held"] else 1
    print(json.dumps({k: v for k, v in summary.items() if k in ("rules_build",)}, default=str))
    print(f"criminal-tier share of charges on counted sections: {share:.4f}")
    sys.exit(rc)


class Logged:

    def __init__(self, con):
        import time
        self.con, self.t0, self.time = con, time.time(), time
    def execute(self, sql, *args):
        r = self.con.execute(sql, *args)
        print(f"{self.time.time()-self.t0:7.1f}s  " + " ".join(sql.split())[:80], flush=True)
        return r
    def __getattr__(self, k):
        return getattr(self.con, k)


def lines_setup(c, in_force_ss):


    c.execute(f"""create temp table counted_now as
        select cfr_section_id, coalesce(has_conduct and criminal_reach in ('settled route','read yes') {in_force_ss}, false) is_criminal_counted,
               coalesce(has_conduct and civil_reach in ('settled route','read yes') {in_force_ss}, false) is_civil_counted
        from federal_rules.prohibition_section_reaches""")
    rels = {r[0] for r in c.sql("select table_name from information_schema.tables where table_catalog = current_database()").fetchall()}
    if "charge_cfr_successors" in rels:
        c.execute("""create temp table ch_succ as
            select s.charge_id, any_value(s.current_cfr_section_id) successor_any,
                   any_value(s.current_cfr_section_id) filter (where k.is_criminal_counted) successor_criminal,
                   any_value(s.current_cfr_section_id) filter (where k.is_civil_counted) successor_civil
            from charge_cfr_successors s left join counted_now k on k.cfr_section_id = s.current_cfr_section_id
            where s.current_cfr_section_id is not null group by 1""")
    else:
        c.execute("create temp table ch_succ (charge_id bigint, successor_any varchar, successor_criminal varchar, successor_civil varchar)")
    if "cfr_part_cite_resolutions" in rels:
        c.execute("""create temp table part_res as select r.cfr_part_id, r.cfr_section_id part_section_id, r.resolution part_resolution,
                     k.is_criminal_counted part_criminal_counted, k.is_civil_counted part_civil_counted
                     from cfr_part_cite_resolutions r left join counted_now k on k.cfr_section_id = r.cfr_section_id""")
    else:
        c.execute("""create temp table part_res (cfr_part_id varchar, part_section_id varchar, part_resolution varchar,
                     part_criminal_counted boolean, part_civil_counted boolean)""")


def classify(c, tbl, kind):

    counted = "is_criminal_counted" if kind == "criminal" else "is_civil_counted"
    reach = "criminal_reach" if kind == "criminal" else "civil_reach"
    p = "cr" if kind == "criminal" else "cv"
    stat_rule = ("""when f.charge_id is not null and coalesce(f.any_reg,false)=false
                    and t.cfr_section_id is not null then '3 charged under a statute with no CFR link'"""
                 if kind == "criminal" else "")
    stat_cols = ("""case when f.charge_id is null then 'no statute on the record'
                       when x.charge_id is not null then 'a record statute links to this section'
                       when coalesce(f.any_reg,false) then 'record statutes reach other regulations only'
                       else 'record statutes reach no regulation' end as statute_context"""
                 if kind == "criminal" else "null::varchar as statute_context")
    joins = ("""left join crim_stat_flags f on f.charge_id=t.charge_id
                left join crim_stat_this x on x.charge_id=t.charge_id""" if kind == "criminal" else "")
    c.execute(f"""
    create temp table cls_{kind} as
    select t.*, s.is_stub, s.in_read, s.has_conduct, s.{reach} as reach, s.duty_label, sa.agency_ids,
           regexp_extract(coalesce(t.cfr_section_id, t.cfr_part_id), 'us:cfr:([0-9]+)', 1) cfr_title,
           coalesce(s.{counted}, false) is_counted,
           coalesce(su.successor_id, nx.successor_ids[1]) successor_id, su.has_successor, ss.{counted} successor_counted,
           cs.successor_{kind} charge_successor_counted_id, pr.part_resolution, pr.part_section_id,
           nx.outcome not_in_rules_outcome,
           case when t.cfr_method like 'inferred%' then 'inferred from charge text' else 'cited' end cite_kind,
           {stat_cols},
           case when coalesce(s.{counted}, false) then '0 counted'
                when t.cfr_section_id is null and coalesce(pr.part_{kind}_counted, false) then '1a part cite resolved, counted'
                when t.cfr_section_id is null then '1 cite unresolved'
                when (s.cfr_section_id is null and nx.outcome in ('removed','moved') or s.is_stub)
                     and cs.successor_{kind} is not null then '2a counted through its successor'
                when s.cfr_section_id is null and nx.outcome in ('removed','moved') then '2 removed or renumbered'
                when s.cfr_section_id is null then '1 cite unresolved'
                when s.is_stub then '2 removed or renumbered'
                when s.has_stated_penalty then '2b penalty stated in a regulation (not routed)'
                {stat_rule}
                when s.in_read and not s.has_conduct then '4 no duty (read''s call)'
                when not s.in_read then '5 section not read'
                when s.{reach}='disputed only' then '6 disputed links only'
                when s.{p}_unsettled then '7 unsettled routes only'
                when s.{p}_excluded then '8 excluded routes only'
                else '9 duty but no criminal route' end as reason
    from {tbl} t
    left join sec_status s on s.cfr_section_id=t.cfr_section_id
    left join sec_agency sa on sa.cfr_section_id=t.cfr_section_id
    left join stub_succ su on su.cfr_section_id=t.cfr_section_id
    left join (select cited_id, any_value(outcome) outcome, any_value(successor_ids) successor_ids
               from cited_ids_not_in_rules where id_kind='cfr_section' group by 1) nx on nx.cited_id=t.cfr_section_id
    left join (select * from counted_now) ss on ss.cfr_section_id=coalesce(su.successor_id, nx.successor_ids[1])
    left join ch_succ cs on cs.charge_id=t.charge_id
    left join part_res pr on pr.cfr_part_id=t.cfr_part_id and t.cfr_section_id is null
    {joins}""")
    if kind == "civil":
        c.execute("update cls_civil set reason = replace(reason, 'criminal route', 'civil route')")


def q(c, sql):
    r = c.execute(sql)
    cols = [d[0] for d in r.description]
    return [dict(zip(cols, row)) for row in r.fetchall()]


def write_csv(c, path, sql):
    c.execute(f"COPY ({sql}) TO '{path}' (HEADER, DELIMITER ',')")


def write_side(c, out, kind, tbl, summary):
    grp_col = "grp"
    side = {"groups": {}}
    groups = [(g["grp"], f"{grp_col}='{g['grp']}'") for g in q(c, f"select distinct {grp_col} grp from {tbl} order by 1")]
    if kind == "criminal":
        groups.append(("all criminal", "tier='criminal'"))
    for g, w in groups:
        tot = q(c, f"""select count(*) n, count(distinct cfr_section_id) s,
                     count(*) filter (where is_counted) n_c, count(distinct cfr_section_id) filter (where is_counted) s_c,
                     count(*) filter (where is_counted or reason in ('1a part cite resolved, counted', '2a counted through its successor')) n_l
                     from {tbl} where {w}""")[0]
        side["groups"][g] = {
            "charges": tot["n"], "sections": tot["s"],
            "charges_counted": tot["n_c"], "sections_counted": tot["s_c"],
            "share_charges_counted": tot["n_c"] / tot["n"] if tot["n"] else None,
            "share_sections_counted": tot["s_c"] / tot["s"] if tot["s"] else None,
            "charges_counted_with_lines": tot["n_l"],
            "share_charges_counted_with_lines": tot["n_l"] / tot["n"] if tot["n"] else None,
            "by_reason": q(c, f"""select reason, count(*) charges, count(distinct cfr_section_id) sections
                                  from {tbl} where {w} group by 1 order by 1"""),
        }
    summary[kind] = side
    base = f"{out}/{kind}"
    write_csv(c, f"{base}_by_reason.csv", f"""select {grp_col} as group_, reason, count(*) charges,
        count(distinct cfr_section_id) sections from {tbl} group by all order by 1,2""")
    write_csv(c, f"{base}_by_reason_and_cite_kind.csv", f"""select {grp_col} as group_, reason, cite_kind, statute_context,
        count(*) charges, count(distinct cfr_section_id) sections from {tbl} group by all order by 1,2,3,4""")
    write_csv(c, f"{base}_part_cites.csv", f"""select cfr_part_id, any_value(part_resolution) part_resolution, any_value(part_section_id) part_section_id,
        string_agg(distinct reason, '; ' order by reason) reason, count(*) charges from {tbl} where cfr_section_id is null group by 1 order by charges desc""")
    write_csv(c, f"{base}_top_sections.csv", f"""select cfr_section_id, any_value(agency_ids) agency_ids, string_agg(distinct reason, '; ' order by reason) reason,
        any_value(reach) reach, any_value(duty_label) duty_label, any_value(successor_id) successor_id,
        any_value(successor_counted) successor_counted,
        count(*) charges, count(*) filter (where {grp_col}='criminal tier' or {grp_col} not like 'LIONS%') charges_tiered,
        count(*) filter (where {grp_col} like 'LIONS%') charges_lions,
        count(*) filter (where cite_kind='inferred from charge text') charges_inferred,
        string_agg(distinct statute_context, '; ') statute_context
        from {tbl} where cfr_section_id is not null group by 1 order by charges desc""")
    write_csv(c, f"{base}_by_agency.csv", f"""select {grp_col} as group_, coalesce(agency_ids,'(none)') agency_ids,
        count(*) charges, count(*) filter (where is_counted) counted, count(distinct cfr_section_id) sections
        from {tbl} group by all order by 1, 3 desc""")
    write_csv(c, f"{base}_by_title.csv", f"""select {grp_col} as group_, cfr_title, count(*) charges,
        count(*) filter (where is_counted) counted, count(distinct cfr_section_id) sections,
        count(distinct cfr_section_id) filter (where is_counted) sections_counted
        from {tbl} group by all order by 1, 3 desc""")


def civil_side(c, out, summary):
    c.execute("""
    create temp table civ as
    with ch as (
      select charge_id, action_id, source_id, cfr_section_id, cfr_method, cfr_part_id, statute_id
      from charges where subject_kind='agency_action'
        and (cfr_section_id is not null or cfr_method in ('part_only','title_not_in_cfr'))),
    t as (select action_id, agency_id, enforcement_tier from tiered_agency_actions
          where action_id in (select action_id from ch))
    select ch.*, t.agency_id, t.enforcement_tier,
      case when t.enforcement_tier in ('administrative_penalty','civil_judicial') then 'penalties (administrative or court)'
           when t.enforcement_tier in ('administrative_order','exclusion_debarment') then 'orders and bars'
           when t.enforcement_tier in ('inspection_finding','warning') then 'inspection findings and warnings'
           when t.enforcement_tier='no_violation_found' then 'clean inspections'
           else 'other or no tier' end as grp
    from ch join t using (action_id)""")
    classify(c, "civ", "civil")

    c.execute("""create temp table civ_c as select x.*, coalesce(s.is_criminal_counted,false) is_criminal_counted
                 from cls_civil x left join sec_status s on s.cfr_section_id=x.cfr_section_id""")
    write_side(c, out, "civil", "civ_c", summary)
    write_csv(c, f"{out}/civil_by_agency_tier.csv", """select agency_id, enforcement_tier, count(*) charges,
        count(*) filter (where is_counted) on_civil_counted, count(*) filter (where is_criminal_counted) on_criminal_counted,
        count(distinct cfr_section_id) sections from civ_c group by all order by 3 desc""")
    summary["civil_extra"] = q(c, """select grp, count(*) charges,
        count(*) filter (where is_counted) on_civil_counted,
        count(*) filter (where is_criminal_counted) on_criminal_counted,
        count(*) filter (where is_counted or is_criminal_counted) on_either
        from civ_c group by 1 order by 1""")


if __name__ == "__main__":
    main()
