"""Normalize database schemas and identifiers for federal rules and reference records."""


import json
import re


FIELD_NAMES = {
    f"{prefix}{'_v' if prefix else 'v'}{edition}{suffix}": label
    for prefix, edition, suffix, label in (
        ('conduct_rule', 2, '', 'conduct_rule_by_duty_language'),
        ('conduct_rule', 3, '', 'conduct_rule_by_duty_language_and_error_rules'),
        ('distinct_prohibitions', 2, '', 'distinct_prohibitions_by_lead_in_lists'),
        ('criminal_exposure', 4, '', 'criminal_exposure_before_exposure_fixes'),
        ('', 5, '_fix', 'exposure_fix_applied'),
        ('', 6, '_rules', 'post_review_rules_applied'),
        ('criminal_exposure', 5, '', 'criminal_exposure_before_post_review_rules'),
        ('conduct_rule', 5, '', 'conduct_rule_before_post_review_rules'),
        ('mens_rea_category', 5, '', 'mens_rea_category_before_post_review_rules'),
        ('misdemeanor_felony', 5, '', 'misdemeanor_felony_before_post_review_rules'),
        ('', 8, '_rules', 'conduct_components_applied'),
        ('conduct_rule', 7, '', 'conduct_rule_before_conduct_components'),
        ('', 8, 'fix', 'fixup_applied'),
        ('conduct_rule', 8, '', 'conduct_rule_before_fixups'),
        ('criminal_exposure', 8, '', 'criminal_exposure_before_fixups'),
        ('penalty_provisions', 8, '', 'penalty_provisions_before_fixups'),
    )
}


RETIRED_TABLES = {
    'enf2_releases_cfr': 'enf_releases_by_cfr_section', 'enf2_releases_prov': 'enf_releases_by_provision',
    'enf2_ticket_schedule': 'enf_ticket_schedule', 'enf2_ticket_district': 'enf_ticket_district',
    'enf2_court_docs_cases': 'enf_court_document_cases', 'enf3_prov_updated': 'enf_releases_by_provision_updated',
    'enf3_cfr_tied': 'enf_cfr_sections_tied_updated',
}


LAYERS = {
    'v5': (1, 'gemini_reading'), 'v6': (1, 'before_adjudication'), 'v7t': (1, 'after_triage'), 'v8': (1, 'after_fixups'),
    'v8.1': (1, 'baseline'), 'consolidation': (1, 'store_assembly'), 'usc1': (1, 'statute_crimes'), 'caseload_v1': (1, 'caseload'),
    'placetype_v2': (1, 'place_types'), 'places_tree': (1, 'place_rules_tree'),
    'v82': (2, 'statute_links'), 'v84': (4, 'structured_text'), 'v85': (5, 'ecfr_addresses'), 'v86': (6, 'authority_and_history'),
    'v87': (7, 'rule_versions_and_coverage'), 'v88': (8, 'agencies'),
    'statute_read': (21, 'statute_read'),
    'authority_check': (23, 'authority_check'),
    'cfr_tree': (25, 'cfr_tree'),
    'usc_tree': (25, 'usc_tree'),
    'cfr_history': (26, 'cfr_history'),

    'fr_lookup': (26, 'fr_lookup'),

    'cfr_amendments': (29, 'cfr_amendments'),

}
LAYER_ORDER = ['gemini_reading', 'before_adjudication', 'after_triage', 'after_fixups', 'baseline']

TABLE_LAYER = {'v7t': 'after_triage', 'v8': 'current', 'compendia_v4': 'park_compendia', 'blind_v7': 'blind_sample_scores',
               'usc1': 'statute_crimes', 'v82': 'statute_links', 'v83': 'registry_patch'}

PASS_NAMES = {'v83_patch': 'registry_patch', 'v5': 'exposure_fixes', 'v8_fixups': 'fixups', 'v8_conduct_fix': 'conduct_components',
              'v7_triage': 'triage'}


def _case(expr, mapping, default=None):
    whens = ' '.join(f"when '{k}' then '{v}'" for k, v in mapping.items())
    return f"case {expr} {whens} else {default if default is not None else expr} end"


def _cols(db, table):
    return [r[0] for r in db.execute(f"select column_name from duckdb_columns() where table_name = '{table}' order by column_index").fetchall()]


def _have(db, table):
    return db.execute(f"select count(*) from duckdb_tables() where table_name = '{table}'").fetchone()[0] > 0


_AT = r'^([A-Za-z0-9_.]+?)@(.*)\.([A-Za-z0-9_]+)$'
FIELD_SQL = f"""case when regexp_matches(field, '{_AT}') then regexp_replace(field, '{_AT}', '\\1.\\3')
                     when strpos(field, '@') > 0 then split_part(field, '@', 1)
                     else regexp_replace(field, '\\[[^\\]]*\\]', '') end"""
ITEM_SQL = f"""case when regexp_matches(field, '{_AT}') then regexp_extract(field, '{_AT}', 2)
                    when strpos(field, '@') > 0 then substr(field, strpos(field, '@') + 1)
                    else coalesce(regexp_extract(field, '\\[([^\\]]*)\\]', 1), '') end"""


def _plain_field(expr):

    out = _case(expr, FIELD_NAMES)
    for old, new in RETIRED_TABLES.items():
        out = f"regexp_replace({out}, '^{old}', '{new}')"
    return f"regexp_replace({out}, 'conduct_rule_v2', 'conduct_rule_by_duty_language')"


def _provenance(expr):
    out = f"replace(replace({expr}, '\"stage\":\"v7t\"', '\"layer\":\"after_triage\"'), '\"stage\":\"v8\"', '\"layer\":\"after_fixups\"')"
    for old, new in PASS_NAMES.items():
        out = f"replace({out}, '\"pass\":\"{old}\"', '\"pass\":\"{new}\"')"
    return out


