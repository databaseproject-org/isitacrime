"""Assemble and check the federal reference database from agency, place and designation records."""


from us.build.resources import reference_input
import csv
import hashlib
import json
import os
import time
from pathlib import Path

from us.build import alias_resolutions, place_matching, reference_columns
from us.build.lib import REFERENCE_DB, STAGING_DIR

ALIAS = 'federal_reference'
HEAD_COLUMNS = ('statutory_head_office', 'statutory_head_short', 'statutory_head_basis', 'statutory_head_source', 'statutory_head_cite_text',
                'executive_schedule_level', 'administrative_head_office', 'administrative_head_short', 'administrative_head_basis',
                'administrative_head_source', 'administrative_head_cite_text', 'head_relation', 'head_kind', 'head_note', 'deputy_office', 'deputy_source')
SUCCESSOR_COLUMNS = ('successor_agency_id', 'successor_basis', 'successor_source', 'successor_note')
STRUCTURE_COLUMNS = ('branch', 'branch_basis', 'branch_source', 'oversight_relation', 'oversight_by', 'oversight_source', 'check_status',
                     'check_note',
                     'branch_rule')
PRESIDENT = 'president-of-the-united-states'
TOP_OFFICES = ('department', 'executive office')
CORRECTABLE = {'short_name', 'name', 'valid_to', 'valid_source', 'description', 'description_source'}
KINDS = ('agency', 'place', 'place_entry', 'restriction_type', 'activity')
INTERNAL_EDGES = {'instance_of', 'matches_activity', 'parent'}
PLACE_KIND = {'National Park Service unit': 'park', 'National Wildlife Refuge': 'refuge', 'National Forest': 'forest', 'State': 'state',
              'National Fish Hatchery': 'hatchery', 'Fish Technology Center': 'fish technology center'}
PLACE_MANAGER = {'nps': 'national-park-service', 'fws': 'fish-and-wildlife-service', 'fs': 'forest-service'}
PLACE_SOURCE = {'nps': 'National Park Service park compendium listings, October 12, 2026',
                'fws': "Refuges with at least one rule, from refuge pages and the Federal Register, October 14, 2026",
                'fs': "National forests with at least one closure order, from Forest Service alerts, October 14, 2026",
                'state': "The 50 states, District of Columbia and five territories, grouping the places in each"}


def attach(con, path=None):

    p = Path(path or REFERENCE_DB)
    have = {r[0] for r in con.execute("select database_name from duckdb_databases()").fetchall()}
    if ALIAS in have or not p.exists():
        return ALIAS in have
    from us.build.lib import refuse_live
    refuse_live(p, 'the reference database')
    con.execute(f"attach '{p}' as {ALIAS} (read_only)")
    return True


def _sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def _lists_naming(a):
    out = []
    if a.get('fr_slug'):
        out.append('Federal Register agency list')
    if a.get('ecfr_slug'):
        out.append('eCFR agency list')
    if a.get('identity_source') not in ('fr', 'ecfr', None, ''):
        out.append('CFR chapter headings (no public list entry)' if a['identity_source'] == 'minted' else f"identity from {a['identity_source']}")
    return '; '.join(out) or 'CFR chapter headings'


