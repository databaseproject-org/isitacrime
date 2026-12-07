"""Define and populate typed columns for federal agency, place and designation records."""


import hashlib
import json
import re
import time
from pathlib import Path

from us.build.alias_resolutions import FISCAL_SERVICE_ALIAS_SOURCE
from us.build.lib import ROOT
from us.build.resources import configured_path, reference_input

PLACE_PREFIX = 'us:place:'

PLACE_RULE_SOURCES = {
    ('local_rules', 'nps_compendia_20261012'): ('nps_compendia', '2026-10-12'),
    ('compendium', None): ('nps_compendia', None),
    ('local_rules', 'cfr_place'): ('cfr_place', None),
    ('local_rules', 'feeds'): ('feeds', None),
    ('local_rules', 'fedreg'): ('fedreg', None),
    ('local_rules', 'fs_orders'): ('fs_orders', None),
    ('place_types_subentry', None): (None, None),
}

TYPE_METHODS = {'place_types_catalogue': ('place rule type read', 'ai_read', 'the place rule type read of 10/17/26 assigned the type'),
                'impl_tree': ('implementation tree keywords', 'keyword_rule', 'keyword rules of the implementation tree'),
                'places_tree': ('places tree keywords', 'keyword_rule', 'keyword matching in federal place rules')}
ACTIVITY_METHODS = {'activity_mapping_second_round': ('activity keywords', 'keyword_rule', 'activity keyword rules over the rule text'),
                    'impl_tree': ('act map, implementation tree', 'act_map', 'the activity of the act, from the implementation tree'),
                    'places_tree': ('act map, places tree', 'act_map', 'the activity of the act, from the places tree'),
                    'place_types_catalogue': ('act map, place rule type read', 'act_map', 'the activity of the act the 10/17/26 read proposed')}

ALIAS_SOURCE_SQL = """CASE
    WHEN contains(lower(source), 'forest service orders') THEN 'Forest Service order listings'
    WHEN contains(lower(source), 'second row for the same unit') THEN 'Alternate name recorded for the same place'
    WHEN contains(lower(source), 'name corrected') THEN 'Corrected place name'
    WHEN starts_with(lower(source), 'places table before') THEN 'Former place name'
    ELSE source END"""

PLAIN_BUILD_NOTES = [(re.compile(r'rebuilt with rules build \d+ \([^)]*archived\)'),
                      'Updated from federal statutes and regulations')]

CHECK_READS = {'part_0': 'agency-structure-check-2026-11-08', 'part_a': 'agency-structure-check-2026-11-08',
               'part_b': 'agency-structure-check-2026-11-08', 'third check (branch rule)': 'agency-structure-branch-rule-2026-11-08'}
SECOND_CHECK = 'agency-structure-second-check-2026-11-08'
PLACE_TYPES = 'place classifications'
PLACE_TYPE_READ = 'place-rule-types-2026-10-17'
ORDERS_READ = 'places-tree-orders-2026-10-16'


READS = [
    {'read_id': PLACE_TYPE_READ, 'what_it_read': 'every place rule (compendium provisions, closure orders, local rules): the restriction '
     'types it sets, with a quote; split rules that set several into sub-entries; proposed the activity categories',
     'model': 'haiku and sonnet (per row: place_rule_types.model)', 'interface': None, 'effort': 'not recorded',
     'read_date': '2026-10-17', 'prompt_file': 'us/reads/place-rule-types-2026-10-17/prompt.txt',
     'pack_builder': 'us/reads/place-rule-types-2026-10-17/pack_builder.py',
     'scope': 'All place rules included in the October 17, 2026 reading', 'answers_file': None,
     'grade_files': ['us/reads/place-rule-types-2026-10-17/grading.txt'], 'grade_results': '270 of 300 test items correct (90.0%)',
     'notes': 'Two models read each rule. A third reading broke ties. A sample of disagreements was checked against the rule text.'},
    {'read_id': ORDERS_READ, 'what_it_read': 'the closure orders that keyword matching could not classify: the restriction types '
     'they set', 'model': 'haiku', 'interface': None, 'effort': 'not recorded', 'read_date': '2026-10-16',
     'prompt_file': 'not recorded', 'pack_builder': 'not recorded', 'scope': 'orders that keyword matching could not classify',
     'answers_file': 'classifications of Forest Service orders', 'grade_files': [],
     'grade_results': 'not recorded', 'notes': None},
    {'read_id': 'agency-structure-check-2026-11-08', 'what_it_read': 'the branch, parent, '
     'and oversight relationships of agencies, using the governing text', 'model': 'not recorded', 'interface': None, 'effort': 'not recorded', 'read_date': '2026-11-08', 'prompt_file': 'not recorded',
     'pack_builder': 'not recorded', 'scope': '188 agencies, 4 fields each', 'answers_file': 'agency_structure_checks.csv',
     'grade_files': [], 'grade_results': 'not graded', 'notes': None},
    {'read_id': SECOND_CHECK, 'what_it_read': 'agency structure, using Government Manual editions from '
     '1985, the establishing Acts, executive orders and reorganization plans', 'model': 'not recorded',
     'interface': None, 'effort': 'not recorded', 'read_date': '2026-11-08',
     'prompt_file': 'not recorded', 'pack_builder': 'not recorded', 'scope': 'Agency structure decisions that required more evidence',
     'answers_file': 'agency_structure_checks.csv', 'grade_files': [], 'grade_results': 'not graded',
     'notes': 'Each decision identifies the kind of legal text it relies on'},
    {'read_id': 'agency-structure-branch-rule-2026-11-08', 'what_it_read': 'the branch of 70 agencies: '
     'appointing authority, appropriations placement, and statutory grouping under the statutes and appropriations acts',
     'model': 'not recorded', 'interface': None, 'effort': 'not recorded',
     'read_date': '2026-11-08', 'prompt_file': 'not recorded', 'pack_builder': 'inputs not included in this release',
     'scope': '70 agencies', 'answers_file': 'inputs not included in this release', 'grade_files': [],
     'grade_results': 'not graded', 'notes': None},
]
READ_COLUMNS = ['read_id', 'what_it_read', 'model', 'interface', 'effort', 'read_date', 'prompt_file', 'prompt_sha256', 'pack_builder',
                'pack_builder_sha256', 'scope', 'answers_file', 'answers_sha256', 'grade_files', 'grade_results', 'notes']

