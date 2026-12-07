"""Check enforcement tables for coverage and matching records. Write the findings to the requested destination."""


import argparse, csv, json, os, re, sys, time, hashlib
from us.build.resources import connect
import duckdb

T0 = time.time()
CASELAW = "('caselaw','caselaw2','caselaw_key')"
SRC_GROUP = """case when {s}='eousa_lions' then 'LIONS' when {s}='doj_press_releases' then 'DOJ press releases'
  when {s}='courtlistener_recap' then 'CourtListener' when {s}='pacer_wy' then 'PACER' when {s}='fjc_criminal' then 'FJC'
  else 'agency:'||{s} end"""
STATES = {"Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR", "California": "CA", "Colorado": "CO",
          "Connecticut": "CT", "Delaware": "DE", "Florida": "FL", "Georgia": "GA", "Hawaii": "HI", "Idaho": "ID",
          "Illinois": "IL", "Indiana": "IN", "Iowa": "IA", "Kansas": "KS", "Kentucky": "KY", "Louisiana": "LA", "Maine": "ME",
          "Maryland": "MD", "Massachusetts": "MA", "Michigan": "MI", "Minnesota": "MN", "Mississippi": "MS", "Missouri": "MO",
          "Montana": "MT", "Nebraska": "NE", "Nevada": "NV", "New Hampshire": "NH", "New Jersey": "NJ", "New Mexico": "NM",
          "New York": "NY", "North Carolina": "NC", "North Dakota": "ND", "Ohio": "OH", "Oklahoma": "OK", "Oregon": "OR",
          "Pennsylvania": "PA", "Rhode Island": "RI", "South Carolina": "SC", "South Dakota": "SD", "Tennessee": "TN",
          "Texas": "TX", "Utah": "UT", "Vermont": "VT", "Virginia": "VA", "Washington": "WA", "West Virginia": "WV",
          "Wisconsin": "WI", "Wyoming": "WY", "District of Columbia": "DC", "Puerto Rico": "PR", "Guam": "GU",
          "Virgin Islands": "VI"}
OLD_ABBR = {"N.Y.": "NY", "Fla.": "FL", "Calif.": "CA", "Mass.": "MA", "Md.": "MD", "Va.": "VA", "N.J.": "NJ", "Conn.": "CT",
            "Wash.": "WA", "Oreg.": "OR", "Tex.": "TX", "La.": "LA", "Mich.": "MI", "Wis.": "WI", "Ill.": "IL", "Pa.": "PA"}


PARK_STATES = {"Yellowstone National Park": "WY MT ID", "Lake Mead National Recreation Area": "NV AZ",
               "Glen Canyon National Recreation Area": "AZ UT", "Great Smoky Mountains National Park": "TN NC",
               "Natchez Trace Parkway": "MS AL TN", "Blue Ridge Parkway": "VA NC", "National Capital Region": "DC MD VA",
               "Delaware Water Gap National Recreation Area": "PA NJ", "Gateway National Recreation Area": "NY NJ",
               "Chesapeake and Ohio Canal National Historical Park": "MD DC WV", "Dinosaur National Monument": "CO UT",
               "Bighorn Canyon National Recreation Area": "MT WY", "Death Valley National Park": "CA NV",
               "Big South Fork National River and Recreation Area": "TN KY", "Cumberland Gap National Historical Park": "KY TN VA",
               "Harpers Ferry National Historical Park": "WV MD VA", "Appalachian National Scenic Trail": "",
               "Chickamauga and Chattanooga National Military Park": "GA TN", "George Washington Memorial Parkway": "VA MD DC",
               "Mount Rushmore National Memorial": "SD"}


def log(*a):
    print(f"[{time.time() - T0:6.0f}s]", *a, flush=True)


class DB:
    def __init__(self, a):
        self.c = connect(a.enforcement, read_only=True)
        self.c.execute(f"ATTACH '{a.reference}' AS federal_reference (READ_ONLY)")
        self.c.execute(f"ATTACH '{a.rules}' AS federal_rules (READ_ONLY)")
        self.c.execute("SET preserve_insertion_order=false")
        if a.temp_dir:
            self.c.execute(f"SET temp_directory='{a.temp_dir}'")

    def x(self, sql, *p):
        return self.c.execute(sql, *p)

    def rows(self, sql, *p):
        return self.c.execute(sql, *p).fetchall()


def write_csv(path, cur_or_rows, header=None):
    if header is None:
        header = [d[0] for d in cur_or_rows.description]
        rows = cur_or_rows.fetchall()
    else:
        rows = cur_or_rows
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return len(rows)


