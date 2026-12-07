"""Move structured facts and their provenance into typed database tables."""


try:
    from us.build.atomic import atomic_write_text, own
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[2]))
    from us.build.atomic import atomic_write_text, own
import argparse
from us.build.resources import connect
import hashlib
import json
import re
import time
from pathlib import Path


HANDED_OFF = {
    'facts': ("field like 'caseload.%' or field in ('enforcement_actions', 'enforcement_charges', 'enforcement_scope') "
              "or field like 'rulings\\_%' escape '\\' or field = 'meta_json'"),
    'nodes': "kind in ('case', 'meta')",
    'edges': "kind = 'construes'",
}


PLACE_ENTRY_VERDICT_FIELDS = ('penalty_statute', 'restricts_conduct', 'penalty', 'mens_rea', 'criminal', 'status', 'confidence',
                              'rule_category', 'operative_verb', 'criminal_exposure', 'restates_nationwide_rule', 'provision_type',
                              'penalty_basis', 'class', 'restates_cfr', 'type_excluded')


PLACE_ENTRY_REFERENCE_FIELDS = {'effective_start': 'effective_start', 'effective_end': 'effective_end', 'restriction_type': 'restriction_type'}


RENAMES = {
    '*': {'statute_node': 'statute_id', 'tier_count': 'n_tiers', 'offense_count': 'n_offenses', 'grade_count': 'n_grades',
          'ladder_count': 'n_ladders', 'enhancement_count': 'n_enhancements', 'step_count': 'n_steps', 'life_term': 'is_life_term',
          'also_willful': 'is_also_willful', 'fine_max_dollars': 'fine_max_usd'},
    'penalty_tiers': {'hand_fixed': 'is_hand_corrected'},
    'penalty_targets': {'target_paragraph': 'target_paragraph_id', 'issued_under': 'issued_under_statute_ids',
                        'officer_definition_node': 'officer_definition_statute_id', 'cfr_chapters': 'chapter_cfr_node_ids'},
    'penalty_limits': {'restates_authorization': 'is_authorization_restated'},
    'penalty_offense_classes': {'life_or_death': 'is_life_or_death', 'no_imprisonment': 'has_no_imprisonment'},
    'penalty_fine_schedules': {'individual_max_dollars': 'individual_max_usd', 'organization_max_dollars': 'organization_max_usd',
                               'individual_max_if_death_dollars': 'individual_max_if_death_usd',
                               'organization_max_if_death_dollars': 'organization_max_if_death_usd'},
    'penalty_scopes': {'member_count': 'n_members', 'read_member_count': 'n_read_members', 'named_apart_count': 'n_named_apart',
                       'note_section': 'note_statute_id'},
    'law_units': {'code_section': 'statute_id', 'code_unit': 'usc_node_id'},
    'grant_unit_checks': {'cfr_part': 'cfr_part_id', 'sections': 'statute_ids', 'date': 'answer_date'},
    'penalty_target_corrections': {'old_value': 'old_target_usc_node_id', 'new_value': 'new_target_usc_node_id'},
    'penalty_chains': {'prohibition_node': 'prohibition_statute_id', 'penalty_node': 'penalty_statute_id'},
    'reads': {'tokens': 'n_tokens'},
    'statute_stub_causes': {'statute': 'statute_id', 'moved_to': 'moved_to_statute_id', 'made_by_build': 'is_made_by_build'},
    'build_inputs': {'bytes': 'n_bytes'},
}


TABLE_RENAMES = {'paragraph_id_map': 'paragraph_id_changes'}

USC_UNIT = r"regexp_matches({c}, ':(subtitle|division|subdivision|ch|subch|part|subpart):')"
SPLITS = {('penalty_targets', 'target_node'): ('target_statute_id', 'target_usc_node_id'),
          ('penalty_scopes', 'scope_node'): ('scope_statute_id', 'scope_usc_node_id')}

DEAD_COLUMNS = {'grant_unit_checks': ['sections_dropped', 'model', 'effort'], 'penalty_targets': ['issued_under_subsection']}

DATE_COLUMNS = {'reads': ['read_date'], 'penalty_limits': ['read_date'], 'grant_unit_checks': ['answer_date']}
PROVENANCE_TERMS = ('official source', 'script', 'model read', 'hand fix')


def _have(db, t):
    return bool(db.execute("select count(*) from duckdb_tables() where database_name = current_database() and table_name = ?",
                           [t]).fetchone()[0])


def _cols(db, t):
    return [r[0] for r in db.execute("select column_name from duckdb_columns() where database_name = current_database() "
                                     "and table_name = ? order by column_index", [t]).fetchall()]


def _n(db, sql):
    return db.execute(sql).fetchone()[0]


def rest_json(attrs, keys):

    lst = '[' + ', '.join("'" + k + "'" for k in keys) + ']'
    return (f"""nullif(to_json(map_from_entries(list_filter(list_transform(json_keys(nullif({attrs}, '')),
               k -> {{'key': k, 'value': json_extract(nullif({attrs}, ''), '$."' || k || '"')}}),
               x -> not list_contains({lst}, x.key))))::varchar, '{{}}')::json""")


def parse(expr, typ):

    if typ == 'VARCHAR':
        return f"nullif({expr}, '')"
    if typ in ('VARCHAR[]', 'DATE[]', 'INTEGER[]'):
        return f"try_cast(json(nullif({expr}, '')) as {typ})"
    if typ == 'JSON':
        return f"json(nullif({expr}, ''))"
    if typ == 'BOOLEAN':
        return f"try_cast(nullif(lower({expr}), '') as BOOLEAN)"
    return f"try_cast(nullif({expr}, '') as {typ})"


def attr(key, src='attrs'):
    return f"json_extract_string(nullif({src}, ''), '$.\"{key}\"')"


def attr_raw(key, src='attrs'):
    return f"json_extract(nullif({src}, ''), '$.\"{key}\"')::varchar"


class Mover:


    def __init__(self, db, reference_alias=None, strict=True):
        self.db, self.ref, self.strict = db, reference_alias, strict
        self.report = {}


    def lost(self, name, source_sql, pairs, allow=None):


        out = {}
        for i, (_, col) in enumerate(pairs):
            out[col] = 0
        if not pairs:
            return out
        sel = ', '.join(f"count(*) filter (where nullif(trim(s.o{i}), '') is not null and t.{col} is null)" for i, (_, col) in enumerate(pairs))
        got = self.db.execute(f"select {sel} from ({source_sql}) s left join {name} t on t.{self.key} = s.k").fetchone()
        for i, (_, col) in enumerate(pairs):
            out[col] = got[i]
        allow = allow or {}
        bad = {c: v for c, v in out.items() if v > allow.get(c, 0)}
        if bad and self.strict:
            raise SystemExit(f'typed_tables: {name}: values lost in the move (present before, NULL after): {bad}')
        return {c: v for c, v in out.items() if v}

    def keys_kept(self, name, source_attrs_sql, mapped):

        lst = '[' + ', '.join("'" + k + "'" for k in mapped) + ']'
        n = _n(self.db, f"""select count(*) from ({source_attrs_sql}) s join {name} t on t.{self.key} = s.k
                            where len(list_filter(json_keys(nullif(s.a, '')), x -> not list_contains({lst}, x)
                                  and not list_contains(coalesce(json_keys(t.details), []), x))) > 0""")
        if n and self.strict:
            raise SystemExit(f'typed_tables: {name}: {n} rows lost attrs keys in the move')
        return n

    def record(self, name, **kw):
        self.report[name] = {**self.report.get(name, {}), **kw}


    def move_nodes(self, kind, name, key, cols, node_cols=(), facts=None, extra_select='', order=None, allow=None, keep_nodes=False):


        db = self.db
        self.key = key
        n_nodes = _n(db, f"select count(*) from nodes where kind = '{kind}'")
        if not n_nodes:
            self.record(name, rows=0, note='no nodes of this kind in this build')
            return 0
        sel = [f"n.id as {key}"]
        sel += [f"{parse('n.' + c, t)} as {new}" for c, new, t in node_cols]
        sel += [f"{parse(attr(k, 'n.attrs') if t not in ('VARCHAR[]', 'DATE[]', 'JSON', 'INTEGER[]') else attr_raw(k, 'n.attrs'), t)} as {new}"
                for k, new, t in cols]
        fjoin = ''
        if facts:
            piv = ', '.join(f"max(value) filter (where field = '{f}') as {re.sub('[^a-z0-9_]', '_', f)}" for f in facts)
            fjoin = (f"left join (select node, {piv}, any_value(source) as f_source, any_value(date) as f_date from facts "
                     f"where field in ({', '.join(repr(f) for f in facts)}) group by node) f on f.node = n.id")
            sel += [f"{parse('f.' + re.sub('[^a-z0-9_]', '_', fld), t)} as {new}" for fld, (new, t) in facts.items()]
        sel += [f"{rest_json('n.attrs', [k for k, _, _ in cols] + ['source'])} as details",
                f"{load_id_sql(attr('source', 'n.attrs'))} as load_id"]
        if extra_select:
            sel.append(extra_select)
        db.execute(f"create or replace table {name} as select {', '.join(sel)} from nodes n {fjoin} where n.kind = '{kind}' "
                   f"order by {order or 'n.id'}")
        n = _n(db, f"select count(*) from {name}")
        if n != n_nodes:
            raise SystemExit(f'typed_tables: {name}: {n} rows for {n_nodes} {kind} nodes')
        pairs = [(attr(k, 'n.attrs') if t not in ('VARCHAR[]', 'DATE[]', 'JSON', 'INTEGER[]') else attr_raw(k, 'n.attrs'), new) for k, new, t in cols]
        pairs += [('n.' + c, new) for c, new, _ in node_cols]
        src = f"select n.id as k, {', '.join(f'{e} as o{i}' for i, (e, _) in enumerate(pairs))} from nodes n where n.kind = '{kind}'"
        lost = self.lost(name, src, pairs, allow)
        if facts:
            fp = [(f"max(value) filter (where field = '{fld}')", new) for fld, (new, _) in facts.items()]
            fsrc = (f"select node as k, {', '.join(f'{e} as o{i}' for i, (e, _) in enumerate(fp))} from facts "
                    f"where field in ({', '.join(repr(f) for f in facts)}) group by node")
            lost.update(self.lost(name, fsrc, fp, allow))
        kept = self.keys_kept(name, f"select id as k, attrs as a from nodes where kind = '{kind}'", [k for k, _, _ in cols] + ['source'])
        self.record(name, rows=n, from_nodes=n_nodes, values_lost=lost, attrs_keys_lost=kept)
        if not keep_nodes:
            db.execute(f"delete from nodes where kind = '{kind}'")
        return n

    def drop_facts(self, where, label):
        n = _n(self.db, f"select count(*) from facts where {where}")
        self.db.execute(f"delete from facts where {where}")
        self.report.setdefault('facts_removed', {})[label] = n
        return n

    def drop_edges(self, where, label):
        n = _n(self.db, f"select count(*) from edges where {where}")
        self.db.execute(f"delete from edges where {where}")
        self.report.setdefault('edges_removed', {})[label] = n
        return n


