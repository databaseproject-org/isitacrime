"""Provide identifiers, schemas and database access for assembling federal legal records."""

try:
    from us.build.atomic import atomic_call, own
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[2]))
    from us.build.atomic import atomic_call, own
import hashlib
from us.build.resources import connect, configured_path
import json
import datetime
import os
import re
import unicodedata
from pathlib import Path

ROOT = Path(os.environ.get('RC_ROOT', Path.cwd()))

RULES_DB = Path(os.environ.get('RC_RULES_DB', ROOT / 'US/federal_rules.duckdb'))
ENFORCEMENT_DB = Path(os.environ.get('RC_ENFORCEMENT_DB', ROOT / 'US/federal_enforcement.duckdb'))
REFERENCE_DB = Path(os.environ.get('RC_REFERENCE_DB', ROOT / 'US/federal_reference.duckdb'))

REFERENCE_DIR = configured_path('RC_REFERENCE_DIR')

BUILD = ROOT / 'scratch'
STAGING_DIR = Path(os.environ.get('RC_STAGING', BUILD / 'staging'))
STORE = Path(os.environ.get('RC_STORE', BUILD / 'assembled'))
TABLES = STORE / 'tables'
TMP = Path(os.environ.get('TMPDIR') or ROOT / 'scratch')

LIVE_ROOT = Path(os.environ.get('RC_LIVE_ROOT', Path.cwd()))


class LiveFileRefused(RuntimeError):
    pass


def live_ok():
    return os.environ.get('LIVE_OK') == '1'


def is_live(path):

    try:
        real = Path(path).resolve()
    except (OSError, TypeError):
        return False
    for top in ('US',):
        base = (LIVE_ROOT / top).resolve()
        if real == base or base in real.parents:
            return True
    return False


def refuse_live(path, what='a database'):

    if path is not None and is_live(path) and not live_ok():
        raise LiveFileRefused(f'refused to open {path} ({what}): it is a live file under {LIVE_ROOT}/US. Work on a copy '
                              f'(RC_RULES_DB, RC_REFERENCE_DB, RC_ENFORCEMENT_DB), or set LIVE_OK=1 for a deliberate '
                              f'read of the live file')
    return path


def database_path(store=None):


    if store is None:
        return RULES_DB
    p = Path(store)
    if p.suffix == '.duckdb':
        return p
    for name in ('federal_rules.duckdb', 'isitacrime.duckdb'):
        if (p / name).exists():
            return p / name
    if p.resolve() == STORE.resolve():
        return RULES_DB
    return p / 'federal_rules.duckdb'


def connect_store(store=None, read_only=True):

    import duckdb
    con = connect(own(str(refuse_live(database_path(store), 'the rules database'))), read_only=read_only)
    TMP.mkdir(parents=True, exist_ok=True)
    con.execute(f"SET temp_directory='{TMP}'")
    con.execute("SET enable_progress_bar=false")
    from us.build import reference
    reference.attach(con)
    return con


def column_list(store, name, published=False):


    from us.build.tidy import FIELD_NAMES
    db = database_path(store)
    if db.name == 'federal_rules.duckdb' and db.exists():
        con = connect_store(db)
        has_pub = con.execute("select count(*) from duckdb_columns() where table_name = 'column_lists' and column_name = 'published_name'").fetchone()[0]
        col = 'published_name' if (published and has_pub) else 'column_name'
        rows = con.execute(f"select list_key, {col} from column_lists where list_name = ? order by list_key, position", [name]).fetchall()
        con.close()
        if not has_pub and not published:
            rows = [(k, FIELD_NAMES.get(c, c)) for k, c in rows]
    else:
        obj = json.load(open(db.parent / f'{name}.json'))
        items = obj.items() if isinstance(obj, dict) else [('', obj)]
        rows = [(k, c if published else FIELD_NAMES.get(c, c)) for k, cols in items for c in cols]
    key = {'v7t': 'after_triage', 'v8': 'current'}
    if name == 'statute_columns':
        return [c for _, c in rows]
    out = {}
    for k, c in rows:
        out.setdefault(key.get(k, k), []).append(c)
    return out