def facts_and_history(db, label='federal'):

    cols = _cols(db, 'facts')
    has_fp = 'fingerprint' in cols
    has_prov = 'provenance' in cols
    build = f"cast({_case('stage', {k: v[0] for k, v in LAYERS.items()}, 'null')} as integer)"
    layer = _case('stage', {k: v[1] for k, v in LAYERS.items()}, "'unknown:' || stage")
    retired = ' or '.join(f"starts_with(field, '{t}') or node = 'us:meta:{t}'" for t in RETIRED_TABLES)
    rank = f"cast({_case('stage', {k: i + 1 for i, k in enumerate(['v5', 'v6', 'v7t', 'v8', 'v8.1'])}, '0')} as integer)"
    sources = ["select *, 'facts' as from_table from facts"]
    for t in ('facts_archive', 'facts_history'):
        if _have(db, t):
            sources.append(f"select {', '.join(c if c in _cols(db, t) else f'null as {c}' for c in cols)}, '{t}' as from_table from {t}")
    db.execute(f"""create temp table f0 as
        select jurisdiction, node, {FIELD_SQL} as raw_field, {ITEM_SQL} as item, value, source, source_kind, evidence, date,
               {build} as build, {layer} as layer, {rank} as layer_rank, chosen, status, role,
               {'fingerprint' if has_fp else 'null'} as fingerprint, {_provenance('provenance') if has_prov else 'null'} as provenance,
               from_table, ({retired}) as retired, stage, row_number() over () as rid
        from ({' union all '.join(sources)})""")
    unknown = db.execute("select distinct stage from f0 where layer like 'unknown:%'").fetchall()
    if unknown:
        raise SystemExit(f'records have an unrecognized classification label: {unknown}')
    db.execute(f"create temp table f1 as select * exclude (raw_field), {_plain_field('raw_field')} as field from f0")
    db.execute("drop table f0")

    db.execute("""create temp table cur0 as
        select *, max(layer_rank) over (partition by node, field, item) as top from f1
        where from_table = 'facts' and role = 'value' and chosen and not retired""")
    db.execute("""create temp table cur as
        select * exclude (top, item, n, k),
               case when n = 1 then item when item = '' then cast(k as varchar) when k = 1 then item else item || '~' || k end as item
        from (select *, count(*) over (partition by node, field, item) as n,
                     row_number() over (partition by node, field, item order by value, source, evidence, date) as k
              from cur0 where layer_rank = top)""")
    keep = ['jurisdiction', 'node', 'field', 'item', 'value', 'source', 'source_kind', 'evidence', 'date', 'build', 'status']
    if has_fp:
        keep += ['fingerprint']
    if has_prov:
        keep += ['provenance']
    order = 'order by node, field, item'
    db.execute("drop table facts")
    db.execute(f"create table facts as select {', '.join(keep)} from cur {order}")
    hist_cols = keep[:9] + ['build', 'layer', 'chosen as chosen_in_layer', 'reason'] + keep[10:]
    db.execute("""create temp table hist as
        select f.*, case when f.retired then 'retired' when f.from_table = 'facts_archive' then 'replaced by the baseline'
                         else 'superseded' end as reason
        from f1 f anti join cur c on c.rid = f.rid where f.role = 'value'""")
    for t in ('facts_archive', 'facts_history'):
        if _have(db, t):
            db.execute(f"drop table {t}")
    db.execute(f"create table facts_history as select {', '.join(hist_cols)} from hist order by node, field, item, build, layer")
    db.execute(f"""create table readings as select {', '.join(keep[:9])}, build, layer, status{', fingerprint' if has_fp else ''}{', provenance' if has_prov else ''}
                   from f1 where role = 'reading' order by node, field, item, source""")
    n = {'facts': db.execute("select count(*) from facts").fetchone()[0],
         'facts_history': db.execute("select count(*) from facts_history").fetchone()[0],
         'readings': db.execute("select count(*) from readings").fetchone()[0],
         'loaded_rows': db.execute("select count(*) from f1").fetchone()[0]}
    if label == 'federal':
        db.execute("""create table facts_after_triage as
            select node, field, item, value from (
              select node, field, item, value, row_number() over (partition by node, field, item order by chosen desc, value) as k
              from f1 where layer = 'after_triage' and role = 'value' and not retired)
            where k = 1 order by node, field, item""")
        n['facts_after_triage'] = db.execute("select count(*) from facts_after_triage").fetchone()[0]
    dup = db.execute("select count(*) from (select node, field, item from facts group by all having count(*) > 1)").fetchone()[0]
    if dup:
        raise SystemExit(f'{dup} (node, field, item) keys hold more than one current fact')
    for t in ('f1', 'cur0', 'cur', 'hist'):
        db.execute(f"drop table {t}")
    return n


def stage_columns(db):


    out = {}
    if _have(db, 'artifacts'):
        db.execute(f"create table a2 as select jurisdiction, {_case('stage', TABLE_LAYER)} as layer, * exclude (jurisdiction, stage) from artifacts")
        db.execute("drop table artifacts"); db.execute("alter table a2 rename to artifacts")
        out['artifacts'] = dict(db.execute("select layer, count(*) from artifacts group by 1 order by 1").fetchall())
    if _have(db, 'column_lists'):
        db.execute(f"""create table c2 as select list_name, {_case('list_key', TABLE_LAYER)} as list_key, position,
                       {_case('column_name', FIELD_NAMES)} as column_name, column_name as published_name from column_lists""")
        db.execute("drop table column_lists"); db.execute("alter table c2 rename to column_lists")
    for t in ('corrections', 'corrections_archive'):
        if _have(db, t):
            cols = _cols(db, t)
            sel = ', '.join(f"{_case('stage', PASS_NAMES)} as correction_pass" if c == 'stage' else
                            (f"{_case('field', FIELD_NAMES)} as field" if c == 'field' else c) for c in cols)
            db.execute(f"create table t2 as select {sel} from {t}")
            db.execute(f"drop table {t}"); db.execute(f"alter table t2 rename to {t}")
            out[t] = dict(db.execute(f"select correction_pass, count(*) from {t} group by 1 order by 1").fetchall())
    if _have(db, 'prohibitions'):
        cols = _cols(db, 'prohibitions')
        m = "case x when 'v7t' then 'after_triage' when 'v8' then 'current' else x end"
        attrs = f"""json_merge_patch(attrs, json_object(
                      'stages', null, 'counted_in', to_json(list_transform(cast(json_extract(attrs, '$.stages') as varchar[]), x -> {m})),
                      'stage', null, 'layer', {m.replace('x', "json_extract_string(attrs, '$.stage')")}))"""
        sel = ', '.join(f"{attrs}::varchar as attrs" if c == 'attrs' else c for c in cols)
        db.execute(f"create table p2 as select {sel} from prohibitions")
        db.execute("drop table prohibitions"); db.execute("alter table p2 rename to prohibitions")
        out['prohibitions_counted_in'] = dict(db.execute("select cast(json_extract(attrs, '$.counted_in') as varchar), count(*) from prohibitions group by 1").fetchall())
    return out