def base(db):

    db.x(f"""create temp table pop as
      select c.charge_id, c.subject_kind, c.source_id, {SRC_GROUP.format(s='c.source_id')} src,
             coalesce(c.case_id, c.document_id, c.action_id) rec, c.case_id, c.document_id, c.action_id,
             c.cfr_section_id, c.cfr_printed, c.cfr_method, c.cfr_paragraph, c.charge_date, c.charge_date_kind,
             c.source_rule_code, c.offense_level,
             case when c.source_id='eousa_lions' then split_part(c.document_id, ':', 2)
                  when c.case_id is not null then split_part(c.case_id, ':', 1) end court
      from charges c where c.cfr_section_id is not null and c.source_id not in {CASELAW}""")
    db.x("""alter table pop add column rec_state varchar""")
    db.x("""update pop set rec_state = case when court='dcd' then 'DC' when court is not null then upper(left(court, 2)) end""")
    db.x("""update pop set rec_state = upper(a.state) from agency_actions a where pop.action_id=a.action_id and pop.rec_state is null
            and length(a.state)=2""")
    db.x("""create temp table anc as with recursive r(agency_id, anc) as (
              select agency_id, agency_id from federal_reference.agencies
              union select r.agency_id, p.parent_agency_id from r join federal_reference.agency_parents p on p.agency_id=r.anc
              where p.parent_agency_id is not null) select * from r""")
    db.x("""create temp table sec as
      select n.id cfr_section_id, n.label, json_extract_string(n.attrs, '$.head') head, left(coalesce(n.text, ''), 600) text600,
             coalesce(json_extract(n.attrs, '$.stub')::boolean, false) is_stub, sa.agency_id rule_agency, sa.co_issuer_agency_ids co
      from federal_rules.nodes n left join federal_rules.section_agencies sa on sa.cfr_node_id=n.id
      where n.kind='cfr_section' and n.id in (select distinct cfr_section_id from pop)""")
    log("base", db.rows("select count(*), count(distinct cfr_section_id) from pop")[0])


def summarize(db, test, out, flag_sql_table, pop_sql_table, extra_group=""):

    q = f"""with p as (select src, count(*) n_tested, count(distinct rec) n_records_tested from {pop_sql_table} group by 1),
      f as (select src, flag, count(*) n_flagged, count(distinct rec) n_records_flagged, count(distinct cfr_section_id) n_sections
            from {flag_sql_table} group by 1, 2)
      select '{test}' test, p.src, f.flag, p.n_tested, p.n_records_tested, coalesce(f.n_flagged, 0) n_flagged,
             coalesce(f.n_records_flagged, 0) n_records_flagged, coalesce(f.n_sections, 0) n_sections,
             round(coalesce(f.n_flagged, 0) / p.n_tested, 5) share_flagged
      from p left join f using (src) order by p.src, f.flag"""
    cur = db.x(q)
    hdr = [d[0] for d in cur.description]
    rows = cur.fetchall()
    write_csv(os.path.join(out, f"t{test}_summary.csv"), rows, hdr)
    return [dict(zip(hdr, r)) for r in rows]


def dump_flags(db, test, table, flags_dir, cols="*"):
    if not flags_dir:
        return
    db.x(f"COPY (select {cols} from {table}) TO '{os.path.join(flags_dir, f't{test}_flags.parquet')}' (FORMAT parquet)")


def test1(db, out, flags_dir):
    secs = db.rows("""select cfr_section_id, head, text600 from sec where
        regexp_matches(cfr_section_id, '^us:cfr:36:(100[1-5]|7|13)\\.') or
        regexp_matches(cfr_section_id, '^us:cfr:50:32\\.([2-7][0-9])$') or
        regexp_matches(cfr_section_id, '^us:cfr:33:(110|117|162|165|334|207)\\.')""")
    places = {r[0].lower(): r[1] for r in db.rows("""select name, state from federal_reference.places
        where place_type='National Park Service unit' and state is not null""")}
    rows = []
    for sid, head, text in secs:
        allowed, place, basis = None, None, None
        num = sid.split(":")[-1]
        if re.match(r"100[1-5]\.", num):
            allowed, place, basis = "cand", "Presidio of San Francisco (area administered by the Presidio Trust)", "court N.D. Cal. only"
        elif num.startswith("13."):
            allowed, place, basis = "AK", "Alaska park units (36 CFR part 13)", "part 13 is Alaska-only"
        elif num.startswith("7."):
            m = re.match(r"§\s*7\.\d+\s+(.*?)\.?$", (head or "").strip())
            place = m.group(1).strip() if m else None
            if place in PARK_STATES:
                allowed, basis = PARK_STATES[place], "hand list of multi-state parks"
            elif place and place.lower() in places:
                allowed, basis = places[place.lower()], "reference places table"
        else:

            h = re.sub(r"^§\s*[\d.\-]+\s*", "", head or "")
            found = {ab for nm, ab in STATES.items() if re.search(r"\b" + re.escape(nm) + r"\b(?!\s+(River|Bay|Sound|Strait|Lake))", h)}
            found |= {c for c in re.findall(r"\b([A-Z]{2})\b", h) if c in set(STATES.values())}
            found |= {ab for k, ab in OLD_ABBR.items() if k in h}
            if found and len(found) <= 2:
                allowed, place, basis = " ".join(sorted(found)), h[:120], "state named in the section heading"
            elif sid.startswith("us:cfr:50:32."):
                st = re.match(r"§\s*32\.\d+\s+(.*?)\.?$", (head or "").strip())
                if st and st.group(1) in STATES:
                    allowed, place, basis = STATES[st.group(1)], st.group(1) + " refuges", "50 CFR 32 state section"
        rows.append((sid, place, allowed, basis))
    db.x("create temp table place_sec (cfr_section_id varchar, place varchar, allowed varchar, basis varchar)")
    if rows:
        db.c.executemany("insert into place_sec values (?,?,?,?)", rows)
    write_csv(os.path.join(out, "t1_place_sections.csv"), db.x("select * from place_sec order by 1"))
    db.x("""create temp table t1_pop as select p.*, ps.place, ps.allowed, ps.basis from pop p join place_sec ps using (cfr_section_id)
            where ps.allowed is not null and p.rec_state is not null""")
    db.x("""create temp table t1_flags as select *,
        case when allowed='cand' and court is distinct from 'cand' then 'outside_place'
             when allowed='cand' then 'presidio_in_district_unverified'
             when allowed<>'cand' and not list_contains(string_split(allowed, ' '), rec_state) then 'outside_place' end flag
        from t1_pop""")
    db.x("delete from t1_flags where flag is null")
    write_csv(os.path.join(out, "t1_by_section_court.csv"), db.x("""select cfr_section_id, place, allowed, src, court, rec_state, flag,
        count(*) n_rows, count(distinct rec) n_records from t1_flags group by all order by n_rows desc"""))
    dump_flags(db, 1, "t1_flags", flags_dir)
    untested = db.rows("""select count(*) from pop p join place_sec ps using (cfr_section_id) where ps.allowed is null or p.rec_state is null""")[0][0]
    return {"summary": summarize(db, 1, out, "t1_flags", "t1_pop"), "place_rows_untested": untested}