TABLE_COLUMNS = {
    'nodes': ['jurisdiction', 'id', 'kind', 'label', 'text', 'source_url', 'fingerprint', 'parent', 'attrs'],
    'edges': ['jurisdiction', 'src', 'dst', 'kind', 'route', 'evidence', 'source', 'attrs'],
    'facts': ['jurisdiction', 'node', 'field', 'value', 'source', 'source_kind', 'evidence', 'date', 'stage', 'chosen', 'status',
              'role', 'fingerprint', 'provenance'],
    'events': ['jurisdiction', 'node', 'date', 'date_precision', 'kind', 'label', 'source', 'source_url', 'evidence', 'attrs'],
    'prohibitions': ['jurisdiction', 'id', 'section', 'paragraph', 'rule', 'n', 'text', 'category', 'source', 'attrs'],
    'sources': ['jurisdiction', 'id', 'kind', 'label', 'url', 'date', 'sha256', 'attrs'],
    'artifacts': ['jurisdiction', 'stage', 'name', 'kind', 'content', 'sha256', 'note'],
    'corrections': ['jurisdiction', 'seq', 'node', 'field', 'old_value', 'new_value', 'source', 'stage', 'evidence', 'date',
                    'fingerprint', 'kind'],
}

TABLE_COLUMNS['corrections_archive'] = list(TABLE_COLUMNS['corrections'])
TABLE_COLUMNS['facts_archive'] = list(TABLE_COLUMNS['facts'])
TABLE_COLUMNS['facts_history'] = list(TABLE_COLUMNS['facts'])


PROV = [('provenance_kind', 'str'), ('provenance', 'str'), ('read_id', 'str')]
_OFFENSE = [('mental_state', 'str'), ('alternatives', 'list'), ('further_intent', 'str'), ('knowledge_of_law', 'str'),
            ('purpose_required', 'str'), ('also_willful', 'bool')]
_GRADE = [('max_term', 'str'), ('max_term_days', 'int'), ('life_term', 'bool'), ('offense_class', 'str'), ('offense_class_rule', 'str'),
          ('min_term', 'str'), ('min_term_days', 'int'), ('fine', 'str'), ('fine_max_dollars', 'bigint'), ('fine_basis', 'str')]
