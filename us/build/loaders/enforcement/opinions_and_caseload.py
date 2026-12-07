"""Load court opinions, opinion links and caseload figures from a supplied collection of Parquet extracts."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import connect_database, require_working_root
from us.build.atomic import atomic_open, atomic_copy, own
import datetime
import hashlib
import json
import os
import shutil
import sys
import duckdb
from us.build.loaders.enforcement import database as duck
from us.build.loaders.enforcement import paths as paths
from us.build.loaders.enforcement import penalty_links as pl
PROOF = f'{paths.LOAD_STATS}/case_law_and_caseload_proof.json'
ARCHIVE_EXTRACTS = ('facts_enforcement_coverage', 'facts_history_rulings', 'nodes_meta')
READ_OF_LAYER = {'layer:caselaw': 'caselaw-opinions-2026-10-16', 'layer:caselaw_second_pass': 'caselaw-second-pass-2026-10-16'}

def sha256(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()

def one(con, sql):
    return con.execute(sql).fetchone()[0]

def doc_id(case_node):
    return f"case when regexp_full_match({case_node}, 'us:case:cl-[0-9]+') then 'cl-opinion:' || substr({case_node}, 12) when {case_node} like 'us:case:x-%' then 'opinion:' || substr({case_node}, 9) when {case_node} = 'us:case:cl-' then 'opinion:findlaw-' || regexp_extract(n.source_url, '/(\\d+)\\.html$', 1) end"

def main():
    handoff = required_path('RC_HANDOFF').resolve()
    archive = configured_path('RC_OPINION_ARCHIVE')
    man = json.load(open(f'{handoff}/manifest.json'))
    sums = dict((reversed(l.split()) for l in open(f'{handoff}/SHA256SUMS') if l.strip()))
    if archive is not None:
        missing = [name for name in ARCHIVE_EXTRACTS if name not in man or f'{name}.parquet' not in sums]
        if missing:
            raise SystemExit('The opinion archive needs manifest and checksum entries for ' + ', '.join(missing))
    for name, m in man.items():
        f = f'{handoff}/{name}.parquet'
        if sums.get(f'{name}.parquet') and sha256(f) != sums[f'{name}.parquet']:
            raise SystemExit(f'{f}: SHA-256 differs from SHA256SUMS')
    db = pl.env_db() or duck.ENFORCEMENT_DB
    con = connect_database(own(db))
    P = lambda n: f"read_parquet('{handoff}/{n}.parquet')"
    for name, m in man.items():
        n = one(con, f'select count(*) from {P(name)}')
        if n != m['rows']:
            raise SystemExit(f'{name}: {n} rows, the manifest says {m['rows']}')
    proof = {'handoff': str(handoff), 'files': man}
    build = one(con, 'select coalesce(max(build_number), 0) + 1 from build_log')
    con.execute(f'create or replace temp table _cases as\n        select n.id case_node, {doc_id('n.id')} document_id, n.label caption, n.source_url, cast(n.attrs as json) a from {P('nodes_case')} n')
    if one(con, 'select count(*) from _cases where document_id is null') or one(con, 'select count(*) - count(distinct document_id) from _cases'):
        raise SystemExit('a case node with no document id, or two case nodes on one document id')
    con.execute("""create or replace table opinions as
        select document_id, caption, nullif(a->>'cite', '') as cite_printed, nullif(a->>'court', '') as court_printed,
               nullif(a->>'court_level', '') as court_level, try_cast(a->>'year' as integer) as decision_year,
               try_cast(a->>'published' as boolean) as is_published,
               try_cast(nullif(a->>'is_criminal_case', '') as boolean) as is_criminal_case,
               try_cast(nullif(a->>'cited_by_count', '') as integer) as n_cited_by, source_url
        from _cases order by document_id""")
    have = one(con, 'select count(*) from _cases c join documents d using (document_id)')
    con.execute("""insert into documents (document_id, document_kind, source_url, document_date, document_date_precision, court, court_level)
        select c.document_id, 'opinion', c.source_url, make_date(try_cast(c.a->>'year' as integer), 1, 1),
               case when try_cast(c.a->>'year' as integer) is not null then 'year' end, nullif(c.a->>'court', ''), nullif(c.a->>'court_level', '')
        from _cases c where c.document_id not in (select document_id from documents)""")
    con.execute("""create table if not exists id_changes (old_id varchar not null, new_id varchar not null, id_kind varchar not null,
                   why varchar, build_number integer)""")
    con.execute("delete from id_changes where id_kind = 'court opinion'")
    con.execute(f"insert into id_changes select case_node, document_id, 'court opinion',\n                    'the rules database case node (retired spelling us:case:cl-<n>) is the enforcement document', {build} from _cases")
    a = one(con, f"select sum(hash(id, label, source_url, nullif(cast(attrs as json)->>'cite', ''), cast(attrs as json)->>'year'))::hugeint from {P('nodes_case')}")
    b = one(con, """select sum(hash(c.case_node, o.caption, o.source_url, o.cite_printed, cast(o.decision_year as varchar)))::hugeint
                    from opinions o join _cases c using (document_id)""")
    proof['opinions'] = {'rows': one(con, 'select count(*) from opinions'), 'already_documents': have, 'documents_added': one(con, 'select count(*) from opinions') - have, 'prints_back': a == b}
    con.execute(f'create or replace temp table _e as select e.*, cast(e.attrs as json) ea, row_number() over () rn from {P('edges_construes')} e')
    con.execute(f"create or replace table opinion_links as\n        select {doc_id('e.src').replace('n.source_url', 'c.source_url')} as document_id,\n               case when e.dst like 'us:usc:%' then e.dst end as statute_id, case when e.dst like 'us:cfr:%' then e.dst end as cfr_section_id,\n               e.route as link_route, e.evidence, e.ea->>'kind' as link_kind, e.ea->>'target_kind' as target_kind, e.ea->>'target_key' as target_printed,\n               try_cast(e.ea->>'seq' as integer) as position, nullif(e.ea->>'holding', '') as holding, nullif(e.ea->>'quote', '') as quote,\n               nullif(e.ea->>'relevance', '') as relevance, nullif(e.ea->>'cfr_cited', '') as cfr_cited_printed,\n               nullif(e.ea->>'outcome', '') as outcome, nullif(e.ea->>'challenge_type', '') as challenge_type,\n               nullif(e.ea->>'holding_or_dicta', '') as holding_or_dicta, nullif(e.ea->>'question', '') as question,\n               case lower(e.ea->>'agrees_with_registry') when 'yes' then true when 'no' then false end as is_agreeing_with_registry,\n               case lower(e.ea->>'quote_verified') when 'yes' then true when 'true' then true when 'no' then false when 'false' then false end as is_quote_verified,\n               case lower(e.ea->>'quote_scrubbed_of_party_names') when 'yes' then true when 'true' then true when 'no' then false when 'false' then false end\n                    as is_quote_scrubbed_of_party_names,\n               e.ea->>'layer' as read_stage,\n               {{'url': e.ea->>'url', 'caption': e.ea->>'caption', 'cite': e.ea->>'cite', 'published': e.ea->>'published', 'year': e.ea->>'year', 'court': e.ea->>'court'}}\n                    as printed_with_link,\n               '{json.dumps(READ_OF_LAYER)}'::json->>e.source as read_id\n        from _e e left join _cases c on c.case_node = e.src order by document_id, e.dst, e.route")
    if one(con, 'select count(*) from opinion_links where read_id is null or document_id is null'):
        raise SystemExit('an opinion link with no read or no document')
    diff = one(con, """select count(*) from opinion_links l join opinions o using (document_id)
                       where l.printed_with_link.url is not null and (l.printed_with_link.url <> o.source_url or l.printed_with_link.caption <> o.caption)""")
    proof['opinion_links'] = {'rows': one(con, 'select count(*) from opinion_links'), 'edges': man['edges_construes']['rows'], 'links_whose_printed_url_or_caption_differ_from_the_opinion': diff}
    if diff == 0:
        con.execute('alter table opinion_links drop column printed_with_link')
    a = one(con, "select sum(hash(dst, route, coalesce(evidence, ''), coalesce(cast(attrs as json)->>'holding', ''), coalesce(cast(attrs as json)->>'quote', '')))::hugeint from _e")
    b = one(con, "select sum(hash(coalesce(statute_id, cfr_section_id), link_route, coalesce(evidence, ''), coalesce(holding, ''), coalesce(quote, '')))::hugeint from opinion_links")
    proof['opinion_links']['prints_back'] = a == b
    con.execute(f"create or replace table opinion_panels as\n        with f as (select node, field, value from {P('facts_rulings')} where field like 'rulings_%')\n        select case when node like 'us:usc:%' then node end as statute_id, case when node like 'us:cfr:%' then node end as cfr_section_id,\n               max(value) filter (where field in ('rulings_rule_heading', 'rulings_statute_heading')) as heading,\n               max(value) filter (where field in ('rulings_rule_cite', 'rulings_statute_cite')) as cite_printed,\n               max(value) filter (where field in ('rulings_rule_key', 'rulings_statute_key')) as panel_key,\n               max(value) filter (where field = 'rulings_statute_coverage') as coverage,\n               try_cast(max(value) filter (where field = 'rulings_statute_appellate') as integer) as n_appellate_opinions,\n               try_cast(max(value) filter (where field = 'rulings_statute_criminal_opinions') as integer) as n_criminal_opinions,\n               max(value) filter (where field = 'rulings_statute_empty') as empty_panel_note\n        from f group by node order by node")
    a = one(con, f"select count(*) from {P('facts_rulings')} where field like 'rulings_%'")
    b = one(con, """select count(heading) + count(cite_printed) + count(panel_key) + count(coverage) + count(n_appellate_opinions)
                    + count(n_criminal_opinions) + count(empty_panel_note) from opinion_panels""")
    meta = con.execute(f"select value from {P('facts_rulings')} where field = 'meta_json'").fetchall()
    con.execute("delete from database_notes where key = 'opinion_panels_meta'")
    if meta:
        con.execute('insert into database_notes values (?, ?)', ['opinion_panels_meta', meta[0][0]])
    proof['opinion_panels'] = {'rows': one(con, 'select count(*) from opinion_panels'), 'facts': a, 'values_back': b, 'meta_json': len(meta)}
    con.execute(f"create or replace table caseload_measures as\n        select case source_id when 'fjc' then 'fjc_criminal' else source_id end as source_id, measure,\n               min(note) as note, min(fetched_date) as fetched_date\n        from {P('statute_caseload')} group by all order by 1, 2")
    nn = one(con, f'select count(*) from (select source_id, measure from {P('statute_caseload')} group by 1, 2 having count(distinct note) > 1 or count(distinct fetched_date) > 1)')
    if nn:
        raise SystemExit(f'{nn} (source, measure) pairs with two notes or dates: caseload_measures would lose one')
    con.execute(f"create or replace table statute_caseloads as\n        select statute_id, case source_id when 'fjc' then 'fjc_criminal' else source_id end as source_id,\n               measure, fiscal_year, value, recorded_as as statute_printed\n        from {P('statute_caseload')} order by statute_id, source_id, measure, fiscal_year")
    con.execute(f'create or replace table statute_caseload_statuses as\n        select statute_id, caseload_status, scope_note, cast(set_date as date) as status_date from {P('statute_caseload_status')} order by 1')
    a = man['facts_caseload']['rows']
    b = one(con, 'select count(*) from statute_caseloads') + one(con, 'select count(*) from statute_caseload_statuses') + one(con, 'select count(scope_note) from statute_caseload_statuses')
    v = one(con, f'select count(*) from {P('statute_caseload')} where try_cast(value_printed as double) is distinct from value')
    proof['caseload'] = {'facts': a, 'rows_back': b, 'values_not_equal_to_printed': v, 'statute_caseloads': one(con, 'select count(*) from statute_caseloads'), 'statuses': one(con, 'select count(*) from statute_caseload_statuses')}
    if a != b:
        raise SystemExit(f'caseload: {a} facts, {b} rows back')
    if archive is not None:
        archive.mkdir(parents=True, exist_ok=True)
        for name in ARCHIVE_EXTRACTS:
            atomic_copy(shutil.copy2, handoff / f'{name}.parquet', archive / f'{name}.parquet')
        proof['archived'] = str(archive)
    con.execute('checkpoint')
    con.close()
    os.makedirs(os.path.dirname(PROOF), exist_ok=True)
    json.dump(proof, atomic_open(PROOF, 'w'), indent=1, default=str)
    bad = [k for k, v in proof.items() if isinstance(v, dict) and v.get('prints_back') is False]
    print(json.dumps({k: v for k, v in proof.items() if k != 'files'}, indent=1, default=str))
    if bad:
        raise SystemExit(f'proof failed: {bad}')
if __name__ == '__main__':
    require_working_root()
    main()