def version_label_check(db, database=None):


    bad = []
    rx = r'(^|[_.])v[0-9]|^v[0-9]|[0-9]v[0-9]|build[0-9]'
    dbn = database or db.execute("select current_database()").fetchone()[0]
    for t, c in db.execute("select table_name, column_name from duckdb_columns() where schema_name = 'main' and database_name = ?", [dbn]).fetchall():
        if re.search(rx, c) or re.search(rx, t):
            bad.append(f'column {t}.{c}')
    for (v,) in db.execute("select view_name from duckdb_views() where not internal and database_name = ?", [dbn]).fetchall():
        if re.search(rx, v):
            bad.append(f'view {v}')
    if database:
        return bad
    if _have(db, 'facts'):
        for (f,) in db.execute(r"select distinct field from facts where regexp_matches(field, '_v[0-9]|\[[0-9]')").fetchall():
            bad.append(f'field {f}')
    return bad


ID_COLUMNS = [('nodes', 'id'), ('nodes', 'parent'), ('edges', 'src'), ('edges', 'dst'), ('facts', 'node'), ('facts_history', 'node'),
              ('readings', 'node'), ('facts_after_triage', 'node'), ('events', 'node'), ('prohibitions', 'section'),
              ('prohibitions', 'paragraph'), ('corrections', 'node'), ('corrections_archive', 'node'), ('fingerprints', 'id'),
              ('ai_cache', 'id'), ('history_nodes', 'node')]


def remap_ids(db, map_table, only=None):


    out = {}
    pairs = only or ID_COLUMNS
    by_table = {}
    for t, c in pairs:
        if _have(db, t) and c in _cols(db, t):
            by_table.setdefault(t, []).append(c)
    for t, cs in by_table.items():
        cols = _cols(db, t)
        n = {c: db.execute(f"select count(*) from {t} x join {map_table} m on m.old_id = x.{c}").fetchone()[0] for c in cs}
        if not any(n.values()):
            continue
        joins = ' '.join(f"left join {map_table} m_{c} on m_{c}.old_id = x.{c}" for c in cs if n[c])
        sel = ', '.join(f"coalesce(m_{c}.new_id, x.{c}) as {c}" if c in cs and n[c] else f"x.{c}" for c in cols)
        db.execute(f"create table remap_tmp as select {sel} from {t} x {joins}")
        db.execute(f"drop table {t}")
        db.execute(f"alter table remap_tmp rename to {t}")
        out.update({f'{t}.{c}': k for c, k in n.items() if k})
    return out


def structure(db, staging):


    h = staging / 'hierarchy'
    if not (h / 'cfr_section_parents.parquet').exists():
        return {'skipped': 'no staging/hierarchy part'}
    out = {}
    db.execute("create temp table hier as select id from nodes where json_extract_string(attrs, '$.source') in ('ecfr_title_xml', 'uslm_119-120') and kind in ('cfr_title', 'cfr_subtitle', 'cfr_chapter', 'cfr_subchapter', 'cfr_part', 'cfr_subpart', 'usc_title', 'usc_subtitle', 'usc_part', 'usc_subpart', 'usc_division', 'usc_subdivision', 'usc_chapter', 'usc_subchapter')")

    db.execute("""create temp table gone as select o.id, o.attrs from nodes o join hier h on h.id = o.id where o.kind = 'cfr_section'""")
    out['part_stubs_replaced'] = db.execute("select count(*) from gone").fetchone()[0]
    db.execute("delete from nodes where kind = 'cfr_section' and id in (select id from gone)")
    db.execute("""update nodes set attrs = json_merge_patch(nodes.attrs, json_object('referenced_by', json_extract(g.attrs, '$.referenced_by')))::varchar
                  from gone g where g.id = nodes.id and json_extract(g.attrs, '$.referenced_by') is not null""")

    db.execute("""update nodes set kind = 'cfr_part', attrs = json_merge_patch(attrs, json_object('stub_reason', 'part or subpart not in the current eCFR'))::varchar
                  where kind = 'cfr_section' and json_extract_string(attrs, '$.part_level') = 'true'""")


    db.execute("""create table node_id_changes as
                  select o.id as old_id,
                         case when coalesce(json_extract_string(o.attrs, '$.chapter'), '') = '' and o.id like '%:subtitle-A'
                              then 'us:cfr:' || json_extract_string(o.attrs, '$.title') || ':subtitle:A'
                              else 'us:cfr:' || json_extract_string(o.attrs, '$.title') || ':ch:' || json_extract_string(o.attrs, '$.chapter') end as new_id,
                         'cfr_chapter' as kind,
                         case when coalesce(json_extract_string(o.attrs, '$.chapter'), '') = '' and o.id like '%:subtitle-A'
                              then 'the agency table names subtitle A of a title with no chapter: it is the subtitle node'
                              else 'chapter ids follow the CFR path (title, ch, chapter)' end as why
                  from nodes o where o.kind = 'cfr_chapter' and o.id like 'us:cfrch:%'""")
    db.execute("""update nodes set attrs = json_merge_patch(nodes.attrs, json_object('agency_heading', json_extract(o.attrs, '$.agency_heading'),
                     'sections', json_extract(o.attrs, '$.sections'), 'store_heading', json_extract(o.attrs, '$.heading')))::varchar
                  from (select m.new_id, n.attrs from nodes n join node_id_changes m on m.old_id = n.id) o where nodes.id = o.new_id""")
    db.execute("""delete from node_id_changes m where false""")

    db.execute("""update nodes set id = m.new_id, kind = case when m.new_id like '%:subtitle:%' then 'cfr_subtitle' else nodes.kind end
                  from node_id_changes m where nodes.id = m.old_id and m.new_id not in (select id from hier)""")
    db.execute("delete from nodes where id in (select old_id from node_id_changes)")

    if (h / 'id_changes.parquet').exists():
        db.execute(f"""insert into node_id_changes select old_id, new_id, kind, why from read_parquet('{h / 'id_changes.parquet'}')
                       where old_id not in (select old_id from node_id_changes)""")
        out['empty_segment_ids_mapped'] = db.execute(f"select count(*) from read_parquet('{h / 'id_changes.parquet'}')").fetchone()[0]

    u = staging / 'usc_tree' / 'id_changes.parquet'
    if u.exists():
        db.execute(f"""insert into node_id_changes select old_id, new_id, kind, why from read_parquet('{u}')
                       where old_id not in (select old_id from node_id_changes)""")
        out['usc_paragraph_ids_respelled'] = db.execute(f"select count(*) from read_parquet('{u}')").fetchone()[0]
    out['chapter_ids_remapped'] = remap_ids(db, 'node_id_changes', [('edges', 'src'), ('edges', 'dst'), ('facts', 'node'), ('facts_history', 'node'), ('nodes', 'parent')])


    db.execute(f"create temp table sp as select * from read_parquet('{h / 'cfr_section_parents.parquet'}')")
    db.execute("""update nodes set parent = sp.parent from sp where nodes.id = sp.section and nodes.kind = 'cfr_section'""")
    db.execute("""update nodes set parent = coalesce(
                     (select p.id from nodes p where p.kind = 'cfr_part' and p.id <> nodes.id and p.id = split_part(nodes.id, ':', 1) || ':cfr:' || split_part(nodes.id, ':', 3) || ':' || split_part(split_part(split_part(nodes.id, ':', 4), '.', 1), '@', 1)),
                     'us:cfr:' || split_part(nodes.id, ':', 3))
                  where kind in ('cfr_section', 'cfr_part') and parent is null and split_part(id, ':', 2) = 'cfr'""")
    db.execute("""update nodes set parent = 'us:cfr:' || split_part(id, ':', 3)
                  where kind in ('cfr_chapter', 'cfr_subtitle') and parent is null""")

    db.execute(f"create temp table us as select * from read_parquet('{h / 'usc_sections.parquet'}')")
    db.execute("""update nodes set parent = us.parent from us where nodes.id = us.section and nodes.kind = 'statute'""")


    db.execute("""update nodes set parent = 'us:usc:' || split_part(id, ':', 3) where kind = 'statute' and parent is null
                  and split_part(id, ':', 3) <> '0'""")

    db.execute("""insert into nodes (jurisdiction, id, kind, label, parent, attrs)
                  select distinct 'us', p, case when p like 'us:cfr:%' then 'cfr_title' else 'usc_title' end,
                         split_part(p, ':', 3) || case when p like 'us:cfr:%' then ' CFR' else ' U.S.C.' end, null,
                         '{"stub":true,"stub_reason":"title not in the local eCFR or U.S. Code files"}'
                  from (select parent as p from nodes where kind in ('cfr_section', 'cfr_part', 'statute')) where p not in (select id from nodes)""")
    out['stub_titles'] = db.execute("""select count(*) from nodes where kind in ('cfr_title', 'usc_title') and json_extract_string(attrs, '$.stub') = 'true'""").fetchone()[0]
    out['no_parent'] = dict(db.execute("""select kind, count(*) from nodes where kind in ('cfr_section', 'cfr_part', 'cfr_subpart', 'cfr_chapter', 'cfr_subchapter',
                  'statute', 'usc_chapter', 'usc_subchapter') and parent is null group by 1""").fetchall())
    out['kinds'] = dict(db.execute("select kind, count(*) from nodes where kind like 'cfr_%' or kind like 'usc_%' or kind = 'statute' group by 1 order by 1").fetchall())

    empty = db.execute("""select id from nodes where (kind like 'cfr_%' or kind like 'usc_%') and (id like '%::%' or id like '%:')
                           union all select parent from nodes where parent like '%::%' or parent like '%:'
                           union all select src from edges where src like '%::%' or src like '%:'
                           union all select dst from edges where dst like '%::%' or dst like '%:' limit 10""").fetchall()
    if empty:
        raise SystemExit(f'structure ids with an empty segment: {empty}')
    for t in ('hier', 'gone', 'sp', 'us'):
        db.execute(f"drop table {t}")
    return out