PENALTY_TABLES = {
    'penalty_sections': [('statute_node', 'str'), ('cite', 'str'), ('kind', 'str'), ('kind_basis', 'str'), ('kind_source', 'str'),
                         ('reader_notes', 'str'), ('reread_reason', 'str'), ('tier_count', 'int'), ('offense_count', 'int'),
                         ('grade_count', 'int'), ('ladder_count', 'int'), ('enhancement_count', 'int'), ('reader', 'str'),
                         ('shared_fields', 'list')] + _OFFENSE + _GRADE + [('term_basis', 'str')] + PROV,
    'penalty_offenses': [('offense_id', 'str'), ('statute_node', 'str'), ('position', 'int'), ('tier_count', 'int')] + _OFFENSE + PROV,
    'penalty_grades': [('grade_id', 'str'), ('statute_node', 'str'), ('grade_kind', 'str'), ('ladder_id', 'str'), ('step', 'int'),
                       ('circumstance', 'str'), ('condition', 'str')] + _GRADE + [('term_basis', 'str'), ('quote', 'str')] + PROV,
    'penalty_ladders': [('ladder_id', 'str'), ('statute_node', 'str'), ('position', 'int'), ('step_count', 'int'), ('tier_count', 'int')] + PROV,
    'penalty_tiers': [('tier_id', 'str'), ('statute_node', 'str'), ('position', 'int'), ('cite', 'str'), ('offense_id', 'str'),
                      ('base_grade_id', 'str'), ('ladder_id', 'str'), ('paragraphs', 'list'), ('act_quote', 'str'), ('term_quote', 'str'),
                      ('mental_state_quote', 'str'), ('pending', 'str'), ('lower_rung_of', 'str'), ('lower_rung_of_tier', 'str'),
                      ('hand_fixed', 'bool'), ('reader', 'str')] + PROV,
    'penalty_targets': [('target_id', 'str'), ('owner_level', 'str'), ('owner_id', 'str'), ('statute_node', 'str'), ('position', 'int'),
                        ('target_kind', 'str'), ('route', 'str'), ('target_node', 'str'), ('subsection', 'str'), ('target_paragraph', 'str'),
                        ('subject_words', 'str'), ('target_text', 'str'), ('role', 'str'), ('resolved_by', 'str'),
                        ('issued_under', 'list'), ('issued_under_subsection', 'str'), ('issued_under_rule', 'str'), ('quote', 'str'),
                        ('scope_basis', 'str'), ('instrument_class', 'str'), ('cfr_map', 'str'), ('issuing_officer', 'str'),
                        ('issuing_agencies', 'list'), ('officer_rule', 'str'), ('officer_definition_node', 'str'),
                        ('officer_definition_quote', 'str'), ('cfr_chapters', 'list'), ('open_group', 'str'), ('other_kind', 'str'),
                        ('confidence', 'str'), ('flags', 'list')] + PROV,


    'penalty_limits': [('limit_id', 'str'), ('tier_id', 'str'), ('limit_kind', 'str'), ('limit_text', 'str'), ('covers', 'str'),
                       ('quote', 'str'), ('quote_from', 'str'), ('defined_as', 'str'), ('definition_cite', 'str'), ('notes', 'str'),
                       ('restates_authorization', 'bool'), ('read', 'str'), ('reader', 'str'), ('read_date', 'str'),
                       ('source_file', 'str')] + PROV,
    'penalty_enhancements': [('enhancement_id', 'str'), ('statute_node', 'str'), ('position', 'int'), ('cite', 'str'), ('quote', 'str'),
                             ('applies_to', 'str'), ('condition', 'str'), ('effect', 'str'), ('reader', 'str')] + PROV,
    'penalty_raises': [('enhancement_id', 'str'), ('tier_id', 'str'), ('scope', 'str'), ('route', 'str'), ('via', 'str'),
                       ('quote', 'str')] + PROV,


    'penalty_tier_retirements': [('tier_id', 'str'), ('statute_node', 'str'), ('cite', 'str'), ('fate', 'str'), ('now_kind', 'str'),
                                 ('now_id', 'str'), ('now_step', 'int'), ('why', 'str'), ('quote', 'str'), ('quote_statute_id', 'str'),
                                 ('target_quote', 'str'), ('target_quote_statute_id', 'str')] + PROV,


    'penalty_fact_rungs': [('tier_id', 'str'), ('rung_step', 'int'), ('fact_kind', 'str'), ('deciding_fact', 'str'), ('quote', 'str'),
                           ('rule', 'str')] + PROV,

    'penalty_offense_classes': [('offense_class', 'str'), ('rank', 'int'), ('term_more_than_days', 'int'), ('term_up_to_days', 'int'),
                                ('life_or_death', 'bool'), ('no_imprisonment', 'bool'), ('quote', 'str')] + PROV,
    'penalty_fine_schedules': [('offense_class', 'str'), ('schedule', 'str'), ('individual_max_dollars', 'bigint'),
                               ('organization_max_dollars', 'bigint'), ('individual_max_if_death_dollars', 'bigint'),
                               ('organization_max_if_death_dollars', 'bigint'), ('alternative', 'str'), ('quote', 'str')] + PROV,
}