def test2(db, out, flags_dir):
    db.x("""create temp table t2_pop as select p.*, a.agency_id rec_agency, s.rule_agency, s.co from pop p
            join agency_actions a using (action_id) join sec s using (cfr_section_id) where p.subject_kind='agency_action'""")
    db.x("""create temp table t2_flags as select *,
        case when rule_agency is null then 'rule_agency_unknown' else 'other_agency_rule' end flag from t2_pop t
        where rule_agency is null or not (rec_agency=rule_agency or list_contains(coalesce(co, []), rec_agency)
              or exists (select 1 from anc where anc.agency_id=t.rec_agency and anc.anc=t.rule_agency)
              or exists (select 1 from anc where anc.agency_id=t.rule_agency and anc.anc=t.rec_agency))""")
    write_csv(os.path.join(out, "t2_agency_pairs.csv"), db.x("""select rec_agency record_agency, coalesce(rule_agency, '(none)') rule_agency,
        string_agg(distinct source_id, ' ' order by source_id) sources, count(*) n_rows, count(distinct rec) n_actions, count(distinct cfr_section_id) n_sections,
        string_agg(distinct regexp_extract(cfr_section_id, '^us:cfr:([0-9]+:[0-9A-Za-z-]+)', 1), ' ' order by regexp_extract(cfr_section_id, '^us:cfr:([0-9]+:[0-9A-Za-z-]+)', 1)) parts
        from t2_flags group by 1, 2 order by n_rows desc"""))
    dump_flags(db, 2, "t2_flags", flags_dir)
    return {"summary": summarize(db, 2, out, "t2_flags", "t2_pop")}


def shingles(text, k=5):
    w = re.findall(r"[a-z]+", text.lower())
    return {" ".join(w[i:i + k]) for i in range(max(1, len(w) - k + 1))}