def load_id_sql(source_expr):


    return f"loads_id({source_expr})"


def _slug(s):
    return re.sub(r'[^a-z0-9]+', '-', (s or '').lower()).strip('-')


def load_id(source):


    if source is None or source == '':
        return None
    m = re.search(r'(?:^|[. (])loaders\.([a-z_]+)', source)
    d = re.search(r'(\d{4}-\d{2}-\d{2})', source)
    what = m.group(1) if m else re.sub(r'\d{4}-\d{2}-\d{2}', '', source.split('(')[0])
    what = re.sub(r'^(pipeline|layer|rule|model):', '', what)
    what = _slug(what.replace('_', ' '))[:60] or 'unnamed'
    return f"{what}-{d.group(1)}" if d else what


def build_load_map(db, staging_dates=None):


    texts = set()
    for sql in ("select distinct source from facts", "select distinct source from edges",
                f"select distinct {attr('source')} from nodes"):
        try:
            texts |= {r[0] for r in db.execute(sql).fetchall() if r[0]}
        except Exception:
            pass
    rows = []
    for t in sorted(texts):
        lid = load_id(t)
        if not re.search(r'\d{4}-\d{2}-\d{2}$', lid or ''):
            part = (lid or '').replace('-', '_')
            d = (staging_dates or {}).get(part)
            if d:
                lid = f'{lid}-{d}'
        rows.append((t, lid))
    db.execute("create or replace temp table load_map (source_text varchar primary key, load_id varchar)")
    if rows:
        db.executemany("insert into load_map values (?, ?)", rows)
    db.execute("create or replace temp macro loads_id(s) as (select any_value(load_id) from load_map where source_text = s)")
    return len(rows)


def hand_off(m):

    db = m.db
    m.drop_facts(HANDED_OFF['facts'], 'case law and caseload facts (enforcement)')
    m.drop_edges(HANDED_OFF['edges'], 'construes (enforcement)')
    n = _n(db, f"select count(*) from nodes where {HANDED_OFF['nodes']}")
    db.execute(f"delete from nodes where {HANDED_OFF['nodes']}")
    m.record('handed_off', case_and_meta_nodes=n)


def _chapter_key(m):
    cols = {r[0] for r in m.db.execute(f"select column_name from duckdb_columns() where database_name = '{m.ref}' and table_name = 'cfr_chapter_agencies'").fetchall()}
    return 'cfr_node_id' if 'cfr_node_id' in cols else 'chapter_node_id'


def _ref_key(m):
    cols = {r[0] for r in m.db.execute(f"select column_name from duckdb_columns() where database_name = '{m.ref}' and table_name = 'place_rules'").fetchall()}
    return 'place_rule_id' if 'place_rule_id' in cols else 'entry_id'


def place_entries(m):


    db = m.db
    if m.ref:
        par = {}
        rc = {r[0] for r in db.execute(f"select column_name from duckdb_columns() where database_name = '{m.ref}' and table_name = 'place_rules'").fetchall()}
        for f, col in PLACE_ENTRY_REFERENCE_FIELDS.items():
            if f'{col}_date' in rc:
                prec = f"p.{col}_date_precision" if f'{col}_date_precision' in rc else "'day'"
                val = f"case {prec} when 'year' then strftime(p.{col}_date, '%Y') when 'month' then strftime(p.{col}_date, '%Y-%m') else strftime(p.{col}_date, '%Y-%m-%d') end"
            else:
                val = f"p.{col}::varchar"
            par[f] = _n(db, f"""select count(*) from facts x left join {m.ref}.place_rules p on p.{_ref_key(m)} = x.node
                                where x.field = '{f}' and x.node like 'us:pentry:%' and (p.{_ref_key(m)} is null or {val} is distinct from x.value)""")
        m.record('place_entry_reference_parity', differences=par)
        if any(par.values()) and m.strict:
            raise SystemExit(f'typed_tables: place-entry facts differ from the reference database: {par}')
        m.drop_facts(f"node like 'us:pentry:%' and field in ({', '.join(repr(f) for f in PLACE_ENTRY_REFERENCE_FIELDS)})",
                     'place-entry dates and restriction types (held by reference.place_rules)')
    m.drop_facts(f"node like 'us:pentry:%' and field in ({', '.join(repr(f) for f in PLACE_ENTRY_VERDICT_FIELDS)})",
                 'place-entry verdict fields of 10/12/26 (archived)')


    for name, pre, col in (('place_rule_sections', 'us:pentry:', 'place_rule_id'), ('restriction_type_sections', 'us:rtype:', 'restriction_type_id')):
        m.key = col
        n_e = _n(db, f"select count(*) from edges where kind = 'implements' and starts_with(src, '{pre}')")
        db.execute(f"""create or replace table {name} as
            select src as {col}, dst as cfr_section_id, route as link_route, nullif(evidence, '') as cite_printed,
                   {attr('column', 'e.attrs')} as source_column, {rest_json('e.attrs', ['column'])} as details,
                   loads_id(e.source) as load_id
            from edges e where kind = 'implements' and starts_with(src, '{pre}') order by src, dst""")
        n = _n(db, f"select count(*) from {name}")
        if n != n_e:
            raise SystemExit(f'typed_tables: {name}: {n} rows for {n_e} edges')
        m.record(name, rows=n, from_edges=n_e)
    left = _n(db, "select count(*) from edges where kind = 'implements' and not (starts_with(src, 'us:pentry:') or starts_with(src, 'us:rtype:'))")
    if left:
        raise SystemExit(f'typed_tables: {left} implements edges from neither a place rule nor a restriction type')
    m.drop_edges("kind = 'implements'", 'implements (place_rule_sections, restriction_type_sections)')


def section_agencies(m):


    db = m.db
    n_f = _n(db, "select count(*) from facts where field = 'agency_id'")
    if not n_f:
        return
    db.execute(r"""create or replace table section_agencies as
        select a.node as cfr_node_id, a.value as agency_id,
               regexp_replace(b.value, ';\s*co-issuers:.*$', '') as basis,
               case when b.value like '%co-issuers:%' then list_transform(string_split(regexp_extract(b.value, 'co-issuers:\s*(.*)$', 1), ','), x -> trim(x)) end as co_issuer_agency_ids,
               try_cast(a.date as date) as set_date, loads_id(a.source) as load_id
        from facts a left join facts b on b.node = a.node and b.field = 'agency_id_basis' and b.item = ''
        where a.field = 'agency_id' and a.item = '' order by a.node""")
    n = _n(db, "select count(*) from section_agencies")

    back = _n(db, r"""select count(*) from facts b join section_agencies s on s.cfr_node_id = b.node
                      where b.field = 'agency_id_basis' and b.value is distinct from
                            s.basis || coalesce('; co-issuers: ' || array_to_string(s.co_issuer_agency_ids, ', '), '')""")
    m.record('section_agencies', rows=n, from_facts=n_f, basis_text_not_rebuilt=back)
    if (n != n_f or back) and m.strict:
        raise SystemExit(f'typed_tables: section_agencies: {n} rows for {n_f} facts, {back} basis texts not rebuilt')


    sec = _n(db, """select count(*) from edges e join nodes n on n.id = e.src and n.kind not in ('cfr_chapter', 'cfr_subtitle')
                    left join section_agencies s on s.cfr_node_id = e.src
                    where e.kind = 'issued_by' and (s.agency_id is distinct from substr(e.dst, 11)
                      or coalesce(list_sort(try_cast(json_extract(nullif(e.attrs, ''), '$.co_issuers') as varchar[])), []) <> coalesce(list_sort(s.co_issuer_agency_ids), []))""")
    m.record('issued_by_parity', section_edges_differing_from_section_agencies=sec)
    if m.ref:
        miss = _n(db, f"""select count(*) from (select distinct e.src, substr(e.dst, 11) a from edges e join nodes n on n.id = e.src
                                                and n.kind in ('cfr_chapter', 'cfr_subtitle') where e.kind = 'issued_by') e
                          where not exists (select 1 from {m.ref}.cfr_chapter_agencies c where c.{_chapter_key(m)} = e.src and c.agency_id = e.a)""")
        m.record('issued_by_parity', chapter_pairs_missing_from_reference=miss)
        if (miss or sec) and m.strict:
            raise SystemExit(f'typed_tables: issued_by: {miss} chapter pairs not in the reference, {sec} section edges differ from section_agencies')
        m.drop_edges("kind = 'issued_by'", 'issued_by (sections: section_agencies; chapters: reference cfr_chapter_agencies)')
    m.drop_facts("field in ('agency_id', 'agency_id_basis')", 'agency_id facts (section_agencies)')