def agency_rows():

    fin = json.load(open(reference_input('RC_AGENCY_DIR', 'agencies') / 'agency_table.json'))
    ag = []
    for a in fin['agencies']:
        ag.append({'agency_id': a['agency_id'], 'node_id': f"us:agency:{a['agency_id']}", 'name': a['canonical_name'], 'short_name': a['short_name'] or None,
                   'parent_agency_id': a['parent_agency_id'], 'kind': a['kind'] or None, 'org_type': a['org_type'], 'level': a['level'],
                   'department_id': a['department_id'], 'independent': bool(a['independent']), 'rollup_group': a['group'],
                   'description': a['description'] or None, 'description_source': a['description_source'] or None,
                   'federal_register_slug': a['fr_slug'], 'ecfr_slug': a['ecfr_slug'], 'valid_from': a['valid_from'], 'valid_to': a['valid_to'],
                   'valid_source': a['valid_source'], 'identity_source': a['identity_source'], 'parent_source': a['parent_source'],
                   'chain': list(a['chain']), 'sources': _lists_naming(a),
                   'in_agency_table_build': True, 'cfr_issuer': None})
    aliases = [(k, al, src) for k, d in fin['aliases'].items() for al, src in d.items()]
    hier = [(l['agency'], l['chosen'], l['fr'], l['ecfr'], l['heading'], l['source'], l['kind'], l.get('note') or None) for l in fin['links']]
    add = reference_input('RC_AGENCY_DIR', 'agencies') / 'agency_additions.csv'
    if add.exists():
        have = {a['agency_id'] for a in ag}
        for r in csv.DictReader(open(add)):
            if r['agency_id'] in have:
                raise SystemExit(f"agency_additions.csv adds {r['agency_id']}, which agency_table.json already holds")
            chain = [r['agency_id']]
            p = r['parent_agency_id'] or None
            byid = {a['agency_id']: a for a in ag}
            while p and p in byid and p not in chain:
                chain.append(p)
                p = byid[p]['parent_agency_id']
            ag.append({'agency_id': r['agency_id'], 'node_id': f"us:agency:{r['agency_id']}", 'name': r['name'], 'short_name': r['short_name'] or None,
                       'parent_agency_id': r['parent_agency_id'] or None, 'kind': None, 'org_type': r['org_type'] or None, 'level': len(chain),
                       'department_id': chain[-1] if len(chain) > 1 and byid.get(chain[-1], {}).get('org_type') == 'department' else None,
                       'independent': not r['parent_agency_id'], 'rollup_group': None, 'description': r['description'] or None,
                       'description_source': r['description_source'] or None, 'federal_register_slug': r['federal_register_slug'] or None,
                       'ecfr_slug': r['ecfr_slug'] or None, 'valid_from': None, 'valid_to': r.get('valid_to') or None,
                       'valid_source': r.get('valid_source') or None, 'identity_source': r['identity_source'],
                       'parent_source': r['parent_source'] or None, 'chain': chain, 'sources': r['sources'],
                       'in_agency_table_build': False, 'cfr_issuer': False})
            hier.append((r['agency_id'], r['parent_agency_id'] or None, r['federal_register_parent'] or None, None, None, r['parent_source'] or 'none',
                         'added_from_public_list', None))
            for al in filter(None, r['aliases'].split('|')):
                aliases.append((r['agency_id'], al, r['sources']))


        byid = {a['agency_id']: a for a in ag}
        for a in ag:
            if a['in_agency_table_build']:
                continue
            chain = [a['agency_id']]
            p = a['parent_agency_id']
            while p and p in byid and p not in chain:
                chain.append(p)
                p = byid[p]['parent_agency_id']
            a['chain'], a['level'] = chain, len(chain)
            a['department_id'] = chain[-1] if len(chain) > 1 and byid.get(chain[-1], {}).get('org_type') == 'department' else None
    issuers = {r['agency_id'] for r in fin['chap_rows']} | {x for _, v in fin['ecfr_unused'] for x in v}
    for a in ag:
        if a['cfr_issuer'] is None:
            a['cfr_issuer'] = a['agency_id'] in issuers
    counts = {}
    p = reference_input('RC_AGENCY_DIR', 'agencies') / 'cfr_chapter_build_counts.csv'
    if p.exists():
        for r in csv.DictReader(open(p)):
            counts[(r['title'], r['chapter'], r['part'], r['agency_id'], r['role'])] = r
    chap = []
    for r in fin['chap_rows']:
        k = (r['title'], r['chapter'] or '', r['part'] or '', r['agency_id'], r['role'])
        c = counts.get(k, {})
        chap.append({'title': r['title'], 'chapter': r['chapter'] if r['basis'] != 'subtitle_a' else '', 'subtitle': r['subtitle'] or None, 'part': r['part'] or None,
                     'agency_id': r['agency_id'], 'role': r['role'], 'basis': r['basis'], 'source': r['source'], 'in_rules_database': True,
                     'agency_heading': c.get('agency_heading'),
                     'nonreserved_sections_at_agency_build': int(c['nonreserved_sections']) if c.get('nonreserved_sections') else None,
                     '_agency_build_chapter': r['chapter']})
    for k, v in fin['ecfr_unused']:
        for a in v:
            chap.append({'title': k[0], 'chapter': k[1] or None, 'subtitle': k[2] or None, 'part': k[3] or None, 'agency_id': a, 'role': 'primary',
                         'basis': 'ecfr_reference_not_in_store', 'source': 'eCFR agencies API cfr_references', 'in_rules_database': False,
                         'agency_heading': None, 'nonreserved_sections_at_agency_build': None, '_agency_build_chapter': k[1]})
    byid = {a['agency_id']: a for a in ag}


    merges = []
    p = reference_input('RC_AGENCY_DIR', 'agencies') / 'agency_merges.csv'
    if p.exists():
        for r in csv.DictReader(open(p, encoding='utf-8')):
            dup, keep = r['agency_id'], r['merged_into']
            if dup not in byid or keep not in byid or dup == keep:
                raise SystemExit(f'agency_merges.csv merges {dup} into {keep}; both must be in the agency table')
            for a in ag:
                if a['parent_agency_id'] == dup:
                    a['parent_agency_id'] = keep
            aliases = [(keep if x[0] == dup else x[0], x[1], x[2]) for x in aliases]
            aliases.append((keep, byid[dup]['name'], f'name of the merged id {dup} ({r["source"][:200]})'))
            for al in filter(None, r['aliases'].split('|')):
                aliases.append((keep, al, r['source']))
            hier = [(h[0], keep if h[1] == dup else h[1], *h[2:]) for h in hier if h[0] != dup]
            ag = [a for a in ag if a['agency_id'] != dup]
            merges.append((dup, keep, byid[dup]['name'], r['source'], r.get('note') or None))
        byid = {a['agency_id']: a for a in ag}

    p = reference_input('RC_AGENCY_DIR', 'agencies') / 'agency_corrections.csv'
    if p.exists():
        for r in csv.DictReader(open(p)):
            a = byid.get(r['agency_id'])
            if a is None:
                raise SystemExit(f"agency_corrections.csv names {r['agency_id']}, which the agency table does not hold")
            f = r['field']
            if f == 'alias_remove':
                n = len(aliases)
                aliases = [x for x in aliases if not (x[0] == r['agency_id'] and x[1] == r['old_value'])]
                if len(aliases) == n:
                    raise SystemExit(f"agency_corrections.csv removes alias {r['old_value']!r} of {r['agency_id']}, which it does not have")
            elif f == 'alias_add':
                aliases.append((r['agency_id'], r['new_value'], r['source']))
            elif f in CORRECTABLE:
                if (a[f] or '') != r['old_value']:
                    raise SystemExit(f"agency_corrections.csv expects {r['agency_id']}.{f} = {r['old_value']!r}, found {a[f]!r}")
                a[f] = r['new_value'] or None
            else:
                raise SystemExit(f'agency_corrections.csv cannot change {f}')

    p = reference_input('RC_AGENCY_DIR', 'agencies') / 'agency_parents.csv'
    if p.exists():
        hix = {h[0]: k for k, h in enumerate(hier)}
        for r in csv.DictReader(open(p)):
            a = byid.get(r['agency_id'])
            if a is None:
                raise SystemExit(f"agency_parents.csv names {r['agency_id']}, which the agency table does not hold")
            if (a['parent_agency_id'] or '') != r['old_parent_agency_id']:
                raise SystemExit(f"agency_parents.csv expects {r['agency_id']} under {r['old_parent_agency_id']!r}, found {a['parent_agency_id']!r}")
            if r['parent_agency_id'] and r['parent_agency_id'] not in byid:
                raise SystemExit(f"agency_parents.csv puts {r['agency_id']} under {r['parent_agency_id']}, which the agency table does not hold")
            a['parent_agency_id'] = r['parent_agency_id'] or None
            a['parent_source'] = r['source']
            old = hier[hix[r['agency_id']]] if r['agency_id'] in hix else (r['agency_id'], None, None, None, None, None, None, None)
            row = (r['agency_id'], a['parent_agency_id'], old[2], old[3], old[4], r['source'], r['link_kind'], f"parent was {r['old_parent_agency_id'] or 'none'}")
            if r['agency_id'] in hix:
                hier[hix[r['agency_id']]] = row
            else:
                hier.append(row)


    for a in ag:
        chain, cur = [], a['agency_id']
        while cur:
            if cur in chain:
                raise SystemExit(f"agency parents loop: {' > '.join(chain + [cur])}")
            if cur not in byid:
                raise SystemExit(f"{a['agency_id']}: parent {cur} is not in the agency table")
            chain.append(cur)
            cur = byid[cur]['parent_agency_id']
        a['chain'], a['level'] = chain, len(chain)
        below = [c for c in chain if c != PRESIDENT]
        top = below[-1] if below else None
        a['department_id'] = top if top and byid[top]['org_type'] in TOP_OFFICES else None
        a['independent'] = a['department_id'] is None and a['agency_id'] != PRESIDENT


    for fn, columns in (('agency_heads.csv', HEAD_COLUMNS), ('agency_successors.csv', SUCCESSOR_COLUMNS), ('agency_structure.csv', STRUCTURE_COLUMNS)):
        rows = {}
        p = reference_input('RC_AGENCY_DIR', 'agencies') / fn
        if p.exists():
            for r in csv.DictReader(open(p)):
                if r['agency_id'] in rows:
                    raise SystemExit(f"{fn} lists {r['agency_id']} twice")
                rows[r['agency_id']] = r
            unknown = sorted(set(rows) - set(byid))
            if unknown:
                raise SystemExit(f'{fn} names agencies the agency table does not hold: {unknown[:10]}')
            if fn == 'agency_successors.csv':

                bad = sorted({s for r in rows.values() for s in r['successor_agency_id'].split(';') if s and s not in ('none', 'not checked') and s not in byid})
                if bad:
                    raise SystemExit(f'agency_successors.csv names successors the agency table does not hold: {bad[:10]}')
        for a in ag:
            h = rows.get(a['agency_id'], {})
            for c in columns:
                a[c] = h.get(c) or None
    return ag, aliases, hier, chap, merges