RETIRED_COMPAT_VIEWS = ('agency', 'agency_alias', 'agency_parent_link', 'cfr_chapter_agency', 'agency_site_entry', 'agency_hierarchy',
                        'agency_merges', 'designation_entity')
_RETIRED_COMPAT_SQL = {
    'agency': """select agency_id, agency_name as canonical_name, short_name, mission_category as kind, org_type, level, parent_agency_id,
                        coalesce(parent_source, case when exists (select 1 from agency_parents h where h.agency_id = agencies.agency_id
                                 and h.link_kind = 'no_parent_found') then 'none' end) as parent_source,
                        department_id, is_independent as independent, rollup_group, description, description_source,
                        federal_register_slug as fr_slug, ecfr_slug, null::varchar as valid_from,
                        case end_date_precision when 'year' then strftime(end_date, '%Y') when 'month' then strftime(end_date, '%Y-%m')
                             else strftime(end_date, '%Y-%m-%d') end as valid_to, end_date_source as valid_source, identity_source,
                        array_to_string(chain, ' > ') as chain,
                        in_agency_table_build
                 from agencies""",
    'agency_alias': 'select agency_id, alias, alias_source as source from agency_aliases',
    'agency_parent_link': """select agency_id, federal_register_parent, ecfr_parent, cfr_heading_parent, parent_agency_id as chosen_parent,
                                    coalesce(parent_source, 'none') as source, link_kind, note
                             from agency_parents where link_kind <> 'added_from_public_list'""",
    'cfr_chapter_agency': """select title, coalesce(chapter, case when basis = 'subtitle_a' then '' end) as chapter, subtitle, part, agency_id,
                                    role, basis, issuer_source as source, in_rules_database, chapter_heading,
                                    case when in_rules_database then coalesce(agency_heading, '') end as agency_heading, n_sections as sections,
                                    nonreserved_sections_at_agency_build
                             from cfr_chapter_agencies""",
    'agency_hierarchy': """select agency_id, parent_agency_id, federal_register_parent, ecfr_parent, cfr_heading_parent,
                                  coalesce(parent_source, 'none') as source, link_kind, note from agency_parents""",
    'agency_merges': """select old_id as agency_id, new_id as merged_into, old_name as merged_name, evidence_text as source, note
                        from id_changes where id_kind = 'agency'""",
    'designation_entity': 'select * from designation_entities',
}

VIEWS = {
    'agency_parent_links': """select agency_id, federal_register_parent, ecfr_parent, cfr_heading_parent, parent_agency_id, parent_source,
                                     link_kind, note
                              from agency_parents where link_kind <> 'added_from_public_list'""",
    'designations_with_lists': """select d.*, l.list_name, l.list_publisher, l.source_file, l.source_url, l.list_page_url, l.published_date,
                                         l.fetched_date
                                  from designations d left join designation_lists l using (list_code)""",
}

PASS_THROUGH = ['agencies', 'agency_aliases', 'agency_parent_links', 'cfr_chapter_agencies']
META = ('build_log', 'build_inputs', 'database_notes', 'reads', 'loads', 'table_sources', 'column_sources')


def _sha(p):
    if str(p) == 'agency_structure_checks.csv':
        agency_dir = configured_path('RC_AGENCY_DIR')
        if agency_dir is not None:
            p = agency_dir / p
    p = ROOT / p if not str(p).startswith('/') else Path(p)
    if not p.is_file():
        return None
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def _replace(con, R, name, sql, drop=()):

    con.execute(f'create or replace table {R}._shape as {sql}')
    for t in (name, *drop):
        con.execute(f'drop table if exists {R}.{t}')
    con.execute(f'alter table {R}._shape rename to {name}')


def _one(con, sql):
    return con.execute(sql).fetchone()[0]


def _cfr_section_ids(con):

    have = {r[0] for r in con.execute("select table_name from duckdb_tables() where database_name = current_database()").fetchall()}
    if 'nodes' not in have:
        return set(), set(), set(), set()
    rows = con.execute("select id, kind from nodes where kind in ('cfr_section', 'cfr_part', 'paragraph', 'statute') "
                       "and (id like 'us:cfr:%' or id like 'us:usc:%')").fetchall()
    out = {'cfr_section': set(), 'cfr_part': set(), 'paragraph': set(), 'statute': set()}
    for i, k in rows:
        out[k].add(i)
    return out['cfr_section'], out['cfr_part'], out['paragraph'], out['statute']


RE_CFR = re.compile(r'^\s*(\d+)\s*C\.?\s?F\.?\s?R\.?\s*(?:§+\s*)?(\d+[A-Za-z]?\.\d+[0-9A-Za-z.\-]*?)(?=\(|\s|$|,|;)(\([^)]*\))*')
RE_USC = re.compile(r'(\d+)\s*U\.\s?S\.\s?C\.?\s*(?:§+\s*)?(\d+[A-Za-z0-9\-]*)')
RE_CFR_ANY = re.compile(r'(\d+)\s*C\.?\s?F\.?\s?R\.?\s*(?:§+\s*)?(\d+[A-Za-z]?\.\d+[0-9A-Za-z.\-]*?)(?=\(|\s|$|,|;)')


def _paragraph(section_id, marks):

    parts = re.findall(r'\(([^)]+)\)', marks or '')
    return f'{section_id}#' + '.'.join(parts) if parts else None


def match_issuing_agencies(con, R, printed_column):

    con.execute(f"""create or replace temp table agency_names as
        select lower(agency_name) as n, agency_id from {R}.agencies
              where lower(agency_name) <> 'office of inspector general'
        union select lower(short_name), agency_id from {R}.agencies
              where short_name is not null and lower(short_name) <> 'fs'
        union select lower(alias), agency_id from {R}.agency_aliases where alias_source is distinct from ?""",
        [FISCAL_SERVICE_ALIAS_SOURCE])
    con.execute(f"""create or replace temp table issuer_ids as
        with v as (select distinct {printed_column} as printed from {R}.place_rules where {printed_column} is not null),
        k as (select printed, lower(trim(regexp_replace(regexp_replace(printed, '\\s*\\([^)]*\\)\\s*$', ''), '^U\\.S\\.\\s+', ''))) as bare from v)
        select printed, coalesce((select min(agency_id) from agency_names a where a.n = lower(printed) having count(distinct agency_id) = 1),
                                 (select min(agency_id) from agency_names a where a.n = bare having count(distinct agency_id) = 1)) as agency_id
        from k""")