def test3(db, out, flags_dir, nperm=64, bands=16):
    import numpy as np
    log("t3: reading section texts")
    charged = {r[0] for r in db.rows("select distinct cfr_section_id from pop")}
    texts = db.rows("""select id, text from federal_rules.nodes where kind='cfr_section' and length(text) >= 200
                       and not coalesce(json_extract(attrs, '$.stub')::boolean, false)""")
    rng = np.random.default_rng(20261124)
    P = (1 << 61) - 1
    A = rng.integers(1, P, nperm, dtype=np.uint64)
    B = rng.integers(0, P, nperm, dtype=np.uint64)
    rpb = nperm // bands
    buckets = {}
    sh = {}
    sig_of = {}
    for sid, t in texts:
        s = shingles(t)
        if len(s) < 5:
            continue
        h = np.fromiter((int.from_bytes(hashlib.blake2b(x.encode(), digest_size=8).digest(), "little") & ((1 << 61) - 1) for x in sorted(s)),
                        dtype=np.uint64, count=len(s))
        sig = ((np.outer(h, A) + B) % np.uint64(P)).min(axis=0) if len(h) < 4000 else ((np.outer(h[:4000], A) + B) % np.uint64(P)).min(axis=0)
        sig_of[sid] = sig
        if sid in charged:
            sh[sid] = s
        for b in range(bands):
            key = (b, sig[b * rpb:(b + 1) * rpb].tobytes())
            buckets.setdefault(key, []).append(sid)
    log("t3: signatures", len(sig_of))
    cand = set()
    for ids in buckets.values():
        if len(ids) < 2 or len(ids) > 200:
            continue
        ch = [i for i in ids if i in charged]
        for a in ch:
            for b in ids:
                if a != b:
                    cand.add((a, b))

    allsec = {r[0] for r in db.rows("select id from federal_rules.nodes where kind='cfr_section'")}
    for a in charged:
        m = re.match(r"^us:cfr:(\d+):(\d+)\.(.+)$", a)
        if not m:
            continue
        t, p, s = m.groups()
        for q in (str(int(p) - 1000), str(int(p) + 1000)):
            b = f"us:cfr:{t}:{q}.{s}"
            if int(q) > 0 and b in allsec:
                cand.add((a, b))
    need = {b for _, b in cand if b not in sh}
    if need:
        for sid, t in db.rows("select id, text from federal_rules.nodes where id in (select unnest(?))", [list(need)]):
            sh[sid] = shingles(t or "")
    pairs = []
    for a, b in cand:
        sa, sb = sh.get(a, set()), sh.get(b, set())
        if not sa or not sb:
            continue
        j = len(sa & sb) / len(sa | sb)
        if j >= 0.5:
            pairs.append((a, b, round(j, 3)))
    log("t3: twin pairs", len(pairs))
    db.x("create temp table twins (cfr_section_id varchar, twin_id varchar, jaccard double)")
    if pairs:
        db.c.executemany("insert into twins values (?,?,?)", pairs)
    db.x("""create temp table twins_info as select t.*, sa.agency_id twin_agency, sa.co_issuer_agency_ids twin_co
            from twins t left join federal_rules.section_agencies sa on sa.cfr_node_id=t.twin_id""")
    write_csv(os.path.join(out, "t3_twin_pairs.csv"), db.x("""with n as (select cfr_section_id, src, count(*) k from pop group by 1, 2),
        tot as (select cfr_section_id, sum(k) k from n group by 1)
        select t.cfr_section_id, s.rule_agency, t.twin_id, t.twin_agency, t.jaccard, coalesce(a.k, 0) rows_on_section,
               coalesce(b.k, 0) rows_on_twin,
               (select string_agg(src || ' ' || k, '; ' order by k desc, src) from n where n.cfr_section_id=t.cfr_section_id) section_rows_by_source
        from twins_info t join sec s using (cfr_section_id) left join tot a on a.cfr_section_id=t.cfr_section_id
        left join tot b on b.cfr_section_id=t.twin_id
        where s.rule_agency is distinct from t.twin_agency or t.jaccard >= 0.9 order by rows_on_section desc"""))

    db.x("""create temp table t3_pop as select p.*, a.agency_id rec_agency from pop p left join agency_actions a using (action_id)
            where p.cfr_section_id in (select cfr_section_id from twins)""")
    db.x("""create temp table t3_flags as
        select p.*, t.twin_id, t.jaccard, 'twin_of_own_agency_rule' flag from t3_pop p join sec s using (cfr_section_id)
          join twins_info t using (cfr_section_id)
        where p.subject_kind='agency_action' and s.rule_agency is distinct from p.rec_agency
          and not list_contains(coalesce(s.co, []), p.rec_agency)
          and (t.twin_agency=p.rec_agency or list_contains(coalesce(t.twin_co, []), p.rec_agency))
        union all
        select p.*, t.twin_id, t.jaccard, 'place_twin_outside_place' flag from t3_pop p join twins_info t using (cfr_section_id)
        where regexp_matches(p.cfr_section_id, '^us:cfr:36:100[1-5]\\.') and regexp_matches(t.twin_id, '^us:cfr:36:[1-5]\\.')
          and p.court is distinct from 'cand' and p.subject_kind<>'agency_action'
        union all
        select p.*, t.twin_id, t.jaccard, 'msha_twin_part_vs_mine_type' flag from t3_pop p join twins_info t using (cfr_section_id)
          join msha_details m on m.action_id=p.action_id
        where p.source_id='msha' and ((p.cfr_section_id like 'us:cfr:30:56.%' and t.twin_id like 'us:cfr:30:57.%' and m.mine_type='Underground')
           or (p.cfr_section_id like 'us:cfr:30:57.%' and t.twin_id like 'us:cfr:30:56.%' and m.mine_type in ('Surface','Facility')))""")
    db.x("""create temp table t3_flags1 as select * exclude (twin_id, jaccard), first(twin_id) twin_id, max(jaccard) jaccard
            from t3_flags group by all""")
    dump_flags(db, 3, "t3_flags1", flags_dir)
    write_csv(os.path.join(out, "t3_flagged_pairs.csv"), db.x("""select flag, cfr_section_id, twin_id, src, count(*) n_rows,
        count(distinct rec) n_records from t3_flags1 group by all order by n_rows desc"""))
    return {"summary": summarize(db, 3, out, "t3_flags1", "pop"), "twin_pairs": len(pairs)}