LINK_TABLES = {
    'law_units': [('law_id', 'str'), ('division', 'str'), ('title', 'str'), ('subtitle', 'str'), ('part', 'str'), ('law_section', 'str'),
                  ('law_subsection', 'str'), ('unit_printed', 'str'), ('code_section', 'str'), ('code_unit', 'str'), ('relation', 'str'),
                  ('stat', 'str'), ('basis', 'str')] + PROV,
    'penalty_scopes': [('scope_id', 'str'), ('owner_id', 'str'), ('statute_node', 'str'), ('target_ids', 'list'), ('target_kind', 'str'),
                       ('phrase', 'str'), ('scope_word', 'str'), ('rule', 'str'), ('scope_basis', 'str'), ('scope_node', 'str'),
                       ('law_id', 'str'), ('law_unit', 'str'), ('note_section', 'str'), ('note_text', 'str'), ('member_count', 'int'),
                       ('read_member_count', 'int'), ('named_apart_count', 'int'), ('agreement', 'str'), ('confidence', 'str')] + PROV,
    'penalty_scope_sections': [('scope_id', 'str'), ('statute_node', 'str'), ('in_scope', 'bool')] + PROV,
    'grant_unit_checks': [('target_id', 'str'), ('cfr_part', 'str'), ('answer', 'str'), ('sections', 'list'), ('sections_dropped', 'list'),
                          ('basis', 'str'), ('quote', 'str'), ('model', 'str'), ('effort', 'str'), ('date', 'str'), ('pack', 'str')] + PROV,


    'penalty_target_corrections': [('target_id', 'str'), ('field', 'str'), ('old_value', 'str'), ('new_value', 'str'), ('rule', 'str'),
                                   ('words', 'str'), ('reason', 'str')] + PROV,


    'penalty_chains': [('chain_id', 'str'), ('statute_node', 'str'), ('chain_kind', 'str'), ('prohibition_node', 'str'),
                       ('prohibition_route', 'str'), ('prohibition_paragraphs', 'list'), ('penalty_node', 'str'), ('penalty_target_id', 'str'),
                       ('tier_ids', 'list'), ('term', 'str'), ('link_words', 'str'), ('definition_quote', 'str'), ('prohibition_quote', 'str'),
                       ('penalty_quote', 'str'), ('object_scope_id', 'str'), ('object_domain', 'str'), ('confidence', 'str')] + PROV,


    'reach_subject_terms': [('owner_kind', 'str'), ('owner_id', 'str'), ('why', 'str'), ('terms', 'list'), ('required_terms', 'list'),
                            ('match_level', 'str'), ('words', 'str')] + PROV,
    'reach_routes': [('target_id', 'str'), ('route', 'str'), ('grant_statute_id', 'str'), ('cfr_node_id', 'str'), ('section_number', 'str'),
                     ('quote', 'str')] + PROV,

    'act_heading_cites': [('grant_statute_id', 'str'), ('cfr_section_id', 'str'), ('act_names', 'list'), ('named_in', 'str')] + PROV,
    'act_penalty_names': [('statute_id', 'str'), ('act_names', 'list')] + PROV,
    'target_agency_limits': [('target_id', 'str'), ('agency_ids', 'list'), ('cfr_node_ids', 'list'), ('how', 'str'),
                             ('imposing_cfr_node_ids', 'list')] + PROV,
    'reach_duty_checks': [('target_id', 'str'), ('cfr_section_id', 'str'), ('test_name', 'str'), ('is_duty_shown', 'bool'),
                          ('is_subject_test_replaced', 'bool'), ('is_added_to_document_test', 'bool')] + PROV,
    'reach_decisions': [('decision_id', 'str'), ('statute_id', 'str'), ('target_id', 'str'), ('grant_statute_id', 'str'), ('grant_from', 'str'),
                        ('penalty_kind', 'str'), ('cfr_node_id', 'str'), ('node_level', 'str'), ('cfr_part_id', 'str'), ('when_status', 'str'),
                        ('when_basis', 'str'), ('action', 'str'), ('reach_status', 'str'), ('reach_rank', 'int'), ('reach_basis', 'str'),
                        ('priority', 'int'), ('source_file', 'str')] + PROV,
}


REGISTRY_TABLES = {
    'reads': [('read_id', 'str'), ('what_it_read', 'str'), ('model', 'str'), ('interface', 'str'), ('effort', 'str'), ('read_date', 'str'),
              ('prompt_file', 'str'), ('prompt_sha256', 'str'), ('pack_builder', 'str'),
              ('pack_builder_sha256', 'str'), ('scope', 'str'), ('items_read', 'int'), ('answers_file', 'str'), ('answers_sha256', 'str'),
              ('grade_files', 'list'), ('grade_results', 'str'), ('tokens', 'bigint'), ('token_basis', 'str'), ('feeds', 'list'),
              ('status', 'str'), ('notes', 'str')] + PROV[:2],
    'column_sources': [('table_name', 'str'), ('column_name', 'str'), ('source_class', 'str'), ('read_id', 'str'), ('script', 'str'),
                       ('rule', 'str'), ('provenance_kind', 'str'), ('provenance', 'str')],
}