FR_ATTRS = [('volume', 'volume', 'INTEGER'), ('page', 'page', 'VARCHAR'), ('date', 'cite_date', 'DATE'),
            ('cites_printed', 'cites_printed', 'VARCHAR[]'), ('notes', 'n_notes', 'INTEGER'),
            ('sections_linked', 'n_sections_linked', 'INTEGER'), ('lookup', 'cfr_history_lookup_note', 'VARCHAR')]
FR_FACTS = {'fr.lookup_status': ('lookup_status', 'VARCHAR'), 'fr.lookup_reason': ('lookup_reason', 'VARCHAR'),
            'fr.document_number': ('document_number', 'VARCHAR'), 'fr.title': ('title', 'VARCHAR'), 'fr.doc_type': ('doc_type', 'VARCHAR'),
            'fr.agency_id': ('agency_ids', 'VARCHAR[]'), 'fr.publication_date': ('publication_date', 'DATE'),
            'fr.effective_date': ('effective_date', 'DATE'), 'fr.start_page': ('start_page', 'INTEGER'), 'fr.end_page': ('end_page', 'INTEGER'),
            'fr.citation': ('citation', 'VARCHAR'), 'fr.rin': ('rins', 'VARCHAR[]'), 'fr.docket_ids': ('docket_ids', 'VARCHAR[]'),
            'fr.proposed_rule_id': ('proposed_rule_document_numbers', 'VARCHAR[]'), 'fr.proposed_rule_dates': ('proposed_rule_dates', 'DATE[]'),
            'fr.match_basis': ('match_basis', 'VARCHAR'), 'fr.confidence': ('lookup_confidence', 'VARCHAR'), 'fr.html_url': ('html_url', 'VARCHAR'),
            'fr.json_url': ('json_url', 'VARCHAR'), 'fr.cfr_references': ('cfr_references', 'JSON'), 'fr.split_documents': ('split_documents', 'JSON')}


def fr_documents(m):


    db = m.db
    ev = ("left join (select node, loads_id(any_value(source)) as lookup_load_id, try_cast(any_value(date) as date) as lookup_fetched_date, "
          "max(evidence) filter (where field not in ('fr.lookup_reason', 'fr.split_documents', 'fr.lookup_status')) as lookup_evidence, "
          "max(evidence) filter (where field = 'fr.lookup_reason') as lookup_reason_evidence, "
          "max(evidence) filter (where field = 'fr.split_documents') as split_documents_evidence "
          "from facts where starts_with(field, 'fr.') group by node) fe on fe.node = n.id")
    n = m.move_nodes('fr_document', 'fr_documents', 'fr_document_id', FR_ATTRS, facts=FR_FACTS, keep_nodes=True)
    if not n:
        return
    db.execute(f"create or replace table fr_documents as select t.*, fe.* exclude (node) from fr_documents t "
               f"{ev.replace('n.id', 't.fr_document_id')} order by t.fr_document_id")

    bad = _n(db, """select count(*) from facts f join fr_documents d on d.fr_document_id = f.node where starts_with(f.field, 'fr.')
                    and coalesce(f.evidence, '') <> coalesce(case f.field when 'fr.lookup_reason' then d.lookup_reason_evidence
                                                                when 'fr.split_documents' then d.split_documents_evidence
                                                                when 'fr.lookup_status' then f.evidence else d.lookup_evidence end, '')""")
    m.record('fr_documents', fact_evidence_not_rebuilt=bad)
    if bad and m.strict:
        raise SystemExit(f'typed_tables: fr_documents: {bad} facts whose evidence the table does not hold')
    left = _n(db, f"select count(*) from facts where starts_with(field, 'fr.') and field not in ({', '.join(repr(f) for f in FR_FACTS)})")
    if left:
        raise SystemExit(f'typed_tables: fr_documents: {left} fr.* facts in fields the table does not hold')
    m.drop_facts("starts_with(field, 'fr.')", 'fr.* facts (fr_documents)')
    db.execute("delete from nodes where kind = 'fr_document'")


CHANGE_ATTRS = [('node_level', 'node_level', 'VARCHAR'), ('verb', 'verb', 'VARCHAR'), ('printed_verb', 'verb_printed', 'VARCHAR'),
                ('date', 'change_date', 'DATE'), ('date_printed', 'date_printed', 'VARCHAR'), ('position', 'position', 'INTEGER'),
                ('note_seq', 'note_seq', 'INTEGER'), ('note_level', 'note_level', 'VARCHAR'), ('note_owner', 'note_owner_printed', 'VARCHAR'),
                ('inherited_from', 'inherited_from_cfr_node_id', 'VARCHAR'), ('section_state', 'section_state', 'VARCHAR'),
                ('parse', 'parse', 'VARCHAR'), ('cite', 'cite_printed', 'VARCHAR'), ('confidence', 'confidence', 'VARCHAR'),
                ('correction_outcome', 'correction_outcome', 'VARCHAR'), ('correction_basis', 'correction_basis', 'VARCHAR'),
                ('checks', 'checks', 'VARCHAR[]'), ('source', 'record', 'VARCHAR'), ('from_range', 'is_from_lsa_range', 'BOOLEAN'),
                ('in_history', 'in_source_notes', 'BOOLEAN'), ('doc_confidence', 'lsa_document_confidence', 'VARCHAR'),
                ('entries', 'lsa_entries', 'JSON'), ('corrected', 'corrected', 'JSON')]


def cfr_section_changes(m):


    db = m.db
    where = "kind in ('enacted_by', 'amended_by') and starts_with(dst, 'us:fr:')"
    n_e = _n(db, f"select count(*) from edges where {where}")
    if not n_e:
        return
    sel = ', '.join(f"{parse(attr(k, 'e.attrs') if t not in ('VARCHAR[]', 'JSON') else attr_raw(k, 'e.attrs'), t)} as {c}" for k, c, t in CHANGE_ATTRS)
    db.execute(f"""create or replace table cfr_section_changes as
        select e.src as cfr_node_id, e.dst as fr_document_id, e.kind as change_role, e.route as link_route, {sel},
               {rest_json('e.attrs', [k for k, _, _ in CHANGE_ATTRS])} as details, loads_id(e.source) as load_id,
               nullif(e.evidence, '') as evidence
        from edges e where {where} order by e.src, e.dst, e.kind""")
    n = _n(db, "select count(*) from cfr_section_changes")
    if n != n_e:
        raise SystemExit(f'typed_tables: cfr_section_changes: {n} rows for {n_e} edges')

    lost = {}
    for k, c, t in CHANGE_ATTRS:
        ex = attr(k, 'attrs') if t not in ('VARCHAR[]', 'JSON') else attr_raw(k, 'attrs')
        a = _n(db, f"select count(*) from edges where {where} and nullif(trim({ex}), '') is not null")
        b = _n(db, f"select count({c}) from cfr_section_changes")
        if a != b:
            lost[c] = a - b
    keys = '[' + ', '.join("'" + k + "'" for k, _, _ in CHANGE_ATTRS) + ']'
    keys_in = _n(db, f"select sum(len(list_filter(json_keys(nullif(attrs, '')), x -> not list_contains({keys}, x)))) from edges where {where}")
    keys_out = _n(db, "select sum(len(json_keys(details))) from cfr_section_changes")
    m.record('cfr_section_changes', rows=n, from_edges=n_e, values_lost=lost, attrs_keys_in_details=[keys_in, keys_out])
    if (lost or (keys_in or 0) != (keys_out or 0)) and m.strict:
        raise SystemExit(f'typed_tables: cfr_section_changes lost values {lost} or attrs keys {keys_in} vs {keys_out}')
    m.drop_edges(where, 'CFR to Federal Register links (cfr_section_changes)')


def cfr_amendment_dates(m):


    db = m.db
    where = "field in ('ecfr.amendment_date', 'ecfr.baseline_amendment_date', 'ecfr.removed_date')"
    n_f = _n(db, f"select count(*) from facts where {where}")
    if not n_f:
        return
    left = _n(db, f"select count(*) from facts where starts_with(field, 'ecfr.') and not ({where})")
    if left:
        raise SystemExit(f'typed_tables: {left} ecfr.* facts in fields cfr_amendment_dates does not hold')
    ev = lambda k: f"json_extract_string(evidence, '$.{k}')"
    db.execute(f"""create or replace table cfr_amendment_dates as
        select node as cfr_node_id,
               case field when 'ecfr.amendment_date' then 'amended' when 'ecfr.baseline_amendment_date' then 'last change before the record'
                          when 'ecfr.removed_date' then 'removed' end as date_kind,
               try_cast(value as date) as change_date, try_cast(nullif(item, '') as integer) as seq,
               try_cast({ev('substantive')} as boolean) as is_substantive, try_cast({ev('removed')} as boolean) as is_removed,
               try_cast(json_extract(evidence, '$.issue_dates') as date[]) as issue_dates, {ev('fr_match')} as fr_match,
               {ev('identifier')} as ecfr_identifier, {ev('name')} as ecfr_name,
               {rest_json('evidence', ['identifier', 'name', 'substantive', 'removed', 'issue_dates', 'fr_match'])} as details,
               try_cast(date as date) as fetched_date, loads_id(source) as load_id
        from facts where {where} order by node, change_date, field""")
    n = _n(db, "select count(*) from cfr_amendment_dates")
    lost = _n(db, f"""select count(*) from facts where {where} and (try_cast(value as date) is null
                      or (json_extract(evidence, '$.issue_dates') is not null and try_cast(json_extract(evidence, '$.issue_dates') as date[]) is null))""")
    m.record('cfr_amendment_dates', rows=n, from_facts=n_f, values_lost=lost)
    if (n != n_f or lost) and m.strict:
        raise SystemExit(f'typed_tables: cfr_amendment_dates: rows {n}/{n_f}, lost {lost}')
    m.drop_facts(where, 'ecfr.* facts (cfr_amendment_dates)')


