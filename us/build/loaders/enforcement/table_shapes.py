"""Shape historical enforcement tables for the published schema."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import connect_database, require_working_root
from us.build.atomic import atomic_open, own, atomic_path
import datetime
import json
import os
import sys
import time
import duckdb
from us.build.loaders.enforcement import database as duck
from us.build.loaders.enforcement import paths as paths
from us.build.loaders.enforcement import penalty_links as pl
from us.build.loaders.enforcement import table_layout as ts
T0 = time.time()
TODAY = os.environ.get('RC_ARCHIVE_DATE') or datetime.date.today().isoformat()
ARCHIVE = os.environ.get('RC_TABLE_ARCHIVE')
ACTION_TYPES = os.environ.get('RC_ACTION_TYPES') or f'{paths.CODE_MAPS}/action_types.csv'
PROOF = f'{paths.LOAD_STATS}/table_shapes_proof.json'
NOAA_CHARGED = 'Charged (NOVA, NOPS or written warning)'
NOAA_SPLIT = """case when coalesce(n.nova, 0) > 0 then 'Charged (NOVA)' when n.nops = 1 then 'Charged (NOPS)'
                     when n.written_warning = 1 then 'Charged (written warning)' else 'Charged (no instrument recorded)' end"""
NOAA_KEYS = {'Charged (NOVA)': ('noaa:nova', 'administrative_penalty', 'administrative_penalty', 'R4'), 'Charged (NOPS)': ('noaa:nops', 'administrative_order', 'administrative_penalty', 'R5'), 'Charged (written warning)': ('noaa:written_warning', 'warning', 'administrative_penalty', 'R6'), 'Charged (no instrument recorded)': ('noaa:charged_no_instrument', 'other', 'administrative_penalty', 'R8')}
CASE_TIERS = [('cases', 'fjc_criminal', None, 'cr', None, 'criminal', 'R1', 'a criminal docket (cr) of a U.S. district court'), ('cases', 'fjc_criminal', None, 'mj', None, 'criminal', 'R1', 'a magistrate judge criminal docket (mj)'), ('cases', 'fjc_criminal', None, 'po', None, 'criminal', 'R1', 'a petty offense docket (po)'), ('cases', 'fjc_civil', None, 'cv', None, 'civil_judicial', 'R2', 'a civil docket (cv) with the United States as plaintiff')]
_REL = 'a DOJ press release at stage {} (justice_releases.py)'
USAO_MATTER_REASON = "A U.S. Attorney's criminal matter begins with a criminal referral. An unfiled matter precedes a court proceeding."
DOC_TIERS = [('press_release', s, 'criminal', _REL.format(s)) for s in ('charged', 'pleaded', 'convicted', 'sentenced', 'acquitted', 'dismissed')] + [
    ('press_release', 'civil', 'civil_judicial', _REL.format('civil')),
    ('press_release', 'other', 'other', _REL.format('other')),
    ('court_filing', 'indictment', 'criminal', 'a charging document (CourtListener RECAP)'),
    ('court_filing', 'information', 'criminal', 'a charging document (CourtListener RECAP)'),
    ('court_filing', 'complaint', 'civil_judicial', 'a civil complaint (CourtListener RECAP)'),
    ('court_filing', 'other/unknown', 'other', 'a filing of no known kind'),
    ('court_filing', 'PACER Document', 'other', 'a PACER document of no known kind'),
    ('opinion', None, 'other', 'an opinion carries no stage (opinion_charges.py)'),
    ('docket', None, 'other', 'a docket (wyoming_federal_cases.py)'),
    ('usao_matter', None, 'criminal', USAO_MATTER_REASON),
]

def log(*a):
    print('%6.0fs' % (time.time() - T0), *a, flush=True)

def q(s):
    return "'" + str(s).replace("'", "''") + "'"

def rels(con, kind='table'):
    if kind == 'table':
        return {r[0] for r in con.execute('select table_name from duckdb_tables() where database_name = current_database()').fetchall()}
    return {r[0] for r in con.execute('select view_name from duckdb_views() where database_name = current_database() and not internal').fetchall()}

def columns(con, t):
    return [r[0] for r in con.execute('select column_name from duckdb_columns() where database_name = current_database() and table_name = ? order by column_index', [t]).fetchall()]

def one(con, sql):
    return con.execute(sql).fetchone()[0]
MADE_AFTER = {'case_relevance', 'statute_id_respelling', 'statute_punished_by', 'statute_key_penalty', 'statute_key_tier', 'rule_penalty_tier', 'rule_penalty_section', 'section_penalty_regime', 'cited_id_not_in_rules', 'agency_coverage', 'agency_coverage_rollup', 'agency_enforcement_path', 'enforcement_benchmarks', 'enforcement_coverage_match', 'charge_wrapper_object', 'tier_rung'}

def check_coverage(con):
    have = rels(con)
    known = set(ts.TABLES) | set(ts.ARCHIVED_TABLES) | {'build_log', 'database_notes'}
    extra = sorted(have - known)
    if extra:
        raise SystemExit(f'tables with no shape in table_layout.py: {extra}')
    problems = []
    for old, sh in ts.TABLES.items():
        if old not in have:
            if old not in MADE_AFTER:
                problems.append(f'{old}: not in the database')
            continue
        cols = set(columns(con, old))
        used = {r for c in sh.cols for r in c.reads} | set(sh.drop)
        if cols - used:
            problems.append(f'{old}: columns with no shape {sorted(cols - used)}')
        if used - cols:
            problems.append(f'{old}: shape reads columns the table lacks {sorted(used - cols)}')
        names = [c.name for c in sh.cols]
        if len(names) != len(set(names)):
            problems.append(f'{old}: a new column name twice')
    if problems:
        raise SystemExit('table_layout.py does not match the database:\n  ' + '\n  '.join(problems))

def archive(con, proof):
    if 'tier_rule' not in rels(con):
        proof['archive'] = 'No earlier classifications were supplied.'
        return
    os.makedirs(ARCHIVE, exist_ok=True)
    parts = {'agency_action_tier_and_kind': 'select action_id, tier, tier_rule_no, action_kind from agency_action order by action_id', 'tier_rule': 'select * from tier_rule order by rule_no', 'case_index_tier': 'select case_uid, tier from case_index order by case_uid', 'document_tier': 'select document_id, tier from document order by document_id', 'fdic_order_tier': 'select action_id, doc_id, tier from fdic_order order by action_id, doc_id'}
    out = {}
    for name, sql in parts.items():
        f = f'{ARCHIVE}/{name}.parquet'
        con.execute(f"copy ({sql}) to '{f}.part' (format parquet, compression zstd)")
        os.replace(f + '.part', f)
        out[name] = one(con, f"select count(*) from '{f}'")
    with atomic_open(f'{ARCHIVE}/README.md', 'w') as fh:
        fh.write(f"# Original classifications\n\nThe extracts preserve the original classifications.\n\n| Extract | Rows | Contents |\n| --- | ---: | --- |\n| `agency_action_tier_and_kind.parquet` | {out['agency_action_tier_and_kind']:,} | `action_id`, the old `tier` and `tier_rule_no` (the number of the rule in `tier_rule`), and `action_kind` |\n| `tier_rule.parquet` | {out['tier_rule']:,} | the original classification rules as SQL text |\n| `case_index_tier.parquet` | {out['case_index_tier']:,} | the old `case_index.tier` (criminal for cr, mj and po dockets, civil_judicial for cv) |\n| `document_tier.parquet` | {out['document_tier']:,} | the old `document.tier` |\n| `fdic_order_tier.parquet` | {out['fdic_order_tier']:,} | the old `fdic_order.tier` (equal to the action's tier on every row) |\n")
    proof['archive'] = {'folder': ARCHIVE, 'rows': out}
    log('archived', out)

def noaa_split(con, proof):
    if not one(con, f'select count(*) from agency_action where action_type = {q(NOAA_CHARGED)}'):
        proof['noaa_split'] = 'nothing to split (the loaders already write the instrument)'
        return
    before = dict(con.execute(f"select action_type, count(*) from agency_action where action_type like 'Charged%' group by 1").fetchall())
    con.execute(f'update agency_action a set action_type = {NOAA_SPLIT} from noaa_case n\n                    where n.action_id = a.action_id and a.action_type = {q(NOAA_CHARGED)}')
    after = dict(con.execute(f"select action_type, count(*) from agency_action where action_type like 'Charged%' group by 1").fetchall())
    if NOAA_CHARGED in after:
        raise SystemExit(f'NOAA charged rows with no noaa_case row: {after[NOAA_CHARGED]}')
    proof['noaa_split'] = {'before': before, 'after': after}
    log('NOAA charged split', after)

def function_of(con, table, key, cols, label):
    k = ', '.join(key) if isinstance(key, (list, tuple)) else key
    n = one(con, f'select count(*) from (select {k} from {table} group by {k} having count(distinct ({', '.join(cols)})) > 1)')
    if n:
        raise SystemExit(f'{label}: {cols} is not a function of {k} in {table} ({n} keys hold two values)')

def source_maps(con, proof):
    con.execute("""create or replace temp table _src_map as
                   select db_charge_source old_value, source_id from source_register where db_charge_source is not null
                   union all select 'agency:nrc_adams_search', 'nrc'
                   union all select 'agency:nrc', 'nrc'""")
    function_of(con, '_src_map', 'old_value', ['source_id'], 'charge source map')
    for t, c in (('charge', 'source'), ('cfr_cite_crosswalk', 'source'), ('statute_cite_crosswalk', 'source')):
        miss = con.execute(f'select distinct {c} from {t} where {c} is not null and {c} not in (select old_value from _src_map)').fetchall()
        if miss:
            raise SystemExit(f'{t}.{c} values with no register id: {[m[0] for m in miss]}')
    con.execute("""create or replace temp table _ds_map as
                   with c as (select a.source_label, a.dataset, m.source_id, count(*) n from agency_action a
                              join charge ch on ch.action_id = a.action_id join _src_map m on m.old_value = ch.source group by all),
                        best as (select source_label, dataset, arg_max(source_id, n) source_id, count(*) k from c group by 1, 2),
                        d as (select distinct source_label, dataset from agency_action)
                   select d.source_label, d.dataset,
                          coalesce(b.source_id, (select min(r.source_id) from source_register r where r.db_source_label = d.source_label
                                                 having count(*) = 1)) source_id, coalesce(b.k, 0) n_sources
                   from d left join best b using (source_label, dataset)""")
    bad = con.execute('select source_label, dataset, n_sources from _ds_map where source_id is null or n_sources > 1').fetchall()
    if bad:
        raise SystemExit(f'datasets with no single register id: {bad}')
    con.execute("""create or replace temp table _reg_map as
                   select source_id old_value, source_id from source_register
                   union all select db_source_label, min(source_id) from source_register where db_source_label is not null
                             and db_source_label not in (select source_id from source_register) group by 1 having count(*) = 1""")
    miss = con.execute('select distinct register_id from source_coverage where register_id not in (select old_value from _reg_map)').fetchall()
    if miss:
        raise SystemExit(f'source_coverage.register_id values with no register id: {miss}')
    proof['source_maps'] = {'charge_sources': one(con, 'select count(*) from _src_map'), 'datasets': one(con, 'select count(*) from _ds_map')}

def lookups(con, proof):
    function_of(con, 'agency_action', ['source_label', 'dataset'], ['as_of'], 'action_datasets')
    con.execute("""create or replace table action_datasets as
                   select m.source_id, a.dataset, a.source_label as action_source_label, cast(min(a.as_of) as date) as fetched_date,
                          count(*) as n_actions
                   from agency_action a join _ds_map m using (source_label, dataset) group by all order by 1, 2""")
    have = rels(con)
    if 'case_relevance' in have:
        function_of(con, 'case_relevance', 'reason', ['class'], 'case_relevance_reasons')
        con.execute('create or replace table case_relevance_reasons as select reason, min(class) as class from case_relevance group by 1 order by 1')
    function_of(con, 'case_source', 'method', ['source', 'cast(left(as_of, 10) as date)'], 'case_source_methods')
    con.execute("""create or replace table case_source_methods as
                   select method, case min(source) when 'courtlistener' then 'courtlistener_bulk' when 'pacer_case_locator' then 'pacer_wy'
                          else min(source) end as source_id, min(source) as source_printed, min(cast(left(as_of, 10) as date)) as fetched_date
                   from case_source group by 1 order by 1""")
    function_of(con, 'document', 'kind', ['source'], 'document_kinds')
    con.execute("""create or replace table document_kinds as
                   select kind as document_kind, case min(source) when 'doj' then 'doj_press_releases' when 'courtlistener' then 'caselaw'
                          when 'recap' then 'courtlistener_recap' else min(source) end as source_id, min(source) as source_printed
                   from document group by 1 order by 1""")
    function_of(con, 'document_agency', 'code', ['agency_id', 'level'], 'document_agency_codes')
    con.execute("""create or replace table document_agency_codes as
                   select code, min(agency_id) as agency_id, min(level) as level from document_agency group by 1 order by 1""")
    if 'statute_punished_by' in have:
        function_of(con, 'statute_punished_by', 'owner_id', ['penalty_section', 'owner_level'], 'penalty_owners')
        con.execute("""create or replace table penalty_owners as
                       select owner_id, min(owner_level) as owner_level, min(penalty_section) as penalty_statute_id
                       from statute_punished_by group by 1 order by 1""")
    have = rels(con)
    proof['lookups'] = {t: one(con, f'select count(*) from {t}') for t in ('action_datasets', 'case_relevance_reasons', 'case_source_methods', 'document_kinds', 'document_agency_codes', 'penalty_owners') if t in have}
    log('lookups', proof['lookups'])

def tier_rules(con, proof):
    con.execute(f"create or replace temp table _at as select * from read_csv('{ACTION_TYPES}', header = true, all_varchar = true)")
    need = {'dataset', 'action_type', 'source_labels', 'instrument_key', 'tier_settled', 'tier', 'tier_with_penalty', 'penalty_test', 'tier_rule', 'tier_basis', 'tier_reason', 'source_definition', 'source_term', 'source_document', 'source_url', 'source_definition_note', 'definition_file', 'definition_fetched'}
    miss = need - {r[0] for r in con.execute('select column_name from (describe _at)').fetchall()}
    if miss:
        raise SystemExit(f'{ACTION_TYPES} lacks columns {sorted(miss)}')
    defs = {}
    dfile = f'{paths.RAW}/action_type_definitions/definitions.json'
    if os.path.exists(dfile):
        defs = {d['key']: d for d in json.load(open(dfile, encoding='utf-8'))}
    con.execute("""create or replace table enforcement_tier_rules (
        record_table varchar not null, source_id varchar, dataset varchar, record_type varchar, record_stage varchar,
        enforcement_tier varchar not null, enforcement_tier_with_penalty varchar not null, penalty_test varchar, tier_rule varchar,
        tier_basis varchar, tier_reason varchar, instrument_key varchar, is_tier_settled boolean, source_term varchar,
        source_definition varchar, source_document varchar, source_url varchar, source_definition_note varchar, definition_file varchar,
        definition_fetched_date date)""")
    con.execute(f"insert into enforcement_tier_rules\n        select distinct 'agency_actions', d.source_id, t.dataset, t.action_type, null, t.tier, t.tier_with_penalty, t.penalty_test, t.tier_rule,\n               t.tier_basis, t.tier_reason, t.instrument_key, cast(t.tier_settled as boolean), t.source_term, t.source_definition,\n               t.source_document, t.source_url, t.source_definition_note, t.definition_file, cast(t.definition_fetched as date)\n        from _at t join (select distinct a.dataset, a.action_type, m.source_id from agency_action a join _ds_map m using (source_label, dataset)) d\n          on d.dataset = t.dataset and d.action_type = t.action_type\n        where t.action_type <> {q(NOAA_CHARGED)}")
    for label, (key, tier, tier_pen, rule) in NOAA_KEYS.items():
        d = defs.get(key, {})
        test = 'penalty_assessed, penalty_paid or penalty_proposed above zero'
        con.execute("insert into enforcement_tier_rules values ('agency_actions', 'noaa', 'civil administrative enforcement reports', ?, null, ?, ?, ?, ?, ?, ?, ?, true, ?, ?, ?, ?, ?, ?, ?)", [
            label,
            tier,
            tier_pen,
            test,
            rule,
            'agency definition' if d.get('found') else 'house rule, no agency definition found',
            {'R4': 'a NOVA proposes a civil penalty: money (R4)', 'R5': 'a NOPS imposes a permit sanction: an order (R5)', 'R6': 'a written warning imposes no penalty or sanction (15 CFR 904.2): warning (R6)', 'R8': 'charged, and the report names no NOVA, NOPS or written warning: other (R8)'}[rule],
            key,
            d.get('term'),
            d.get('quote') if d.get('found') else 'not found',
            d.get('document'),
            d.get('url'),
            d.get('note'),
            'health_env/' + d['raw_file'] if d.get('raw_file') else None,
            '2026-11-08' if d else None,
        ])
    for rt, sid, ds, typ, stage, tier, rule, why in CASE_TIERS:
        con.execute("insert into enforcement_tier_rules values (?, ?, ?, ?, ?, ?, ?, null, ?, 'house rule', ?, null, true, null, null, null, null, null, null, null)", [rt, sid, ds, typ, stage, tier, tier, rule, why])
    for kind, stage, tier, why in DOC_TIERS:
        rule = {'criminal': 'R1', 'civil_judicial': 'R2'}.get(tier, 'R8')
        con.execute("""insert into enforcement_tier_rules select 'documents', (select source_id from document_kinds where document_kind = ?), null, ?, ?,
                       ?, ?, null, ?, 'house rule', ?, null, true, null, null, null, null, null, null, null""", [kind, kind, stage, tier, tier, rule, why])
    miss = con.execute("""select distinct d.kind, d.stage from document d where not exists (select 1 from enforcement_tier_rules r
                          where r.record_table = 'documents' and r.record_type = d.kind and r.record_stage is not distinct from d.stage)""").fetchall()
    if miss:
        raise SystemExit(f'document kinds and stages with no tier rule (add them to DOC_TIERS): {miss}')
    con.execute("""create or replace temp table _tiered as
        select a.action_id, a.tier old_tier, case when coalesce(a.penalty_assessed, 0) > 0 or coalesce(a.penalty_paid, 0) > 0
                    or (r.penalty_test like '%penalty_proposed%' and coalesce(a.penalty_proposed, 0) > 0)
               then r.enforcement_tier_with_penalty else r.enforcement_tier end new_tier, a.source_label, a.dataset, a.action_type
        from agency_action a join _ds_map m using (source_label, dataset)
        left join enforcement_tier_rules r on r.record_table = 'agency_actions' and r.source_id = m.source_id and r.dataset = a.dataset
             and r.record_type = a.action_type""")
    n_act, n_t, n_null = con.execute('select (select count(*) from agency_action), count(*), count(*) filter (where new_tier is null) from _tiered').fetchone()
    if n_act != n_t or n_null:
        raise SystemExit(f'actions {n_act}, tiered rows {n_t}, with no rule {n_null}: the lookup does not cover every action once')
    changes = con.execute('select old_tier, new_tier, count(*) from _tiered where old_tier is distinct from new_tier group by 1, 2 order by 3 desc').fetchall()
    os.makedirs(paths.CODE_MAPS, exist_ok=True)
    with atomic_path(f'{paths.CODE_MAPS}/action_types_changes.csv') as _t:
        con.execute(f"copy (select source_label, dataset, action_type, old_tier, new_tier, count(*) n_actions from _tiered\n                              where old_tier is distinct from new_tier group by all order by n_actions desc)\n                        to '{_t}' (header)")
    dc = one(con, """select count(*) from document d left join enforcement_tier_rules r on r.record_table = 'documents' and r.record_type = d.kind
                     and r.record_stage is not distinct from d.stage where d.tier is not null and r.enforcement_tier is distinct from d.tier""")
    cc = one(con, """select count(*) from case_index c left join enforcement_tier_rules r on r.record_table = 'cases' and r.record_type = c.case_type
                     where c.tier is not null and r.enforcement_tier is distinct from c.tier""")
    if dc or cc:
        raise SystemExit(f'document rows whose rule tier differs from the stored one: {dc}; cases: {cc}')
    proof['enforcement_tier_rules'] = {'rows': one(con, 'select count(*) from enforcement_tier_rules'), 'actions_changing_tier': sum((r[2] for r in changes)), 'changes': [list(r) for r in changes], 'documents_differing': dc, 'cases_differing': cc}
    log('enforcement_tier_rules', proof['enforcement_tier_rules']['rows'], 'actions changing tier', proof['enforcement_tier_rules']['actions_changing_tier'])

def respell_action_ids(con, proof):
    new = "regexp_replace(regexp_replace(action_id, '::+', ':', 'g'), ':+$', '')"
    con.execute(f"create or replace temp table _respell as select action_id old_id, {new} new_id from agency_actions\n                    where action_id like '%::%' or action_id like '%:'")
    clash = one(con, 'select count(*) from _respell r join agency_actions a on a.action_id = r.new_id')
    if clash:
        raise SystemExit(f'{clash} re-spelled action ids are already ids of other actions')
    con.execute("""create table if not exists id_changes (old_id varchar not null, new_id varchar not null, id_kind varchar not null,
                   why varchar, build_number integer)""")
    build = one(con, 'select coalesce(max(build_number), 0) + 1 from build_log')
    con.execute(f"insert into id_changes select old_id, new_id, 'action', 'an empty segment dropped (skill 4d)', {build} from _respell\n                    where old_id not in (select old_id from id_changes)")
    n = {}
    cols = con.execute("""select table_name, column_name, data_type from duckdb_columns() where database_name = current_database()
                          and column_name in ('action_id', 'admin_action_id', 'litigation_action_id', 'action_ids', 'source_record_id', 'member_id')
                          and table_name in (select table_name from duckdb_tables() where database_name = current_database())""").fetchall()
    for t, c, typ in cols:
        if t == 'id_changes':
            continue
        if typ.endswith('[]'):
            k = one(con, f'select count(*) from "{t}" where list_has_any({c}, (select list(old_id) from _respell))')
            if k:
                con.execute(f'update "{t}" set {c} = list_transform({c}, x -> coalesce((select new_id from _respell where old_id = x), x))\n                                where list_has_any({c}, (select list(old_id) from _respell))')
        else:
            extra = " and member_kind = 'agency_action'" if c == 'member_id' else ''
            k = one(con, f'select count(*) from "{t}" x join _respell r on r.old_id = x.{c}{extra.replace('member_kind', 'x.member_kind')}')
            if k:
                con.execute(f'update "{t}" x set {c} = r.new_id from _respell r where r.old_id = x.{c}{extra.replace('member_kind', 'x.member_kind')}')
        if k:
            n[f'{t}.{c}'] = k
    k = one(con, "select count(*) from agency_actions where native_id like '%::%' or native_id like '%:'")
    con.execute("update agency_actions set native_id = regexp_replace(regexp_replace(native_id, '::+', ':', 'g'), ':+$', '') where native_id like '%::%' or native_id like '%:'")
    n['agency_actions.native_id'] = k
    proof['action_ids_respelled'] = {'ids': one(con, 'select count(*) from _respell'), 'rows_changed': n}
    log('action ids re-spelled', proof['action_ids_respelled'])
VIEW_NAMES = {
    'charge_statute': 'charge_statutes',
    'charge_penalty_tier': 'charge_penalty_tiers',
    'charge_branch': 'charge_branches',
    'rule_statute_chain': 'rule_statute_chains',
    'count_group': 'count_groups',
    'offense_group': 'offense_groups',
    'statute_punished_by': 'statute_punishing_sections',
    'link_map:cfr_method': 'link_map:cfr_method',
    'link_map:statute_method': 'link_map:statute_method',
}
RETIRED_METHOD_ROWS = ('agency_action.tier', 'case_index.tier', 'document.tier', 'agency_action.action_kind', 'tier_rule')

def rename_method_rows(con, proof):
    n_del = one(con, f"select count(*) from method_definitions where table_name in {tuple(RETIRED_METHOD_ROWS)} or table_name like 'tier_rule%'")
    con.execute(f"delete from method_definitions where table_name in {tuple(RETIRED_METHOD_ROWS)} or table_name like 'tier_rule%'")
    changed = 0
    for tn, in con.execute('select distinct table_name from method_definitions').fetchall():
        t, dot, c = tn.partition('.')
        nt = ts.NAMES.get(t) or VIEW_NAMES.get(t) or t
        nc = ts.COLUMNS.get(t, {}).get(c, c) if dot else ''
        new = nt + (dot + nc if dot else '')
        if new != tn:
            con.execute('update method_definitions set table_name = ? where table_name = ?', [new, tn])
            changed += 1
    proof['method_definitions'] = {'table_names_renamed': changed, 'retired_rows_dropped': n_del}

def select_sql(old, sh):
    joins = ''
    srcs = {c.reads for c in sh.cols if c.sql == 'm.source_id'}
    if ('source_label', 'dataset') in srcs:
        joins += ' left join _ds_map m on m.source_label = o.source_label and m.dataset = o.dataset'
    elif srcs:
        joins += ' left join _src_map m on m.old_value = o.source'
    if any((c.sql == 'r.source_id' for c in sh.cols)):
        joins += ' left join _reg_map r on r.old_value = o.register_id'
    if any((c.sql == 'k.letter_id' for c in sh.cols)):
        joins += ' left join fda_warning_letters k on k.letter_key_printed = o.letter_key'
    body = ',\n  '.join((f'{c.sql} as "{c.name}"' for c in sh.cols))
    order = f' order by {sh.order_by}' if sh.order_by else ''
    return f'select\n  {body}\nfrom "{old}" o{joins}{order}'

def prove(con, old, sh, tmp):
    out = {'rows_old': one(con, f'select count(*) from "{old}"'), 'rows_new': one(con, f'select count(*) from "{tmp}"'), 'columns': {}}
    ok = out['rows_old'] == out['rows_new']
    for c in sh.cols:
        r = {}
        src = c.reads[0] if c.reads else None
        so = f'o."{src}"' if src else None
        if c.kind == 'same':
            a = one(con, f'select sum(hash("{src}")::hugeint) from "{old}"')
            b = one(con, f'select sum(hash("{c.name}")::hugeint) from "{tmp}"')
            r = {'hash_equal': a == b}
            ok &= a == b
        elif c.kind == 'null':
            a = con.execute(f'select count(*) filter (where ({c.sql}) is not null), sum(hash("{src}")::hugeint) filter (where ({c.sql}) is not null),\n                                       count(*) filter (where "{src}" is not null and ({c.sql}) is null) from "{old}" o').fetchone()
            b = con.execute(f'select count("{c.name}"), sum(hash("{c.name}")::hugeint) filter (where "{c.name}" is not null) from "{tmp}"').fetchone()
            r = {'kept': a[0], 'blanks_to_null': a[2], 'hash_equal': a[1] == b[1] and a[0] == b[0]}
            ok &= r['hash_equal']
        elif c.kind in ('date', 'bool', 'json', 'list'):
            lost = one(con, f'''select count(*) from "{old}" o where {so} is not null and trim(cast({so} as varchar)) not in ('', 'unknown')\n                                 and ({c.sql}) is null''')
            r = {'lost': lost, 'old_nonnull': one(con, f'select count("{src}") from "{old}"'), 'new_nonnull': one(con, f'select count("{c.name}") from "{tmp}"')}
            if c.kind == 'date' and c.note in ('iso', 'partial'):
                prec = f'"{c.name}_precision"' if c.note == 'partial' else "'day'"
                back = f"case {prec} when 'year' then strftime({c.name}, '%Y') when 'month' then strftime({c.name}, '%Y-%m') else strftime({c.name}, '%Y-%m-%d') end"
                a = one(con, f'''select sum(hash(left(trim("{src}"), 10))::hugeint) from "{old}" where trim("{src}") <> '' ''')
                b = one(con, f'select sum(hash({back})::hugeint) from "{tmp}" where {c.name} is not null')
                r['prints_back'] = a == b
                ok &= a == b
            if c.kind == 'list':
                rx = {';': '\\s*;\\s*', '|': '\\s*\\|\\s*', ',': '\\s*,\\s*', '; or ,': '\\s*[;,]\\s*'}.get(c.note.split(' :: ')[0], '\\s*;\\s*')
                norm = f"""regexp_replace(regexp_replace(trim("{src}"), '{rx}', chr(31), 'g'), '(^' || chr(31) || '+)|(' || chr(31) || '+$)', '', 'g')"""
                a = one(con, f'''select sum(hash(regexp_replace({norm}, chr(31) || '+', chr(31), 'g'))::hugeint) from "{old}" where trim("{src}") <> ''\n                                 and len(({c.sql.replace('o."', '"')})) > 0''')
                b = one(con, f'select sum(hash(array_to_string({c.name}, chr(31)))::hugeint) from "{tmp}" where len({c.name}) > 0')
                r['joins_back'] = a == b
                ok &= a == b
                if a != b:
                    r['example'] = con.execute(f'''select "{src}" from "{old}" where trim("{src}") <> '' and\n                        regexp_replace({norm}, chr(31) || '+', chr(31), 'g') <> array_to_string(({c.sql.replace('o."', '"')}), chr(31)) limit 1''').fetchone()
            if c.kind == 'bool':
                r['values'] = con.execute(f'select cast({so} as varchar), count(*) from "{old}" o group by 1 order by 2 desc limit 6').fetchall()
            ok &= lost == 0
        else:
            r = {'old_nonnull': [one(con, f'select count("{x}") from "{old}"') for x in c.reads], 'new_nonnull': one(con, f'select count("{c.name}") from "{tmp}"'), 'note': c.note}
            if c.sql == 'm.source_id' or c.sql == 'r.source_id':
                n = one(con, f'select count(*) from "{tmp}" where source_id is null')
                o = one(con, f'select count(*) from "{old}" where "{c.reads[0]}" is null')
                r['unmapped'] = n - o
                ok &= n == o
            if c.name == 'cfr_part_id' and 'cfr_part' in c.reads:
                bad = one(con, f'select count(*) from "{old}" o where o.cfr_part is not null and ({c.sql}) is null')
                r['part_values_not_read'] = bad
                ok &= bad == 0
        out['columns'][c.name] = r
    return (ok, out)

def shape_table(con, old, sh, proof):
    tmp = f'_new_{sh.name}'
    con.execute(f'drop table if exists "{tmp}"')
    con.execute(f'create table "{tmp}" as {select_sql(old, sh)}')
    ok, detail = prove(con, old, sh, tmp)
    detail['dropped'] = sh.drop
    for (t, c), sql in getattr(ts, 'DROP_PROOFS', {}).items():
        if t == old:
            n = con.execute(sql).fetchone()[0]
            detail.setdefault('drop_proofs', {})[c] = {'rows_that_differ': n}
            ok = ok and n == 0
    proof['tables'][old] = {'new': sh.name, **detail}
    if not ok:
        bad = {k: v for k, v in detail['columns'].items() if v.get('hash_equal') is False or v.get('lost') or v.get('prints_back') is False or v.get('unmapped')}
        raise SystemExit(f'proof failed for {old} -> {sh.name}: rows {detail['rows_old']} -> {detail['rows_new']}; {json.dumps(bad, default=str)[:3000]}')
    con.execute(f'drop table "{old}"')
    con.execute(f'alter table "{tmp}" rename to "{sh.name}"')

def main():
    db = pl.env_db() or duck.ENFORCEMENT_DB
    con = connect_database(own(db), config={'threads': int(os.environ.get('RC_THREADS', '4'))})
    con.execute('set preserve_insertion_order = true')
    have = rels(con)
    proof = {'database': db, 'started': datetime.datetime.now().isoformat(timespec='seconds'), 'tables': {}}
    out = PROOF
    if 'agency_action' not in have and 'agency_actions' in have:
        log('already in the published shape: registries only')
        out = PROOF.replace('table_shapes_proof.json', 'table_shapes_registries.json')
    else:
        check_coverage(con)
        for v in sorted(rels(con, 'view')):
            con.execute(f'drop view "{v}"')
        if ARCHIVE:
            archive(con, proof)
        noaa_split(con, proof)
        source_maps(con, proof)
        lookups(con, proof)
        tier_rules(con, proof)
        order = ['fda_warning_letter'] + [t for t in ts.TABLES if t != 'fda_warning_letter']
        present = rels(con)
        for old in order:
            if old in MADE_AFTER and old not in present:
                proof['tables'][old] = {'made_after_this_step': True}
                continue
            sh = ts.TABLES[old]
            t1 = time.time()
            shape_table(con, old, sh, proof)
            log(f'{old} -> {sh.name}', proof['tables'][old]['rows_new'], 'rows', '%.0fs' % (time.time() - t1))
        respell_action_ids(con, proof)
        rename_method_rows(con, proof)
        for t in ts.ARCHIVED_TABLES:
            con.execute(f'drop table if exists "{t}"')
        con.execute("alter table build_log alter built_at type timestamp using cast(regexp_replace(cast(built_at as varchar), '(\\d\\d:\\d\\d(:\\d\\d(\\.\\d+)?)?)[+-]\\d\\d:?(\\d\\d)?$', '\\1') as timestamp)")
        for s, in con.execute('select sequence_name from duckdb_sequences() where database_name = current_database()').fetchall():
            con.execute(f'drop sequence if exists "{s}"')
        con.execute("delete from database_notes where key in ('rules_database_build_at_compaction', 'built')")
    seed = os.path.join(paths.CODE_MAPS, 'method_definitions_seed.csv')
    if os.path.exists(seed) and 'method_definitions' in rels(con):
        n_seed = con.execute(f"insert into method_definitions select s.table_name, s.method, s.meaning\n                               from read_csv('{seed}', header = true, all_varchar = true) s\n                               where not exists (select 1 from method_definitions m where m.table_name = s.table_name and m.method = s.method)").fetchone()[0]
        proof['method_definitions_seeded'] = n_seed
    from us.build.loaders.enforcement import registries as registries
    registries.write(con, proof)
    con.execute('checkpoint')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with atomic_open(out + '.part', 'w') as f:
        json.dump(proof, f, indent=1, default=str)
    os.replace(out + '.part', out)
    con.close()
    log('done; written', out)
if __name__ == '__main__':
    require_working_root()
    main()