def test4(db, out, flags_dir):


    db.x("""create temp table rem as
        select cfr_node_id cfr_section_id, min(change_date) removed_date from federal_rules.cfr_amendment_dates
        where date_kind='removed' and cfr_node_id in (select cfr_section_id from sec) group by 1""")
    db.x("""create temp table moved as select old_cfr_section_id cfr_section_id, min(change_date) moved_date,
            string_agg(distinct coalesce(new_cfr_section_id, '(none)'), ' ' order by coalesce(new_cfr_section_id, '(none)')) successors
            from federal_rules.cfr_section_successors where old_cfr_section_id in (select cfr_section_id from sec)
              and old_paragraph is null and change_date is not null group by 1""")
    db.x("""create temp table born as select new_cfr_section_id cfr_section_id, min(change_date) born_date,
            string_agg(distinct old_cfr_section_id, ' ' order by old_cfr_section_id) predecessors
            from federal_rules.cfr_section_successors where new_cfr_section_id in (select cfr_section_id from sec)
              and old_paragraph is null and new_paragraph is null and change_date is not null group by 1""")
    db.x("""create temp table origin as
        select c.cfr_node_id cfr_section_id, min(coalesce(f.effective_date, f.publication_date)) origin_date
        from federal_rules.cfr_section_changes c join federal_rules.fr_documents f using (fr_document_id)
        where c.verb='original' and c.change_role='enacted_by' and c.cfr_node_id in (select cfr_section_id from sec) group by 1""")
    db.x("""create temp table t4_pop as select p.*, s.is_stub, least(r.removed_date, m.moved_date) gone_date, m.successors,
            o.origin_date, b.born_date, b.predecessors
            from pop p join sec s using (cfr_section_id) left join rem r using (cfr_section_id) left join moved m using (cfr_section_id)
            left join origin o using (cfr_section_id) left join born b using (cfr_section_id)
            where p.charge_date is not null and p.charge_date_kind not in ('report_year_end')""")
    db.x("""create temp table t4_all as select *,
        case when is_stub and gone_date is not null and charge_date > gone_date + interval 365 day then 'after_removal_over_1y'
             when is_stub and gone_date is not null and charge_date > gone_date then 'after_removal_within_1y'
             when born_date is not null and charge_date < born_date and coalesce(origin_date, born_date) >= born_date - interval 30 day
                  then 'before_number_existed'
             when origin_date is not null and charge_date < origin_date then 'before_source_note' end flag
        from t4_pop""")
    db.x("create temp table t4_flags as select * from t4_all where flag in ('after_removal_over_1y','after_removal_within_1y','before_number_existed')")
    write_csv(os.path.join(out, "t4_by_section.csv"), db.x("""select flag, cfr_section_id, src, min(charge_date) first_date,
        max(charge_date) last_date, any_value(gone_date) gone_date, any_value(born_date) born_date, any_value(origin_date) origin_date,
        any_value(successors) successors, any_value(predecessors) predecessors,
        count(*) n_rows, count(distinct rec) n_records from t4_all where flag is not null group by flag, cfr_section_id, src order by n_rows desc"""))
    write_csv(os.path.join(out, "t4_before_source_note_weak.csv"), db.x("""select src, count(*) n_rows, count(distinct cfr_section_id) n_sections
        from t4_all where flag='before_source_note' group by 1 order by 2 desc"""))
    dump_flags(db, 4, "t4_flags", flags_dir)
    return {"summary": summarize(db, 4, out, "t4_flags", "t4_pop")}


def test5(db, out, flags_dir):
    db.x("""create temp table recs5 as select distinct subject_kind, rec from pop""")
    db.x("""create temp table rs as select ch.charge_id, ch.subject_kind, coalesce(ch.case_id, ch.document_id, ch.action_id) rec,
              ch.statute_id, ch.statute_sub from charges ch
            where ch.statute_id is not null and coalesce(ch.case_id, ch.document_id, ch.action_id) in (select rec from recs5)""")
    db.x("""create temp table rec_stat as
        select rs.subject_kind, rs.rec, coalesce(m.statute_id, rs.statute_id) statute_id from rs
          left join statute_id_respellings m on m.printed_statute_id=rs.statute_id
        union
        select rs.subject_kind, rs.rec, k.penalty_statute_id from rs join statute_id_respellings m on m.printed_statute_id=rs.statute_id
          join statute_key_penalties k on k.statute_id=m.statute_id and k.statute_sub is not distinct from rs.statute_sub
        union
        select rs.subject_kind, rs.rec, k.penalty_statute_id from rs join charge_wrapper_objects w on w.charge_id=rs.charge_id
          join statute_key_penalties k on k.statute_id=w.object_statute_id and k.statute_sub is not distinct from w.object_statute_sub
        union
        select rs.subject_kind, rs.rec, cps.penalty_statute_id from rs join statute_civil_penalty_sections cps
          on cps.conduct_statute_id=rs.statute_id""")
    db.x("""create temp table sec_reach as select distinct cfr_section_id, statute_id from federal_rules.regulation_reaches
            where cfr_section_id in (select cfr_section_id from sec)
            union select distinct cfr_section_id, grant_statute_id from federal_rules.regulation_reaches
            where cfr_section_id in (select cfr_section_id from sec) and grant_statute_id is not null""")
    db.x("""create temp table stated as select distinct s.cfr_section_id from sec s, federal_rules.regulation_stated_penalties r
            where r.cfr_section_id=s.cfr_section_id
               or list_contains(r.cfr_node_ids, regexp_extract(s.cfr_section_id, '^(us:cfr:[0-9]+:[0-9A-Za-z-]+)\\.', 1))""")
    db.x("""create temp table t5_all as select p.*,
        exists (select 1 from rec_stat r where r.subject_kind=p.subject_kind and r.rec=p.rec) has_statute,
        exists (select 1 from rec_stat r join sec_reach x on x.statute_id=r.statute_id
                where r.subject_kind=p.subject_kind and r.rec=p.rec and x.cfr_section_id=p.cfr_section_id) reaches,
        p.cfr_section_id in (select cfr_section_id from stated) stated_penalty
        from pop p""")
    db.x("""create temp table regstat as select distinct statute_id from federal_rules.regulation_reaches
            union select distinct grant_statute_id from federal_rules.regulation_reaches where grant_statute_id is not null""")
    db.x("""alter table t5_all add column has_reg_statute boolean""")
    db.x("""update t5_all set has_reg_statute = exists (select 1 from rec_stat r join regstat g using (statute_id)
            where r.subject_kind=t5_all.subject_kind and r.rec=t5_all.rec)""")
    db.x("""create temp table t5_pop as select * from t5_all where has_reg_statute""")
    db.x("""create temp table t5_flags as select *, 'statute_does_not_reach' flag from t5_pop where not reaches and not stated_penalty""")
    write_csv(os.path.join(out, "t5_untested.csv"), db.x("""select src, case when not has_statute then 'no statute on record'
        else 'statutes on record reach no regulation (separate counts or authority cites)' end why, count(*) n_rows,
        count(distinct rec) n_records, sum(stated_penalty::int) n_stated_penalty from t5_all where not has_reg_statute
        group by 1, 2 order by 3 desc"""))
    write_csv(os.path.join(out, "t5_by_section.csv"), db.x("""select f.src, f.cfr_section_id,
        (select string_agg(distinct r.statute_id, ' ' order by r.statute_id) from rec_stat r where r.rec=min(f.rec) and r.subject_kind=min(f.subject_kind)) example_record_statutes,
        count(*) n_rows, count(distinct rec) n_records from t5_flags f group by 1, 2 order by n_rows desc"""))
    dump_flags(db, 5, "t5_flags", flags_dir)
    return {"summary": summarize(db, 5, out, "t5_flags", "t5_pop")}