ACT_ATTRS = [('law_kind', 'law_kind_detail', 'VARCHAR'), ('congress', 'congress_number', 'INTEGER'), ('number', 'law_number', 'INTEGER'),
             ('chapter', 'chapter', 'VARCHAR'), ('date', 'enacted_date', 'DATE'), ('stat_cite', 'statutes_at_large_cite', 'VARCHAR'),
             ('stat_cites', 'statutes_at_large_cites', 'VARCHAR[]'), ('govinfo', 'govinfo_link', 'VARCHAR'),
             ('sections_with_credit', 'n_sections_with_credit', 'INTEGER'), ('amendment_notes', 'n_amendment_notes', 'INTEGER')]
AMEND_ATTRS = [('law_section', 'law_section_printed', 'VARCHAR'), ('law_sections', 'law_sections_printed', 'VARCHAR[]'),
               ('change', 'change', 'VARCHAR'), ('designation', 'designation', 'VARCHAR'), ('section', 'statute_id', 'VARCHAR'),
               ('substituted', 'substituted', 'JSON'), ('inserted', 'inserted', 'JSON'), ('struck_out', 'struck_out', 'JSON'),
               ('unit_unresolved', 'unit_unresolved', 'VARCHAR'), ('range', 'range_printed', 'VARCHAR')]


def acts(m):


    db = m.db
    if not _n(db, "select count(*) from nodes where kind = 'public_law'"):
        return
    law = "(starts_with(dst, 'us:pl:') or starts_with(dst, 'us:act:'))"
    db.execute(f"""create or replace temp table law_link_counts as
        select dst as law_id, count(distinct src) filter (where kind = 'enacted_by') as n_sections_enacted,
               count(distinct src) filter (where kind = 'amended_by') as n_sections_amended,
               count(*) filter (where kind = 'amended_by') as n_amendment_links
        from edges where kind in ('enacted_by', 'amended_by') and {law} group by dst""")
    m.move_nodes('public_law', 'acts', 'law_id', ACT_ATTRS, node_cols=[('label', 'label', 'VARCHAR')],
                 extra_select="case when starts_with(n.id, 'us:pl:') then 'public law' else 'session law' end as law_kind")
    db.execute("""create or replace table acts as select a.*, coalesce(c.n_sections_enacted, 0) as n_sections_enacted,
                  coalesce(c.n_sections_amended, 0) as n_sections_amended, coalesce(c.n_amendment_links, 0) as n_amendment_links
                  from acts a left join law_link_counts c using (law_id) order by law_id""")


    if _have(db, 'law_units'):
        sc = f"kind in ('enacted_by', 'amended_by') and route = 'source_credit' and {law}"
        miss = _n(db, f"""select count(*) from (select distinct src, dst from edges where {sc}) e
                          where not exists (select 1 from law_units u where u.law_id = e.dst and (u.code_section = e.src or u.code_unit = e.src))""")
        miss_sec = _n(db, f"""select count(*) from (select distinct e.src, e.dst, unnest(cast(json_extract(e.attrs, '$.law_sections') as varchar[])) ls
                              from edges e where {sc}) e
                              where not exists (select 1 from law_units u where u.law_id = e.dst and (u.code_section = e.src or u.code_unit = e.src)
                                                and (u.unit_printed = e.ls or e.ls like u.unit_printed || '%' or u.unit_printed like e.ls || '%'))""")
        other = _n(db, f"select count(*) from edges where {sc} and len(list_filter(json_keys(nullif(attrs, '')), x -> x <> 'law_sections')) > 0")
        m.record('source_credit_links_in_law_units', pairs_missing=miss, law_sections_missing=miss_sec, other_attrs=other)
        if (miss or other) and m.strict:
            raise SystemExit(f'typed_tables: source-credit links not in law_units: {miss} pairs, {other} rows with other attrs')
        m.drop_edges(sc, 'U.S. Code source credits (law_units holds them)')
    an = f"kind = 'amended_by' and route = 'amendment_note' and {law}"
    n_e = _n(db, f"select count(*) from edges where {an}")
    sel = ', '.join(f"{parse(attr(k, 'e.attrs') if t not in ('VARCHAR[]', 'JSON') else attr_raw(k, 'e.attrs'), t)} as {c}"
                    for k, c, t in AMEND_ATTRS if c != 'statute_id')
    db.execute(f"""create or replace table usc_amendments as
        select coalesce({attr('section', 'e.attrs')}, e.src) as statute_id, case when e.src like '%#%' then e.src end as paragraph_id,
               e.dst as law_id, {sel}, {rest_json('e.attrs', [k for k, _, _ in AMEND_ATTRS])} as details,
               nullif(e.evidence, '') as evidence, loads_id(e.source) as load_id
        from edges e where {an} order by 1, 2, 3""")
    n = _n(db, "select count(*) from usc_amendments")
    bad_sec = _n(db, "select count(*) from usc_amendments where paragraph_id is not null and not starts_with(paragraph_id, statute_id || '#')")
    m.record('usc_amendments', rows=n, from_edges=n_e, paragraph_not_in_section=bad_sec)
    if n != n_e:
        raise SystemExit(f'typed_tables: usc_amendments: {n} rows for {n_e} edges')
    m.drop_edges(an, 'U.S. Code amendment notes (usc_amendments)')
    left = _n(db, f"select count(*) from edges where {law}")
    if left:
        raise SystemExit(f'typed_tables: {left} edges still point at a law')


RV_ATTRS = [('valid_from', 'valid_from_date', 'DATE'), ('valid_to', 'valid_to_date', 'DATE'), ('valid_from_is_lower_bound', 'is_valid_from_lower_bound', 'BOOLEAN'),
            ('edition_year', 'edition_year', 'INTEGER'), ('editions_merged', 'editions_merged', 'INTEGER[]'),
            ('fetched_for_date', 'fetched_for_date', 'DATE'), ('note', 'note', 'VARCHAR'), ('rule_node_id', 'cfr_section_id', 'VARCHAR')]


def rule_versions(m):

    db = m.db
    if not _n(db, "select count(*) from nodes where kind = 'rule_version'"):
        return
    par = _n(db, f"""select count(*) from nodes n left join edges e on e.src = n.id and e.kind = 'version_of'
                     where n.kind = 'rule_version' and (e.dst is distinct from {attr('rule_node_id', 'n.attrs')} or n.parent is distinct from e.dst
                       or {attr('valid_from', 'e.attrs')} is distinct from {attr('valid_from', 'n.attrs')}
                       or {attr('valid_to', 'e.attrs')} is distinct from {attr('valid_to', 'n.attrs')}
                       or n.fingerprint is distinct from {attr('text_fingerprint', 'n.attrs')})""")
    m.record('rule_versions_parity', edge_parent_or_fingerprint_differences=par)
    if par and m.strict:
        raise SystemExit(f'typed_tables: rule_versions: {par} versions whose edge, parent or fingerprint disagree')


    m.move_nodes('rule_version', 'rule_versions', 'rule_version_id', RV_ATTRS + [('source', 'text_source', 'VARCHAR'), ('text_fingerprint', 'fingerprint_of_text', 'VARCHAR')],
                 keep_nodes=True)
    db.execute("""create or replace table rule_versions as select r.* exclude (fingerprint_of_text, load_id),
                  e.load_id from rule_versions r left join (select src, loads_id(any_value(source)) load_id from edges where kind = 'version_of' group by src) e
                  on e.src = r.rule_version_id order by r.cfr_section_id, r.valid_from_date""")
    db.execute("""update nodes set attrs = json_object('source', e.src_text)::varchar
                  from (select src, any_value(source) as src_text from edges where kind = 'version_of' group by src) e
                  where nodes.kind = 'rule_version' and nodes.id = e.src""")
    m.drop_edges("kind = 'version_of'", 'version_of (rule_versions; the node parent holds the section)')


STD_ATTRS = [('publisher', 'publisher', 'VARCHAR'), ('publisher_as_listed', 'publisher_printed', 'VARCHAR'), ('edition', 'edition', 'VARCHAR'),
             ('year', 'year', 'INTEGER'), ('free_copy', 'free_access', 'VARCHAR'), ('free_copy_source', 'free_access_source', 'VARCHAR'),
             ('obtain_from', 'obtain_from', 'VARCHAR'), ('found_in', 'found_in', 'VARCHAR'), ('part_level_only', 'is_part_level_only', 'BOOLEAN'),
             ('incorporating_sections', 'incorporating_sections_printed', 'VARCHAR[]')]
STD_FACTS = {'ibr_publisher': ('ibr_publisher', 'VARCHAR'), 'ibr_free_copy': ('ibr_free_access', 'VARCHAR'), 'ibr_year': ('ibr_year', 'INTEGER'),
             'ibr_edition': ('ibr_edition', 'VARCHAR')}