def finish(con, R, info=None):


    t0 = time.time()
    out = {}
    secs, parts, paras, statutes = _cfr_section_ids(con)


    bad = con.execute(f"""select count(*) from {R}.agencies where valid_to is not null and not regexp_matches(valid_to, '^\\d{{4}}(-\\d{{2}}(-\\d{{2}})?)?$')""").fetchone()[0]
    if bad:
        raise SystemExit(f'agencies.valid_to: {bad} values in a form other than YYYY, YYYY-MM or YYYY-MM-DD')
    bad = con.execute(f"select count(*) from {R}.agencies where valid_from is not null").fetchone()[0]
    if bad:
        raise SystemExit(f'agencies.valid_from holds {bad} values; the standard form drops it as always empty')
    con.execute(f"""create or replace table {R}.agency_successors as
        select agency_id, trim(s) as successor_agency_id, i as position
        from (select agency_id, unnest(string_split(successor_agency_id, ';')) as s, generate_subscripts(string_split(successor_agency_id, ';'), 1) as i
              from {R}.agencies where successor_agency_id is not null and successor_agency_id not in ('none', 'not checked'))
        order by agency_id, position""")
    bad = con.execute(f"select list(successor_agency_id) from {R}.agency_successors where successor_agency_id not in (select agency_id from {R}.agencies)").fetchone()[0]
    if bad:
        raise SystemExit(f'agency_successors: successors the agency table does not hold: {bad[:10]}')
    _replace(con, R, 'agencies', f"""select agency_id, node_id, name as agency_name, short_name, parent_agency_id, kind as mission_category, org_type,
               level, department_id, independent as is_independent, rollup_group, description, description_source, federal_register_slug,
               ecfr_slug,
               case length(valid_to) when 4 then make_date(valid_to::integer, 1, 1) when 7 then cast(valid_to || '-01' as date)
                    when 10 then cast(valid_to as date) end as end_date,
               case length(valid_to) when 4 then 'year' when 7 then 'month' when 10 then 'day' end as end_date_precision,
               valid_source as end_date_source, identity_source, nullif(parent_source, 'none') as parent_source, chain,
               string_split(sources, '; ') as public_lists, in_agency_table_build, cfr_issuer as is_cfr_issuer,
               statutory_head_office, statutory_head_short, statutory_head_basis, nullif(statutory_head_source, 'not found') as statutory_head_source,
               statutory_head_cite_text, executive_schedule_level, administrative_head_office, administrative_head_short, administrative_head_basis,
               nullif(administrative_head_source, 'not found') as administrative_head_source, administrative_head_cite_text, head_relation,
               head_kind, head_note, deputy_office, deputy_source,
               case when successor_agency_id is null then null when successor_agency_id in ('none', 'not checked') then successor_agency_id
                    else 'found' end as successor_status,
               nullif(successor_basis, 'not checked') as successor_basis, successor_source, successor_note, branch, branch_basis, branch_source,
               oversight_relation, oversight_by, oversight_source, check_status, check_note, branch_rule
        from {R}.agencies order by agency_id""")
    con.execute(f"create or replace table {R}._ag as select agency_id from {R}.agencies")
    _replace(con, R, 'agency_aliases', f"select agency_id, alias, source as alias_source from {R}.agency_aliases order by agency_id, alias")
    _replace(con, R, 'agency_parents', f"""select agency_id, parent_agency_id, federal_register_parent, ecfr_parent, cfr_heading_parent,
               nullif(source, 'none') as parent_source, link_kind, note from {R}.agency_hierarchy order by agency_id""", drop=('agency_hierarchy',))
    _replace(con, R, 'cfr_chapter_agencies', f"""select title, chapter, subtitle, part, chapter_node_id as cfr_node_id, agency_id, role, basis,
               source as issuer_source, in_rules_database, chapter_heading, nullif(agency_heading, '') as agency_heading, sections as n_sections,
               nonreserved_sections_at_agency_build from {R}.cfr_chapter_agencies""")

    rows = con.execute(f"select rowid, basis_cite from {R}.agency_structure_checks").fetchall()
    ids = []
    for rid, cite in rows:
        st = cf = None
        for m in RE_USC.finditer(cite or ''):
            x = f'us:usc:{m.group(1)}:{m.group(2)}'
            if x in statutes:
                st = x
                break
        m = RE_CFR_ANY.search(cite or '')
        if m and f'us:cfr:{m.group(1)}:{m.group(2)}' in secs:
            cf = f'us:cfr:{m.group(1)}:{m.group(2)}'
        ids.append((rid, st, cf))
    con.execute("create or replace temp table check_ids (rid bigint, statute_id varchar, cfr_section_id varchar)")
    con.executemany("insert into check_ids values (?, ?, ?)", ids)
    case_read = ' '.join(f"when '{k}' then '{v}'" for k, v in CHECK_READS.items())
    _replace(con, R, 'agency_structure_checks', f"""select c.agency_id, c.field, c.old_value, c.new_value, c.verdict,
               nullif(c.basis_cite, 'none found') as basis_cite_printed, i.statute_id, i.cfr_section_id, c.basis_quote, c.url,
               case when c.lane like 'second check (%' then regexp_extract(c.lane, '^second check \\((.*)\\)$', 1) end as check_source_kind,
               c.rule_test,
               case when c.lane = 'third check (branch rule)' then 'model read + hand fix' else 'model read' end as provenance_kind,
               case c.lane {case_read} else case when c.lane like 'second check%' then '{SECOND_CHECK}' end end as read_id
        from (select rowid as rid, * from {R}.agency_structure_checks) c join check_ids i using (rid) order by c.agency_id, c.field""")
    if _one(con, f"select count(*) from {R}.agency_structure_checks where read_id is null"):
        raise SystemExit('agency_structure_checks: a result has no corresponding read identifier')
    out['agency_structure_checks_ids'] = dict(con.execute(f"""select 'statute_id', count(statute_id) from {R}.agency_structure_checks union all
        select 'cfr_section_id', count(cfr_section_id) from {R}.agency_structure_checks union all
        select 'cite with neither', count(*) from {R}.agency_structure_checks where basis_cite_printed is not null and statute_id is null and cfr_section_id is null""").fetchall())


    con.execute(f"""create or replace table {R}.id_changes (old_id varchar, new_id varchar, id_kind varchar, old_name varchar, why varchar,
                    evidence_text varchar, note varchar, build_number integer)""")
    con.execute(f"""insert into {R}.id_changes select agency_id, merged_into, 'agency', merged_name,
                    'a second id for the same body, merged into the id kept (eCFR id)', source, note, 20 from {R}.agency_merges""")
    con.execute(f"""insert into {R}.id_changes select m, entry_id, 'place_rule', null,
                    'the newer pull of the same provision, folded into the older place rule', null, null, 16
                    from (select entry_id, unnest(merged_entry_ids) as m from {R}.place_rules where merged_entry_ids is not null)""")
    con.execute(f"""insert into {R}.id_changes select former_place_rule_id, designation_id, 'place_rule to designation', null,
                    'a sanctions or export list entry, moved out of place_rules into designations', null, null, 16
                    from {R}.designations where former_place_rule_id is not null""")
    con.execute(f"drop table {R}.agency_merges")

    con.execute(f"create or replace table {R}.id_kinds as select distinct id_kind, why from {R}.id_changes order by id_kind")
    if _one(con, f"select count(*) - count(distinct id_kind) from {R}.id_kinds"):
        raise SystemExit('id_changes: one id kind with two reasons')
    con.execute(f"alter table {R}.id_changes drop column why")


    con.execute(f"""create or replace temp table member_bad as select x from (select unnest(member_places) as x from {R}.places)
                    where case when x like '{PLACE_PREFIX}%' then x else '{PLACE_PREFIX}' || x end not in (select place_id from {R}.places)""")
    if _one(con, 'select count(*) from member_bad'):
        raise SystemExit(f"places.member_places: {con.execute('select list(x) from member_bad').fetchone()[0][:10]} are not places")
    _replace(con, R, 'places', f"""select place_id, name, kind as place_category, place_type, state, managing_agency_id, source as list_source, source_url,
               site_listed as is_site_listed, site_rules as n_site_rules,
               case when len(member_places) > 0 then list_transform(member_places, x -> case when x like '{PLACE_PREFIX}%' then x else '{PLACE_PREFIX}' || x end) end
                   as member_place_ids,
               nps_unit,
               nullif(json_merge_patch(details::json, '{{"place_type":null,"site_listed":null,"site_rules":null,"state":null,"member_places":null,"unit":null,"stub":null,"source":null}}'::json)::varchar, '{{}}')::json as details
        from {R}.places order by place_id""")
    if _one(con, f"select count(*) from {R}.places where details is not null") == 0:
        con.execute(f'alter table {R}.places drop column details')
    _replace(con, R, 'place_aliases', f"""select place_id, alias, alias_kind,
               {ALIAS_SOURCE_SQL}
                   as alias_source from {R}.place_aliases""")


    bad = _one(con, f"""select count(*) from {R}.place_rules where (effective_start is not null and not regexp_matches(effective_start, '^\\d{{4}}(-\\d{{2}}-\\d{{2}})?$'))
                        or (effective_end is not null and not regexp_matches(effective_end, '^\\d{{4}}-\\d{{2}}-\\d{{2}}$'))""")
    if bad:
        raise SystemExit(f'place_rules: {bad} effective dates in a form other than YYYY or YYYY-MM-DD')
    srcs = {(s, l) for s, l in con.execute(f"select distinct source, source_lane from {R}.place_rules").fetchall()}
    if srcs - set(PLACE_RULE_SOURCES):
        raise SystemExit(f'place_rules: sources us/build/reference_columns.py PLACE_RULE_SOURCES does not name: {sorted(srcs - set(PLACE_RULE_SOURCES), key=str)}')
    con.execute("create or replace temp table pr_src (source varchar, source_lane varchar, source_id varchar, fetched_date date)")
    con.executemany("insert into pr_src values (?, ?, ?, ?)", [[s, l, a, d] for (s, l), (a, d) in PLACE_RULE_SOURCES.items()])

    cites = con.execute(f"select distinct cfr_anchor from {R}.place_rules where coalesce(cfr_anchor, '') <> ''").fetchall()
    cmap = []
    for (c,) in cites:
        m = RE_CFR.match(c)
        sid = f'us:cfr:{m.group(1)}:{m.group(2)}' if m else None
        cmap.append((c, sid if sid in secs else None))
    con.execute("create or replace temp table cite_ids (cite varchar, cfr_section_id varchar)")
    con.executemany("insert into cite_ids values (?, ?)", cmap)
    out['place_rule_cites'] = {'printed cites': len(cmap), 'resolved to a CFR section': sum(1 for _, s in cmap if s),
                               'not resolved (parts, subparts, U.S. Code cites)': [c for c, s in cmap if not s][:40]}
    match_issuing_agencies(con, R, 'issuing_agency')
    out['issuing_agencies_not_resolved'] = [r[0] for r in con.execute("select printed from issuer_ids where agency_id is null order by 1").fetchall()]
    patch = ("""case when json_extract(p.details, '$.cols') is null then '{"source":null,"stub":null,"tree_place":null}'
                     when json_extract(p.details, '$.cols.place_name') is not null then '{"source":null,"stub":null,"cols":{"source_lane":null,"place_name":null,"state":null,"agency":null,"cfr_anchor":null}}'
                     else '{"source":null,"stub":null,"tree_place":null,"cols":{"source_lane":null,"state":null,"agency":null,"cfr_anchor":null}}' end""")
    patch2 = """case when json_extract(p.details, '$.cols.cfr_anchor') is not null then '{}' else '{"cfr_cite":null}' end"""
    _replace(con, R, 'place_rules', f"""select p.entry_id as place_rule_id, p.title, p.text, p.source_url, s.source_id, s.fetched_date, p.place_basis,
               nullif(trim(p.place_name), '') as place_name_printed, p.state as state_printed, p.issuing_agency as issuing_agency_printed,
               ia.agency_id as issuing_agency_id, nullif(p.cfr_anchor, '') as cfr_cite_printed, ci.cfr_section_id, p.restriction_type,
               case when length(p.effective_start) = 4 then make_date(p.effective_start::integer, 1, 1) else cast(p.effective_start as date) end
                   as effective_start_date,
               case length(p.effective_start) when 4 then 'year' when 10 then 'day' end as effective_start_date_precision,
               cast(p.effective_end as date) as effective_end_date, p.fingerprint,
               nullif(json_merge_patch(json_merge_patch(p.details::json, ({patch})::json), ({patch2})::json)::varchar, '{{}}')::json as details,
               case when p.source = 'place_types_subentry' then 'official source + model read' else 'official source + script' end as provenance_kind,
               case when p.source = 'place_types_subentry' then '{PLACE_TYPE_READ}' end as read_id,
               case when p.source <> 'place_types_subentry' then 'places-loader' end as load_id
        from {R}.place_rules p join pr_src s on s.source = p.source and s.source_lane is not distinct from p.source_lane
             left join issuer_ids ia on ia.printed = p.issuing_agency left join cite_ids ci on ci.cite = p.cfr_anchor
        order by p.entry_id""")
    _replace(con, R, 'place_rule_places', f"""select entry_id as place_rule_id, place_id, link_basis, matched_text, link_source
        from {R}.place_rule_places order by place_rule_id, place_id""")


    rt = con.execute(f"select restriction_type_id, cfr_id, section_key, level, act_id from {R}.restriction_types").fetchall()
    rmap, unres = [], []
    rt_ids = {r[0] for r in rt}
    for rid, cfr_id, key, level, act in rt:
        node = para = None
        if cfr_id:
            m = re.match(r'^cfr-(\d+)-(.+)$', cfr_id)
            title, rest = m.group(1), m.group(2)
            if key:
                k = re.match(r'^(\d+[A-Za-z]?\.\d+[0-9A-Za-z.\-]*?)((\([^)]*\))*)$', key)
                if k and f'us:cfr:{title}:{k.group(1)}' in secs:
                    node, para = f'us:cfr:{title}:{k.group(1)}', _paragraph(f'us:cfr:{title}:{k.group(1)}', k.group(2))
            if node is None:
                bits = rest.split('-')
                for i in range(len(bits), 0, -1):
                    cand = f"us:cfr:{title}:{'-'.join(bits[:i])}"
                    if cand in secs or cand in parts:
                        node = cand
                        if i < len(bits):
                            para = f"{cand}#{'.'.join(bits[i:])}"
                        break
            if node is None:
                unres.append(cfr_id)
            if para and para not in paras:
                para = None
        gen = f'us:rtype:{act}' if act and level != 'act' else None

        proposed = act if (gen and gen not in rt_ids) or (level == 'act' and act and f'us:rtype:{act}' != rid) else None
        rmap.append((rid, node, para, None if proposed else gen, proposed))
    con.execute("create or replace temp table rt_ids (restriction_type_id varchar, cfr_node_id varchar, paragraph_id varchar, general_restriction_type_id varchar, proposed_act varchar)")
    con.executemany("insert into rt_ids values (?, ?, ?, ?, ?)", rmap)
    out['restriction_types_proposed_acts'] = sum(1 for r in rmap if r[4])
    out['restriction_type_cfr'] = {'cfr ids': sum(1 for r in rt if r[1]), 'resolved': sum(1 for r in rmap if r[1]),
                                   'with a paragraph node': sum(1 for r in rmap if r[2]), 'not resolved': sorted(set(unres))[:40]}
    bad = _one(con, f"select count(*) from rt_ids where general_restriction_type_id not in (select restriction_type_id from {R}.restriction_types)")
    if bad:
        raise SystemExit(f'restriction_types: {bad} general types (act_id) that are not restriction types')
    model_rt = "(json_extract(r.details::json, '$.defs.place_types') is not null)"
    _replace(con, R, 'restriction_types', f"""select r.restriction_type_id, r.name, r.description, r.parent_restriction_type_id, r.level,
               i.general_restriction_type_id, i.cfr_node_id, i.paragraph_id,
               nullif(json_merge_patch(r.details::json, json_object('act_id', null, 'cfr_id', null, 'section_key', null, 'level', null, 'stub', null,
                       'proposed_act', i.proposed_act))::varchar, '{{}}')::json as details,
               case when {model_rt} then 'official source + model read' else 'official source + script' end as provenance_kind,
               case when {model_rt} then '{PLACE_TYPE_READ}' end as read_id,
               case when not {model_rt} then 'places-loader' end as load_id
        from {R}.restriction_types r join rt_ids i using (restriction_type_id) order by r.restriction_type_id""")


    con.execute("create or replace temp table type_methods (source varchar, method varchar, route varchar, description varchar)")
    con.executemany("insert into type_methods values (?, ?, ?, ?)", [[k, *v] for k, v in TYPE_METHODS.items()])
    srcs = {r[0] for r in con.execute(f"select distinct source from {R}.place_rule_types").fetchall()}
    if srcs - set(TYPE_METHODS):
        raise SystemExit(f'place_rule_types: sources TYPE_METHODS does not name: {sorted(srcs - set(TYPE_METHODS))}')
    con.execute(f"""create or replace table {R}.place_rule_type_methods as
                    select method, route, description, case when route = 'ai_read' then '{PLACE_TYPE_READ}' end as read_id from type_methods
                    where source in (select distinct source from {R}.place_rule_types) order by method""")
    haiku = "(t.source = 'places_tree' and json_extract_string(t.attrs, '$.method') like '%haiku%')"
    model_row = f"(t.source = 'place_types_catalogue' or {haiku})"
    _replace(con, R, 'place_rule_types', f"""select t.entry_id as place_rule_id, t.restriction_type_id, m.method, t.evidence,
               case when t.source = 'place_types_catalogue' then json_extract_string(t.attrs, '$.read_source')
                    when {haiku} then 'haiku' end as model,
               json_extract_string(t.attrs, '$.reader') as reader_agreement, json_extract_string(t.attrs, '$.confidence') as confidence,
               nullif(json_merge_patch(t.attrs::json, json_object('layer', null, 'stage', null, 'type_id', null, 'act_id', null, 'read_source', null,
                       'reader', null, 'confidence', null,
                       'entry_id', null, 'read_item', json_extract(t.attrs::json, '$.entry_id')))::varchar, '{{}}')::json as details,
               case when {model_row} then 'official source + model read' else 'official source + script' end as provenance_kind,
               case when t.source = 'place_types_catalogue' then '{PLACE_TYPE_READ}' when {haiku} then '{ORDERS_READ}' end as read_id,
               case when not {model_row} then 'places-loader' end as load_id
        from {R}.place_rule_types t join type_methods m using (source) order by place_rule_id, t.restriction_type_id""")
    con.execute("create or replace temp table activity_methods (source varchar, method varchar, route varchar, description varchar)")
    con.executemany("insert into activity_methods values (?, ?, ?, ?)", [[k, *v] for k, v in ACTIVITY_METHODS.items()])
    srcs = {r[0] for r in con.execute(f"select distinct source from {R}.activity_matches").fetchall()}
    if srcs - set(ACTIVITY_METHODS):
        raise SystemExit(f'activity_matches: sources ACTIVITY_METHODS does not name: {sorted(srcs - set(ACTIVITY_METHODS))}')
    con.execute(f"""create or replace table {R}.activity_match_methods as select method, route, description from activity_methods
                    where source in (select distinct source from {R}.activity_matches) order by method""")
    _replace(con, R, 'activity_matches', f"""select case when a.from_id like 'us:pentry:%' then a.from_id end as place_rule_id,
               case when a.from_id like 'us:rtype:%' then a.from_id end as restriction_type_id, a.activity_id, m.method, a.evidence,
               nullif(json_merge_patch(a.attrs::json, '{{"layer":null,"stage":null}}'::json)::varchar, '{{}}')::json as details,
               case when a.source = 'place_types_catalogue' then 'model read + script' else 'official source + script' end as provenance_kind,
               case when a.source = 'place_types_catalogue' then '{PLACE_TYPE_READ}' end as read_id,
               case when a.source <> 'place_types_catalogue' then 'places-loader' end as load_id
        from {R}.activity_matches a join activity_methods m using (source) order by a.activity_id, a.from_id""")
    if _one(con, f"select count(*) from {R}.activity_matches where place_rule_id is null and restriction_type_id is null"):
        raise SystemExit('activity_matches: a match from something that is neither a place rule nor a restriction type')
    _replace(con, R, 'activities', f"""select activity_id, name, description, activity_group, question, synonyms, merged_from,
               nullif(json_merge_patch(details::json, '{{"group":null,"merged_from":null,"question":null,"synonyms":null,"stub":null}}'::json)::varchar, '{{}}')::json as details
        from {R}.activities order by activity_id""")
    if _one(con, f"select count(*) from {R}.activities where details is not null") == 0:
        con.execute(f'alter table {R}.activities drop column details')


    con.execute(f"""create or replace table {R}.designation_lists as
        select distinct list_code, list as list_name, list_publisher, source_file, source_url, list_page_url, cast(source_published as date) as published_date,
               fetched_date from {R}.designations order by list_code""")
    if _one(con, f"select count(*) - count(distinct list_code) from {R}.designation_lists"):
        raise SystemExit('designation_lists: a list whose list facts differ between its entries')
    bad = _one(con, f"select count(*) from {R}.designations where standard_order is not null and upper(trim(standard_order)) not in ('Y', 'N')")
    if bad:
        raise SystemExit(f'designations.standard_order: {bad} values other than Y or N')
    _replace(con, R, 'designations', f"""select designation_id, list_code, list_entry_id, name, entity_type, first_name, last_name, title, alt_names,
               alt_name_detail::json as alt_name_detail, programs, country_codes, country_names, addresses::json as addresses, nationalities,
               citizenships, dates_of_birth, places_of_birth, identifiers, attributes::json as attributes, vessel_info::json as vessel_info,
               remarks, license_requirement, license_policy,
               case upper(trim(standard_order)) when 'Y' then true when 'N' then false end as is_standard_order,
               federal_register_notice, date_listed as listed_date, date_end as end_date
        from {R}.designations order by designation_id""")
    _replace(con, R, 'designation_entities', f"select * from {R}.designation_entity order by designation_id, entity_id", drop=('designation_entity',))


    live = f"""select place_rule_id as id from {R}.place_rules union all select agency_id from {R}.agencies
               union all select designation_id from {R}.designations"""
    bad = con.execute(f"select list(old_id) from {R}.id_changes where old_id in ({live})").fetchone()[0]
    if bad:
        raise SystemExit(f'id_changes: retired ids that are live ids again: {bad[:10]}')
    links = {
        'agencies.parent_agency_id': f"select parent_agency_id from {R}.agencies where parent_agency_id not in (select agency_id from {R}._ag)",
        'agencies.department_id': f"select department_id from {R}.agencies where department_id not in (select agency_id from {R}._ag)",
        'agency_successors.successor_agency_id': f"select successor_agency_id from {R}.agency_successors where successor_agency_id not in (select agency_id from {R}._ag)",
        'cfr_chapter_agencies.agency_id': f"select agency_id from {R}.cfr_chapter_agencies where agency_id not in (select agency_id from {R}._ag)",
        'places.managing_agency_id': f"select managing_agency_id from {R}.places where managing_agency_id not in (select agency_id from {R}._ag)",
        'place_rules.issuing_agency_id': f"select issuing_agency_id from {R}.place_rules where issuing_agency_id not in (select agency_id from {R}._ag)",
        'place_rule_places.place_id': f"select place_id from {R}.place_rule_places where place_id not in (select place_id from {R}.places)",
        'place_rule_places.place_rule_id': f"select place_rule_id from {R}.place_rule_places where place_rule_id not in (select place_rule_id from {R}.place_rules)",
        'place_rule_types.place_rule_id': f"select place_rule_id from {R}.place_rule_types where place_rule_id not in (select place_rule_id from {R}.place_rules)",
        'place_rule_types.restriction_type_id': f"select restriction_type_id from {R}.place_rule_types where restriction_type_id not in (select restriction_type_id from {R}.restriction_types)",
        'activity_matches.place_rule_id': f"select place_rule_id from {R}.activity_matches where place_rule_id not in (select place_rule_id from {R}.place_rules)",
        'activity_matches.activity_id': f"select activity_id from {R}.activity_matches where activity_id not in (select activity_id from {R}.activities)",
        'id_changes.new_id': f"select new_id from {R}.id_changes where new_id not in ({live})",
    }
    lost = {k: n for k, q in links.items() if (n := _one(con, f'select count(*) from ({q})'))}
    if lost:
        raise SystemExit(f'reference links that lost their target: {lost}')
    con.execute(f'drop table {R}._ag')
    out['seconds'] = round(time.time() - t0, 1)
    return out