def load_place_rules(fed, R):

    fed.execute(f"""create table {R}.place_rules as
        with d as (select node, max(value) filter (where field = 'effective_start') s, max(value) filter (where field = 'effective_end') e,
                          max(value) filter (where field = 'restriction_type') rt
                   from facts where node like 'us:pentry:%' and field in ('effective_start', 'effective_end', 'restriction_type') and item = '' group by node)
        select n.id as entry_id,
               n.parent as place_id,
               n.label as title, n.text, nullif(n.source_url, '') as source_url,
               coalesce(json_extract_string(n.attrs, '$.source'), case when n.id like 'us:pentry:lr:%' then 'local_rules' end) as source,
               json_extract_string(n.attrs, '$.cols.source_lane') as source_lane, coalesce(json_extract_string(n.attrs, '$.cols.place_name'), json_extract_string(n.attrs, '$.tree_place')) as place_name,
               nullif(coalesce(json_extract_string(n.attrs, '$.cols.state'), ''), '') as state, json_extract_string(n.attrs, '$.cols.agency') as issuing_agency,
               coalesce(json_extract_string(n.attrs, '$.cols.cfr_anchor'), json_extract_string(n.attrs, '$.cfr_cite')) as cfr_anchor,
               d.rt as restriction_type, d.s as effective_start, d.e as effective_end, n.fingerprint,
               coalesce(cast(json_extract_string(n.attrs, '$.stub') as boolean), false) as stub, n.attrs as details
        from nodes n left join d on d.node = n.id where n.kind = 'place_entry' order by n.id""")