def incorporated_standards(m):


    db = m.db
    if not _n(db, "select count(*) from nodes where kind = 'standard'"):
        return

    m.move_nodes('standard', 'incorporated_standards', 'standard_id', STD_ATTRS, facts=STD_FACTS,
                 node_cols=[('label', 'title', 'VARCHAR'), ('text', 'designation_printed', 'VARCHAR'), ('fingerprint', 'fingerprint', 'VARCHAR')])
    same = {c: _n(db, f"select count(*) from incorporated_standards where {c} is distinct from {f} and {f} is not null")
            for c, f in (('publisher', 'ibr_publisher'), ('free_access', 'ibr_free_access'), ('year', 'ibr_year'), ('edition', 'ibr_edition'))}
    m.record('incorporated_standards', ibr_fact_differs_from_attrs=same)
    for c, f in (('publisher', 'ibr_publisher'), ('free_access', 'ibr_free_access'), ('year', 'ibr_year'), ('edition', 'ibr_edition')):
        if not same[c]:
            db.execute(f"alter table incorporated_standards drop column {f}")


    ev = _n(db, "select count(*) from (select node from facts where field in ('ibr_publisher', 'ibr_year', 'ibr_edition') group by node having count(distinct evidence) > 1)")
    db.execute("""create or replace table incorporated_standards as select s.* exclude (load_id), f.designation_evidence, f.free_access_evidence, f.ibr_load_id as load_id
                  from incorporated_standards s left join (
                    select node, max(evidence) filter (where field = 'ibr_publisher') as designation_evidence,
                           max(evidence) filter (where field = 'ibr_free_copy') as free_access_evidence, loads_id(any_value(source)) as ibr_load_id
                    from facts where field like 'ibr\\_%' escape '\\' group by node) f
                  on f.node = s.standard_id order by s.standard_id""")
    m.record('incorporated_standards', standards_whose_publisher_year_edition_evidence_differ=ev)
    if ev and m.strict:
        raise SystemExit(f'typed_tables: incorporated_standards: {ev} standards with two designation evidence texts')
    m.drop_facts("field like 'ibr\\_%' escape '\\'", 'ibr_* facts (incorporated_standards)')
    where = "kind = 'incorporates' and starts_with(dst, 'us:ibr:')"
    n_e = _n(db, f"select count(*) from edges where {where}")
    db.execute(f"""create or replace table cfr_incorporations as
        select src as cfr_section_id, dst as standard_id, route as link_route, nullif(evidence, '') as evidence,
               nullif(attrs, '')::json as details, loads_id(source) as load_id
        from edges where {where} order by src, dst""")
    m.record('cfr_incorporations', rows=_n(db, "select count(*) from cfr_incorporations"), from_edges=n_e)
    m.drop_edges(where, 'incorporates to a standard (cfr_incorporations)')


def statute_notes(m):

    db = m.db
    where = "field in ('effective_date_note', 'short_title_note')"
    n_f = _n(db, f"select count(*) from facts where {where}")
    if not n_f:
        return
    db.execute(f"""create or replace table statute_notes as
        select node as statute_id, replace(field, '_note', '') as note_kind, value as note_text, nullif(evidence, '') as note_source,
               try_cast(date as date) as fetched_date, loads_id(source) as load_id
        from facts where {where} order by node, field""")
    m.record('statute_notes', rows=_n(db, "select count(*) from statute_notes"), from_facts=n_f)
    m.drop_facts(where, 'statute notes (statute_notes)')


def stale_authority_cites(m):


    db = m.db
    where = "field = 'authority.stale_cites'"
    n_f = _n(db, f"select count(*) from facts where {where}")
    if not n_f:
        return
    n_items = _n(db, f"select sum(json_array_length(value)) from facts where {where}")
    db.execute(f"""create or replace table stale_authority_cites as
        select node as cfr_section_id, json_extract_string(x, '$.cite') as cite_printed, json_extract_string(x, '$.status') as cite_status,
               try_cast(json_extract(x, '$.now') as varchar[]) as now_statute_ids, try_cast(date as date) as set_date, loads_id(source) as load_id
        from (select node, date, source, unnest(json_extract(value, '$[*]')) as x from facts where {where}) order by 1, 2""")
    n = _n(db, "select count(*) from stale_authority_cites")
    other = _n(db, f"""select count(*) from (select unnest(json_extract(value, '$[*]')) x from facts where {where})
                       where len(list_filter(json_keys(x), k -> k not in ('cite', 'status', 'now'))) > 0""")
    m.record('stale_authority_cites', rows=n, from_facts=n_f, list_items=n_items, items_with_other_keys=other)
    if (n != n_items or other) and m.strict:
        raise SystemExit(f'typed_tables: stale_authority_cites: {n} rows for {n_items} items, {other} with other keys')
    m.drop_facts(where, 'authority.stale_cites (stale_authority_cites)')


def addresses(m):


    db = m.db
    n_f = _n(db, "select count(*) from facts where field = 'address'")
    if not n_f:
        return
    dup = _n(db, "select count(*) from (select node from facts where field = 'address' group by node having count(*) > 1)")
    if dup:
        raise SystemExit(f'typed_tables: {dup} nodes with two addresses')
    other = _n(db, f"""select count(*) from facts f join nodes n on n.id = f.node where f.field = 'address'
                       and f.source <> 'implied_level' and f.source is distinct from {attr('source', 'n.attrs')}""")
    m.record('addresses', facts=n_f, source_not_the_nodes_own=other)
    if other and m.strict:
        raise SystemExit(f'typed_tables: {other} address facts from a load other than their node')

    db.execute("""create or replace temp table node_addresses as
        select node, value as address, nullif(evidence, '') as address_note from facts where field = 'address'""")
    got = _n(db, "select count(*) from node_addresses a join nodes n on n.id = a.node")
    if got != n_f:
        raise SystemExit(f'typed_tables: addresses: {got} on nodes for {n_f} facts')
    m.drop_facts("field = 'address'", 'address facts (nodes.address)')


def facts_and_history(m):

    db = m.db
    left = db.execute("select field, count(*) from facts group by 1 order by 2 desc").fetchall() if _have(db, 'facts') else []
    m.record('facts_left', fields=dict(left))
    if left:
        raise SystemExit(f'typed_tables: facts rows with no typed home: {left[:20]} (add a move for the family)')
    db.execute("drop table if exists facts")
    db.execute("drop table if exists facts_history")


def fingerprints(m):


    db = m.db
    if not _have(db, 'fingerprints'):
        return
    n0 = _n(db, "select count(*) from fingerprints")
    rep = _n(db, "select count(*) from fingerprints f join nodes n on n.id = f.id and f.kind in ('cfr_section', 'statute') and n.fingerprint = f.fingerprint")
    gone = _n(db, "select count(*) from fingerprints f where f.kind in ('cfr_section', 'statute', 'cfr_authority') and f.id not in (select id from nodes)")

    pe = f"f.kind = 'place_entry' and f.id not in (select {_ref_key(m)} from {m.ref}.place_rules)" if m.ref else 'false'
    gone_pe = _n(db, f"select count(*) from fingerprints f where {pe}")
    db.execute(f"""create or replace table fingerprints as
        select f.kind as unit_kind,
               case when f.kind in ('cfr_section', 'cfr_authority') then f.id end as cfr_section_id,
               case when f.kind = 'statute' then f.id end as statute_id,
               case when f.kind = 'place_entry' then f.id end as place_rule_id,
               nullif(f.fingerprint, '') as fingerprint, f.source_file, try_cast(f.source_date as date) as source_date
        from fingerprints f
        where not (f.kind in ('cfr_section', 'statute') and exists (select 1 from nodes n where n.id = f.id and n.fingerprint = f.fingerprint))
          and not (f.kind in ('cfr_section', 'statute', 'cfr_authority') and f.id not in (select id from nodes))
          and not ({pe})
        order by unit_kind, coalesce(cfr_section_id, statute_id, place_rule_id)""")
    other = _n(db, "select count(*) from fingerprints where unit_kind not in ('cfr_section', 'cfr_authority', 'statute', 'place_entry')")
    if other:
        raise SystemExit(f'typed_tables: {other} fingerprints of a kind with no id column')
    m.record('fingerprints', rows_before=n0, repeated_node_fingerprint=rep, unit_not_in_database=gone, place_rule_not_in_reference=gone_pe,
             rows=_n(db, "select count(*) from fingerprints"), empty_fingerprint=_n(db, "select count(*) from fingerprints where fingerprint is null"))


def graph_columns(m):


    db = m.db
    notes = {}
    for t in ('nodes', 'edges', 'sources', 'fingerprints'):
        if _have(db, t) and 'jurisdiction' in _cols(db, t):
            vals = [r[0] for r in db.execute(f"select distinct jurisdiction from {t}").fetchall()]
            if vals not in ([], ['us']):
                raise SystemExit(f'typed_tables: {t}.jurisdiction holds {vals}')
            if t in ('sources', 'fingerprints'):
                db.execute(f"alter table {t} drop column jurisdiction")
            notes['jurisdiction'] = 'us'


    select = f"""select id, kind, label, text, nullif(source_url, '') as source_url, nullif(fingerprint, '') as fingerprint, parent,
               a.address, a.address_note, {rest_json('attrs', ['source'])} as attrs, loads_id({attr('source', 'attrs')}) as load_id
        from nodes n left join node_addresses a on a.node = n.id"""
    cuts = [r[0] for r in db.execute("""select min(id) from (select id, ntile(32) over (order by id) as k from nodes)
                                         group by k order by 1""").fetchall()]
    db.execute(f"create or replace table nodes_sliced as {select} limit 0")
    for lo, hi in zip(cuts, cuts[1:] + [None]):
        top = ' and n.id < ?' if hi is not None else ''
        db.execute(f"insert into nodes_sliced {select} where n.id >= ?{top} order by id", [lo] if hi is None else [lo, hi])
    a_, b_ = _n(db, "select count(*) from nodes"), _n(db, "select count(*) from nodes_sliced")
    if a_ != b_:
        raise SystemExit(f'typed_tables: nodes slices hold {b_} rows of {a_}')
    db.execute("drop table nodes")
    db.execute("alter table nodes_sliced rename to nodes")

    db.execute(f"""create or replace table edges as
        select src, dst, kind, route, nullif(evidence, '') as evidence, nullif(attrs, '')::json as attrs, loads_id(source) as load_id,
               case when kind = 'authorizes' and json_extract(nullif(attrs, ''), '$.grant_check') is not null then 'grant-pair-checks-2026-11-07' end as read_id
        from edges order by kind, src, dst""")
    db.execute("create or replace table database_notes (key varchar primary key, value varchar)")
    for k, v in notes.items():
        db.execute("insert into database_notes values (?, ?)", [k, v])
    db.execute("insert into database_notes values ('graph', 'The graph holds U.S. Code and CFR units and the links between them. Other tables describe the legal text and its sources.')")
    if _have(db, 'sources'):
        db.execute("create or replace table sources as select id, kind, label, url, try_cast(date as date) as as_of_date, sha256, nullif(attrs, '')::json as attrs from sources order by id")