def test7(db, out, flags_dir):
    db.x(f"""create temp table t7_pop as select c.charge_id, c.source_id, {SRC_GROUP.format(s='c.source_id')} src, c.case_id rec,
            c.statute_id cfr_section_id, c.statute_printed, c.statute_sub, c.offense_level, c.prison_months, c.probation_months, c.fine_usd,
            c.penalty_text, c.disposition
          from charges c where c.source_id='fjc_criminal' and c.stage='termination'
            and (c.prison_months > 0 or c.probation_months > 0 or c.fine_usd > 0 or c.penalty_text='life')""")

    db.x("""create temp table t7_rung as select r.charge_id, r.tier_id, max(g.max_term_days) rung_days,
            bool_or(coalesce(g.max_term, '') ilike '%life%') rung_life,
            bool_or(g.max_term_days is null and not coalesce(g.max_term, '') ilike '%life%') rung_unknown
          from charge_penalty_rungs r semi join t7_pop p using (charge_id)
          join federal_rules.penalty_tier_rungs g on g.tier_id = r.tier_id and g.rung_step = r.rung_step group by 1, 2""")
    db.x("""create temp table t7_tl as select r.tier_id, bool_or(coalesce(r.max_term, '') ilike '%life%') any_rung_life
          from federal_rules.penalty_tier_rungs r group by 1""")
    db.x("""create temp table t7_lim as select t.charge_id,
            max(case when coalesce(f.is_life_term, false) or coalesce(tl.any_rung_life, false) then null
                     else coalesce(f.max_term_days_high, f.max_term_days) end) max_days,
            bool_or(coalesce(f.is_life_term, false) or coalesce(tl.any_rung_life, false)) any_life,
            bool_or(coalesce(f.max_term_days_high, f.max_term_days) is null and not coalesce(f.is_life_term, false)
                    and not coalesce(tl.any_rung_life, false)) any_unknown_term,
            max(case when coalesce(ru.rung_life, f.is_life_term, false) then null else coalesce(ru.rung_days, f.max_term_days_high, f.max_term_days) end) settled_days,
            bool_or(coalesce(ru.rung_life, f.is_life_term, false)) settled_life,
            bool_or(case when ru.tier_id is not null then ru.rung_unknown
                         else coalesce(f.max_term_days_high, f.max_term_days) is null and not coalesce(f.is_life_term, false) end) settled_unknown,
            max(greatest(coalesce(pf.individual_max_usd, 0), coalesce(pf.organization_max_usd, 0),
                         coalesce(pf.individual_max_if_death_usd, 0), coalesce(pf.organization_max_if_death_usd, 0))) fine_max,
            bool_or(pf.individual_max_usd is null and pf.organization_max_usd is null) any_unknown_fine,
            bool_and(f.offense_class ilike '%infraction%') all_infraction,
            string_agg(distinct t.tier_id, ' ' order by t.tier_id) tiers, count(distinct t.tier_id) n_tiers
          from (select distinct charge_id, tier_id from charge_penalty_tiers) t join t7_pop p using (charge_id)
          join federal_rules.flat_penalty_tiers f on f.tier_id=t.tier_id
          left join federal_rules.penalty_tier_fines pf on pf.tier_id=t.tier_id
          left join t7_tl tl on tl.tier_id = t.tier_id
          left join t7_rung ru on ru.charge_id = t.charge_id and ru.tier_id = t.tier_id
          group by 1""")
    db.x("""create temp table t7_pop2 as select p.*, l.* exclude (charge_id) from t7_pop p join t7_lim l using (charge_id)""")
    db.x("""create temp table t7_flags as
        select *, 'prison_above_max' flag from t7_pop2 where not coalesce(any_life, false) and not coalesce(any_unknown_term, false)
               and max_days is not null and prison_months * 30.4375 > max_days + 31 and prison_months < 999
        union all select *, 'prison_above_settled_rung' flag from t7_pop2 where prison_months < 999
               and not (not coalesce(any_life, false) and not coalesce(any_unknown_term, false) and max_days is not null
                        and prison_months * 30.4375 > max_days + 31)
               and not coalesce(settled_life, false) and not coalesce(settled_unknown, false) and settled_days is not null
               and prison_months * 30.4375 > settled_days + 31
        union all select *, 'prison_coded_999' flag from t7_pop2 where prison_months >= 999
        union all select *, 'probation_above_limit' flag from t7_pop2
               where probation_months > case when all_infraction then 12 else 60 end
        union all select *, 'fine_above_max' flag from t7_pop2 where not coalesce(any_unknown_fine, false) and fine_max > 0
               and fine_usd > fine_max""")
    write_csv(os.path.join(out, "t7_by_statute.csv"), db.x("""select flag, cfr_section_id statute_id, statute_sub, tiers, max_days,
        fine_max, count(*) n_rows, count(distinct rec) n_cases, median(prison_months) median_prison_months, max(prison_months) max_prison_months,
        max(probation_months) max_probation_months, max(fine_usd) max_fine_usd
        from t7_flags group by all order by n_rows desc"""))
    dump_flags(db, 7, "t7_flags", flags_dir)
    nolink = db.rows("select count(*) from t7_pop where charge_id not in (select charge_id from t7_lim)")[0][0]
    return {"summary": summarize(db, 7, out, "t7_flags", "t7_pop2"), "sentenced_rows_without_tier_link": nolink}