def build(fed, path, previous=None, job=None, note=None):


    import duckdb
    t0 = time.time()
    for f in (Path(path), Path(str(path) + '.wal')):
        if f.exists():
            f.unlink()
    ag, aliases, hier, chap, merges = agency_rows()
    fed.execute(f"attach '{path}' as ref_build")
    R = 'ref_build'
    fed.execute(f"""create table {R}.agencies (agency_id varchar primary key, node_id varchar, name varchar, short_name varchar, parent_agency_id varchar,
                    kind varchar, org_type varchar, level integer, department_id varchar, independent boolean, rollup_group varchar, description varchar,
                    description_source varchar, federal_register_slug varchar, ecfr_slug varchar, valid_from varchar, valid_to varchar, valid_source varchar,
                    identity_source varchar, parent_source varchar, chain varchar[], sources varchar, in_agency_table_build boolean,
                    cfr_issuer boolean, {', '.join(c + ' varchar' for c in HEAD_COLUMNS + SUCCESSOR_COLUMNS + STRUCTURE_COLUMNS)})""")
    cols = ['agency_id', 'node_id', 'name', 'short_name', 'parent_agency_id', 'kind', 'org_type', 'level', 'department_id', 'independent', 'rollup_group',
            'description', 'description_source', 'federal_register_slug', 'ecfr_slug', 'valid_from', 'valid_to', 'valid_source', 'identity_source',
            'parent_source', 'chain', 'sources', 'in_agency_table_build', 'cfr_issuer', *HEAD_COLUMNS, *SUCCESSOR_COLUMNS, *STRUCTURE_COLUMNS]
    fed.executemany(f"insert into {R}.agencies values ({', '.join('?' * len(cols))})", [[a[c] for c in cols] for a in ag])
    fed.execute(f"create table {R}.agency_aliases (agency_id varchar, alias varchar, source varchar, primary key (agency_id, alias))")
    seen = set()
    rows = []
    for r in alias_resolutions.agency_aliases(aliases):
        if (r[0], r[1]) not in seen:
            seen.add((r[0], r[1]))
            rows.append(r)
    fed.executemany(f"insert into {R}.agency_aliases values (?, ?, ?)", rows)
    fed.execute(f"""create table {R}.agency_hierarchy (agency_id varchar primary key, parent_agency_id varchar, federal_register_parent varchar,
                    ecfr_parent varchar, cfr_heading_parent varchar, source varchar, link_kind varchar, note varchar)""")
    fed.executemany(f"insert into {R}.agency_hierarchy values (?, ?, ?, ?, ?, ?, ?, ?)", hier)

    fed.execute("""create temp table chap_in as select * from (values (null::varchar, null::varchar, null::varchar, null::varchar, null::varchar, null::varchar,
                   null::varchar, null::varchar, null::boolean, null::varchar, null::integer, null::varchar)) t(title, chapter, subtitle, part, agency_id, role, basis,
                   source, in_rules_database, agency_heading, nonreserved_sections_at_agency_build, agency_build_chapter) where false""")
    fed.executemany("insert into chap_in values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [[c['title'], c['chapter'], c['subtitle'], c['part'], c['agency_id'], c['role'], c['basis'], c['source'], c['in_rules_database'],
                      c['agency_heading'], c['nonreserved_sections_at_agency_build'], c['_agency_build_chapter']] for c in chap])
    fed.execute(f"""create table {R}.cfr_chapter_agencies as
        with e as (select e.src, substr(e.dst, 11) as agency_id, json_extract_string(e.attrs, '$.role') as role, coalesce(json_extract_string(e.attrs, '$.part'), '') as part,
                          c.kind, json_extract_string(c.attrs, '$.title') as title,
                          case when c.kind = 'cfr_subtitle' then '' else json_extract_string(c.attrs, '$.chapter') end as chapter,
                          json_extract_string(c.attrs, '$.heading') as heading, cast(json_extract_string(c.attrs, '$.sections') as integer) as sections
                   from edges e join nodes c on c.id = e.src and c.kind in ('cfr_chapter', 'cfr_subtitle') where e.kind = 'issued_by')
        select i.title, nullif(i.chapter, '') as chapter, i.subtitle, i.part, e.src as chapter_node_id, i.agency_id, i.role, i.basis, i.source,
               i.in_rules_database, e.heading as chapter_heading, i.agency_heading, e.sections, i.nonreserved_sections_at_agency_build
        from chap_in i left join e on i.in_rules_database and e.title = i.title and coalesce(e.chapter, '') = coalesce(i.chapter, '')
             and e.part = coalesce(i.part, '') and e.agency_id = i.agency_id and e.role = i.role
        order by i.in_rules_database desc, i.title, i.chapter, i.part, i.agency_id""")

    checks = reference_input('RC_AGENCY_DIR', 'agencies') / 'agency_structure_checks.csv'
    fed.execute(f"""create table {R}.agency_structure_checks (agency_id varchar, field varchar, old_value varchar, new_value varchar, verdict varchar,
                    basis_cite varchar, basis_quote varchar, url varchar, lane varchar, rule_test varchar, primary key (agency_id, field))""")
    if checks.exists():
        rows = list(csv.DictReader(open(checks, encoding='utf-8')))
        unknown = sorted({r['agency_id'] for r in rows} - {a['agency_id'] for a in ag})
        if unknown:
            raise SystemExit(f'agency_structure_checks.csv names agencies the agency table does not hold: {unknown[:10]}')

        fed.executemany(f"insert into {R}.agency_structure_checks values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        [[r.get(c) or None for c in ('agency_id', 'field', 'old_value', 'new_value', 'verdict', 'basis_cite', 'basis_quote', 'url', 'lane',
                                                     'rule_test')] for r in rows])
    fed.execute(f"create table {R}.agency_merges (agency_id varchar primary key, merged_into varchar, merged_name varchar, source varchar, note varchar)")
    fed.executemany(f"insert into {R}.agency_merges values (?, ?, ?, ?, ?)", merges)

    fed.execute(f"""create table {R}.places as
        select id as place_id, label as name, coalesce(case json_extract_string(attrs, '$.place_type') {' '.join(f"when '{k}' then '{v}'" for k, v in PLACE_KIND.items())} end,
                                                     'other') as kind,
               json_extract_string(attrs, '$.place_type') as place_type, nullif(json_extract_string(attrs, '$.state'), '') as state,
               case split_part(substr(id, 10), '-', 1) {' '.join(f"when '{k}' then '{v}'" for k, v in PLACE_MANAGER.items())} end as managing_agency_id,
               case split_part(substr(id, 10), '-', 1) {' '.join("when '%s' then '%s'" % (k, v.replace("'", "''")) for k, v in PLACE_SOURCE.items())} end as source,
               nullif(source_url, '') as source_url, coalesce(cast(json_extract_string(attrs, '$.site_listed') as boolean), false) as site_listed,
               cast(json_extract_string(attrs, '$.site_rules') as integer) as site_rules,
               coalesce(cast(json_extract(attrs, '$.member_places') as varchar[]), []) as member_places,
               json_extract(attrs, '$.unit') as nps_unit, coalesce(cast(json_extract_string(attrs, '$.stub') as boolean), false) as stub, attrs as details
        from nodes where kind = 'place' order by id""")
    added = reference_input('RC_PLACE_LISTS_DIR', 'places') / 'places_added.csv'
    if added.exists():
        fed.execute(f"""insert into {R}.places select place_id, name, kind, place_type, nullif(state, ''), managing_agency_id, source, source_url, false, 0,
                        []::varchar[], null::json, false, to_json(struct_pack(source := source, added_from_official_list := true))::varchar
                        from read_csv('{added}', all_varchar = true, header = true) where place_id not in (select place_id from {R}.places)""")
    load_place_rules(fed, R)
    fed.execute(f"""create table {R}.restriction_types as
        select id as restriction_type_id, label as name, text as description, parent as parent_restriction_type_id, json_extract_string(attrs, '$.level') as level,
               json_extract_string(attrs, '$.act_id') as act_id, json_extract_string(attrs, '$.cfr_id') as cfr_id, json_extract_string(attrs, '$.section_key') as section_key,
               coalesce(cast(json_extract_string(attrs, '$.stub') as boolean), false) as stub, attrs as details
        from nodes where kind = 'restriction_type' order by id""")
    fed.execute(f"""create table {R}.activities as
        select id as activity_id, label as name, text as description, json_extract_string(attrs, '$.group') as activity_group,
               json_extract_string(attrs, '$.question') as question, string_split(coalesce(json_extract_string(attrs, '$.synonyms'), ''), '|') as synonyms,
               nullif(json_extract_string(attrs, '$.merged_from'), '') as merged_from, coalesce(cast(json_extract_string(attrs, '$.stub') as boolean), false) as stub,
               attrs as details
        from nodes where kind = 'activity' order by id""")
    ref_ids = f"(select id from nodes where kind in ({', '.join(repr(k) for k in KINDS)}))"
    fed.execute(f"""create table {R}.place_rule_types as
        select src as entry_id, dst as restriction_type_id, route, evidence, source, attrs from edges where kind = 'instance_of' and src in {ref_ids} and dst in {ref_ids}""")
    fed.execute(f"""create table {R}.activity_matches as
        select src as from_id, case when src like 'us:rtype:%' then 'restriction_type' else 'place_entry' end as from_kind, dst as activity_id, route, evidence, source, attrs
        from edges where kind = 'matches_activity' and src in {ref_ids} and dst in {ref_ids}""")


    place_info = place_matching.tidy(fed, R)

    shape = reference_columns.finish(fed, R)
    alias_resolutions.check(fed, R)

    from us.build import reference_standards
    std_info = reference_standards.load(fed, R)

    from us.build import local_rules
    lr_info = local_rules.apply_reference(fed, R, STAGING_DIR)

    fed.execute(f"""create table {R}.build_log (build_number integer primary key, built_at timestamp, what_changed varchar, row_counts json, job varchar,
                    seconds double, details json)""")
    fed.execute(f"create table {R}.build_inputs (build_number integer, kind varchar, name varchar, path varchar, n_bytes bigint, sha256 varchar)")
    if previous and Path(previous).exists():
        fed.execute(f"attach '{previous}' as ref_prev (read_only)")
        fed.execute(f"""insert into {R}.build_log select build_number, cast(built_at as timestamp), what_changed, row_counts, job, seconds, details
                        from ref_prev.build_log""")
        for rx, plain in reference_columns.PLAIN_BUILD_NOTES:
            for n, w in fed.execute(f"select build_number, what_changed from {R}.build_log").fetchall():
                if w and rx.search(w):
                    fed.execute(f"update {R}.build_log set what_changed = ? where build_number = ?", [rx.sub(plain, w), n])
        fed.execute(f"insert into {R}.build_inputs select * from ref_prev.build_inputs")
        fed.execute("detach ref_prev")
    num = (fed.execute(f"select max(build_number) from {R}.build_log").fetchone()[0] or 0) + 1
    counts = {t: fed.execute(f'select count(*) from {R}."{t}"').fetchone()[0]
              for (t,) in fed.execute(f"select table_name from duckdb_tables() where database_name = '{R}' and table_name not in {reference_columns.META} order by 1").fetchall()}
    inputs = [('agency_input', p.name, str(p), p.stat().st_size, _sha(p)) for p in sorted(reference_input('RC_AGENCY_DIR', 'agencies').glob('*')) if p.suffix in ('.json', '.csv')]
    if added.exists():
        inputs.append(('place_list_input', added.name, str(added), added.stat().st_size, _sha(added)))
    for p in (reference_input('RC_PLACE_LISTS_DIR', 'places') / f for f in ('place_aliases.csv', 'place_corrections.csv', 'place_units.csv', 'place_unit_aliases.csv',
                                                     'fws_place_corrections.csv', 'fws_place_aliases.csv',
                                                     'place_rule_links.csv')):
        if p.exists():
            inputs.append(('place_list_input', p.name, str(p), p.stat().st_size, _sha(p)))
    for p in sorted(reference_input('RC_DESIGNATIONS_DIR', 'designations').glob('*.parquet')):
        inputs.append(('designation_input', p.name, str(p), p.stat().st_size, _sha(p)))
    for p in reference_standards.files():
        inputs.append(('standards_input', p.name, str(p), p.stat().st_size, _sha(p)))
    if lr_info.get('loaded'):
        for p in sorted(local_rules.part_dir(STAGING_DIR).rglob('*')):
            if p.is_file():
                inputs.append(('local_rules_input', str(p.relative_to(local_rules.part_dir(STAGING_DIR))), str(p), p.stat().st_size, _sha(p)))
    fed.execute(f"insert into {R}.build_log values (?, ?, ?, ?, ?, ?, ?)",
                [num, time.strftime('%Y-%m-%d %H:%M:%S'), note or os.environ.get('RC_REFERENCE_NOTE', 'rebuilt by the assembly command'), json.dumps(counts),
                 job or os.environ.get('RC_JOB', 'the assembly command'), round(time.time() - t0, 1), json.dumps(json.loads(os.environ.get('RC_REFERENCE_DETAILS', '{}')))])
    fed.executemany(f"insert into {R}.build_inputs values (?, ?, ?, ?, ?, ?)", [[num] + list(r) for r in inputs])

    regs = reference_columns.registries(fed, R, num, time.strftime('%Y-%m-%d'), staging=STAGING_DIR / 'places')
    create_reference_views(fed, R)
    fed.execute(f"detach {R}")
    return {'build_number': num, 'rows': counts, 'places': place_info, 'standard_form': shape, 'registries': regs, 'standards': std_info,
            'local_rules': lr_info}