_MARK = re.compile(r'\(([^()\s]{1,12})\)')
_TERM = re.compile(r'[“"]([^”"]+)[”"]')
_ORD = re.compile(r'\s*\((?:\d+(?:st|nd|rd|th))\)\s*$')


def _slug(s, n=60):
    s = re.sub(r'[^A-Za-z0-9]+', '-', s).strip('-').lower()
    return s[:n].rstrip('-') or 'x'


def address_path(rest):

    rest = _ORD.sub('', rest or '')
    segs = []
    m = _TERM.search(rest)
    term = m.group(1) if m else None
    if m:
        rest = rest[:m.start()] + rest[m.end():]
    pos = 0
    rest = rest.strip()
    while pos < len(rest):
        mm = _MARK.match(rest, pos)
        if mm:
            segs.append(re.sub(r'[^A-Za-z0-9-]', '-', mm.group(1)))
            pos = mm.end()
            continue
        nxt = _MARK.search(rest, pos)
        label = rest[pos:nxt.start() if nxt else len(rest)].strip(' .,;')
        if label:
            segs.append(re.sub(r'[^A-Za-z0-9-]+', '-', label).strip('-'))
        pos = nxt.start() if nxt else len(rest)
    if term:
        segs.append('term-' + _slug(term))
    return [s for s in segs if s]


UNADDRESSED = frozenset(('lead', 'continued', 'text'))
_HASHED = re.compile(r'~t([0-9a-f]{8})(?:-(\d+))?$')


_POSITIONAL = re.compile(r'(~\d+$)|([#.](lead|continued|text)$)')


def text_key(text):


    import unicodedata
    t = unicodedata.normalize('NFKC', text or '')
    t = t.replace('“', '"').replace('”', '"').replace('‘', "'").replace('’', "'")
    return re.sub(r'\s+', ' ', t).strip().casefold()


def text_hash(base, text):

    import hashlib
    return hashlib.blake2b(f'{base}\n{text_key(text)}'.encode('utf-8'), digest_size=4).hexdigest()


def is_unaddressed(path):

    return bool(set(path.split('~', 1)[0].split('.')) & UNADDRESSED)