MAP_TABLES = {
    'usc_title_summaries': [('usc_node_id', 'str'), ('summary', 'str'), ('organization', 'str'), ('crime_relevance', 'str')],
    'usc_unit_summaries': [('usc_node_id', 'str'), ('summary', 'str'), ('shape', 'str'), ('also_shapes', 'list'), ('status_terms', 'list'),
                           ('place_kind', 'str'), ('who_must_comply', 'str'), ('notes', 'str')],
    'cfr_unit_summaries': [('cfr_node_id', 'str'), ('summary', 'str'), ('shape', 'str'), ('also_shapes', 'list'), ('who_must_comply', 'str'),
                           ('notes', 'str')],
    'cfr_part_duty_labels': [('cfr_part_id', 'str'), ('duties', 'str'), ('rule_kind', 'str')],
}


CIVIL_TABLES = {
    'civil_penalty_sections': [('statute_id', 'str'), ('kind', 'str'), ('reader_notes', 'str')],
    'civil_penalties': [('civil_penalty_id', 'str'), ('statute_id', 'str'), ('position', 'int'), ('cite', 'str'),
                        ('paragraph_id', 'str'), ('conduct_quote', 'str'), ('liable', 'str'), ('mental_state', 'str'),
                        ('imposed_by', 'str'), ('imposing_officials', 'list'), ('amount_quote', 'str')],
    'civil_penalty_amounts': [('civil_penalty_id', 'str'), ('rung', 'int'), ('condition', 'str'), ('max_amount_printed', 'str'),
                              ('max_usd', 'float'), ('min_amount_printed', 'str'), ('min_usd', 'float'), ('amount_basis', 'str'),
                              ('amount_basis_printed', 'str'), ('quote', 'str')],
    'civil_penalty_pointers': [('civil_pointer_id', 'str'), ('statute_id', 'str'), ('position', 'int'), ('quote', 'str'),
                               ('penalty_cite_printed', 'str'), ('penalty_statute_id', 'str'), ('penalty_subsection', 'str')],
    'civil_penalty_targets': [('target_id', 'str'), ('owner_id', 'str'), ('statute_id', 'str'), ('position', 'int'),
                              ('target_kind', 'str'), ('instrument_kind', 'str'), ('target_statute_id', 'str'), ('subsection', 'str'),
                              ('target_paragraph_id', 'str'), ('unit_words', 'str'), ('unit_named', 'str'), ('quote', 'str')],
}


CONDITION_FIELDS = [('paragraph_id', 'str'), ('condition_printed', 'str'), ('incorporation_kind', 'str'), ('under_statute_ids', 'list'),
                    ('under_printed', 'list'), ('quote', 'str')]
DEFINITION_TABLES = {
    'statute_definitions': [('definition_id', 'str'), ('statute_id', 'str'), ('paragraph_id', 'str'), ('term', 'str'), ('kind', 'str'),
                            ('scope_kind', 'str'), ('scope_node_ids', 'list'), ('scope_quote', 'str'), ('quote', 'str'),
                            ('using_statute_ids', 'list'), ('tier_ids', 'list'), ('is_term_of_punished_conduct', 'bool'), ('why', 'str'),
                            ('agency_law_conditions', 'condition_list'), ('reader_notes', 'str')],
}


DUTY_LABELS = ('duties on the public', 'procedure or organization', 'grant or program criteria', 'definitions, purpose or scope', 'empty')
DUTY_TABLES = {
    'cfr_section_duties': [('cfr_section_id', 'str'), ('duty_label', 'str'), ('provenance_kind', 'str'), ('read_id', 'str'), ('load_id', 'str')],
}