def remove_from_rules(fed):

    ids = f"(select id from nodes where kind in ({', '.join(repr(k) for k in KINDS)}))"
    ne = fed.execute(f"select count(*) from edges where kind in ({', '.join(repr(k) for k in INTERNAL_EDGES)}) and src in {ids} and dst in {ids}").fetchone()[0]
    fed.execute(f"create temp table ref_ids as {ids}")
    fed.execute(f"""create or replace table edges as select * from edges e
                    where not (e.kind in ({', '.join(repr(k) for k in INTERNAL_EDGES)}) and e.src in (select id from ref_ids) and e.dst in (select id from ref_ids))""")
    nn = fed.execute("select count(*) from ref_ids").fetchone()[0]
    fed.execute("create or replace table nodes as select * from nodes where id not in (select id from ref_ids)")
    out = {'nodes_moved': nn, 'edges_moved': ne}


    if fed.execute("select count(*) from duckdb_tables() where table_name = 'moved_place_entries' and temporary").fetchone()[0]:
        moved = '(select entry_id from moved_place_entries)'
        out['facts_of_moved_place_entries'] = fed.execute(f"select count(*) from facts where node in {moved}").fetchone()[0]
        out['edges_of_moved_place_entries'] = fed.execute(f"select count(*) from edges where src in {moved} or dst in {moved}").fetchone()[0]
        fed.execute(f"delete from facts where node in {moved}")
        fed.execute(f"create or replace table edges as select * from edges where src not in {moved} and dst not in {moved}")
    return out


REFERENCE_VIEWS = dict(reference_columns.VIEWS)
OLD_PASS_THROUGH = ['agency', 'agency_alias', 'agency_parent_link', 'cfr_chapter_agency', 'agency_site_entry']
PASS_THROUGH = reference_columns.PASS_THROUGH + OLD_PASS_THROUGH


def create_reference_views(con, schema=ALIAS):

    reference_columns.create_views(con, schema)


def create_views(con):


    for name in PASS_THROUGH:
        con.execute(f'create or replace view {name} as select * from {ALIAS}.{name}')


ENFORCEMENT_VIEWS = {name: f'select * from {ALIAS}.{name}' for name in PASS_THROUGH}