def paragraph_ids(db):


    import pyarrow as pa
    rows = db.execute("""
        select n.id, coalesce(json_extract_string(n.attrs, '$.section'), json_extract_string(n.attrs, '$.section_version'), split_part(n.id, '#', 1)) as base,
               json_extract_string(n.attrs, '$.role') as role, json_extract_string(n.attrs, '$.chain') as chain,
               json_extract_string(n.attrs, '$.continues') as cont, json_extract_string(n.attrs, '$.structure') as struct,
               cast(json_extract(n.attrs, '$.order') as bigint) as ord, a.value as addr, json_extract_string(n.attrs, '$.cite') as cite,
               n.text
        from nodes n left join (select node, any_value(value) as value from facts where field = 'address' and item = '' group by 1) a on a.node = n.id
        where n.kind = 'paragraph' order by base, ord, n.id""").fetchall()
    path, rule = {}, {}
    pending = []
    for nid, base, role, chain, cont, struct, ord_, addr, cite, _text in rows:
        if role == 'lead':
            segs, r = ['lead'], 'lead'
        elif role == 'continuation':
            pending.append((nid, base, cont))
            continue
        elif struct == 'flat':
            segs, r = (address_path(chain) or ['text']), 'flat'
        elif addr:
            t, sec = base.split(':')[2], base.split(':', 3)[3]
            pre = cite or f'{t} CFR {sec}'
            rest = addr[len(pre):] if addr.startswith(pre) else addr
            segs, r = address_path(rest), 'address'
            if not segs:
                segs, r = ['text'], 'no_marker'
        else:
            segs, r = address_path(chain), 'chain'
            if not segs:
                segs, r = ['text'], 'no_marker'
        path[nid], rule[nid] = (base, '.'.join(segs)), r
    for _ in range(5):
        left = []
        for nid, base, cont in pending:
            if cont in path:
                path[nid], rule[nid] = (base, path[cont][1] + '.continued'), 'continuation'
            else:
                left.append((nid, base, cont))
        pending = left
    for nid, base, cont in pending:
        path[nid], rule[nid] = (base, 'continued'), 'continuation_without_target'


    taken, seen, new = set(), {}, {}
    for nid, base, *_, text in rows:
        b, p = path[nid]
        hashed = is_unaddressed(p) or rule[nid] == 'flat'
        if not hashed and (b, p) not in taken:
            taken.add((b, p))
            new[nid] = f'{b}#{p}'
            continue
        if not hashed:
            rule[nid] += '+repeat'
        cand = f'{b}#{p}~t{text_hash(b, text)}'
        k = seen.get(cand, 0) + 1
        seen[cand] = k
        new[nid] = cand if k == 1 else f'{cand}-{k}'
        rule[nid] += '+text_hash' if k == 1 else '+text_hash+same_text'
    tbl = pa.table({'old_id': list(new), 'new_id': list(new.values()), 'rule': [rule[k] for k in new]})
    db.register('pm_arrow', tbl)
    db.execute("create or replace table paragraph_id_map as select * from pm_arrow order by old_id")
    db.unregister('pm_arrow')
    clash = db.execute("select count(*) from paragraph_id_map m join nodes n on n.id = m.new_id and n.kind <> 'paragraph'").fetchone()[0]
    if clash or db.execute("select count(*) - count(distinct new_id) from paragraph_id_map").fetchone()[0]:
        raise SystemExit('paragraph ids are not unique')
    out = {'paragraphs': len(new), 'rules': dict(db.execute("select rule, count(*) from paragraph_id_map group by 1 order by 2 desc").fetchall())}
    db.execute("create temp table pmap as select old_id, new_id from paragraph_id_map where old_id <> new_id")
    out['rewritten'] = remap_ids(db, 'pmap')

    for key in ('continues', 'address_duplicate_of'):
        db.execute(f"""update nodes set attrs = json_merge_patch(nodes.attrs, json_object('{key}', m.new_id))::varchar
                       from pmap m where nodes.kind = 'paragraph' and json_extract_string(nodes.attrs, '$.{key}') = m.old_id""")
    db.execute("drop table pmap")
    return out


_PSEG = re.compile(r'^[A-Za-z0-9]{1,8}$')


def implied_paragraphs(db):


    import pyarrow as pa
    rows = db.execute("""select id, parent, attrs from nodes
                         where kind = 'paragraph' and id like 'us:cfr:%' and json_extract_string(attrs, '$.role') = 'structural'


                         order by try_cast(json_extract_string(attrs, '$.order') as integer) nulls last, id""").fetchall()
    have = {r[0] for r in db.execute("select id from nodes where kind = 'paragraph' and id like 'us:cfr:%'").fetchall()}
    addr = dict(db.execute("""select node, any_value(build) from facts where field = 'address' and item = '' and node like 'us:cfr:%#%' group by 1""").fetchall())
    new_nodes, reparent, stats = {}, {}, {'gaps': 0, 'with_implicit_attr': 0, 'with_combined_label': 0, 'neither': 0,
                                          'children_to_existing_node': 0, 'skipped_repeat_or_label_path': 0}
    for nid, parent, attrs in rows:
        base, _, path = nid.partition('#')
        if '~' in path:
            stats['skipped_repeat_or_label_path'] += 1
            continue
        segs = path.split('.')
        if len(segs) < 2 or not all(_PSEG.match(x) for x in segs) or set(segs) & {'lead', 'text', 'continued'}:
            continue
        if parent == base:
            psegs = []
        elif parent and parent.startswith(base + '#') and '~' not in parent:
            psegs = parent.partition('#')[2].split('.')
        else:
            continue
        if psegs != segs[:len(psegs)] or len(psegs) >= len(segs) - 1:
            continue
        a = json.loads(attrs or '{}')
        stats['gaps'] += 1
        if a.get('implicit'):
            stats['with_implicit_attr'] += 1
        elif ')(' in (a.get('chain') or ''):
            stats['with_combined_label'] += 1
        else:
            stats['neither'] += 1
        up = parent
        for k in range(len(psegs) + 1, len(segs)):
            iid = f"{base}#{'.'.join(segs[:k])}"
            if iid not in have and iid not in new_nodes:
                t, sec = base.split(':')[2], base.split(':', 3)[3].split('@', 1)[0]
                na = {'implicit': True, 'role': 'structural', 'chain': ''.join(f'({x})' for x in segs[:k]), 'depth': k - 1,
                      'order': a.get('order'), 'tag': 'implied'}
                for key in ('section', 'section_version'):
                    if key in a:
                        na[key] = a[key]
                if a.get('cite'):
                    na['cite'] = a['cite']
                new_nodes[iid] = (up, na, (a.get('cite') or f"{t} CFR {sec}") + ''.join(f'({x})' for x in segs[:k]), addr.get(nid))
            elif iid in have and k == len(segs) - 1:
                stats['children_to_existing_node'] += 1
            up = iid
        reparent[nid] = up
    if new_nodes:
        tbl = pa.table({'jurisdiction': ['us'] * len(new_nodes), 'id': list(new_nodes),
                        'label': [f"({k.rsplit('#', 1)[1].rsplit('.', 1)[-1]})" for k in new_nodes],
                        'parent': [v[0] for v in new_nodes.values()],
                        'attrs': [json.dumps(v[1], sort_keys=True) for v in new_nodes.values()]})
        db.register('imp_arrow', tbl)
        db.execute("""insert into nodes (jurisdiction, id, kind, label, text, source_url, fingerprint, parent, attrs)
                      select jurisdiction, id, 'paragraph', label, null, null, null, parent, attrs from imp_arrow""")
        db.unregister('imp_arrow')
        ftbl = pa.table({'node': list(new_nodes), 'value': [v[2] for v in new_nodes.values()],
                         'build': pa.array([v[3] for v in new_nodes.values()], pa.int32())})
        db.register('imp_facts', ftbl)
        db.execute("""insert into facts (jurisdiction, node, field, item, value, source, source_kind, evidence, date, build, status, fingerprint, provenance)
                      select 'us', node, 'address', '', value, 'implied_level', 'derived',
                             'combined paragraph marker: no paragraph of its own for this level', null, build, null, null, null from imp_facts""")
        db.unregister('imp_facts')
    if reparent:
        rt = pa.table({'id': list(reparent), 'parent': list(reparent.values())})
        db.register('rp_arrow', rt)
        db.execute("create temp table rp as select * from rp_arrow")
        db.unregister('rp_arrow')
        db.execute("update nodes set parent = rp.parent from rp where nodes.id = rp.id")
        db.execute("drop table rp")
    stats['implied_nodes_added'] = len(new_nodes)
    stats['paragraphs_reparented'] = len(reparent)
    return stats