def test8(db, out, flags_dir):
    cpi = dict(db.rows("select calendar_year, cpi_u from cpi_annual_averages"))
    c15 = cpi.get(2015)
    fac = []
    for y in range(1990, 2027):
        f = 2.5 * (cpi.get(y - 1, cpi[max(cpi)]) / c15) if y >= 2017 and c15 else 2.5
        fac.append((y, max(f, 2.5)))
    db.x("create temp table infl (yr integer, factor double)")
    db.c.executemany("insert into infl values (?,?)", fac)
    db.x("""create temp table caps as select civil_penalty_id, max(max_usd) filter (where amount_basis in ('per violation','total','as printed')) cap,
            bool_and(amount_basis in ('per day','per violation per day')) per_day_only,
            bool_or(amount_basis in ('per day','per violation per day')) any_per_day
            from federal_rules.civil_penalty_amounts group by 1""")
    db.x("""create temp table act8 as select a.action_id, a.source_id, a.agency_id, a.penalty_best_usd amt, a.penalty_best_basis,
            coalesce(year(a.closed_date), year(a.opened_date), a.penalty_best_year) yr
            from tiered_agency_actions ta join agency_actions a using (action_id)
            where ta.enforcement_tier in ('administrative_penalty','civil_judicial') and a.penalty_best_usd > 0""")
    db.x("""create temp table ch8 as select c.charge_id, c.action_id, c.cfr_section_id, c.statute_id, c.fine_usd from charges c
            where c.subject_kind='agency_action' and c.action_id in (select action_id from act8)""")
    db.x("""create temp table link8 as
            select ch.charge_id, ch.action_id, r.civil_owner_id from ch8 ch join rule_civil_penalties r using (cfr_section_id)
            where r.reach_status in ('settled','unsettled','disputed')
            union select ch.charge_id, ch.action_id, s.civil_owner_id from ch8 ch join statute_civil_penalty_sections s
            on s.conduct_statute_id=ch.statute_id""")
    db.x("""create temp table act8b as select a.*, count(distinct l.charge_id) n_viol, max(k.cap) cap, bool_and(k.per_day_only) per_day_only,
            bool_or(k.any_per_day) any_per_day, string_agg(distinct l.civil_owner_id, ' ' order by l.civil_owner_id) owners
            from act8 a join link8 l using (action_id) join caps k on k.civil_penalty_id=l.civil_owner_id group by all""")
    db.x(f"""create temp table t8_pop as select b.*, {SRC_GROUP.format(s='b.source_id')} src, b.action_id rec, null::varchar cfr_section_id,
            coalesce(i.factor, 2.5) factor from act8b b left join infl i on i.yr=b.yr""")
    db.x("""create temp table t8_flags as select *, case
            when per_day_only or (cap is null and any_per_day) then 'per_day_cap_only'
            when amt > cap * n_viol * factor then 'above_cap_with_max_inflation'
            when amt > cap * n_viol then 'above_printed_cap_only' end flag from t8_pop""")
    db.x("delete from t8_flags where flag is null")

    db.x(f"""create temp table t8_osha as select ch.charge_id, ch.action_id rec, ch.cfr_section_id, ch.fine_usd amt, a.yr, k.cap, i.factor,
            'agency:osha (per item)' src from ch8 ch join act8 a using (action_id)
            join link8 l using (charge_id) join caps k on k.civil_penalty_id=l.civil_owner_id left join infl i on i.yr=a.yr
            where a.source_id='osha' and ch.fine_usd > 0""")
    db.x("""create temp table t8_osha_f as select charge_id, any_value(rec) rec, any_value(cfr_section_id) cfr_section_id, any_value(amt) amt,
            any_value(yr) yr, max(cap) cap, any_value(factor) factor, any_value(src) src from t8_osha group by 1""")
    db.x("""create temp table t8_osha_flags as select *, case when amt > cap * coalesce(factor, 2.5) then 'above_cap_with_max_inflation'
            when amt > cap then 'above_printed_cap_only' end flag from t8_osha_f where cap is not null""")
    db.x("delete from t8_osha_flags where flag is null")
    write_csv(os.path.join(out, "t8_by_source_owner.csv"), db.x("""select flag, src, owners, count(*) n_actions, median(amt) median_amt,
        max(amt) max_amt, any_value(cap) cap from t8_flags group by all order by n_actions desc"""))
    dump_flags(db, 8, "t8_flags", flags_dir)
    s = summarize(db, 8, out, "t8_flags", "t8_pop")
    s2 = summarize(db, "8_osha_items", out, "t8_osha_flags", "t8_osha_f")
    unl = db.rows("select count(*) from act8 where action_id not in (select action_id from act8b)")[0][0]
    return {"summary": s, "summary_osha_items": s2, "penalty_actions_without_civil_link": unl,
            "inflation_factor_note": "2.5 x CPI-U(year-1)/CPI-U(2015) from 2017, 2.5 before; the largest the 2015 Act's catch-up allows"}