def renames(db):

    done = []
    tables = [r[0] for r in db.execute("select table_name from duckdb_tables() where database_name = current_database()").fetchall()]
    for t in tables:
        cols = _cols(db, t)
        for (tt, c), (a, b) in SPLITS.items():
            if tt == t and c in cols:
                db.execute(f"alter table {t} add column {a} varchar")
                db.execute(f"alter table {t} add column {b} varchar")
                db.execute(f"update {t} set {b} = case when {USC_UNIT.format(c=c)} then {c} end, {a} = case when not {USC_UNIT.format(c=c)} then {c} end")
                db.execute(f"alter table {t} drop column {c}")
                done.append(f'{t}.{c} -> {a}, {b}')
        cols = _cols(db, t)
        for old, new in {**RENAMES['*'], **RENAMES.get(t, {})}.items():
            if old in cols and new not in cols:
                db.execute(f'alter table {t} rename column "{old}" to "{new}"')
                done.append(f'{t}.{old} -> {new}')
        for c in DEAD_COLUMNS.get(t, []):
            if c in _cols(db, t):
                db.execute(f"alter table {t} drop column {c}")
                done.append(f'{t}.{c} dropped')
        for c in DATE_COLUMNS.get(t, []):
            if c in _cols(db, t):
                bad = _n(db, f"select count(*) from {t} where nullif({c}, '') is not null and try_cast({c} as date) is null")
                if bad:
                    raise SystemExit(f'typed_tables: {t}.{c}: {bad} values are not dates')
                db.execute(f"alter table {t} alter column {c} type date using try_cast(nullif({c}, '') as date)")
                done.append(f'{t}.{c} DATE')
    if _have(db, 'penalty_target_corrections'):
        db.execute("update penalty_target_corrections set field = 'target_usc_node_id' where field = 'target_node'")
    for old, new in TABLE_RENAMES.items():
        if _have(db, old) and not _have(db, new):
            db.execute(f"alter table {old} rename to {new}")
            done.append(f'table {old} -> {new}')
    return done


def statute_stub_causes(m):


    db = m.db
    if not (_have(db, 'statute_stub_causes') and _have(db, 'node_id_changes')):
        return
    moved = _n(db, "select count(*) from statute_stub_causes where moved_to is not null and statute not in (select id from nodes)")
    inmap = _n(db, """select count(*) from statute_stub_causes s join node_id_changes m on m.old_id = s.statute and m.new_id = s.moved_to
                      where s.moved_to is not null and s.statute not in (select id from nodes)""")
    if inmap < moved:
        db.execute("""insert into node_id_changes (old_id, new_id, kind, why)
                      select statute, moved_to, 'statute', cause from statute_stub_causes s
                      where moved_to is not null and statute not in (select id from nodes)
                        and not exists (select 1 from node_id_changes m where m.old_id = s.statute and m.new_id = s.moved_to)""")
    db.execute("delete from statute_stub_causes where moved_to is not null and statute not in (select id from nodes)")
    m.record('statute_stub_causes', moved_rows_to_node_id_map=moved, already_in_map=inmap)


def penalty_printed_cites(db):

    from us.build.lib import usc_id
    def ids(text):
        out = []
        for part in re.split(r';\s*', text or ''):
            try:
                i = usc_id(part)
            except ValueError:
                continue
            m = re.match(r'us:usc:\d+[A-Za-z]?:[0-9A-Za-z.\-]+', i)
            if m:
                out.append(re.sub(r'\.$', '', m.group(0)))
        return out or None
    try:
        db.create_function('statute_ids_of', ids, ['VARCHAR'], 'VARCHAR[]', null_handling='special')
    except Exception:
        pass
    done = []
    for t, c, new_printed, new_id, as_list in (('penalty_limits', 'quote_from', 'quote_from_printed', 'quote_from_statute_ids', True),
                                                ('penalty_limits', 'definition_cite', 'definition_cites_printed', 'definition_statute_ids', True),
                                                ('penalty_fine_schedules', 'schedule', 'schedule_printed', 'schedule_statute_id', False)):
        if _have(db, t) and c in _cols(db, t):
            db.execute(f"alter table {t} rename column {c} to {new_printed}")
            db.execute(f"alter table {t} add column {new_id} {'varchar[]' if as_list else 'varchar'}")
            db.execute(f"update {t} set {new_id} = {'statute_ids_of(' + new_printed + ')' if as_list else 'statute_ids_of(' + new_printed + ')[1]'}")

            if as_list:
                db.execute(f"""update {t} set {new_id} = s.ids from (
                                 select limit_id, list(x) filter (where x in (select id from nodes)) as ids
                                 from (select limit_id, unnest({new_id}) as x from {t}) group by limit_id) s
                               where {t}.limit_id = s.limit_id""")
                db.execute(f"update {t} set {new_id} = null where len({new_id}) = 0")
            else:
                db.execute(f"update {t} set {new_id} = null where {new_id} not in (select id from nodes)")
            done.append(f'{t}.{c} -> {new_printed} + {new_id}')
    return done


KIND_FIX = {'model read + model decision': 'model read', 'model decision': 'model read', 'derived': 'script', 'official text': 'official source',
            'pipeline': 'official source + script', 'rule': 'script', 'layer': 'script', 'model': 'model read'}

UNIFORM = {
    'law_units': ('official source + script', 'the statutory and regulatory crosswalk, loaded by us/build/loaders/linking.py',
                  'the source credits of the OLRC USLM release (the section each row comes from is statute_id)'),
    'penalty_offense_classes': ('official source', 'us/build/loaders/usc_penalties.py', '18 U.S.C. 3559(a), checked word for word against the Code text'),
    'penalty_fine_schedules': ('official source', 'us/build/loaders/usc_penalties.py', '18 U.S.C. 3571(b) and (c), checked word for word against the Code text'),
    'penalty_target_corrections': ('script', 'the statutory and regulatory crosswalk', 'a named unit the read resolved to the wrong node'),
    'paragraph_id_changes': ('script', 'us/build/tidy.py paragraph_ids', 'each CFR paragraph id from its legal address (old positional id -> address id)'),
    'node_id_changes': ('script', 'us/build/tidy.py structure, statute_stubs and paragraph_id_changes, us/build/typed_tables.py statute_stub_causes',
                    'ids that changed: CFR chapters, placeholder statutes, and every CFR paragraph id that stopped naming its paragraph (carried from an earlier snapshot or supplied paragraph history)'),
    'statute_stub_causes': ('script', 'us/build/tidy.py statute_stubs', 'statute nodes with no text, sorted by cause against the release'),
    'build_inputs': ('script', 'us/build/build.py', 'the files each build read, hashed as read'),
    'sources': ('official source', 'the loaders of each part (us/build/loaders)', 'one row per source file, page or dataset a loader read'),
    'cfr_section_current_successors': ('official source + script', 'us/build/loaders/cfr_successors.py from the published amendment sources',
                                       'cfr_section_successors followed change by change to a section in force today (scripts/build_successors.py); '
                                       'a chain starting at a model read row rests on that row (its provenance_kind and read_id)'),
}


MODEL_READ_TABLES = {
    t: ('code-cfr-map-2026-11-12', 'us/build/loaders/code_cfr_map.py from the U.S. Code to CFR crosswalk '
                                   '(scripts/compile_map.py)', note)
    for t, note in (('usc_title_summaries', 'one answer per U.S. Code title'), ('usc_unit_summaries', 'one answer per U.S. Code chapter'),
                    ('cfr_unit_summaries', 'one answer per CFR chapter, or title for parts under no chapter'),
                    ('cfr_part_duty_labels', 'the part labels of each CFR unit answer, each resolved to its part node'))}

MODEL_READ_TABLES['prohibition_link_sample_checks'] = (
    'queue-sample-check-2026-11-22', 'us/build/loaders/prohibition_read.py from the saved CFR reading inputs',
    'one row per disputed link in the seeded sample of 400, read alone by GPT-6-Astra (high) and GPT-6.1-Sol (low), blind')
CIVIL_READ_TABLES = {
    'civil_penalty_sections': 'one row per section the civil read read',
    'civil_penalties': 'one row per civil penalty the read found; statute_id and paragraph_id resolved by script',
    'civil_penalty_amounts': 'one row per amount rung; max_usd, min_usd and amount_basis parsed by script',
    'civil_penalty_pointers': 'one row per pointer sentence; penalty_statute_id resolved by script',
    'civil_penalty_targets': 'one row per target of a civil penalty or pointer; ids and kinds resolved by script'}


DEFINITION_READ_TABLES = {
    'statute_definitions': 'one row per U.S. Code definition the definition-chain read judged; ids, uses and the condition '
                           'paragraph and statute ids resolved by script'}


def definitions_read_id(staging=None):

    from us.build.lib import STAGING_DIR
    p = Path(staging or STAGING_DIR) / 'usc_definitions' / 'load_report.json'
    return json.loads(p.read_text(encoding='utf-8')).get('read_id') if p.exists() else None


def civil_read_id(staging=None):

    from us.build.lib import STAGING_DIR
    p = Path(staging or STAGING_DIR) / 'usc_civil_penalties' / 'load_report.json'
    return json.loads(p.read_text(encoding='utf-8')).get('read_id') if p.exists() else None


