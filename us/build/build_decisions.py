"""Apply statutory and regulatory decisions to the supplied rules database."""


from us.build.resources import required_path
import hashlib
import json
import os
from pathlib import Path

from us.build import regulation_penalties, section_reviews
from us.build.lib import ROOT


def lid(p):
    return 'derivation-' + hashlib.sha256(p.encode()).hexdigest()[:12]


def registry_file(rel):
    return required_path('REGISTRY_OVERLAY') / rel


def _register(db, t, kind, note, per_row=True, load_id=None):
    db.execute("delete from table_sources where table_name = ?", [t])
    db.execute("delete from column_sources where table_name = ?", [t])
    db.execute("insert into table_sources values (?, ?, ?, null, ?, ?)", [t, kind, load_id, per_row, note])
    for (c,) in db.execute("select column_name from duckdb_columns() where database_name = current_database() and table_name = ? order by column_index", [t]).fetchall():
        k = 'script' if c in ('provenance_kind', 'load_id') else kind
        db.execute("insert into column_sources (table_name, column_name, provenance_kind, read_id, load_id, note) values (?, ?, ?, null, ?, ?)",
                   [t, c, k, load_id, note])


def _load_row(db, load_id, script, files, note):
    db.execute("delete from loads where load_id = ?", [load_id])
    db.execute("insert into loads values (?, ?, ?, null, null, ?)",
               [load_id, script, json.dumps([{'file': str(f), 'sha256': hashlib.sha256(open(f, 'rb').read()).hexdigest()} for f in files]) if files else None, note])