def paragraph_id_changes(db, previous, ledger=None):


    import difflib
    from pathlib import Path
    import pyarrow as pa
    stats = {}
    cur = db.execute("select current_database()").fetchone()[0]
    if not db.execute("select count(*) from duckdb_tables() where table_name = 'node_id_changes' and database_name = current_database()").fetchone()[0]:
        db.execute("create table node_id_changes (old_id varchar, new_id varchar, kind varchar, why varchar)")
    live = {r[0] for r in db.execute("select id from nodes").fetchall()}
    hist = {}
    have_prev = bool(previous) and Path(previous).exists()
    if have_prev:
        db.execute(f"attach '{previous}' as prevp (read_only)")
        history = db.execute("""select table_name from duckdb_tables()
                                where database_name = 'prevp' and table_name in ('node_id_changes', 'node_id_map')
                                order by table_name limit 1""").fetchone()
        if history:
            history_table = history[0]
            for o, n, w in db.execute(f"select old_id, new_id, why from prevp.{history_table} where kind = 'paragraph' order by old_id").fetchall():
                hist.setdefault(o, (n, w))
        stats['carried_from_previous'] = len(hist)
    if ledger and Path(ledger).exists():
        k0 = len(hist)
        for o, n, w in db.execute(f"select old_id, new_id, why from read_parquet('{ledger}') where kind = 'paragraph' order by old_id").fetchall():
            hist.setdefault(o, (n, w))
        stats['from_ledger'] = len(hist) - k0
    pairs = {}
    if have_prev:
        q = """select coalesce(json_extract_string(attrs, '$.section'), split_part(id, '#', 1)) as base, id, fingerprint,
                      cast(json_extract(attrs, '$.order') as bigint) as ord
               from {d}.nodes where kind = 'paragraph' and id like 'us:cfr:%' and text is not null"""
        for d, name in (('prevp', 'pp_old'), (cur, 'pp_new')):
            db.execute(f"create temp table {name} as " + q.format(d=d))
        db.execute("""create temp table pp_diff as
                      select base from (select base, string_agg(id || '=' || coalesce(fingerprint, ''), '|' order by ord, id) as s from pp_old group by 1) o
                      full join (select base, string_agg(id || '=' || coalesce(fingerprint, ''), '|' order by ord, id) as s from pp_new group by 1) n
                      using (base) where o.s is distinct from n.s""")
        rows = {'o': {}, 'n': {}}
        for k, t in (('o', 'pp_old'), ('n', 'pp_new')):
            for base, nid, fp in db.execute(f"select base, id, fingerprint from {t} where base in (select base from pp_diff) order by base, ord, id").fetchall():
                rows[k].setdefault(base, []).append((nid, fp))
        stats.update({'sections_compared': len(set(rows['o']) | set(rows['n'])), 'same_text': 0, 'text_changed_same_place': 0,
                      'old_unmatched': 0, 'old_unmatched_to_section': 0})
        why = {'same text': 'CFR paragraph id changed since the previous build: same text, same section (it took an address it did not '
                            'have, the id rule changed, or a block added before it moved its place among the unaddressed paragraphs)',
               'text changed in place': 'CFR paragraph id changed since the previous build: same place in the same section, text changed '
                                        '(a heading split off the paragraph, an equation placeholder added, an amendment)',
               'gone': 'CFR paragraph of the previous build that no paragraph of this build matches (removed or rewritten): '
                       'mapped to its section',
               'implied': 'implied level of the previous build that this build does not imply (the paragraphs that implied it '
                          'are no longer read as addressed): mapped to the nearest level above, or the section'}
        for base in set(rows['o']) | set(rows['n']):
            a, b = rows['o'].get(base, []), rows['n'].get(base, [])
            sm = difflib.SequenceMatcher(a=[x[1] for x in a], b=[x[1] for x in b], autojunk=False)
            for op, i1, i2, j1, j2 in sm.get_opcodes():
                if op == 'equal' or (op == 'replace' and i2 - i1 == j2 - j1):
                    for i, j in zip(range(i1, i2), range(j1, j2)):
                        if a[i][0] != b[j][0]:
                            pairs[a[i][0]] = (b[j][0], why['same text' if op == 'equal' else 'text changed in place'])
                    stats['same_text' if op == 'equal' else 'text_changed_same_place'] += i2 - i1
                elif op in ('delete', 'replace'):
                    for i in range(i1, i2):
                        stats['old_unmatched'] += 1
                        if a[i][0] not in live and base in live:
                            pairs[a[i][0]] = (base, why['gone'])
                            stats['old_unmatched_to_section'] += 1

        stats['implied_levels_gone'] = 0
        for (pid,) in db.execute("select id from prevp.nodes where kind = 'paragraph' and id like 'us:cfr:%#%' and text is null").fetchall():
            if pid in live or pid in pairs:
                continue
            b, _, path = pid.partition('#')
            segs = path.split('.')
            up = next((f"{b}#{'.'.join(segs[:k])}" for k in range(len(segs) - 1, 0, -1) if f"{b}#{'.'.join(segs[:k])}" in live),
                      b if b in live else None)
            if up:
                pairs[pid] = (up, why['implied'])
                stats['implied_levels_gone'] += 1
        for t in ('pp_old', 'pp_new', 'pp_diff'):
            db.execute(f"drop table {t}")
        db.execute("detach prevp")
    else:
        stats['previous'] = 'none: only the ledger is carried'

    out, also = dict(hist), {}
    for o, (n, w) in pairs.items():
        if o in out:
            also[o] = n
        else:
            out[o] = (n, w)
    stats['ids_new_this_build'] = sum(1 for o in pairs if o not in hist)
    stats['old_ids_the_previous_build_gave_to_another_paragraph'] = len(also)

    def resolve(n):
        seen = set()
        while n not in live and n in pairs and n not in seen:
            seen.add(n)
            n = pairs[n][0]
        while n not in live and n in out and n not in seen:
            seen.add(n)
            n = out[n][0]
        return n
    final, dropped, unresolved = [], [], 0
    for o, (n, w) in out.items():
        n2 = resolve(n)
        if n2 not in live:
            base = n2.split('#', 1)[0] if n2 else None
            if base in live:
                n2, w = base, w + '; its paragraph is gone since: mapped to its section'
            else:
                unresolved += 1
        if o in also and also[o] != n2:
            w = w + f'; until this build the id also named another paragraph, now {resolve(also[o])}'
        if o in live and o != n2:
            path = o.split('#', 1)[1] if '#' in o else ''
            if '~' not in path and not is_unaddressed(path):
                dropped.append(o)
                continue
        if o != n2:
            final.append((o, n2, w))
    stats.update({'paragraph_rows': len(final), 'address_ids_printed_again_rows_left_out': len(dropped),
                  'rows_whose_paragraph_and_section_are_gone': unresolved})
    db.execute("delete from node_id_changes where kind = 'paragraph'")
    if final:
        tbl = pa.table({'old_id': [r[0] for r in final], 'new_id': [r[1] for r in final], 'kind': ['paragraph'] * len(final),
                        'why': [r[2] for r in final]})
        db.register('pic_arrow', tbl)
        db.execute("insert into node_id_changes by name select * from pic_arrow order by old_id")
        db.unregister('pic_arrow')
    return stats