SUCCESSOR_STATUSES = ('named', 'no successor found', 'successor described, not mapped', 'not stated')
SUCCESSOR_PROVENANCE = ('official source + script', 'model read')


SUCCESSOR_LOAD_STATUSES = ('named',)
CHAIN_OUTCOMES = ('current successor', 'no successor found', 'not stated')
SUCCESSOR_TABLES = {
    'cfr_section_successors': [('cfr_successor_id', 'bigint'), ('old_cfr_section_id', 'str'), ('old_paragraph', 'str'), ('change_kind', 'str'),
                               ('successor_status', 'str'), ('new_cfr_section_id', 'str'), ('new_paragraph', 'str'), ('change_date', 'date'),
                               ('change_date_precision', 'str'), ('change_date_basis', 'str'), ('change_document_number', 'str'),
                               ('change_fr_document_id', 'str'), ('change_fr_citation', 'str'), ('quote', 'str'), ('quote_kind', 'str'),
                               ('quote_document_number', 'str'), ('source_url', 'str'), ('source_sha256', 'str'), ('lsa_line', 'str'),
                               ('evidence_kinds', 'list'), ('is_document_text_checked', 'bool'), ('mapping_note', 'str'), ('conflict_note', 'str'),
                               ('provenance_kind', 'str'), ('read_id', 'str')],
    'cfr_section_current_successors': [('cfr_successor_id', 'bigint'), ('current_cfr_section_id', 'str'),
                                       ('chain_outcome', 'str'), ('chain_cfr_section_ids', 'list'), ('n_changes', 'int'), ('last_change_date', 'date')],
}


LINK_CHECKS = ('kept', 'no duty', 'disputed')
PROHIBITION_TABLES = {
    'prohibition_sections': [('cfr_section_id', 'str'), ('has_conduct', 'bool'), ('has_government_conduct', 'bool'), ('binds', 'str'),
                             ('reader_notes', 'str'), ('n_counted_items', 'bigint'), ('n_acts', 'bigint'), ('read_id', 'str'),
                             ('provenance_kind', 'str'), ('duty_kind_provisional', 'str'), ('duty_kind_basis', 'str')],
    'prohibition_items': [('cfr_section_id', 'str'), ('paragraph_printed', 'str'), ('paragraph_id', 'str'), ('item_kind', 'str'),
                          ('subject', 'str'), ('quote', 'str'), ('is_counted', 'bool'), ('n_acts', 'bigint'), ('read_id', 'str'),
                          ('provenance_kind', 'str')],
    'prohibition_route_answers': [('cfr_section_id', 'str'), ('statute_id', 'str'), ('penalty_kind', 'str'),
                                  ('asked_as', 'str'), ('is_reached', 'bool'), ('reason', 'str'), ('has_conduct_in_pack', 'bool'),
                                  ('link_check', 'str'), ('read_id', 'str'), ('provenance_kind', 'str')],
    'prohibition_link_sample_checks': [('cfr_section_id', 'str'), ('statute_id', 'str'), ('penalty_kind', 'str'), ('sample_result', 'str'),
                                       ('is_reached_astra', 'bool'), ('is_reached_sol', 'bool'), ('astra_reason', 'str'), ('sol_reason', 'str')],
}