def apply(db):
    from us.sources.incremental.authority import _paperwork_only, OWN_LEVELS
    have = {r[0] for r in db.execute("select table_name from duckdb_tables() where database_name = current_database()").fetchall()}
    out = {}
    if {'penalty_targets', 'target_agency_limits'} <= have:
        out['civil targets given an issuing agency'] = db.execute("""
            update penalty_targets set issuing_agencies = l.agency_ids, chapter_cfr_node_ids = l.cfr_node_ids
            from target_agency_limits l where penalty_targets.target_id = l.target_id and regexp_matches(penalty_targets.owner_id, '!civil(_pointer)?:')
              and penalty_targets.issuing_agencies is null""").fetchone()[0]

    pra = []
    for sid, auth in db.execute("""select id, json_extract(attrs, '$.authority') from nodes where kind = 'cfr_section'
                                   and id in (select dst from edges where kind = 'authorizes' and json_extract_string(attrs, '$.precision') = 'general_part_line_section_has_own_note')""").fetchall():
        lines = json.loads(auth) if auth else []
        own = [x.get('text') or '' for x in lines if x.get('level') in OWN_LEVELS]
        if own and all(_paperwork_only(t) for t in own):
            pra.append(sid)
    db.execute("create or replace temp table pra_sections as select unnest(?::varchar[]) as cfr_section_id", [pra])
    db.execute("""create or replace temp table pra_fix as
      with w as (select e.src, e.dst, s.parent as p from edges e join nodes s on s.id = e.dst
                 where e.kind = 'authorizes' and e.dst in (select cfr_section_id from pra_sections)
                   and json_extract_string(e.attrs, '$.precision') = 'general_part_line_section_has_own_note'),
           sib as (select e.src, n.parent as p, json_extract_string(e.attrs, '$.precision') as precision,
                          try_cast(json_extract_string(e.attrs, '$.precision_rank') as integer) as precision_rank, count(*) as n
                   from edges e join nodes n on n.id = e.dst
                   where e.kind = 'authorizes' and e.src in (select src from w) and n.parent in (select p from w)
                     and json_extract_string(e.attrs, '$.precision') <> 'general_part_line_section_has_own_note'
                     and json_extract_string(e.attrs, '$.level') like '%part%'
                   group by all)
      select w.src, w.dst, arg_max(sib.precision, sib.n) as precision, arg_max(sib.precision_rank, sib.n) as precision_rank
      from w join sib on sib.src = w.src and sib.p = w.p group by all""")
    out['authority precision'] = {'sections whose only own note is a Paperwork Reduction Act approval': len(pra),
                      'part-line links given the precision of the part': db.execute("select count(*) from pra_fix").fetchone()[0]}
    db.execute("""update edges set attrs = json_merge_patch(edges.attrs, json_object('precision', f.precision, 'precision_rank', f.precision_rank,
                                                             'precision_before', 'general_part_line_section_has_own_note'))
                  from pra_fix f where edges.kind = 'authorizes' and edges.src = f.src and edges.dst = f.dst
                    and json_extract_string(edges.attrs, '$.precision') = 'general_part_line_section_has_own_note'""")
    p153 = ('a Paperwork Reduction Act approval note is not an own note '
            '(us/sources/incremental/authority.py _paperwork_only); part-line precision taken from the part')
    db.execute("insert into loads values (?, 'us/build/build_decisions.py', null, null, null, ?) on conflict do nothing", [lid(p153), p153])

    if 'penalty_limits' in have:
        p137 = "40 U.S.C. 3708 reaches 29 CFR 1926 for covered contractors only"
        cols = {r[0] for r in db.execute("select column_name from duckdb_columns() where database_name = current_database() and table_name = 'penalty_limits'").fetchall()}
        row = dict(limit_id='us:usc:40:3708!tier:1#limit:1', tier_id='us:usc:40:3708!tier:1', limit_kind='persons',
                   limit_text='contractors and subcontractors on contracts covered by 40 U.S.C. 3704 (federal construction over $100,000)',
                   quote='A contractor or subcontractor having a duty to employ, direct, or control a laborer or mechanic employed in the performance of work contemplated by a contract to which this chapter applies',
                   quote_from_printed='40 U.S.C. 3708', defined_as='contracts for construction over $100,000 under 40 U.S.C. 3704(a)(1)',
                   notes='the route to 29 CFR 1926 holds for these persons only', is_authorization_restated=False,
                   read='hand decision', reader=None, read_date='2026-11-13', source_file=None,
                   provenance_kind='hand fix', read_id=None, quote_from_statute_ids=['us:usc:40:3708'], load_id=lid(p137))
        row = {k: v for k, v in row.items() if k in cols}
        db.execute("delete from penalty_limits where limit_id = ?", [row['limit_id']])
        db.execute(f"insert into penalty_limits ({', '.join(row)}) values ({', '.join('?' * len(row))})", list(row.values()))
        db.execute("insert into loads values (?, 'us/build/build_decisions.py', null, null, null, ?) on conflict do nothing", [lid(p137), p137])
        out['contractor limits penalty_limits rows'] = 1

    f_rsp = registry_file('regulation_stated_penalties/regulation_stated_penalties.csv')
    f_srv = registry_file('section_reviews/section_reviews.csv')
    l_rsp, l_srv = 'regulation-stated-penalties-2026-11-14', 'section-reviews-2026-11-15'
    _load_row(db, l_rsp, 'us/build/regulation_penalties.py', [f_rsp], 'the penalty 36 CFR 1001.3 states for the Presidio Trust rules ')
    _load_row(db, l_srv, 'us/build/section_reviews.py', [f_srv], 'the checks of statutory and regulatory text that remain applicable')
    out['regulation_stated_penalties'] = regulation_penalties.load(db, f_rsp)
    _register(db, 'regulation_stated_penalties', 'hand fix', 'the penalty a regulation states for itself (us/build/regulation_penalties.py)', per_row=False, load_id=l_rsp)
    out['section_reviews'] = section_reviews.load(db, f_srv, l_srv)
    _register(db, 'section_reviews', 'hand fix + model read', 'reviews of sections, statutes, parts and penalty parts (us/build/section_reviews.py)', per_row=True)
    return out