PER_ROW_LOAD = {
    'prohibition_sections': 'us/build/loaders/prohibition_read.py from the saved CFR reading inputs (the act counts: scripts/act_counter)',
    'prohibition_items': 'us/build/loaders/prohibition_read.py from the saved CFR reading inputs (n_acts: scripts/act_counter)',
    'prohibition_route_answers': 'us/build/loaders/prohibition_read.py from the saved CFR reading inputs',
    'fr_documents': 'us/build/loaders/cfr_history.py, us/build/loaders/fr_lookup.py, us/build/loaders/cfr_amendments.py',
    'cfr_section_changes': 'us/build/loaders/cfr_history.py, us/build/loaders/cfr_amendments.py',
    'cfr_amendment_dates': 'us/build/loaders/cfr_amendments.py',
    'acts': 'us/build/loaders/usc_tree.py', 'usc_amendments': 'us/build/loaders/usc_tree.py', 'rule_versions': 'the rule_versions_and_coverage staging part',
    'incorporated_standards': 'the incorporated_standards staging part (the incorporation-by-reference source records)',
    'cfr_incorporations': 'the incorporated_standards staging part (the incorporation-by-reference source records)',
    'statute_notes': 'us/build/loaders/usc_tree.py', 'stale_authority_cites': 'us/build/loaders/cfr_authority.py',
    'section_agencies': 'us/build/steps/agencies.py (part agencies)', 'place_rule_sections': 'us/build/loaders/places.py (part places)',
    'restriction_type_sections': 'us/build/loaders/places.py (part places)', 'fingerprints': 'the change_tracking staging part',
    'nodes': 'us/build/loaders/cfr_tree.py, us/build/loaders/usc_tree.py and the build (stubs, implied levels)', 'edges': 'the loaders of each part',
    'regulation_reaches': 'us/build/typed_tables.py regulation_reaches (from penalty_targets, penalty_scopes, edges authorizes)',

    'act_heading_cites': 'the statutory and regulatory crosswalk', 'act_penalty_names': 'the statutory and regulatory crosswalk',
    'target_agency_limits': 'the statutory and regulatory crosswalk', 'reach_duty_checks': 'the statutory and regulatory crosswalk',
    'reach_decisions': 'the statutory and regulatory crosswalk from corrections checked against the published law',

    'cfr_section_successors': 'us/build/loaders/cfr_successors.py from the published amendment sources (scripts/build_successors.py; reads/)',
}

EXTRA_READS = {
    'incorporation-reads-2026-10-17': {
        'what_it_read': 'CFR incorporation-by-reference passages the parser could not resolve (routes inline_read and the Haiku pass of the incorporated-standards index)',
        'model': 'Claude Haiku (version not recorded)', 'interface': 'not recorded', 'effort': 'not recorded', 'read_date': '2026-10-17',
        'answers_file': 'the incorporation-by-reference source records', 'scope': 'incorporates links with route inline_read',
        'status': 'in the database (cfr_incorporations rows with link_route inline_read)', 'feeds': ['cfr_incorporations'],
        'notes': 'The prompt, packet builder and token count were not recorded.'},
}


def provenance(db, build_number=None, inputs=None):


    out = {}
    tabs = [r[0] for r in db.execute("select table_name from duckdb_tables() where database_name = current_database() order by 1").fetchall()]

    if _have(db, 'penalty_scope_sections') and 'provenance' in _cols(db, 'penalty_scope_sections'):
        db.execute("""update penalty_scope_sections set read_id = case when provenance like '%rule model_answer%' then 'expansion-questions-2026-11-08'
                        when provenance like 'named in the same words%' then 'reach-read-2026-11-06' end
                      where provenance_kind like '%model%' and read_id is null""")
    if _have(db, 'reads'):
        have = {r[0] for r in db.execute("select read_id from reads").fetchall()}
        for rid, r in EXTRA_READS.items():
            if rid not in have:
                cols = ['read_id'] + list(r)
                db.execute(f"insert into reads ({', '.join(cols)}) values ({', '.join('?' * len(cols))})", [rid] + list(r.values()))
        if 'provenance_kind' in _cols(db, 'reads'):
            db.execute("update reads set provenance_kind = 'model read' where provenance_kind is null")
    if _have(db, 'cfr_incorporations'):
        db.execute("alter table cfr_incorporations add column if not exists read_id varchar")
        db.execute("update cfr_incorporations set read_id = 'incorporation-reads-2026-10-17' where regexp_matches(coalesce(details::varchar, ''), '(?i)haiku') or link_route = 'inline_read'")
    if _have(db, 'edges'):
        db.execute("update edges set read_id = 'incorporation-reads-2026-10-17' where kind = 'incorporates' and regexp_matches(coalesce(attrs::varchar, ''), '(?i)haiku')")

    db.execute("""create or replace table loads (load_id varchar primary key, script varchar, inputs json, build_number integer,
                  source_texts varchar[], note varchar)""")
    by_part = {}
    for kind, name, path, size, sha in (inputs or []):
        if kind == 'assembled_part':
            part = Path(name).name.split('__')[0]
            by_part.setdefault(part, []).append({'file': name, 'sha256': sha})
    for lid, texts in db.execute("select load_id, list(source_text order by source_text) from load_map where load_id is not null group by 1 order by 1").fetchall():
        m = re.search(r'(?:^|[. (])loaders\.([a-z_]+)', ' '.join(texts))
        part = re.sub(r'-\d{4}-\d{2}-\d{2}$', '', lid).replace('-', '_')
        script = f'us/build/loaders/{m.group(1)}.py' if m else (f'staging part {part}' if part in by_part else None)
        files = by_part.get(m.group(1) if m else part)
        db.execute("insert into loads values (?, ?, ?, ?, ?, ?)", [lid, script, json.dumps(files) if files else None, build_number, texts,
                                                                   'graph rows and typed tables loaded from this source'])
    db.execute("insert into loads values ('rules-build', 'us/build/build.py', null, ?, null, "
               "'rows the build itself adds: stub nodes for ids other rows name, implied paragraph levels') on conflict do nothing", [build_number])
    db.execute("update nodes set load_id = 'rules-build' where load_id is null")

    if _have(db, 'cfr_section_duties'):
        for (lid,) in db.execute("select distinct load_id from cfr_section_duties where load_id is not null").fetchall():
            files = by_part.get('cfr_duty_map')
            db.execute("insert into loads values (?, 'us/build/loaders/cfr_duty_map.py', ?, ?, null, ?) on conflict do nothing",
                       [lid, json.dumps(files) if files else None, build_number,
                        'CFR sections that print no text, labelled empty without a read (cfr_section_duties)'])

    texts = {}
    for t in tabs:
        cols = _cols(db, t)
        if 'provenance_kind' in cols:
            db.execute(f"update {t} set provenance_kind = {_kind_case('provenance_kind')}")
        if t in ('reads', 'column_sources') or 'provenance' not in cols:
            continue
        if t in UNIFORM:
            for c in ('provenance', 'provenance_kind'):
                if c in _cols(db, t):
                    db.execute(f"alter table {t} drop column {c}")
            if 'read_id' in _cols(db, t) and not _n(db, f"select count(read_id) from {t}"):
                db.execute(f"alter table {t} drop column read_id")
            continue
        for (p,) in db.execute(f"select distinct provenance from {t} where provenance is not null").fetchall():
            texts.setdefault(p, set()).add(t)
        db.execute(f"alter table {t} add column if not exists load_id varchar")
        db.execute(f"update {t} set load_id = 'derivation-' || substr(sha256(provenance), 1, 12) where provenance is not null")
        db.execute(f"alter table {t} drop column provenance")
        if 'read_id' in _cols(db, t) and not _n(db, f"select count(read_id) from {t}"):
            db.execute(f"alter table {t} drop column read_id")
    for p, ts in sorted(texts.items()):
        lid = 'derivation-' + hashlib.sha256(p.encode()).hexdigest()[:12]
        note = re.sub(r',? prompt v\d+ \(([^)]*)\)', r' (prompt \1)', p)
        db.execute("insert into loads values (?, ?, null, ?, null, ?) on conflict do nothing", [lid, 'rows of ' + ', '.join(sorted(ts)), build_number, note])
    out['derivation_loads'] = len(texts)
    out['loads'] = _n(db, "select count(*) from loads")

    tabs = [r[0] for r in db.execute("select table_name from duckdb_tables() where database_name = current_database() order by 1").fetchall()]
    db.execute("""create or replace table table_sources (table_name varchar primary key, provenance_kind varchar, load_id varchar, read_id varchar,
                  is_per_row boolean, note varchar)""")
    for t in tabs:
        cols = _cols(db, t)
        if t in UNIFORM:
            k, script, note = UNIFORM[t]
            db.execute("insert into table_sources values (?, ?, null, null, false, ?)", [t, k, f'{note} ({script})'])
        elif t in MODEL_READ_TABLES:
            rid, script, note = MODEL_READ_TABLES[t]
            db.execute("insert into table_sources values (?, 'model read', null, ?, false, ?)", [t, rid, f'{note} ({script})'])
        elif t in CIVIL_READ_TABLES:
            db.execute("insert into table_sources values (?, 'model read + script', null, ?, false, ?)",
                       [t, civil_read_id(), f'{CIVIL_READ_TABLES[t]} (us/build/loaders/usc_civil_penalties.py)'])
        elif t in DEFINITION_READ_TABLES:
            db.execute("insert into table_sources values (?, 'model read + script', null, ?, false, ?)",
                       [t, definitions_read_id(), f'{DEFINITION_READ_TABLES[t]} (us/build/loaders/usc_definitions.py)'])
        elif 'provenance_kind' in cols:
            kinds = sorted({x for (v,) in db.execute(f"select distinct provenance_kind from {t}").fetchall() if v for x in v.split(' + ')},
                           key=lambda x: PROVENANCE_TERMS.index(x) if x in PROVENANCE_TERMS else 9)
            db.execute("insert into table_sources values (?, ?, null, null, true, ?)",
                       [t, ' + '.join(kinds), f"per row: provenance_kind with read_id or load_id ({PER_ROW_LOAD.get(t, 'us/build/loaders')})"])
        elif t in PER_ROW_LOAD:
            k = 'script' if t in ('regulation_reaches', 'section_agencies', 'fingerprints') else 'official source + script'
            if t in ('edges', 'cfr_incorporations'):
                k = 'official source + script + model read'
            one = None
            if 'load_id' in cols and not _n(db, f"select count(*) from {t} where load_id is null"):
                ids = [r[0] for r in db.execute(f"select distinct load_id from {t}").fetchall()]
                one = ids[0] if len(ids) == 1 else None
            if one:
                db.execute(f"alter table {t} drop column load_id")
                db.execute("insert into table_sources values (?, ?, ?, null, false, ?)", [t, k, one, f'one load made every row ({PER_ROW_LOAD[t]})'])
            else:
                db.execute("insert into table_sources values (?, ?, null, null, true, ?)",
                           [t, k, f'per row: load_id (and read_id where a model read gave the row) ({PER_ROW_LOAD[t]})'])
        elif t in ('build_log', 'database_notes', 'loads', 'column_sources', 'reads', 'node_id_changes'):
            db.execute("insert into table_sources values (?, 'script', null, null, false, 'build metadata (us/build/build.py, us/build/typed_tables.py)')", [t])
    db.execute("insert into table_sources values ('table_sources', 'script', null, null, false, 'build metadata (us/build/typed_tables.py)')")

    for t, rid in db.execute("""select table_name, null from table_sources""").fetchall():
        if 'read_id' in _cols(db, t) and t != 'reads':
            ids = [r[0] for r in db.execute(f"select distinct read_id from {t} where read_id is not null").fetchall()]
            if len(ids) == 1 and not _n(db, f"select count(*) from {t} where read_id is null"):
                db.execute("update table_sources set read_id = ? where table_name = ?", [ids[0], t])
    db.execute("update table_sources set provenance_kind = 'script' where coalesce(provenance_kind, '') = ''")
    missing = [t for t in tabs if not _n(db, f"select count(*) from table_sources where table_name = '{t}'")]
    out['tables_without_source'] = missing

    if _have(db, 'column_sources'):
        cs = _cols(db, 'column_sources')
        if 'source_class' in cs:
            db.execute(f"update column_sources set provenance_kind = {_kind_case('source_class')}")
            db.execute("alter table column_sources drop column source_class")
        if 'provenance' in cs:
            db.execute("alter table column_sources drop column provenance")
        for t, ren in RENAMES.items():
            for old, new in ren.items():
                if t == '*':
                    db.execute("update column_sources set column_name = ? where column_name = ?", [new, old])
                else:
                    db.execute("update column_sources set column_name = ? where table_name = ? and column_name = ?", [new, t, old])
        for (t, c), (a, b) in SPLITS.items():
            db.execute("update column_sources set column_name = ? where table_name = ? and column_name = ?", [a, t, c])
            db.execute("""insert into column_sources (table_name, column_name, read_id, script, rule, provenance_kind)
                          select table_name, ?, read_id, script, rule, provenance_kind from column_sources where table_name = ? and column_name = ?""", [b, t, a])

        db.execute("""create or replace table column_sources as
                      select table_name, column_name, provenance_kind, read_id, null::varchar as load_id,
                             nullif(concat_ws(' ', rule, '(' || script || ')'), '') as note
                      from column_sources""")
        for old, new in TABLE_RENAMES.items():
            db.execute("update column_sources set table_name = ? where table_name = ?", [new, old])
        db.execute("""delete from column_sources where (table_name, column_name) not in
                      (select table_name, column_name from duckdb_columns() where database_name = current_database())""")
        db.execute("""insert into column_sources (table_name, column_name, provenance_kind, read_id, load_id, note)
                      select c.table_name, c.column_name, s.provenance_kind, s.read_id, s.load_id, 'as the table: ' || coalesce(s.note, '')
                      from duckdb_columns() c join table_sources s on s.table_name = c.table_name
                      where c.database_name = current_database()
                        and (c.table_name, c.column_name) not in (select table_name, column_name from column_sources)""")
        for t, c, rid in (('edges', 'read_id', 'grant-pair-checks-2026-11-07'), ('cfr_incorporations', 'read_id', 'incorporation-reads-2026-10-17')):
            db.execute("update column_sources set read_id = ?, provenance_kind = 'model read', note = 'the read that gave the row (see reads)' "
                       "where table_name = ? and column_name = ?", [rid, t, c])
        out['column_sources'] = _n(db, "select count(*) from column_sources")
    unresolved = []
    for t in tabs:
        if 'read_id' in _cols(db, t) and t != 'reads':
            unresolved += [(t, r[0]) for r in db.execute(f"select distinct read_id from {t} where read_id is not null and read_id not in (select read_id from reads)").fetchall()]
    out['read_ids_not_in_reads'] = unresolved
    if unresolved:
        raise SystemExit(f'typed_tables: read ids that name no read: {unresolved}')
    return out