STATUTE_CRIME_TABLES = {
    'statute_crime_sections': [('statute_id', 'str'), ('creates_crime', 'str'), ('crime_quote', 'str'), ('n_crimes_baker', 'bigint'),
                               ('n_acts', 'bigint'), ('n_items', 'bigint'), ('max_prison_months', 'int'), ('offense_class', 'str'),
                               ('fine_stated_max_usd', 'float'), ('fine_max_individual_usd', 'float'), ('penalized_statute_ids', 'list'),
                               ('penalized_printed', 'list'), ('is_regulation_penalty', 'bool'), ('regulation_quote', 'str'),
                               ('activity_id', 'str'), ('confidence', 'str'), ('review_status', 'str'), ('model', 'str'),
                               ('screen_route', 'str'), ('reader_notes', 'str'), ('read_id', 'str'), ('provenance_kind', 'str')],
    'statute_crime_items': [('statute_id', 'str'), ('item_number', 'int'), ('paragraph_printed', 'str'), ('conduct', 'str'),
                            ('conduct_quote', 'str'), ('n_acts', 'bigint'), ('max_prison_printed', 'str'), ('max_prison_months', 'int'),
                            ('prison_quote', 'str'), ('offense_class', 'str'), ('fine_printed', 'str'), ('fine_quote', 'str'),
                            ('mental_state_words', 'list'), ('mental_state', 'str'), ('mental_state_quote', 'str'), ('is_counted', 'bool'),
                            ('not_counted_reason', 'str'), ('read_id', 'str'), ('provenance_kind', 'str')],
}
TYPED_TABLES = {**PENALTY_TABLES, **LINK_TABLES, **REGISTRY_TABLES, **MAP_TABLES, **CIVIL_TABLES, **DEFINITION_TABLES, **DUTY_TABLES,
                **SUCCESSOR_TABLES, **PROHIBITION_TABLES, **STATUTE_CRIME_TABLES}
NODE_KINDS = {'meta', 'statute', 'usc_paragraph', 'cfr_section', 'paragraph', 'prohibition', 'restriction_type', 'place_entry', 'place', 'activity', 'case', 'standard', 'public_law', 'rule_version', 'agency', 'cfr_chapter', 'fr_document'}
EDGE_KINDS = {'makes_criminal', 'punished_by', 'incorporates', 'implements', 'instance_of', 'changed_by', 'construes', 'matches_activity', 'refers_to', 'element_of', 'authorizes', 'enacted_by', 'amended_by', 'version_of', 'parent', 'issued_by'}

_ws = re.compile(r'\s+')


def norm_text(text):
    return _ws.sub(' ', unicodedata.normalize('NFC', text or '')).strip()


def fingerprint(text):
    t = norm_text(text)
    return hashlib.sha256(t.encode('utf-8')).hexdigest()[:16] if t else ''


def cfr_id(cite, jurisdiction='us'):

    m = re.match(r'\s*(\d+)\s*C\.?F\.?R\.?\s*(?:§+\s*)?(.+?)\s*$', cite)
    if not m:
        raise ValueError(f'not a CFR cite: {cite!r}')
    return f'{jurisdiction}:cfr:{m.group(1)}:{m.group(2)}'


_PART_WORD = re.compile(r'\b(sub)?parts?\b|\s', re.I)


def cfr_part_level(section):


    return bool(_PART_WORD.search(section)) or '.' not in section


def cite_from_cfr_id(node_id):
    _, _, t, s = node_id.split(':', 3)
    return f'{t} CFR {s}'


def usc_id(cite, jurisdiction='us'):

    m = re.match(r'\s*(\d+[A-Za-z]?)\s*U\.?\s*S\.?\s*C\.?\s*(?:App\.?\s*)?(?:§+\s*)?(.+?)\s*$', cite)
    if not m:
        raise ValueError(f'not a U.S.C. cite: {cite!r}')
    return f'{jurisdiction}:usc:{m.group(1)}:{m.group(2)}'


_CODE_NAMES = {}


def _code_section_names(title):


    t = str(title).lstrip('0').lower()
    if t not in _CODE_NAMES:
        names = {}
        for c in (os.environ.get('USCODE_DIR'), os.environ.get('RC_USLM_PARSED')):
            files = sorted(Path(c).glob(f'title{t}.uslm*.v4.json'), key=lambda p: [int(x) for x in re.findall(r'\d+', p.name.split('.uslm')[1].split('.v4')[0])]) if c else []
            if files:
                for k in json.load(open(files[-1], encoding='utf-8'))['sections']:
                    names.setdefault(k.lower(), []).append(k)
                break
        _CODE_NAMES[t] = names
    return _CODE_NAMES[t]