def _main_read(con, R, t):
    r = con.execute(f'select read_id from {R}.{t} where read_id is not null group by 1 order by count(*) desc limit 1').fetchone()
    return r[0] if r else None


def _inputs(paths):
    return [{'path': str(Path(p).relative_to(ROOT)) if str(p).startswith(str(ROOT)) else str(p), 'sha256': _sha(p)} for p in paths]


def registries(con, R, num, build_date, staging=None):

    from us.build import local_rules, place_matching, reference, reference_standards
    loads = {
        'places-loader': ('us/build/loaders/places.py',
                          sorted(Path(staging).rglob('*.parquet')) if staging and Path(staging).exists() else []),
        'agency-lists': ('us/build/reference.py', sorted(p for p in reference_input('RC_AGENCY_DIR', 'agencies').glob('*') if p.suffix in ('.csv', '.json'))),
        'place-lists': ('us/build/place_matching.py', sorted(p for p in reference_input('RC_PLACE_LISTS_DIR', 'places').glob('*.csv'))),
        'designation-lists': ('us/build/place_matching.py', sorted(reference_input('RC_DESIGNATIONS_DIR', 'designations').glob('*.parquet'))),
        'standard-lists': ('us/build/reference_standards.py', reference_standards.files()),
    }
    lr_reads = local_rules.reads(Path(staging).parent) if staging else []
    if lr_reads:
        loads[local_rules.LOAD_KEY] = ('us/build/local_rules.py',
                                       sorted(p for p in local_rules.part_dir(Path(staging).parent).rglob('*') if p.is_file()))

    lid = {k: f'{k}-{build_date}' for k in loads}
    con.execute(f"""create or replace table {R}.loads (load_id varchar primary key, script varchar, inputs json, build_number integer)""")
    for k, (script, files) in loads.items():
        con.execute(f'insert into {R}.loads values (?, ?, ?, ?)', [lid[k], script, json.dumps(_inputs(files)), num])
    for t in ('place_rules', 'restriction_types', 'place_rule_types', 'activity_matches'):
        con.execute(f"update {R}.{t} set load_id = ? where load_id = 'places-loader'", [lid['places-loader']])
    if lr_reads:
        for t in ('place_rules', 'activity_matches', 'place_rule_signers', 'place_rule_signer_gaps'):
            if _one(con, f"select count(*) from duckdb_tables() where database_name = '{R}' and table_name = '{t}'"):
                con.execute(f"update {R}.{t} set load_id = ? where load_id = ?", [lid[local_rules.LOAD_KEY], local_rules.LOAD_KEY])
    for t in reference_standards.TABLES:
        if _one(con, f"select count(*) from duckdb_columns() where database_name = '{R}' and table_name = '{t}' and column_name = 'load_id'"):
            con.execute(f"update {R}.{t} set load_id = ? where load_id = 'standard-lists'", [lid['standard-lists']])
    con.execute(f"create or replace table {R}.reads ({', '.join(c + (' varchar[]' if c == 'grade_files' else ' date' if c == 'read_date' else ' varchar') for c in READ_COLUMNS)}, primary key (read_id))")
    used = {}
    for t in ('place_rules', 'restriction_types', 'place_rule_types', 'activity_matches', 'agency_structure_checks') + reference_standards.TABLES:
        for r, n in con.execute(f'select read_id, count(*) from {R}.{t} where read_id is not null group by 1').fetchall():
            used[r] = used.get(r, 0) + n
    for r in READS + reference_standards.READS:
        row = dict(r)
        for f, s in (('prompt_file', 'prompt_sha256'), ('pack_builder', 'pack_builder_sha256'), ('answers_file', 'answers_sha256')):
            row[s] = _sha(reference_standards.resolve(row[f].split(' (')[0])) if row.get(f) and row[f] != 'not recorded' else None
        con.execute(f"insert into {R}.reads values ({', '.join('?' * len(READ_COLUMNS))})", [row.get(c) for c in READ_COLUMNS])
    rcols = READ_COLUMNS
    for r in lr_reads:
        con.execute(f"insert into {R}.reads values ({', '.join('?' * len(rcols))})", [r.get(c) for c in rcols])
    missing = sorted(set(used) - {r['read_id'] for r in READS + reference_standards.READS + lr_reads})
    if missing:
        raise SystemExit(f'read ids with no row in reads: {missing}')

    T = {
        'agencies': ('official source + script + model read + hand fix', 'agency-lists', 'agency-structure-check-2026-11-08', 'Published government registers and directories identify agencies. Governing laws determine their structure.'),
        'agency_aliases': ('official source + script + hand fix', 'agency-lists', None, None),
        'agency_parents': ('official source + script + hand fix', 'agency-lists', None, None),
        'agency_successors': ('official source + hand fix', 'agency-lists', None, 'agency_successors.csv'),
        'cfr_chapter_agencies': ('official source + script', 'agency-lists', None, 'eCFR agencies API; chapter nodes of the rules database'),
        'id_kinds': ('script', 'agency-lists', None, 'us/build/reference_columns.py'),
        'id_changes': ('script', 'agency-lists', None, 'agency_merges.csv; the place rule merges and moves of us/build/place_matching.py'),
        'places': ('official source + script + hand fix', 'place-lists', None, 'the places part plus the official place lists, place_corrections.csv and fws_place_corrections.csv'),
        'place_aliases': ('official source + script', 'place-lists', None, None),
        'place_rule_places': ('official source + script + hand fix', 'place-lists', None, 'place_rule_links.csv holds the reviewed links'),
        'place_rule_type_methods': ('script + model read', 'places-loader', PLACE_TYPE_READ, 'the read route names the place rule type read'),
        'activity_match_methods': ('script', 'places-loader', None, None),
        'activities': ('script', 'places-loader', None, None),
        'designations': ('official source + script', 'designation-lists', None, None),
        'designation_lists': ('official source + script', 'designation-lists', None, None),
        'designation_entities': ('script', 'designation-lists', None, 'matches to federal_enforcement entities'),
    }
    if lr_reads:
        main_read = lr_reads[0]['read_id']
        for t, (k, note) in local_rules.TABLE_SOURCES.items():
            T[t] = (k, local_rules.LOAD_KEY, main_read if 'model read' in k else None, note)
    per_row = {'place_rules', 'restriction_types', 'place_rule_types', 'activity_matches', 'agency_structure_checks', *reference_standards.TABLES}
    con.execute(f"""create or replace table {R}.table_sources (table_name varchar primary key, provenance_kind varchar, load_id varchar, read_id varchar,
                    is_per_row boolean, note varchar)""")
    tables = [r[0] for r in con.execute(f"select table_name from duckdb_tables() where database_name = '{R}' order by 1").fetchall()]
    for t in tables:
        if t in META or t == 'table_sources':
            continue
        if t in per_row:
            kinds = ' + '.join(k for k in ('official source', 'script', 'model read', 'hand fix')
                               if _one(con, f"select count(*) from {R}.{t} where provenance_kind like '%{k}%'"))
            con.execute(f'insert into {R}.table_sources values (?, ?, ?, ?, ?, ?)', [t, kinds, None, _main_read(con, R, t), True,
                        'per row: provenance_kind with read_id or load_id; read_id here is the read behind most model-fed rows'])
        elif t in T:
            k, l, rd, note = T[t]
            con.execute(f'insert into {R}.table_sources values (?, ?, ?, ?, ?, ?)', [t, k, lid.get(l), rd, False, note])
        else:
            raise SystemExit(f'table_sources: {t} has no provenance (us/build/reference_columns.py registries)')

    model_cols = {('agencies', c): [r['read_id'] for r in READS if r['read_id'].startswith('agency-structure')]
                  for c in ('branch', 'branch_basis', 'branch_source', 'oversight_relation', 'oversight_by', 'oversight_source', 'check_status',
                            'check_note', 'branch_rule')}
    for c in ('verdict', 'new_value', 'basis_cite_printed', 'basis_quote', 'url', 'check_source_kind', 'rule_test'):
        model_cols[('agency_structure_checks', c)] = [r['read_id'] for r in READS if r['read_id'].startswith('agency-structure')]
    for c in ('restriction_type_id', 'evidence', 'model', 'reader_agreement', 'confidence', 'details'):
        model_cols[('place_rule_types', c)] = [PLACE_TYPE_READ, ORDERS_READ]
    for t, c in (('place_rules', 'title'), ('place_rules', 'text'), ('restriction_types', 'name'), ('restriction_types', 'description'),
                 ('activity_matches', 'activity_id')):
        model_cols[(t, c)] = [PLACE_TYPE_READ]
    if lr_reads:
        lr_ids = [r['read_id'] for r in lr_reads]
        for t in ('place_rule_readings', 'place_rule_items'):
            if t in tables:
                for (c,) in con.execute(f"select column_name from duckdb_columns() where database_name = '{R}' and table_name = ?", [t]).fetchall():
                    if c not in local_rules.SCRIPT_COLUMNS:
                        model_cols[(t, c)] = lr_ids
        for t, cs in local_rules.SIGNER_MODEL_COLUMNS.items():
            if t in tables:
                sids = sorted({r[0] for r in con.execute(f'select distinct read_id from {R}.{t} where read_id is not null').fetchall()})
                for c in cs:
                    if sids and c in [x for (x,) in con.execute(f"select column_name from duckdb_columns() where database_name = '{R}' and table_name = ?", [t]).fetchall()]:
                        model_cols[(t, c)] = sids
    con.execute(f"""create or replace table {R}.column_sources (table_name varchar, column_name varchar, provenance_kind varchar, read_id varchar,
                    load_id varchar, note varchar)""")
    rows = []
    for t in tables:
        if t in META or t == 'table_sources' or t == 'column_sources':
            continue
        tk, tl = con.execute(f"select provenance_kind, load_id from {R}.table_sources where table_name = ?", [t]).fetchone()
        for (c,) in con.execute(f"select column_name from duckdb_columns() where database_name = '{R}' and table_name = ? order by column_index", [t]).fetchall():
            if c in ('provenance_kind', 'read_id', 'load_id'):
                rows.append([t, c, 'script', None, None, 'set by us/build/reference_columns.py from how the row was made'])
            elif (t, c) in model_cols:
                for rd in model_cols[(t, c)]:
                    rows.append([t, c, 'model read', rd, None, 'per row where read_id is set' if t in per_row else None])
            elif t in per_row:
                rows.append([t, c, tk, None, None, 'per row: the row\'s provenance_kind'])
            else:
                rows.append([t, c, tk, None, tl, None])
    con.executemany(f'insert into {R}.column_sources values (?, ?, ?, ?, ?, ?)', rows)
    con.execute(f"create or replace table {R}.database_notes (key varchar primary key, value varchar)")
    notes = {'stub rows': 'All place, place-rule and restriction-type records describe an identified item.',
             'compatibility views': 'none: agency, agency_alias, agency_parent_link, cfr_chapter_agency, agency_site_entry, agency_hierarchy, '
                                    'agency_merges and designation_entity were removed with the use of the published table names',
             'id map': 'id_changes: every retired id (merged agencies, merged and moved place rules) with the id that replaced it'}
    if lr_reads:
        notes['local place rules'] = ('place_rule_readings holds one reading of each local place rule (park compendia, forest orders, refuge CFR '
                                      'rules, BLM notices, Corps CFR rules, refuge pages and brochures) under the narrow rule: new '
                                      'conduct is only a whole act no CFR section covers; place_rule_counts counts it; federal_crime_counts shows '
                                      'the entries read as new conduct as their own slice; refuge and Corps CFR paragraphs are CFR text the '
                                      'headline already counts (is_cfr_text), a split only (us/build/local_rules.py)')
    con.executemany(f'insert into {R}.database_notes values (?, ?)', list(notes.items()))
    return {'loads': list(lid.values()), 'reads': {r['read_id']: used.get(r['read_id'], 0) for r in READS + reference_standards.READS}}


def create_views(con, schema):


    for name in RETIRED_COMPAT_VIEWS:
        con.execute(f'drop view if exists {schema}.{name}')
    for name, sql in VIEWS.items():
        con.execute(f'create or replace view {schema}.{name} as {sql}')