def paragraph_id_reuse(db):


    bad = {}
    q = lambda sql: [r[0] for r in db.execute(sql).fetchall()]
    if not _have(db, 'node_id_changes'):
        db.execute("create table node_id_changes (old_id varchar, new_id varchar, kind varchar, why varchar)")
    bad['retired_id_given_again'] = q("""select m.old_id from node_id_changes m join nodes n on n.id = m.old_id
                                         where m.kind = 'paragraph' and m.old_id <> m.new_id limit 20""")
    bad['map_target_not_a_node'] = q("""select m.old_id from node_id_changes m left join nodes n on n.id = m.new_id
                                        where m.kind = 'paragraph' and n.id is null limit 20""")
    bad['old_id_twice'] = q("select old_id from node_id_changes group by 1 having count(*) > 1 limit 20")
    wrong, pos = [], []
    for nid, text in db.execute("""select id, text from nodes where kind = 'paragraph' and id like 'us:cfr:%#%'
                                   and (contains(id, '~') or regexp_matches(id, '[#.](lead|continued|text)$'))""").fetchall():
        base, _, path = nid.partition('#')
        m = _HASHED.search(path)
        if m:
            if m.group(1) != text_hash(base, text):
                wrong.append(nid)
        elif _POSITIONAL.search('#' + path):
            pos.append(nid)
    bad['hash_does_not_match_text'] = wrong[:20]
    bad['position_based_form'] = pos[:20]
    counts = {'hash_does_not_match_text': len(wrong), 'position_based_form': len(pos)}
    return {k: {'count': counts.get(k, len(v)), 'examples': v} for k, v in bad.items() if v}


def unit_id_history(db, previous):


    from pathlib import Path
    out = {'carried': 0, 'unit_ids_mapped': 0}
    if not previous or not Path(previous).exists():
        return out
    db.execute(f"attach '{previous}' as prevu (read_only)")
    try:
        history = db.execute("""select table_name from duckdb_tables()
                                where database_name = 'prevu' and table_name in ('node_id_changes', 'node_id_map')
                                order by table_name limit 1""").fetchone()
        if history:
            history_table = history[0]
            n0 = db.execute("select count(*) from node_id_changes").fetchone()[0]
            db.execute(f"""insert into node_id_changes select old_id, new_id, kind, why from prevu.{history_table}
                          where kind <> 'paragraph' and old_id not in (select old_id from node_id_changes)
                            and old_id not in (select id from nodes)""")
            out['carried'] = db.execute("select count(*) from node_id_changes").fetchone()[0] - n0
        live = {r[0] for r in db.execute("select id from nodes where kind like 'usc_%'").fetchall()}
        pre = {'ch': 'ch', 'subch': 'sch', 'part': 'pt', 'subpart': 'spt', 'subtitle': 'st', 'division': 'd', 'subdivision': 'sd'}

        def strip(i):
            segs = i.split(':')
            out_ = []
            for k, x in enumerate(segs):
                p_ = pre.get(segs[k - 1]) if k else None
                out_.append(x[len(p_):] if p_ and x.startswith(p_) and len(x) > len(p_) else x)
            return ':'.join(out_)
        rows = []
        for i, kind in db.execute("""select id, kind from prevu.nodes where kind in ('usc_chapter', 'usc_subchapter', 'usc_part',
                                     'usc_subpart', 'usc_subtitle', 'usc_division', 'usc_subdivision')""").fetchall():
            if i in live:
                continue
            n = strip(i)
            if n != i and n in live:
                rows.append((i, n, kind, "the identifier carried an extra level prefix"))
        known = {r[0] for r in db.execute("select old_id from node_id_changes").fetchall()}
        rows = [r for r in rows if r[0] not in known]
        if rows:
            db.executemany("insert into node_id_changes values (?, ?, ?, ?)", rows)
        out['unit_ids_mapped'] = len(rows)
        out['unit_ids_mapped_examples'] = [r[0] + ' -> ' + r[1] for r in rows[:10]]
    finally:
        db.execute("detach prevu")
    return out