def usc_run_on_section(title, section):


    names = _code_section_names(title)
    if not names or not re.fullmatch(r'\d+', section or ''):
        return section
    nums = [int(k) for k in names if k.isdigit()]
    if not nums or int(section) <= max(nums):
        return section
    for k in range(len(section) - 1, 0, -1):
        if section[:k] in names:
            return names[section[:k]][0]
    return section


def usc_section_id(cite, jurisdiction='us'):


    m = re.match(r'\s*(\d+[A-Za-z]?)\s*U\.?\s*S\.?\s*C\.?\s*(?:App\.?\s*)?(?:§+\s*)?([0-9A-Za-z][0-9A-Za-z\-\.]*?)\s*((?:\([0-9A-Za-z]+\))*)'
                 r'(?:\s*(\[[^\[\]]+\])|\s+(note))?\s*(?:et\.?\s*seq\.?)?\s*$', cite)
    if not m:
        raise ValueError(f'not a U.S.C. cite: {cite!r}')
    title, name = m.group(1).upper(), m.group(2)
    spellings = _code_section_names(title).get(name.lower())
    key = (name if name in spellings else sorted(spellings)[0]) if spellings else name.lower()
    return f'{jurisdiction}:usc:{title}:{key}', ' '.join(x for x in (m.group(3), m.group(4) or m.group(5)) if x)


def usc_cite_kind(tail):


    t = tail.strip()
    if re.match(r'ch\.\s*\S+$', t, re.I):
        return 'chapter'
    if re.search(r'\*$', t):
        return 'range'
    if re.search(r'\[[^\[\]]+\]\s*$', t):
        return 'bracketed'
    if re.search(r'\snote$', t):
        return 'note'
    return 'section' if re.match(r'[0-9A-Za-z][0-9A-Za-z\-\.]*(?:\([0-9A-Za-z]+\))*$', t) else 'other'


def slug(s):
    return re.sub(r'[^a-z0-9]+', '-', (s or '').lower()).strip('-')


def jdump(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':')) if obj else ''


def write_typed(rows, table, path):


    import pyarrow as pa
    import pyarrow.parquet as pq
    cols = TYPED_TABLES[table]
    names = {c for c, _ in cols}
    for r in rows:
        extra = set(r) - names
        if extra:
            raise ValueError(f'{table}: unknown columns {sorted(extra)}')
    typ = {'str': pa.string(), 'int': pa.int32(), 'bigint': pa.int64(), 'bool': pa.bool_(), 'list': pa.list_(pa.string()),
           'float': pa.float64()}
    typ['condition_list'] = pa.list_(pa.struct([(f, typ[t]) for f, t in CONDITION_FIELDS]))
    typ['date'] = pa.date32()
    data = {}
    for c, t in cols:
        vals = [r.get(c) for r in rows]
        vals = [None if v in ('', [], None) else (list(v) if t == 'list' else v) for v in vals]
        if t == 'date':
            vals = [v if v is None or isinstance(v, datetime.date) else datetime.date.fromisoformat(str(v)[:10]) for v in vals]
        data[c] = pa.array(vals, typ[t])
    Path(path).parent.mkdir(parents=True, exist_ok=True)


    tmp = f'{path}.part{os.getpid()}'
    atomic_call(pq.write_table, pa.table(data), tmp, compression='zstd')
    os.replace(tmp, path)
    return len(rows)


def write_table(rows, table, path):

    import pyarrow as pa
    import pyarrow.parquet as pq
    cols = TABLE_COLUMNS[table]
    data = {}
    for c in cols:
        vals = [r.get(c) for r in rows]
        if c == 'chosen':
            data[c] = pa.array([bool(v) for v in vals], pa.bool_())
        elif c == 'role':
            data[c] = pa.array([v or 'value' for v in vals], pa.string())
        elif c in ('seq', 'n'):
            data[c] = pa.array([None if v in (None, '') else int(v) for v in vals], pa.int64())
        else:
            data[c] = pa.array([None if v in (None, '') else (v if isinstance(v, str) else jdump(v) if isinstance(v, (dict, list)) else str(v)) for v in vals], pa.string())
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    atomic_call(pq.write_table, pa.table(data), path, compression='zstd')
    return len(rows)