def test9(db, out, flags_dir):
    db.x("""create temp table t9_pop as select p.*, ta.enforcement_tier, a.agency_id rec_agency, r.has_conduct, r.civil_reach, r.criminal_reach
            from pop p join tiered_agency_actions ta using (action_id) join agency_actions a using (action_id)
            left join federal_rules.prohibition_section_reaches r using (cfr_section_id)
            where p.subject_kind='agency_action' and ta.enforcement_tier in ('administrative_penalty','civil_judicial')""")
    db.x("""create temp table t9_flags as select *, case when civil_reach is null then 'no_civil_route' else 'civil_route_not_settled' end flag
            from t9_pop where has_conduct and coalesce(civil_reach, '') not in ('settled route','read yes')""")
    write_csv(os.path.join(out, "t9_by_agency_statute.csv"), db.x("""select f.flag, f.rec_agency, f.criminal_reach,
        (select string_agg(distinct c.statute_id, ' ' order by c.statute_id) from charges c where c.action_id=min(f.rec) and c.statute_id is not null) example_statutes,
        regexp_extract(f.cfr_section_id, '^us:cfr:([0-9]+:[0-9A-Za-z-]+)', 1) part, count(*) n_rows, count(distinct f.rec) n_actions,
        count(distinct f.cfr_section_id) n_sections from t9_flags f group by f.flag, f.rec_agency, f.criminal_reach, part order by n_rows desc"""))
    dump_flags(db, 9, "t9_flags", flags_dir)
    return {"summary": summarize(db, 9, out, "t9_flags", "t9_pop")}


TESTS = {"1": test1, "2": test2, "3": test3, "4": test4, "5": test5, "7": test7, "8": test8, "9": test9}


def gate(summary, gate_cfg, baseline):

    fails = []
    for t, by_src in (gate_cfg or {}).items():
        rows = summary.get(t, {}).get("summary", [])
        for src, by_flag in by_src.items():
            for flag, lim in by_flag.items():
                sh = sum(r["n_flagged"] for r in rows if (src == "*" or r["src"] == src) and (flag == "*" or r["flag"] == flag))
                n = sum(r["n_tested"] for r in {(r["src"]): r for r in rows if src == "*" or r["src"] == src}.values())
                share = sh / n if n else 0
                if share > lim:
                    fails.append(f"test {t} {src} {flag}: flagged share {share:.4f} > {lim}")
                if baseline:
                    brow = baseline.get(t, {}).get("summary", [])
                    if flag != "*" and not any(r["flag"] == flag for r in brow):
                        continue
                    bsh = sum(r["n_flagged"] for r in brow if (src == "*" or r["src"] == src) and (flag == "*" or r["flag"] == flag))
                    bn = sum(r["n_tested"] for r in {(r["src"]): r for r in brow if src == "*" or r["src"] == src}.values())
                    bshare = bsh / bn if bn else 0
                    if share > bshare + 0.01:
                        fails.append(f"test {t} {src} {flag}: share rose from {bshare:.4f} to {share:.4f}")
    return fails


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rules", required=True)
    ap.add_argument("--reference", required=True)
    ap.add_argument("--enforcement", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tests", default="1,2,3,4,5,7,8,9")
    ap.add_argument("--flags-dir", default=None)
    ap.add_argument("--temp-dir", default=None)
    ap.add_argument("--gate", default=None)
    ap.add_argument("--baseline", default=None)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    if a.flags_dir:
        os.makedirs(a.flags_dir, exist_ok=True)
    db = DB(a)
    summary = {"rules_build": [str(x) for x in db.rows("select build_number, built_at from federal_rules.build_log order by 1 desc limit 1")[0]],
               "enforcement_build": [str(x) for x in db.rows("select * from build_log order by 1 desc limit 1")[0][:2]]}
    base(db)
    for t in a.tests.split(","):
        log("test", t)
        summary[t] = TESTS[t](db, a.out, a.flags_dir)
        log("test", t, "done")
    with open(os.path.join(a.out, "summary.json"), "w") as f:
        json.dump(summary, f, indent=1, default=str)
    rc = 0
    if a.gate:
        fails = gate(summary, json.load(open(a.gate)), json.load(open(a.baseline)) if a.baseline else None)
        for x in fails:
            print("GATE FAIL:", x)
        rc = 1 if fails else 0
    sys.exit(rc)


if __name__ == "__main__":
    main()