def export_paragraph_id_history(db, ledger):


    from pathlib import Path
    ledger = Path(ledger)
    ledger.parent.mkdir(parents=True, exist_ok=True)
    part = ledger.with_name(ledger.name + '.part')
    db.execute(f"copy (select old_id, new_id, kind, why from node_id_changes where kind = 'paragraph' order by old_id) to '{part}' (format parquet)")
    part.replace(ledger)
    return db.execute("select count(*) from node_id_changes where kind = 'paragraph'").fetchone()[0]


def statute_stubs(db, staging):


    h = staging / 'hierarchy' / 'usc_sections.parquet'
    if not h.exists():
        return {'skipped': 'no staging/hierarchy part'}
    db.execute(f"create temp table us as select * from read_parquet('{h}')")


    db.execute("""create temp table st as select id, split_part(id, ':', 3) as t, split_part(id, ':', 4) as sec,
                  json_extract_string(attrs, '$.stub') = 'true' as build_stub from nodes
                  where kind = 'statute' and coalesce(text, '') = ''
                    and not (json_extract_string(attrs, '$.status') is not null and coalesce(json_extract_string(attrs, '$.stub'), '') <> 'true')""")
    db.execute("""create temp table maxsec as select split_part(section, ':', 3) as t,
                  max(try_cast(regexp_extract(split_part(section, ':', 4), '^[0-9]+', 0) as bigint)) as mx from us group by 1""")
    secs = {r[0] for r in db.execute("select section from us").fetchall()}
    active = {r[0] for r in db.execute("select section from us where status = ''").fetchall()}
    status = dict(db.execute("select section, status from us").fetchall())
    mx = dict(db.execute("select t, mx from maxsec").fetchall())
    chapters = {r[0] for r in db.execute("select id from nodes where kind = 'usc_chapter'").fetchall()}
    rows = db.execute("select id, t, sec, build_stub from st order by id").fetchall()

    pros = {r[0] for r in db.execute("""select f.node from facts f join st on st.id = f.node group by 1
                  having bool_and(starts_with(f.field, 'enf_lions_charge.') or starts_with(f.field, 'enf_eousa.'))""").fetchall()}
    pros -= {r[0] for r in db.execute("select src from edges join st on st.id = src union select dst from edges join st on st.id = dst").fetchall()}

    from us.build.loaders.usc_ranges import Ranges, is_range
    by_title = {}
    for (s_,) in db.execute("select section from us").fetchall():
        tt, kk = s_.split(':')[2], s_.split(':', 3)[3]
        if is_range(kk):
            by_title.setdefault(tt, []).append(kk)
    ranges = {tt: Ranges(ks) for tt, ks in by_title.items()}
    out_rows, remap, chapter_parent = [], [], []
    for nid, t, sec, build_stub in rows:
        target, cause = None, None
        num = re.match(r'^(\d+)$', sec)
        rg = ranges.get(t)
        inside = rg.containing(sec) if rg and nid not in secs else None
        if inside is None and rg and nid not in secs and '-' in sec:
            for i in [m.start() for m in re.finditer('-', sec)]:
                inside = rg.containing_span(sec[:i], sec[i + 1:])
                if inside:
                    break
        if nid in secs:
            cause = 'text not loaded' if status[nid] == '' else f'{status[nid]} in the release'
        elif inside:

            target, cause = f'us:usc:{t}:{inside}', 'inside a range the release prints as one entry'
        elif re.match(r'^ch\.?\s*', sec):
            ch = 'us:usc:' + t + ':ch:' + re.sub(r'^ch\.?\s*', '', sec)
            cause = 'chapter cite'
            if ch in chapters:
                chapter_parent.append((nid, ch))
        elif num and mx.get(t) and int(sec) > mx[t] and nid not in pros:
            cause = 'number above every section of the title'
        elif num and mx.get(t) and int(sec) > mx[t]:
            for k in range(len(sec) - 1, 0, -1):
                cand = f'us:usc:{t}:{sec[:k]}'
                if cand in active:
                    target = cand
                    break
            cause = 'misread cite'
        elif re.search(r'[0-9a-zA-Z]-[0-9]', sec) and any(f'us:usc:{t}:{sec[:i]}' in secs for i in [m.start() for m in re.finditer('-', sec)]):
            cause = 'range of sections'
        else:
            cause = 'not in the local Code'
        out_rows.append((nid, cause, target, build_stub))
        if target:
            remap.append((nid, target))
    db.execute("create table statute_stub_causes (statute varchar, cause varchar, moved_to varchar, made_by_build boolean)")
    db.executemany("insert into statute_stub_causes values (?, ?, ?, ?)", out_rows)
    db.execute("create temp table smap (old_id varchar, new_id varchar)")
    if remap:
        db.executemany("insert into smap values (?, ?)", remap)

    for t in ('facts', 'facts_history', 'readings'):
        if _have(db, t):
            db.execute(f"""update {t} set item = 'as recorded: ' || split_part(node, ':', 4) || case when item = '' then '' else ' / ' || item end
                           where node in (select old_id from smap)""")
    moved = remap_ids(db, 'smap', [('facts', 'node'), ('facts_history', 'node'), ('readings', 'node'), ('facts_after_triage', 'node'),
                                   ('edges', 'src'), ('edges', 'dst'), ('events', 'node'), ('corrections', 'node'), ('corrections_archive', 'node')])
    db.execute("insert into node_id_changes select old_id, new_id, 'statute', 'placeholder statute: misread cite moved to the real section' from smap")
    db.execute("delete from nodes where id in (select old_id from smap)")
    for nid, ch in chapter_parent:
        db.execute("update nodes set parent = ? where id = ?", [ch, nid])
    db.execute("""update nodes set attrs = json_merge_patch(coalesce(nodes.attrs, '{}'), json_object('stub', true, 'stub_reason', c.cause))::varchar
                  from statute_stub_causes c where c.statute = nodes.id and c.moved_to is null""")
    dup = db.execute("select count(*) from (select node, field, item from facts group by all having count(*) > 1)").fetchone()[0]
    if dup:
        raise SystemExit(f'moving placeholder statutes left {dup} duplicate facts keys')
    res = {'by_cause': dict(db.execute("select cause || case when moved_to is null then '' else ' (moved)' end, count(*) from statute_stub_causes group by 1 order by 2 desc").fetchall()),
           'moved': moved}
    for t in ('us', 'st', 'maxsec', 'smap'):
        db.execute(f"drop table {t}")
    return res