NEW_TABLES = ('fr_documents', 'cfr_section_changes', 'cfr_amendment_dates', 'acts', 'usc_amendments', 'rule_versions', 'incorporated_standards',
              'cfr_incorporations', 'section_agencies', 'place_rule_sections', 'restriction_type_sections', 'statute_notes',
              'stale_authority_cites', 'fingerprints', 'sources')


def settle_columns(db):


    out = []
    for t in NEW_TABLES:
        if not _have(db, t):
            continue
        n = _n(db, f"select count(*) from {t}")
        for c, ty in db.execute("select column_name, data_type from duckdb_columns() where database_name = current_database() and table_name = ?", [t]).fetchall():
            if n and not _n(db, f'select count("{c}") from {t}'):
                db.execute(f'alter table {t} drop column "{c}"')
                out.append(f'{t}.{c} dropped (empty on every row)')
            elif c in ('set_date', 'fetched_date') and _n(db, f'select count(distinct "{c}") from {t}') == 1 and not _n(db, f'select count(*) from {t} where "{c}" is null'):
                db.execute(f'alter table {t} drop column "{c}"')
                out.append(f'{t}.{c} dropped (one value on every row: the load\'s date)')
            elif ty == 'VARCHAR' and _n(db, f"select count(*) from {t} where \"{c}\" is not null") and not _n(
                    db, f"select count(*) from {t} where \"{c}\" is not null and lower(\"{c}\") not in ('yes', 'no', 'true', 'false')"):
                new = 'is_' + re.sub(r'_printed$', '', c)
                db.execute(f'alter table {t} alter column "{c}" type boolean using lower("{c}") in (\'yes\', \'true\')')
                db.execute(f'alter table {t} rename column "{c}" to "{new}"')
                out.append(f'{t}.{c} -> {new} BOOLEAN')
            elif ty == 'VARCHAR' and c.endswith('_evidence') and _n(db, f'select count("{c}") from {t}') and not _n(
                    db, f"select count(*) from {t} where \"{c}\" is not null and not (json_valid(\"{c}\") and (starts_with(trim(\"{c}\"), '[') or starts_with(trim(\"{c}\"), '{{')))"):
                db.execute(f'alter table {t} alter column "{c}" type json using json("{c}")')
                out.append(f'{t}.{c} JSON')
    return out


def _kind_case(col):
    whens = ' '.join(f"when {col} = '{k}' then '{v}'" for k, v in KIND_FIX.items())
    return f"case {whens} else {col} end"


def apply(db, reference_alias=None, strict=True, build_number=None, staging_dates=None, inputs=None):

    t0 = time.time()
    m = Mover(db, reference_alias, strict)
    m.report['load_texts'] = build_load_map(db, staging_dates)
    if not _have(db, 'facts'):
        return {'skipped': 'no facts table: already applied'}

    for (v,) in db.execute("select view_name from duckdb_views() where not internal and database_name = current_database()").fetchall():
        db.execute(f'drop view if exists "{v}"')
    for step in (hand_off, place_entries, section_agencies, fr_documents, cfr_section_changes, cfr_amendment_dates, acts, rule_versions,
                 incorporated_standards, statute_notes, stale_authority_cites, addresses, facts_and_history, fingerprints, statute_stub_causes,
                 graph_columns):
        t1 = time.time()
        step(m)
        m.report.setdefault('seconds', {})[step.__name__] = round(time.time() - t1, 1)
    m.report['renames'] = renames(db)
    m.report['printed_cites'] = penalty_printed_cites(db)
    m.report['columns_settled'] = settle_columns(db)
    m.report['provenance'] = provenance(db, build_number, inputs)
    m.report['seconds_total'] = round(time.time() - t0, 1)
    return m.report


def staging_dates(staging):

    out = {}
    for d in Path(staging).iterdir() if Path(staging).is_dir() else []:
        if d.is_dir():
            ts = [p.stat().st_mtime for p in d.glob('*.parquet') if not p.is_symlink()]
            if ts:
                out[d.name] = time.strftime('%Y-%m-%d', time.localtime(max(ts)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--db', required=True, help='a copy of a built rules database (changed in place)')
    ap.add_argument('--reference-db', default=None)
    ap.add_argument('--staging', default=None, help='folder containing the source extracts and their dates')
    ap.add_argument('--report', default=None)
    ap.add_argument('--no-strict', action='store_true')
    a = ap.parse_args()
    import duckdb
    from us.build.lib import STAGING_DIR
    db = connect(own(a.db))
    db.execute("SET preserve_insertion_order=false")
    alias = None
    if a.reference_db:
        db.execute(f"attach '{a.reference_db}' as federal_reference (read_only)")
        alias = 'federal_reference'
    num = db.execute("select max(build_number) from build_log").fetchone()[0]
    inputs = db.execute("select kind, name, path, bytes, sha256 from build_inputs where build_number = ?", [num]).fetchall()
    rep = apply(db, alias, strict=not a.no_strict, build_number=num + 1, staging_dates=staging_dates(a.staging or STAGING_DIR), inputs=inputs)
    db.execute('checkpoint')
    db.close()
    s = json.dumps(rep, indent=1, default=str)
    if a.report:
        atomic_write_text(Path(a.report), s)
    print(s)


if __name__ == '__main__':
    main()
