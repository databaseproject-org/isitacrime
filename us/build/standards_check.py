"""Check supplied federal databases against the schema and data rules. Write the findings."""


from us.build.resources import configured_path
try:
    from us.build.atomic import atomic_open, atomic_call
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[2]))
    from us.build.atomic import atomic_open, atomic_call
import argparse
import ast
import csv
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(os.environ.get('RC_ROOT', Path.cwd()))


DATABASES = {
    'rules': Path(os.environ.get('RC_RULES_DB', ROOT / 'US/federal_rules.duckdb')),
    'reference': Path(os.environ.get('RC_REFERENCE_DB', ROOT / 'US/federal_reference.duckdb')),
    'enforcement': Path(os.environ.get('RC_ENFORCEMENT_DB', ROOT / 'US/federal_enforcement.duckdb')),
}

PREVIOUS = {
    'rules': configured_path('RC_PREVIOUS_RULES_DB'),
    'reference': configured_path('RC_PREVIOUS_REFERENCE_DB'),
}
REPORT_ONLY = set()


FAIL_CLASSES = ('reused_id', 'vanished_link_target', 'dangling_reference')


CLEARED = {
    'rules': ('text_boolean', 'json_as_text', 'packed_list', 'empty_string_for_none', 'provenance_missing',
              'cross_database_edge', 'typed_data_in_graph', 'table_without_builder', 'file_size_over_data',
              'view_definitions_differ'),
    'reference': ('text_date', 'text_boolean', 'json_as_text', 'packed_list', 'empty_string_for_none', 'always_empty_column',
                  'provenance_missing', 'model_table_not_registered', 'cross_database_edge', 'typed_data_in_graph',
                  'table_without_builder', 'build_log_out_of_date', 'stale_build_reference', 'file_size_over_data',
                  'view_definitions_differ'),


    'enforcement': ('text_date', 'text_boolean', 'json_as_text', 'empty_string_for_none', 'provenance_missing',
                    'model_table_not_registered', 'cross_database_edge', 'typed_data_in_graph', 'view_definitions_differ'),
}
BASELINE = Path(__file__).with_name('standards_baseline.csv')
SAMPLE_ROWS = 50000
SAMPLE_SEED = 42
THREADS = 2

CLASSES = {
    'text_date': 'a date or time stored as text (VARCHAR), or as a number in a column named as a date',
    'text_boolean': 'a yes/no fact stored as text or as a 0/1 integer instead of BOOLEAN',
    'json_as_text': 'JSON stored in a VARCHAR column instead of the JSON type or typed columns',
    'packed_list': 'a list packed into delimited text (or a view that flattens a list column to text) instead of a LIST',
    'empty_string_for_none': "'' , blanks or a sentinel word ('none', 'not found') where NULL means none",
    'always_empty_column': 'a column NULL or empty on every row (or a table with no rows), or filled on a negligible share',
    'version_label': 'a version, round, phase, build or date label in a name or a data value (skill section 1)',
    'repeated_fact': 'the same fact stored again: one value on every row, columns that are functions of a repeated key (a '
                     'lookup stored wide), one-to-one recodings, the same key-to-value pairs in two tables (skill 4c)',
    'duplicate_id_kind': 'one thing under two id spellings: a retired spelling, a printed cite with no id column beside it, an '
                         'id with an empty segment',
    'provenance_missing': 'a table with no provenance_kind and no registry row, provenance text with no kind, or a value '
                          'outside the provenance vocabulary',
    'model_table_not_registered': 'rows fed by a model read with no read_id that names a row of reads',
    'reused_id': 'an id that named one thing in an earlier build and names a different thing now (node_id_changes and the other '
                 'old-to-new maps)',
    'vanished_link_target': 'a link inside one database whose target id is not there',
    'dangling_reference': 'a reference into another database whose target id is not there',
    'cross_database_edge': 'a graph edge or fact that points at a row of another database (references between databases are '
                           'typed columns, not graph edges)',
    'singular_table_name': 'a table or view name that is not plural (table names are plural)',
    'name_outside_dictionary': 'a column name that is not the dictionary name for its concept (id kinds, units, counts, dates, '
                               'booleans, overloaded words)',
    'doc_states_live_count': 'a README, DESIGN, SOURCES or other prose doc that states a live row count or a build number '
                             '(counts live in SCHEMA.md and CHANGELOG.md)',
    'unreachable_script': 'a script no run list reaches (Makefile, *.mk, run_*.sh, us.build.build, the incremental steps, the unit '
                          'test runner), directly or through imports',
    'typed_data_in_graph': 'records kept as graph facts, node attrs or edge attrs and read back by a view, dense on their node '
                           'kind, or with a key inside the field name',
    'table_without_builder': 'a table no script in the tree creates or writes',
    'build_log_out_of_date': "the last build_log row's row counts differ from the live tables",
    'stale_build_reference': 'a value that names a build of a database other than its current build',
    'file_size_over_data': 'a database file holding a large share of free blocks (compact after big loads, skill 4c)',
    'view_definitions_differ': 'a view with one name in two databases and different columns',
    'layout': 'tree layout: loose files, empty folders, temp leftovers, a missing doc set, nonstandard doc names, a component in '
              'the wrong domain, a database below its jurisdiction level, model-read folders not named reads/',
}


ID_KINDS = {
    'statute':        ('statute_id',        r'us:usc:\d+[A-Za-z]?:[0-9A-Za-z][0-9A-Za-z.\-*]*(_to_[0-9A-Za-z.\-]+)?', 'rules.nodes'),
    'paragraph':      ('paragraph_id',      r'us:(?:cfr|usc):\d+[A-Za-z]?:[^#\s!]+#\S+', 'rules.nodes'),
    'rule_version':   ('rule_version_id',   r'us:cfr:[^@\s#!]+@\d{4}-\d{2}-\d{2}', 'rules.nodes'),
    'cfr_section':    ('cfr_section_id',    r'us:cfr:\d+:\d+[A-Za-z]*(-\d+[A-Za-z]*)?\.[0-9A-Za-z.\-()]+', 'rules.nodes'),
    'cfr_part':       ('cfr_part_id',       r'us:cfr:\d+:\d+[A-Za-z]*(-\d+[A-Za-z]*)?', 'rules.nodes'),
    'cfr_level':      ('cfr_node_id',       r'us:cfr:\d+(?::(?:subtitle|ch|subch|part|subpart):[^#@!\s]+)+', 'rules.nodes'),
    'usc_level':      ('usc_node_id',       r'us:usc:\d+[A-Za-z]?(?::(?:subtitle|division|subdivision|ch|subch|part|subpart):[^#@!\s]+)+', 'rules.nodes'),
    'fr_document':    ('fr_document_id',    r'us:fr:\d+:\d+', 'rules.nodes'),
    'law':            ('law_id',            r'us:(?:pl:\d+-\d+|act:\d{4}-\d{2}-\d{2}:\S+)', 'rules.nodes'),
    'penalty_part':   (None,                r'us:usc:[^!\s]+!(tier|offense|grade|ladder|enhancement|target|scope|limit|civil|civil_pointer):\S+', 'rules.penalty_*'),
    'place_rule':     ('place_rule_id',     r'us:pentry:\S+', 'reference.place_rules'),
    'place':          ('place_id',          r'us:place:\S+', 'reference.places'),
    'case':           ('case_id',           r'[a-z]{2,6}:[0-9a-z\-]{1,3}:\d{4}:[a-z]{1,4}:\d+', 'enforcement.cases'),
}
PENALTY_PART_NAMES = {'tier': 'tier_id', 'offense': 'offense_id', 'grade': 'grade_id', 'ladder': 'ladder_id',
                      'enhancement': 'enhancement_id', 'target': 'target_id', 'scope': 'scope_id', 'limit': 'limit_id',
                      'civil': 'civil_penalty_id', 'civil_pointer': 'civil_pointer_id'}
GRAPH_KINDS = ('statute', 'paragraph', 'rule_version', 'cfr_section', 'cfr_part', 'cfr_level', 'usc_level', 'fr_document', 'law')

RETIRED_ID_SPELLINGS = [
    (r'^us:agency:', 'agency', "agency_id (the slug, e.g. 'national-park-service')"),
    (r'^us:case:', 'court opinion', "document_id 'cl-opinion:<n>' in the enforcement database (case law lives there)"),
    (r'^cfr-[0-9]', 'CFR section', "cfr_section_id 'us:cfr:<title>:<section>'"),
    (r'^us:cfrch:', 'CFR chapter', "'us:cfr:<title>:ch:<chapter>'"),
]

ID_PLACEHOLDERS = {'case_uid': ':-:', 'case_id': ':-:', 'cr_case_uid': ':-:', 'mj_case_uid': ':-:', 'criminal_case_id': ':-:',
                   'magistrate_case_id': ':-:'}

NAME_REFERENCES = {
    'agency': (('reference', 'agencies', 'agency_id'),
               {'agency_id', 'parent_agency_id', 'department_id', 'managing_agency_id', 'merged_into', 'successor_agency_id',
                'issuing_agencies', 'issuing_agency_id'}, None),
    'place': (('reference', 'places', 'place_id'), {'place_id', 'member_places', 'member_place_ids'}, None),
    'place_rule': (('reference', 'place_rules', 'place_rule_id'),
                   {'entry_id', 'place_rule_id', 'merged_entry_ids', 'former_place_rule_id', 'current_entry_id'}, None),
    'restriction_type': (('reference', 'restriction_types', 'restriction_type_id'),
                         {'restriction_type_id', 'parent_restriction_type_id'}, None),
    'activity': (('reference', 'activities', 'activity_id'), {'activity_id'}, {'reference'}),
    'designation': (('reference', 'designations', 'designation_id'), {'designation_id'}, None),
    'read': (('rules', 'reads', 'read_id'), {'read_id'}, None),

    'action': (('enforcement', 'agency_actions', 'action_id'), {'action_id', 'admin_action_id', 'litigation_action_id', 'action_ids'}, {'enforcement'}),
    'charge': (('enforcement', 'charges', 'charge_id'), {'charge_id'}, {'enforcement'}),
    'case': (('enforcement', 'cases', 'case_id'), {'case_id', 'criminal_case_id', 'magistrate_case_id'}, {'enforcement'}),
    'document': (('enforcement', 'documents', 'document_id'), {'document_id'}, {'enforcement'}),
    'entity': (('enforcement', 'entities', 'entity_id'), {'entity_id'}, {'enforcement'}),
    'source': (('enforcement', 'sources', 'source_id'), {'source_id'}, {'enforcement'}),
}

NOT_REFERENCES = {'old_id', 'new_id'}


RULES_TYPED_HOMES = (('acts', 'law_id'), ('fr_documents', 'fr_document_id'), ('rule_versions', 'rule_version_id'))


RETIRED_ID_MAPS = {'rules': (('node_id_changes', 'old_id', 'new_id'), ('penalty_tier_retirements', 'tier_id', 'now_id'))}


SPLIT_MAPS = {('rules', 'penalty_tier_retirements')}

UNRESOLVED_REGISTERS = {('enforcement', 'cited_ids_not_in_rules'),


                        ('rules', 'cfr_section_successors'), ('rules', 'cfr_section_current_successors'),
                        ('enforcement', 'cfr_cite_successors')}

PRINTED = re.compile(r'(^printed_|_printed$)')

SYNONYMS = {
    'statute_node': 'statute_id', 'statute': 'statute_id', 'code_section': 'statute_id', 'regime_key': 'statute_id',
    'penalty_section': 'penalty_statute_id', 'conduct_section': 'conduct_statute_id', 'charged_section': 'charged_statute_id',
    'grant_statute': 'grant_statute_id', 'rule_node_id': 'cfr_section_id (cfr_node_id where the level varies)',
    'node': 'the id kind it holds (cfr_section_id ...)', 'node_id': 'the id kind it holds', 'cfr_section': 'cfr_section_id',
    'paragraph_node': 'paragraph_id', 'target_node': 'the id kind it holds (statute_id)', 'act_id': 'law_id',
    'entry_id': 'place_rule_id', 'from_id': 'the id kind it holds (place_rule_id)', 'current_entry_id': 'place_rule_id',
    'merged_entry_ids': 'place_rule_ids', 'canonical_name': 'agency_name (or <thing>_name)', 'agency_or_court': 'agency_name',
    'issuing_agency': 'agency_id (plus agency_name)', 'case_uid': 'case_id', 'cr_case_uid': 'criminal_case_id',
    'mj_case_uid': 'magistrate_case_id', 'event_uid': 'event_id', 'count_uid': 'count_group_id', 'offense_uid': 'offense_group_id',
    'tier': 'enforcement_tier', 'tier_rule_no': 'enforcement_tier_rule_id', 'source_label': 'source_id',
    'register_id': 'source_id', 'db_charge_source': 'source_id', 'db_source_label': 'source_id', 'fy': 'fiscal_year',
    'source_lane': 'source_id (plus fetched_date)', 'cfr_id': 'cfr_section_id', 'section_key': 'cfr_section_id',
    'cfr_anchor': 'cfr_section_id (plus cfr_cite_printed)', 'fr_slug': 'federal_register_slug', 'lane': 'read_id',
    'layer': 'read_id or load_id', 'filled_by': 'provenance_kind', 'source_kind': 'provenance_kind',
    'source_class': 'provenance_kind', 'store_case_node': 'the opinion id (document_id)', 'store_sections': 'n_sections',
    'store_heading': 'chapter_heading', 'store_text_start': 'text_start', 'build': 'build_number',
}

OVERLOADED = {
    'source': "says which: source_id (an outside dataset), provenance (how the row was made), model (a reader), source_file",
    'tier': 'enforcement_tier in the enforcement database; tier_id is a penalty tier',
    'id': 'the id kind (statute_id ...); a bare id is allowed only as the key of the graph tables nodes and sources',
    'date': '<event>_date (which event)', 'kind': 'one of kind or <x>_type per table, saying what it classifies',
}
BARE_ID_ALLOWED = {('rules', 'nodes'), ('rules', 'sources'), ('rules', 'source_records')}


OWNED_ELSEWHERE = {'fact_families': {'caseload': 'enforcement', 'enforcement_scope': 'enforcement',
                                     'enforcement_actions': 'enforcement', 'enforcement_charges': 'enforcement',
                                     'rulings': 'enforcement'},
                   'node_kinds': {'case': 'enforcement', 'meta': 'enforcement'},
                   'edge_kinds': {'construes': 'enforcement'}}


SPARSE_FACT_FIELDS = set()

NODE_KIND_IDS = {'statute': 'statute', 'cfr_section': 'cfr_section', 'paragraph': 'paragraph', 'fr_document': 'fr_document',
                 'rule_version': 'rule_version', 'public_law': 'law', 'cfr_part': 'cfr_part'}
META_TABLES = {'build_log', 'build_logs', 'build_inputs', 'database_notes', 'reads', 'column_sources', 'loads', 'table_sources',
               'method_def', 'penalty_def', 'artifacts'}

PROVENANCE_TERMS = ('official source', 'script', 'model read', 'hand fix')
PROVENANCE_KIND_COLUMNS = {'provenance_kind'}
OTHER_VOCABULARY_COLUMNS = {('rules', 'column_sources', 'source_class'), ('rules', 'facts', 'source_kind'),
                            ('rules', 'facts_history', 'source_kind')}

PLURAL_WORDS = {'data', 'criteria', 'people', 'media', 'metadata', 'aliases', 'indices', 'children'}
SINGULAR_S = {'status', 'basis', 'analysis', 'census', 'process', 'news', 'series', 'bus', 'class', 'access', 'address', 'loss',
              'gas', 'atlas', 'canvas', 'alias', 'bonus', 'focus', 'corpus', 'apparatus', 'radius', 'axis', 'thesis', 'campus'}


RE_DATE_ISO = r'\d{4}-\d{2}(-\d{2})?([ T]\d{2}:\d{2}(:\d{2}(\.\d+)?)?)?(Z|[+-]\d{2}:?\d{2})?'
RE_DATE_MDY = r'\d{1,2}/\d{1,2}/\d{2,4}( \d{1,2}:\d{2}(:\d{2})?( ?[AP]M)?)?'
RE_DATE_LONG = r'(?i)(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.? \d{1,2},? \d{4}'
RE_DATE_COMPACT = r'(19|20)\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])'
RE_YEAR = r'(19|20)\d{2}'
RE_LIST_SEMI = r'[^;|]{1,60}(\s*[;|]\s*[^;|]{1,60})+'
RE_LIST_COMMA = r'[^\s,;]{1,60}(\s*[^\s,;]{1,60})+'
RE_LIST_URLS = r'https?://\S+([\s;,|]+https?://\S+)+'
BOOL_WORDS = ('yes', 'no', 'y', 'n', 'true', 'false', 't', 'f', 'unknown')
SENTINELS = ('none', 'not checked', 'not found', 'n/a', 'na', 'null', 'unknown', '-', '--', '?', 'tbd', 'missing', 'nan',
             'not recorded', 'not applicable')
DATE_NAME = re.compile(r'(^|_)(date|dates|day|issued|terminated|as_of|built_at|snapshot|posted|filed|filedate|termdate|'
                       r'effective_start|effective_end|valid_from|valid_to|noie|deferral|susp_effect|susp_abeyance|closure_low|'
                       r'closure_loi|first_report|last_report|counts_refreshed|data_as_of|date_pulled|date_retrieved|'
                       r'fetched|published|source_published|pacer_first_seen|status_date)($|_)')
COUNT_NAME = re.compile(r'(^n_|_count$|^count$|counts$|^num_|_num$|_total$|^total|year|^fy$|seq|rank|position|step|level|page|'
                        r'bytes|months|days|chars|^cases$|^violations$|^rows|_rows$|^nops$|^agencies$|sections|_id$|^ord$|'
                        r'build)')
FLAG_NAME = re.compile(r'(^is_|^has_|^in_|^names_|_flag$|_ind$|^individual|^contested$|_ok$|^regulatory$|^primary|_primary$|'
                       r'^verified$|^stub$|^dup_|^existing_|^written_warning$|^invalid_|^knowing_|^loaded$|^in_)')
TEXT_NAME = re.compile(r'(text|quote|title|name|label|note|notes|description|comment|summary|subject|reason|evidence|condition|'
                       r'remarks|address|heading|phrase|words|why|definition|caption|conduct|outcome|disposition|_raw$|printed|'
                       r'sql$|content|details?$|attrs$|attributes|remarks|vessel_info|license|order$|query|what_|how$|'
                       r'charge_text|findings|sanctions|forms$|severity|penalty_text|violation_desc|action_text|program|'
                       r'provenance|basis|meaning|route|scope|status|reading|term$|admission|effect|defined_as|results|'
                       r'model$|reader$|^fine$|pending|^value$|respondent|comparable|table_or_page|_key$|member_id|'
                       r'source$|_source$)')
VALUE_EXCLUDE = re.compile(r'(url|path|file|sha|quote|text|title|name|label|note|description|comment|summary|subject|reason|'
                           r'evidence|condition|remarks|address|heading|phrase|words|why|definition|caption|alias|docket|'
                           r'case_number|native_id|cite|_raw$|printed|query|sql|content|attrs|details|value$|^id$|_id$|_uid$|'
                           r'_ids$|^node$|^src$|^dst$|^parent$|old_id|new_id|key$|_no$|number|identifier|respondent|company|'
                           r'firm|carrier|operator|vessel|facility|location|city|bank|product|model_no|series|^fingerprint$)')
VERSION_TOKEN = re.compile(r'(?i)(?:^|[_\-.:/ (])(v\d+(?:\.\d+)*[a-z]?|(?<=_)r\d+|round_?\d+|second_round|third_round|phase_?\d+|'
                           r'build_?\d+|build \d+|pass_?\d+|prompt v\d+)(?=$|[_\-.:/ )])')
DATESTAMP = re.compile(r'(?:^|[_\-])((?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:[0-2]\d|3[01]))(?=$|[_\-.])')
NAME_SUFFIX = re.compile(r'(?i)(?:^|[_\-])(new|old|final|fix|fixed|tmp|temp|copy|bak|backup|draft|latest)$')

CODE_NUMBER = re.compile(r'^[a-z]+\d+[a-z]?$')
CODE_NUMBER_OK = re.compile(r'^(title|part|ch|cfr|usc|fy|sha256|md5|utf8|s3|x\d+|q\d|h\d|p\d+|v)\d*$')
BUILD_NAMED = re.compile(r'(?i)\b(rules|reference|enforcement)\s+build\s+(\d+)\b')
MODEL_MARK = re.compile(r'(?i)(model:|model read|\bsonnet\b|\bhaiku\b|\bopus\b|\bgpt|claude|\bllm\b|ai_read|gemini|'
                        r'place_types_catalogue)')
MODEL_COLUMNS = {'model', 'reader', 'llm_verdict', 'ai_verdict', 'verdict', 'holding', 'relevance'}
QUOTE = '"'


def qi(name):
    return QUOTE + name.replace(QUOTE, QUOTE * 2) + QUOTE


def sq(s):
    return "'" + str(s).replace("'", "''") + "'"


def is_plural(name):

    if name == 'build_log':
        return True
    w = name.lower().split('_')[-1]
    if w in PLURAL_WORDS:
        return True
    if w in SINGULAR_S or w.endswith(('ss', 'us', 'is')):
        return False
    return w.endswith('s')


def plural_of(name):
    parts = name.split('_')
    w = parts[-1]
    if w.endswith('y') and not w.endswith(('ay', 'ey', 'oy', 'uy')):
        w = w[:-1] + 'ies'
    elif w.endswith(('s', 'x', 'ch', 'sh')):
        w = w + 'es'
    else:
        w = w + 's'
    return '_'.join(parts[:-1] + [w])


def version_labels(text, name=False, code=False):


    if not name:
        text = re.sub(r'https?://[^\s<>]+', '', text, flags=re.I)
    hits = [m.group(1) for m in VERSION_TOKEN.finditer(text)]
    hits += [m.group(1) for m in DATESTAMP.finditer(text)]
    if name:
        stem = re.sub(r'\.[A-Za-z0-9]+$', '', text)
        m = NAME_SUFFIX.search(stem)
        if m:
            hits.append(m.group(0).lstrip('_-'))
        if code:
            words = stem.lower().split('_')
            if len(words) > 1 and re.fullmatch(r'\d', words[-1]):
                hits.append('_' + words[-1])
            hits += [w for w in words if CODE_NUMBER.match(w) and not CODE_NUMBER_OK.match(w)]
    return sorted(set(hits))


def provenance_kind_ok(value):
    return all(p.strip() in PROVENANCE_TERMS for p in str(value).split('+'))


class Check:
    @staticmethod
    def structural_tables():

        from us.build.structural_cleanup import LOOKUPS

        return {(database, table + suffix): table for database, plans in LOOKUPS.items()
                for table, definitions in plans.items()
                for suffix in ['_records', *['_' + suffix for suffix, _, _ in definitions]]}

    def __init__(self, dbs=None, root=None, tmp=None, log=True, previous=None):
        import duckdb
        from us.build.lib import is_live, live_ok


        inputs = DATABASES if dbs is None else dbs
        self.skipped = {k: str(v) for k, v in inputs.items() if Path(v).exists() and is_live(v) and not live_ok()}
        self.dbs = {k: Path(v) for k, v in inputs.items() if Path(v).exists() and k not in self.skipped}
        self.root = Path(root or ROOT)
        self.rows = []
        self.log = log
        self.tmp = Path(tmp or os.environ.get('TMPDIR') or self.root / 'scratch').resolve()
        self.tmp.mkdir(parents=True, exist_ok=True)
        self.con = duckdb.connect(':memory:', config={'temp_directory': str(self.tmp), 'memory_limit': '6GB',
                                                      'max_temp_directory_size': '4GB'})
        self.con.execute(f"SET threads={THREADS}; "
                         "SET enable_progress_bar=false; SET preserve_insertion_order=false")
        for name, path in self.dbs.items():
            self.con.execute(f'ATTACH {sq(path)} AS {name} (READ_ONLY)')
        for name, path in self.skipped.items():
            print(f'note: {name} not checked: {path} is a live file (set RC_{name.upper()}_DB to a copy, or LIVE_OK=1)',
                  file=sys.stderr)
        self.previous = {}
        for name, path in (previous if previous is not None else (PREVIOUS if dbs is None else {})).items():
            path = Path(path)
            if name in self.dbs and path is not None and path.exists() and path.resolve() != self.dbs[name].resolve():
                if is_live(path) and not live_ok():
                    self.skipped['previous_' + name] = str(path)
                    continue
                self.con.execute(f'ATTACH {sq(path)} AS previous_{name} (READ_ONLY)')
                self.previous[name] = path
        self.tables = {}
        self.views = {}
        self.samples = {}
        self.idkinds = {}
        self.codevals = {}
        self.samplevals = {}
        self.text_dates = set()
        self.t0 = time.time()

    def q(self, sql, params=None):
        return self.con.execute(sql, params or []).fetchall()

    def say(self, msg):
        if self.log:
            print(f'[{time.time() - self.t0:7.1f}s] {msg}', file=sys.stderr, flush=True)

    def add(self, store, table, column, cls, count, example='', detail=''):
        self.rows.append({'store': store, 'table_name': table or '', 'column_name': column or '', 'class': cls,
                          'count': int(count or 0), 'example': str(example or '')[:300], 'detail': str(detail or '')[:500]})


    def profile(self):
        for db in self.dbs:
            base = {r[0] for r in self.q('select table_name from duckdb_tables() where database_name = ?', [db])}
            cols = self.q('select table_name, column_name, data_type from information_schema.columns where table_catalog = ? '
                          'order by table_name, ordinal_position', [db])
            by = {}
            for t, c, ty in cols:
                by.setdefault(t, {})[c] = ty
            for v, sql in self.q('select view_name, sql from duckdb_views() where database_name = ? and not internal', [db]):
                self.views[(db, v)] = {'sql': sql or '', 'cols': by.get(v, {})}
            for t in sorted(base):
                self._profile_table(db, t, by.get(t, {}))

    def _profile_table(self, db, t, cols):
        ft = f'{db}.{qi(t)}'
        exprs, keys = ['count(*)'], []
        for c, ty in cols.items():
            q = qi(c)
            exprs.append(f'count({q})'); keys.append((c, 'nonnull'))
            scalar = not (ty.endswith('[]') or ty.startswith(('STRUCT', 'MAP', 'UNION')))
            if scalar:
                exprs.append(f'approx_count_distinct({q})'); keys.append((c, 'distinct'))
            if ty == 'VARCHAR':
                exprs.append(f"count_if({q} = '')"); keys.append((c, 'empty'))
                exprs.append(f"count_if({q} <> '' and trim({q}) = '')"); keys.append((c, 'blank'))
            if ty.endswith('[]'):
                exprs.append(f'count_if(len({q}) = 0)'); keys.append((c, 'empty_list'))
            if ty in ('BIGINT', 'INTEGER', 'SMALLINT', 'TINYINT', 'HUGEINT', 'UBIGINT', 'UINTEGER'):
                exprs.append(f'min({q})'); keys.append((c, 'min'))
                exprs.append(f'max({q})'); keys.append((c, 'max'))
        r = self.q(f'select {", ".join(exprs)} from {ft}')[0]
        info = {'rows': r[0], 'cols': {c: {'type': ty} for c, ty in cols.items()}}
        for (c, k), v in zip(keys, r[1:]):
            info['cols'][c][k] = v
        self.tables[(db, t)] = info
        if info['rows']:
            self._sample(db, t, info)

    def _sampled(self, sql):


        self.con.execute('SET threads=1')
        try:
            self.con.execute(sql)
        finally:
            self.con.execute(f'SET threads={THREADS}')

    def _sample(self, db, t, info):
        ft = f'{db}.{qi(t)}'
        n = info['rows']
        src = f'(select * from {ft} using sample reservoir({SAMPLE_ROWS} rows) repeatable ({SAMPLE_SEED}))' if n > SAMPLE_ROWS else ft
        self._sampled(f'create or replace temp table s as select * from {src}')
        vc = [c for c, x in info['cols'].items() if x['type'] == 'VARCHAR']
        stats = {}
        for i in range(0, len(vc), 40):
            chunk = vc[i:i + 40]
            exprs = []
            for c in chunk:
                q = qi(c)
                nz = f"{q} is not null and {q} <> ''"
                exprs += [f'count_if({nz})',
                          f"count_if(regexp_full_match({q}, {sq(RE_DATE_ISO)}))",
                          f"count_if(regexp_full_match({q}, {sq(RE_DATE_MDY)}))",
                          f"count_if(regexp_full_match({q}, {sq(RE_DATE_LONG)}))",
                          f"count_if(regexp_full_match({q}, {sq(RE_DATE_COMPACT)}))",
                          f"count_if(regexp_full_match({q}, {sq(RE_YEAR)}))",
                          f"count_if(lower(trim({q})) in ({', '.join(sq(b) for b in BOOL_WORDS)}))",
                          f"count_if(({q} like '{{%' or {q} like '[%') and json_valid({q}))",
                          f"count_if(regexp_full_match({q}, {sq(RE_LIST_SEMI)}))",
                          f"count_if(regexp_full_match({q}, {sq(RE_LIST_COMMA)}))",
                          f"count_if(regexp_full_match({q}, {sq(RE_LIST_URLS)}))",
                          f"count_if(lower(trim({q})) in ({', '.join(sq(b) for b in SENTINELS)}))",
                          f'avg(length({q}))',
                          f"count_if(regexp_matches({q}, '^[a-z][a-z0-9_-]*:'))",
                          f'count(distinct {q})']
            r = self.q(f'select {", ".join(exprs)} from s')[0]
            names = ['nz', 'iso', 'mdy', 'long', 'compact', 'year', 'bool', 'json', 'semi', 'comma', 'urls', 'sentinel', 'avglen',
                     'prefixed', 'sdistinct']
            for j, c in enumerate(chunk):
                stats[c] = dict(zip(names, r[j * len(names):(j + 1) * len(names)]))
        sn = self.q('select count(*) from s')[0][0]
        for c in stats:
            stats[c]['srows'] = sn

        for c in vc:
            st = stats[c]
            if not st['nz']:
                continue
            vals = [x[0] for x in self.q(f"select {qi(c)} v, count(*) from s where {qi(c)} is not null and {qi(c)} <> '' "
                                          f'group by 1 order by 2 desc limit 3000')]
            self.samplevals[(db, t, c)] = vals[:300]
            if st['prefixed'] / st['nz'] >= 0.5 or re.search(r'_id$|_uid$|^id$|_node$|^node$|^src$|^dst$|^parent$|_section$|statute',
                                                              c):
                self.idkinds[(db, t, c)] = self._kind_of(vals)
            if st['sdistinct'] <= 2000 and not VALUE_EXCLUDE.search(c.lower()):
                self.codevals[(db, t, c)] = vals
        for c, x in info['cols'].items():
            if x['type'] == 'VARCHAR[]':
                vals = [v[0] for v in self.q(f'select distinct unnest({qi(c)}) from s limit 3000') if v[0]]
                if vals:
                    self.idkinds[(db, t, c)] = self._kind_of(vals)
        self.samples[(db, t)] = stats

    @staticmethod
    def _kind_of(vals):

        if not vals:
            return (None, 0)
        counts = {}
        for v in vals:
            for k, (_n, rx, _h) in ID_KINDS.items():
                if re.fullmatch(rx, v):
                    counts[k] = counts.get(k, 0) + 1
                    break
        if not counts:
            return (None, 0)
        k = max(counts, key=counts.get)
        graph = sum(n for kk, n in counts.items() if kk in GRAPH_KINDS)
        if k in GRAPH_KINDS and graph / len(vals) >= 0.8 and counts[k] / len(vals) < 0.8:
            return ('graph_mixed', graph / len(vals))
        return (k, counts[k] / len(vals))


    def check_types(self):
        for (db, t), info in self.tables.items():
            n = info['rows']
            if not n:
                continue
            st = self.samples.get((db, t), {})
            ft = f'{db}.{qi(t)}'
            full = []
            for c, x in info['cols'].items():
                ty, lc = x['type'], c.lower()
                s = st.get(c)
                if s and s['nz']:
                    nz = s['nz']
                    dates = s['iso'] + s['mdy'] + s['long']
                    named_date = bool(DATE_NAME.search(lc))
                    if ty == 'VARCHAR' and (dates / nz >= 0.9 or (named_date and (dates + s['year'] + s['compact']) / nz >= 0.9)):
                        expr = (f"count_if(regexp_full_match({qi(c)}, {sq(RE_DATE_ISO)}) or regexp_full_match({qi(c)}, "
                                f"{sq(RE_DATE_MDY)}) or regexp_full_match({qi(c)}, {sq(RE_DATE_LONG)}) or "
                                f"regexp_full_match({qi(c)}, {sq(RE_DATE_COMPACT)}) or regexp_full_match({qi(c)}, {sq(RE_YEAR)}))")
                        forms = [f for f, k in (('YYYY-MM-DD and longer', 'iso'), ('month/day/year', 'mdy'),
                                                ('month name', 'long'), ('YYYYMMDD', 'compact'), ('year only', 'year')) if s[k]]
                        full.append((c, 'text_date', expr, 'forms in the sample: ' + ', '.join(forms)))
                    elif ty == 'VARCHAR' and s['bool'] / nz >= 0.95 and s['sdistinct'] <= 4:
                        full.append((c, 'text_boolean',
                                     f"count_if(lower(trim({qi(c)})) in ({', '.join(sq(b) for b in BOOL_WORDS)}))",
                                     'yes/no words as text'))
                    elif ty == 'VARCHAR' and s['sdistinct'] == 1 and FLAG_NAME.search(lc):
                        full.append((c, 'text_boolean', f'count({qi(c)})', 'one text value or NULL used as a flag'))
                    if ty == 'VARCHAR' and s['json'] / nz >= 0.5:
                        full.append((c, 'json_as_text', f"count_if(json_valid({qi(c)}) and ({qi(c)} like '{{%' or {qi(c)} like '[%'))",
                                     'JSON objects or arrays in VARCHAR'))
                    elif ty == 'VARCHAR' and c != 'lsa_line' and not TEXT_NAME.search(lc) and (s['avglen'] or 0) < 200 and (
                            s['semi'] / nz >= 0.1 or s['urls'] / nz >= 0.05 or
                            (s['comma'] / nz >= 0.2 and re.search(r'(s|_ids|numbers|urls)$', lc))):
                        full.append((c, 'packed_list',
                                     f"count_if(regexp_full_match({qi(c)}, {sq(RE_LIST_SEMI)}) or "
                                     f"regexp_full_match({qi(c)}, {sq(RE_LIST_COMMA)}) or regexp_full_match({qi(c)}, {sq(RE_LIST_URLS)}))",
                                     'delimited values in one text field'))
                    if ty == 'VARCHAR' and s['sentinel'] and (re.search(r'(_id|_uid|_key|_source|_ids)$', lc) or
                                                             (db, t, c) in self.idkinds):
                        full.append((c, 'empty_string_for_none',
                                     f"count_if(lower(trim({qi(c)})) in ({', '.join(sq(b) for b in SENTINELS)}))",
                                     'a sentinel word in an id or source column'))
                if ty == 'VARCHAR' and (x.get('empty') or x.get('blank')):
                    self.add(db, t, c, 'empty_string_for_none', (x.get('empty') or 0) + (x.get('blank') or 0), "''",
                             f"{x.get('empty') or 0} empty and {x.get('blank') or 0} blank strings of {x['nonnull']} values")
                if ty in ('BIGINT', 'INTEGER', 'SMALLINT', 'TINYINT') and x.get('nonnull') and x.get('min') is not None and \
                        x['min'] >= 0 and x['max'] <= 1 and (FLAG_NAME.search(lc) or (n >= 1000 and not COUNT_NAME.search(lc))):
                    self.add(db, t, c, 'text_boolean', x['nonnull'], f'{ty} 0/1',
                             f'a flag stored as {ty} (values 0 and 1 only)')
                if ty in ('BIGINT', 'INTEGER') and DATE_NAME.search(lc) and x.get('min') and x['min'] >= 19000101:
                    self.add(db, t, c, 'text_date', x['nonnull'], x['min'], 'a date stored as a number')

                nonnull = x.get('nonnull') or 0
                if nonnull == 0:
                    self.add(db, t, c, 'always_empty_column', n, 'NULL', f'NULL on all {n} rows')
                elif ty == 'VARCHAR' and (x.get('empty') or 0) + (x.get('blank') or 0) == nonnull:
                    self.add(db, t, c, 'always_empty_column', n, "''", f'empty or NULL on all {n} rows')
                elif ty.endswith('[]') and (x.get('empty_list') or 0) == nonnull:
                    self.add(db, t, c, 'always_empty_column', n, '[]', f'empty list or NULL on all {n} rows')
                elif n >= 1_000_000 and nonnull / n < 1e-5:
                    self.add(db, t, c, 'always_empty_column', nonnull, '', f'filled on {nonnull} of {n} rows')
            if full:
                exprs = ', '.join(f[2] for f in full)
                r = self.q(f'select {exprs} from {ft}')[0]
                for (c, cls, expr, detail), cnt in zip(full, r):
                    if cnt and cls == 'text_date':
                        self.text_dates.add((db, t, c))
                    if cnt:
                        cond = expr[len('count_if('):-1] if expr.startswith('count_if(') else f'{qi(c)} is not null'
                        ex = self.q(f'select {qi(c)} from {ft} where {cond} limit 1')
                        self.add(db, t, c, cls, cnt, ex[0][0] if ex else '', detail)

        for (db, v), x in self.views.items():
            listcols = {c for (d, t), i in self.tables.items() if d == db for c, cx in i['cols'].items() if cx['type'].endswith('[]')}
            for c, ty in x['cols'].items():
                if ty == 'VARCHAR' and c in listcols:
                    self.add(db, v, c, 'packed_list', 1, '', 'a view turns a list column of its table into text')
        for (d, t), info in self.tables.items():
            if info['rows'] == 0:
                self.add(d, t, '*', 'always_empty_column', 0, '', 'a table with no rows')


    def check_names(self):
        names = [(db, t, 'table') for (db, t) in self.tables] + [(db, v, 'view') for (db, v) in self.views]
        for db, t, what in names:
            for lab in version_labels(t, name=True, code=True):
                self.add(db, t, '', 'version_label', 1, t, f'{what} name carries {lab!r}')
            if not is_plural(t):
                info = self.tables.get((db, t))
                self.add(db, t, '', 'singular_table_name', 1, plural_of(t),
                         f'{what}' + (f' of {info["rows"]} rows' if info else '') + f'; plural: {plural_of(t)}')
        physical = self.structural_tables()
        for (db, t), info in list(self.tables.items()) + [((d, v), {'cols': {c: {'type': ty} for c, ty in x['cols'].items()},
                                                                      'view': True}) for (d, v), x in self.views.items()]:
            cols = info['cols']
            is_view = info.get('view')
            for c, x in cols.items():
                lc = c.lower()
                is_graph_link = (t == 'edges' and c in {'src', 'dst'}) or (t == 'nodes' and c == 'parent')
                if is_graph_link or (physical.get((db, t), t), c) == ('cfr_section_changes', 'date_printed'):
                    continue
                if (t in {'id_changes', 'id_changes_records', 'node_id_changes', 'paragraph_id_changes'}
                        and c in {'old_id', 'new_id'}):
                    continue
                for lab in version_labels(c, name=True, code=True):
                    self.add(db, t, c, 'version_label', 1, c, f'column name carries {lab!r}')
                why = None
                if t=='local_rule_slices' and lc=='source':
                    continue
                if t in {'charge_cites_not_in_rules','cited_ids_not_in_rules'} and lc in {
                    'cited_provision_id','successor_provision_ids'
                }:
                    continue
                if (db, t, lc) == ('enforcement', 'provision_case_counts', 'provision_id') and 'provision_kind' in cols:
                    continue
                if is_view:
                    if lc in SYNONYMS:
                        self.add(db, t, c, 'name_outside_dictionary', 1, c, f'dictionary name: {SYNONYMS[lc]} (view column)')
                    continue
                if lc in SYNONYMS:
                    why = SYNONYMS[lc]
                elif lc in OVERLOADED and not (lc == 'id' and (db, t) in BARE_ID_ALLOWED) and not (
                        lc == 'tier' and db != 'enforcement') and lc != 'kind':
                    why = OVERLOADED[lc]
                elif lc.endswith('_dollars'):
                    why = lc[:-8] + '_usd'
                elif x['type'] in ('BIGINT', 'INTEGER', 'HUGEINT') and (lc.endswith('_count') or lc == 'count' or lc.startswith('num_')):
                    why = 'n_' + re.sub(r'_count$|^num_', '', lc) + ' (counts are n_<thing>)'
                elif x['type'] == 'BOOLEAN' and not re.match(r'(is|has|in)_', lc):
                    why = 'is_/has_/in_' + lc + ' (booleans start is_, has_ or in_)'
                elif x['type'] == 'DATE' and not lc.endswith('_date'):
                    why = re.sub(r'_on$', '', lc) + '_date (dates are <event>_date)'
                elif x['type'].startswith('TIMESTAMP') and not lc.endswith('_at'):
                    why = lc + '_at (times are <event>_at)'
                elif (db, t, c) in self.text_dates and not re.search(r'(_date|_at|_date_raw)$', lc):
                    why = re.sub(r'_raw$', '', lc) + '_date (dates are <event>_date)'
                elif x['type'] in ('BIGINT', 'INTEGER', 'HUGEINT') and re.fullmatch(r'[a-z_]*[a-z]s', lc) and not lc.startswith('n_') \
                        and not re.search(r'(_ms|_days|_months|_years|_bytes|_cents|status|basis|class)$', lc):
                    why = 'n_' + lc + ' (counts are n_<things>)'
                elif (db, t, c) in self.idkinds:
                    k, share = self.idkinds[(db, t, c)]
                    if k and share >= 0.8 and k not in ('graph_mixed',):
                        want = ID_KINDS[k][0]
                        is_reach_target = (db, t, lc) == ('rules', 'reach_decisions', 'target_id') and 'target_paragraph_id' in cols
                        if k == 'penalty_part' or (k == 'paragraph' and is_reach_target):
                            want = None
                        mixed_cfr = k in {'cfr_section', 'cfr_part', 'cfr_level', 'paragraph'} and lc.endswith(('cfr_node_id', 'cfr_node_ids'))
                        mixed_usc = k in {'statute', 'usc_level', 'paragraph'} and lc.endswith(('usc_node_id', 'usc_node_ids'))
                        if want and not (mixed_cfr or mixed_usc or lc.endswith(want) or lc.endswith(want + 's') or (lc == 'id' and (db, t) in BARE_ID_ALLOWED)
                                         or (lc == want.replace('_id', '_ids'))):
                            if not (k == 'case' and lc.endswith('case_uid')):
                                why = f'{want} (its values are {k} ids)'
                if why:
                    self.add(db, t, c, 'name_outside_dictionary', 1, c, f'dictionary name: {why}')

            if not is_view and 'kind' in cols and any(cc == 'type' or cc.endswith('_type') for cc in cols):
                tc = [cc for cc in cols if cc == 'type' or cc.endswith('_type')]
                self.add(db, t, 'kind', 'name_outside_dictionary', 1, 'kind + ' + tc[0],
                         'a kind column and a type column on one table: keep one, or name what each classifies')

    def check_version_values(self):
        latest = {}
        for db in self.dbs:
            try:
                latest[db] = self.q(f'select max(build_number) from {db}.build_log')[0][0]
            except Exception:
                latest[db] = None
        for (db, t, c), vals in self.codevals.items():
            if t == 'build_log':
                continue
            ft = f'{db}.{qi(t)}'
            hit = [v for v in vals if version_labels(v)]
            stale = [v for v in vals for m in BUILD_NAMED.finditer(v)
                     if latest.get(m.group(1).lower()) and int(m.group(2)) != latest[m.group(1).lower()]]
            for cls, vs in (('version_label', hit), ('stale_build_reference', stale)):
                if not vs:
                    continue
                vs = sorted(set(vs))[:500]
                cnt = self.q(f'select count(*) from {ft} where {qi(c)} in ({", ".join(sq(v) for v in vs)})')[0][0]
                labs = sorted({lab for v in vs for lab in version_labels(v)}) if cls == 'version_label' else \
                    sorted({m.group(0) for v in vs for m in BUILD_NAMED.finditer(v)})
                detail = (f'{len(vs)} distinct values carry ' + ', '.join(repr(x) for x in labs[:8])) if cls == 'version_label' else \
                    'names ' + ', '.join(labs[:6]) + '; current: ' + ', '.join(f'{k} build {v}' for k, v in latest.items() if v)
                self.add(db, t, c, cls, cnt, vs[0], detail)


    def check_repetition(self):
        for (db, t), info in self.tables.items():
            n = info['rows']
            if n < 1000:
                continue
            for c, x in info['cols'].items():
                if x.get('distinct') == 1 and x.get('nonnull') == n and c not in ('jurisdiction',):
                    ex = self.q(f'select {qi(c)} from {db}.{qi(t)} limit 1')[0][0]
                    self.add(db, t, c, 'repeated_fact', n, ex, f'one value on every one of {n} rows: a table-level fact '
                                                               '(registry row), not a column')
                elif x.get('distinct') == 1 and x.get('nonnull') == n:
                    ex = self.q(f'select {qi(c)} from {db}.{qi(t)} limit 1')[0][0]
                    self.add(db, t, c, 'repeated_fact', n, ex, f'one value on every one of {n} rows (the database is one '
                                                               'jurisdiction already)')
            if n >= 20000:
                self._functional(db, t, info)
        self._cross_table_pairs()

    def _functional(self, db, t, info):

        scal = [c for c, x in info['cols'].items() if not x['type'].endswith('[]') and not x['type'].startswith(('STRUCT', 'MAP'))
                and x['type'] not in ('DOUBLE', 'FLOAT', 'REAL') and x.get('distinct', 0) > 1]
        st = self.samples.get((db, t), {})
        texty = {c for c in scal if (st.get(c) or {}).get('avglen') and st[c]['avglen'] > 200}
        scal = [c for c in scal if c not in texty]
        if len(scal) < 2:
            return
        self._sampled(f'create or replace temp table s2 as select {", ".join(qi(c) for c in scal)} from '
                      f'{db}.{qi(t)} using sample reservoir({min(SAMPLE_ROWS, info["rows"])} rows) repeatable ({SAMPLE_SEED})')
        sn = self.q('select count(*) from s2')[0][0]
        d = dict(zip(scal, self.q('select ' + ', '.join(f'count(distinct {qi(c)})' for c in scal) + ' from s2')[0]))
        keys = [k for k in scal if 2 <= d[k] <= sn / 5]
        found = []
        for k in keys:
            others = [c for c in scal if c != k and d[c] > 1]
            if not others:
                continue
            r = self.q('select ' + ', '.join(f'count(distinct row({qi(k)}, {qi(c)}))' for c in others) + ' from s2')[0]
            dep = [c for c, v in zip(others, r) if v == d[k]]
            if dep:
                found.append((len(dep), k, dep))
        found.sort(reverse=True)
        done = set()
        for _n, k, dep in found[:3]:
            dep = [c for c in dep if c not in done][:8]
            if not dep:
                continue
            r = self.q(f'select count(*), ' + ', '.join(f'count_if(d{i} > 1)' for i in range(len(dep))) + ' from (select ' +
                       ', '.join(f'count(distinct {qi(c)}) d{i}' for i, c in enumerate(dep)) + f' from {db}.{qi(t)} group by {qi(k)})')[0]
            nkeys, viol = r[0], r[1:]
            held = [c for c, v in zip(dep, viol) if v == 0]
            if not held:
                continue
            rows = info['rows']
            recode = [c for c in held if abs((info['cols'][c].get('distinct') or 0) - (info['cols'][k].get('distinct') or 0)) <= 1
                      and (info['cols'][k].get('distinct') or 0) <= 100]
            if rows / max(nkeys, 1) >= 10 and (len(held) >= 2 or recode):
                done.update(held)
                kind = 'a one-to-one recoding of' if recode and len(held) == len(recode) else 'functions of'
                self.add(db, t, ', '.join(held), 'repeated_fact', rows, f'{k} -> {", ".join(held[:4])}',
                         f'{kind} {k}: {rows} rows repeat {nkeys} keys; store the mapping once in a lookup keyed on {k} '
                         'and join it back in a view')

    def _cross_table_pairs(self):

        idcols = {}
        for (db, t, c), (k, share) in self.idkinds.items():
            if k and share >= 0.8 and (db, t) in self.tables and self.tables[(db, t)]['cols'][c]['type'] == 'VARCHAR':
                idcols.setdefault('graph' if k in GRAPH_KINDS + ('graph_mixed',) else k, []).append((db, t, c))
        for k, cols in idcols.items():
            tabs = {}
            for db, t, c in cols:
                tabs.setdefault((db, t), []).append(c)
            pairs = {}
            for (db, t), keycols in tabs.items():
                info = self.tables[(db, t)]
                if info['rows'] < 100 or info['rows'] > 5_000_000 or t in META_TABLES or t in ('edges', 'facts', 'facts_history'):
                    continue
                for kc in keycols[:1]:
                    for vc in info['cols']:
                        if vc in keycols or re.search(r'^(provenance|source|read_id|jurisdiction|label|text|quote|title|name|'
                                                      r'kind|method|route|basis|confidence|attrs|details|evidence|note)', vc) or \
                                info['cols'][vc]['type'] not in ('VARCHAR',):
                            continue
                        pairs.setdefault(vc, []).append((db, t, kc))
            for vc, where in pairs.items():
                if len(where) < 2:
                    continue
                for i in range(len(where)):
                    for j in range(i + 1, len(where)):
                        (d1, t1, k1), (d2, t2, k2) = where[i], where[j]
                        if (d1, t1) == (d2, t2):
                            continue
                        r = self.q(f'select count(*), count_if(b.k is not null) from (select distinct {qi(k1)} k, {qi(vc)} v from '
                                   f'{d1}.{qi(t1)} where {qi(vc)} is not null) a left join (select distinct {qi(k2)} k, {qi(vc)} v '
                                   f'from {d2}.{qi(t2)}) b on a.k = b.k and a.v = b.v')[0]
                        if r[0] and r[1] / r[0] >= 0.5:
                            self.add(d1, t1, f'{k1}, {vc}', 'repeated_fact', r[1], f'also {d2}.{t2}({k2}, {vc})',
                                     f'{r[1]} of {r[0]} distinct ({k1}, {vc}) pairs are stored again in {d2}.{t2}: one home')


    def _id_sets(self):

        if 'rules' in self.dbs:
            parts = ['select id from rules.nodes']
            for tb, col in (('penalty_tiers', 'tier_id'), ('penalty_offenses', 'offense_id'), ('penalty_grades', 'grade_id'),
                            ('penalty_ladders', 'ladder_id'), ('penalty_enhancements', 'enhancement_id'),
                            ('penalty_targets', 'target_id'), ('penalty_scopes', 'scope_id'), ('penalty_limits', 'limit_id'),
                            ('civil_penalties', 'civil_penalty_id'), ('civil_penalty_pointers', 'civil_pointer_id'),
                            ('civil_penalty_targets', 'target_id')):
                if ('rules', tb) in self.tables:
                    parts.append(f'select {col} from rules.{tb}')
            for tb, col in RULES_TYPED_HOMES:
                relation = self.tables.get(('rules', tb)) or self.views.get(('rules', tb))
                if relation and col in relation['cols']:
                    parts.append(f'select {col} from rules.{tb}')
            self.con.execute('create or replace temp table ids_rules as ' + ' union all '.join(parts))

        parts = [f'select {qi(old)}::varchar id, {sq(t)} via from {db}.{qi(t)}' for db, maps in RETIRED_ID_MAPS.items()
                 for t, old, _new in maps if (db, t) in self.tables and old in self.tables[(db, t)]['cols']]
        self.con.execute('create or replace temp table ids_retired as ' + (' union all '.join(parts) if parts else
                                                                            'select null::varchar id, null::varchar via where false'))
        if 'reference' in self.dbs:
            parts = [f'select {c} id from reference.{t}' for t, c in (('place_rules', 'place_rule_id'), ('place_rules', 'entry_id'), ('places', 'place_id'),
                                                                       ('agencies', 'agency_id'), ('agencies', 'node_id'),
                                                                       ('restriction_types', 'restriction_type_id'))
                     if ('reference', t) in self.tables and c in self.tables[('reference', t)]['cols']]
            self.con.execute('create or replace temp table ids_reference as ' + ' union all '.join(parts))
    def check_ids(self):
        self._id_sets()
        homes_by_name = {}
        for kind, (home, names, dbs) in NAME_REFERENCES.items():
            for nm in names:
                homes_by_name[nm] = (kind, home, dbs)
        todo = []
        map_old = {(db, t, old) for db, maps in RETIRED_ID_MAPS.items() for t, old, _new in maps}
        physical = self.structural_tables()
        for (db, t), info in self.tables.items():
            logical = physical.get((db, t), t)
            if not info['rows'] or (db, logical) in UNRESOLVED_REGISTERS:
                continue
            for c, x in info['cols'].items():
                lc = c.lower()
                if lc in NOT_REFERENCES or (lc == 'id' and (db, t) in BARE_ID_ALLOWED) or PRINTED.search(lc) \
                        or (db, t, c) in map_old:
                    continue
                is_list = x['type'] == 'VARCHAR[]'
                if x['type'] not in ('VARCHAR', 'VARCHAR[]', 'BIGINT', 'INTEGER'):
                    continue
                if lc in homes_by_name:
                    kind, (hd, ht, hc), dbs = homes_by_name[lc]
                    if kind == 'read' and (db, 'reads') in self.tables:
                        hd, ht, hc = db, 'reads', 'read_id'
                    if (dbs and db not in dbs) or (db, t, c) == (hd, ht, hc) or hd not in self.dbs:
                        continue
                    if (db, t, c) in self.idkinds and self.idkinds[(db, t, c)][0] in GRAPH_KINDS + ('graph_mixed', 'penalty_part') \
                            and self.idkinds[(db, t, c)][1] >= 0.8:
                        pass
                    else:
                        todo.append((db, t, c, is_list, hd, f'select {qi(hc)}::varchar id from {hd}.{qi(ht)}', kind))
                        continue
                k, share = self.idkinds.get((db, t, c), (None, 0))
                if not k or share < 0.8:
                    continue
                if k in GRAPH_KINDS or k in ('graph_mixed', 'penalty_part'):
                    if t in ('nodes',) and c == 'id':
                        continue
                    if 'rules' in self.dbs:
                        todo.append((db, t, c, is_list, 'rules', 'select id from ids_rules', k))
                elif k in ('place_rule', 'place') and 'reference' in self.dbs and not (db == 'reference' and c in ('place_rule_id', 'entry_id', 'place_id')
                                                                                     and t in ('place_rules', 'places')):
                    todo.append((db, t, c, is_list, 'reference', 'select id from ids_reference', k))
                elif k == 'case' and 'enforcement' in self.dbs and lc not in homes_by_name and t != 'cases':
                    todo.append((db, t, c, is_list, 'enforcement', 'select case_id id from enforcement.cases', k))
        graph = {('rules', 'edges', 'src'), ('rules', 'edges', 'dst'), ('rules', 'facts', 'node'), ('rules', 'nodes', 'parent'),
                 ('rules', 'facts_history', 'node'),
                 ('rules', 'fingerprints', 'id')}
        seen = {(a, b, c) for a, b, c, *_ in todo}
        for g in graph:
            if g not in seen and (g[0], g[1]) in self.tables and g[2] in self.tables[(g[0], g[1])]['cols'] and g[0] in self.dbs:
                hd = g[0]
                home = 'select id from ids_rules'
                todo.append((g[0], g[1], g[2], False, hd, home, 'graph'))
        for db, t, c, is_list, hd, home, kind in todo:
            ft = f'{db}.{qi(t)}'
            src = f'select unnest({qi(c)})::varchar x from {ft}' if is_list else f'select {qi(c)}::varchar x from {ft}'
            byk = ', kind' if (t == 'edges' and 'kind' in self.tables[(db, t)]['cols']) else ''
            if byk:
                src = (f'select unnest({qi(c)})::varchar x, kind from {ft}' if is_list else f'select {qi(c)}::varchar x, kind from {ft}')
            sent = ', '.join(sq(s) for s in SENTINELS)
            live = (f"x is not null and x <> '' and lower(trim(x)) not in ({sent}) "
                    f'and not exists (select 1 from ({home}) h where h.id = a.x)')
            if hd in RETIRED_ID_MAPS:

                ret = self.q(f'select count(*), count(distinct x), min(x), min(r.via) from ({src}) a join ids_retired r on r.id = a.x '
                             f'where {live}')[0]
                if ret[0]:
                    self.add(db, t, c, 'duplicate_id_kind', ret[0], ret[2], f'{ret[1]} distinct retired ids still in use: '
                             f'map them through {hd}.{ret[3]} to the id that replaced them')
                live += ' and not exists (select 1 from ids_retired r where r.id = a.x)'
            sql = (f"select {'kind' if byk else 'null'} k, regexp_extract(x, '^([a-z\\-]+:[a-z]+)') p, count(*), count(distinct x), "
                   f'min(x) from ({src}) a where {live} group by all order by 3 desc')
            r = self.q(sql)
            if not r:
                continue
            for kk, prefix, cnt, nd, ex in r[:12]:
                other = None
                if db != 'reference' and 'reference' in self.dbs and prefix in ('us:pentry', 'us:agency', 'us:place', 'us:rtype'):
                    other = 'reference'
                if t in ('edges', 'facts', 'facts_history', 'fingerprints') and other:
                    cls = 'cross_database_edge'
                    found = self.q(f"select count(*) from ({src}) a where x like {sq(prefix + ':%')} and exists "
                                   f'(select 1 from ids_reference h where h.id = a.x)' + (f' and kind = {sq(kk)}' if byk else ''))[0][0]
                    det = (f'{kk + " " if kk else ""}{t} rows point at {prefix} ids: {found} of them are rows of the reference '
                           f'database, the rest resolve nowhere')
                    self.add(db, t, c, cls, cnt, ex, det)
                    continue
                if kind in NAME_REFERENCES and not prefix:
                    hp = self.q(f"select regexp_extract(id, '^([a-z\\-]+:[a-z]+:)') p, count(*) from ({home}) group by 1 "
                                f'order by 2 desc limit 1')
                    hp = hp[0][0] if hp and hp[0][0] else None
                    if hp:
                        fixed = self.q(f"select count(*) from ({src}) a where x is not null and x <> '' and not exists "
                                       f'(select 1 from ({home}) h where h.id = a.x) and exists (select 1 from ({home}) h '
                                       f'where h.id = {sq(hp)} || a.x)')[0][0]
                        if fixed:
                            self.add(db, t, c, 'duplicate_id_kind', fixed, ex, f'{fixed} {kind} ids written without the '
                                     f"{hp!r} prefix their home uses: one spelling")
                            cnt -= fixed
                            if cnt <= 0:
                                continue
                cls = 'vanished_link_target' if hd == db else 'dangling_reference'
                where = {'rules': 'the rules database', 'reference': 'the reference database', 'enforcement': 'the enforcement '
                         'database'}[hd]
                what = f'{kind} ids' if kind in NAME_REFERENCES or kind == 'graph' else 'ids'
                self.add(db, t, c, cls, cnt, ex, f'{(kk + " ") if kk else ""}{nd} distinct {what} ({prefix or "other prefix"}) '
                                                 f'not in {where}' + (', reached through a list column' if is_list else ''))

    def check_reused(self):


        if 'rules' in self.previous:


            r = self.q("with recursive mv as (select n.id, n.kind, o.kind okind, o.parent op, n.parent np from rules.nodes n "
                       "join previous_rules.nodes o on o.id = n.id "
                       "where (o.kind <> n.kind or coalesce(o.parent, '') <> coalesce(n.parent, '')) "
                       "and not (o.kind = n.kind and exists (select 1 from rules.node_id_changes m where m.old_id = o.parent "
                       "and m.new_id = n.parent))), "
                       "an(id, a, d) as (select id, np, 0 from mv union all select an.id, x.parent, d + 1 from an "
                       "join rules.nodes x on x.id = an.a where d < 15), "
                       "ao(id, a, d) as (select id, op, 0 from mv union all select ao.id, x.parent, d + 1 from ao "
                       "join previous_rules.nodes x on x.id = ao.a where d < 15) "
                       "select kind, count(*), min(id || ' (was under ' || coalesce(op, '-') || ', now ' || coalesce(np, '-') || ')') "
                       "from mv where not (okind = kind and (exists (select 1 from an where an.id = mv.id and an.a = mv.op) "
                       "or exists (select 1 from ao where ao.id = mv.id and ao.a = mv.np) "
                       "or (strpos(op, '~t') > 0 and split_part(op, '~t', 1) = split_part(np, '~t', 1)))) "
                       "group by 1 order by 2 desc")
            for kind, cnt, ex in r:
                self.add('rules', 'nodes', 'id', 'reused_id', cnt, ex, f'{cnt} {kind} ids of the previous build '
                         f'({self.previous["rules"].name}) now sit under another parent or kind: the id names a different thing')
            for tb, col in (('penalty_tiers', 'tier_id'), ('penalty_targets', 'target_id'), ('penalty_offenses', 'offense_id')):
                if ('rules', tb) not in self.tables:
                    continue

                new_st = next((s for s in ('statute_id', 'statute_node') if s in self.tables[('rules', tb)]['cols']), None)
                old_cols = {x[0] for x in self.q('select column_name from duckdb_columns() where database_name = ? and '
                                                 'table_name = ?', ['previous_rules', tb])}
                old_st = next((s for s in ('statute_id', 'statute_node') if s in old_cols), None)
                if not new_st or not old_st or col not in old_cols:
                    continue
                r = self.q(f'select count(*), min(n.{col}) from rules.{tb} n join previous_rules.{tb} o on o.{col} = n.{col} '
                           f'where o.{old_st} <> n.{new_st}')[0]
                if r[0]:
                    self.add('rules', tb, col, 'reused_id', r[0], r[1], 'ids of the previous build now on another statute')
        maps = {(db, t): (old, new) for db, ms in RETIRED_ID_MAPS.items() for t, old, new in ms}
        for (db, t), info in self.tables.items():
            cols = info['cols']
            if (db, t) in maps:
                old, new = maps[(db, t)]
            elif 'old_id' in cols:
                old = 'old_id'
                new = 'new_id' if 'new_id' in cols else next((c for c in cols if c.endswith('_id') and c != 'old_id'), None)
            else:
                continue
            if not info['rows'] or not new or old not in cols or new not in cols:
                continue
            home = 'select id from ids_rules'
            if db not in ('rules', 'enforcement') or 'rules' not in self.dbs:
                continue
            o, n = qi(old), qi(new)
            r = self.q(f"select count(*), min({o} || ' -> ' || coalesce({n}, '-')) from {db}.{qi(t)} m "
                       f'where {o} is distinct from {n} and exists (select 1 from ({home}) h where h.id = m.{o})')[0]
            if r[0]:
                self.add(db, t, old, 'reused_id', r[0], r[1],
                         f'{r[0]} retired ids are live ids again: a reader holding the old id gets a different thing')
            if (db, t) in SPLIT_MAPS:
                continue
            r = self.q(f'select count(*), min({o}) from (select {o} from {db}.{qi(t)} group by 1 '
                       f'having count(distinct {n}) > 1)')[0]
            if r[0]:
                original = self.structural_tables().get((db, t), t)
                self.add(db, original, old, 'reused_id', r[0], r[1], 'one old id mapped to two or more new ids')

    def check_retired_spellings(self):
        like = ' or '.join(f"x like {sq(p.lstrip('^').replace('[0-9]', '') + '%')}" for p, *_ in RETIRED_ID_SPELLINGS)
        for (db, t, c), (k, share) in self.idkinds.items():
            if c == 'old_id' and t in {'id_changes', 'id_changes_records', 'node_id_changes', 'paragraph_id_changes'}:
                continue
            info = self.tables.get((db, t))
            if not info or not info['rows']:
                continue
            ty = info['cols'][c]['type']
            src = f'select unnest({qi(c)}) x from {db}.{qi(t)}' if ty.endswith('[]') else f'select {qi(c)} x from {db}.{qi(t)}'
            r = self.q(f"select regexp_extract(x, '^(us:[a-z]+:|cfr-)'), count(*), min(x) from ({src}) where ({like}) "
                       f"and not regexp_matches(x, '^cfr-[^0-9]') group by 1")
            for _prefix, cnt, ex in r:
                thing, use = next(((th, u) for p, th, u in RETIRED_ID_SPELLINGS if re.match(p, ex)), ('', ''))
                self.add(db, t, c, 'duplicate_id_kind', cnt, ex, f'retired spelling of the {thing} id; use {use}')
            if ty == 'VARCHAR' and re.search(r'(_id|_uid|^id|^src|^dst|^node|^parent|_node)$', c) and not re.search(r'raw|url|printed', c):
                cond = ("x like '%::%' or (x like '%:' and x not like '%::') or (x like '%:-:%' and not "
                        "regexp_matches(x, '^[a-z0-9]{2,6}:-:[0-9]{4}:'))")
                r = self.q(f'select count(*), min(x) from ({src}) where {cond}')[0]
                if r[0]:
                    self.add(db, t, c, 'duplicate_id_kind', r[0], r[1], 'ids with an empty segment (or an undocumented '
                                                                       "placeholder '-')")

        for (db, t), st in self.samples.items():
            cols = self.tables[(db, t)]['cols']
            has_id = any(self.idkinds.get((db, t, c), (None, 0))[0] in GRAPH_KINDS + ('graph_mixed',) and
                         self.idkinds[(db, t, c)][1] >= 0.5 for c in cols)
            if has_id:
                continue
            for c, s in st.items():
                if not s['nz'] or re.search(r'(_raw|printed|text|quote)$|source', c):
                    continue
                vals = self.samplevals.get((db, t, c)) or []
                pr = sum(1 for v in vals if re.fullmatch(r'\d+\s*(C\.?\s?F\.?\s?R\.?|U\.?\s?S\.?\s?C\.?)\s*(§+|[Pp]arts?)?\s*\d\S*.*', v or ''))
                if vals and pr / len(vals) >= 0.5:
                    cnt = self.q(f"select count(*) from {db}.{qi(t)} where regexp_matches({qi(c)}, '^\\d+\\s*(C\\.?\\s?F\\.?\\s?R|U\\.?\\s?S\\.?\\s?C)')")[0][0]
                    self.add(db, t, c, 'duplicate_id_kind', cnt, vals[0], 'a printed cite with no id column beside it: add the id '
                                                                         'column (cfr_section_id or statute_id) and keep the printed '
                                                                         'form as <name>_printed')


    def check_provenance(self):
        registered = set()
        for (rdb, reg) in [k for k in self.tables if k[1] in ('column_sources', 'table_sources')]:
            registered |= {(rdb, r[0]) for r in self.q(f'select distinct table_name from {rdb}.{reg}')}
        for (db, t), info in self.tables.items():
            if t in META_TABLES:
                continue
            cols = info['cols']
            has_kind = any(c in PROVENANCE_KIND_COLUMNS for c in cols)
            has_key = 'read_id' in cols or 'load_id' in cols
            in_registry = (db, t) in registered
            if not has_kind and not in_registry:
                if 'provenance' in cols:
                    self.add(db, t, 'provenance', 'provenance_missing', info['rows'], '', 'provenance text with no provenance_kind '
                                                                                       'and no registry row')
                else:
                    self.add(db, t, '', 'provenance_missing', info['rows'], '', 'no provenance_kind, no read_id or load_id, no '
                                                                             'registry row')
            elif has_kind and not has_key and not in_registry:
                self.add(db, t, '', 'provenance_missing', info['rows'], '', 'provenance_kind with no read_id or load_id')
            for c in cols:
                if c in PROVENANCE_KIND_COLUMNS and info['rows']:
                    bad = [(v, n) for v, n in self.q(f'select {qi(c)}, count(*) from {db}.{qi(t)} group by 1')
                           if v is None or not provenance_kind_ok(v)]
                    if bad:
                        self.add(db, t, c, 'provenance_missing', sum(n for _v, n in bad), bad[0][0],
                                 'values outside the vocabulary (' + ', '.join(PROVENANCE_TERMS) + ', joined with +): ' +
                                 ', '.join(repr(v) for v, _n in bad[:6]))
                if (db, t, c) in OTHER_VOCABULARY_COLUMNS and info['rows']:
                    vals = self.q(f'select {qi(c)}, count(*) from {db}.{qi(t)} group by 1 order by 2 desc')
                    self.add(db, t, c, 'provenance_missing', sum(n for _v, n in vals), vals[0][0] if vals else '',
                             'a second provenance vocabulary: ' + ', '.join(repr(v) for v, _n in vals[:6]))

    def check_model_registry(self):
        reads = {}
        registered = set()
        for (rdb, reg) in list(self.tables):
            if reg == 'reads':
                reads[rdb] = {r[0] for r in self.q(f'select read_id from {rdb}.reads')}
            elif reg == 'column_sources':
                registered |= {(rdb, r[0]) for r in self.q(f'select distinct table_name from {rdb}.column_sources where read_id is not null')}
        physical = self.structural_tables()
        logical = {(db, t): info for (db, t), info in self.tables.items() if (db, t) not in physical}
        for (db, table), info in self.views.items():
            storage = self.tables.get((db, table + '_records'))
            if storage:
                logical[db, table] = {'rows': storage['rows'],
                                      'cols': {col: {'type': typ} for col, typ in info['cols'].items()}}
        for (db, t), info in logical.items():
            if t in ('reads', 'column_sources') or not info['rows']:
                continue
            cols = info['cols']
            conds = []
            if 'provenance_kind' in cols:
                conds.append("provenance_kind like '%model%'")
            for c in cols:
                if cols[c]['type'] == 'VARCHAR' and re.fullmatch(r'(source|route|layer|lane|method|reader|link_source|source_lane|'
                                                                r'filled_by|match_basis|link_basis|basis|identity_source|'
                                                                r'[a-z_]*_source|[a-z_]*_method)', c):
                    sv = self.samplevals.get((db, t, c)) or []
                    if any(MODEL_MARK.search(v) for v in sv) or info['rows'] > SAMPLE_ROWS:
                        conds.append(f'regexp_matches({qi(c)}, {sq(MODEL_MARK.pattern)})')
            for c in cols:
                if c in MODEL_COLUMNS:
                    conds.append(f'{qi(c)} is not null')
            if t in ('edges', 'nodes') and 'attrs' in cols:
                conds.append("(attrs like '%\"model\"%' or attrs like '%\"reader\"%' or attrs like '%haiku%' or attrs like '%sonnet%' "
                             "or attrs like '%\"holding\"%' or attrs like '%\"relevance\"%')")
            if not conds:
                continue
            where = ' or '.join(f'({c})' for c in conds)
            if 'read_id' in cols:
                rs = ', '.join(sq(r) for r in reads.get(db, ())) or "''"
                bad = f'({where}) and (read_id is null or read_id not in ({rs}))'
            else:
                bad = where
            grp = 'kind' if t in ('edges', 'nodes') else None
            r = self.q(f'select {grp or "null"}, count(*) from {db}.{qi(t)} where {bad} group by 1')
            for g, cnt in r:
                if not cnt:
                    continue
                det = ('model-fed rows with no read_id' if 'read_id' not in cols else 'model-fed rows whose read_id is empty or not a read')
                if (db, t) not in registered:
                    det += '; the table has no column_sources row naming a read'
                self.add(db, t, 'read_id', 'model_table_not_registered', cnt, f'{grp}={g}' if grp else conds[0][:120],
                         (f'{g} rows: ' if g else '') + det)


    def check_graph(self):
        for db in ('rules',):
            if (db, 'nodes') not in self.tables:
                continue
            kinds = dict(self.q(f'select kind, count(*) from {db}.nodes group by 1'))
            r = [] if (db, 'facts') not in self.tables else self.q(f"select split_part(f.field, '.', 1) fam, n.kind, count(*), count(distinct f.node), min(f.field), "
                       f"count_if(regexp_matches(f.field, '(fy|_)?(19|20)[0-9][0-9]')) from {db}.facts f left join {db}.nodes n "
                       f'on n.id = f.node group by all')
            viewsql = ' '.join(x['sql'] for (d, v), x in self.views.items() if d in (db, 'enforcement'))
            for fam, kind, cnt, nodes, ex, keyed in r:
                if kind is None:
                    continue
                dense = nodes / max(kinds.get(kind, 1), 1)
                pivot = re.search(r"field\s*(=|like|in)\s*\(?\s*'" + re.escape(fam), viewsql) is not None
                why = []
                if fam in OWNED_ELSEWHERE['fact_families']:
                    why.append(f"data the {OWNED_ELSEWHERE['fact_families'][fam]} database owns")
                if keyed:
                    why.append(f'{keyed} rows with a year or key inside the field name')
                if pivot:
                    why.append('read back by a view')
                if dense >= 0.5 and cnt >= 1000:
                    why.append(f'on {dense:.0%} of {kind} nodes')
                if not why and cnt >= 1000 and ex not in SPARSE_FACT_FIELDS:
                    why.append(f'a field family of {cnt} rows (only listed sparse notes stay facts)')
                if why:
                    self.add(db, 'facts', f'field {fam}*', 'typed_data_in_graph', cnt, ex,
                             f'{cnt} facts on {nodes} {kind} nodes: ' + '; '.join(why) + ': a typed table or column')
            for kd, n in sorted(kinds.items()):
                if kd in OWNED_ELSEWHERE['node_kinds'] and db == 'rules':
                    self.add(db, 'nodes', f'kind {kd}', 'typed_data_in_graph', n, kd,
                             f"{n} {kd} nodes hold data the {OWNED_ELSEWHERE['node_kinds'][kd]} database owns")
                if kd in NODE_KIND_IDS:
                    rx = ID_KINDS[NODE_KIND_IDS[kd]][1]
                    bad = self.q(f'select count(*), min(id) from {db}.nodes where kind = ? and not regexp_full_match(id, ?)', [kd, rx])[0]
                    if bad[0]:
                        self.add(db, 'nodes', f'kind {kd}', 'duplicate_id_kind', bad[0], bad[1],
                                 f'{bad[0]} nodes of kind {kd} carry ids that are not {NODE_KIND_IDS[kd]} ids: the kind or the id is wrong')
            ekinds = dict(self.q(f'select kind, count(*) from {db}.edges group by 1')) if (db, 'edges') in self.tables else {}
            for kd, n in ekinds.items():
                if kd in OWNED_ELSEWHERE['edge_kinds'] and db == 'rules':
                    self.add(db, 'edges', f'kind {kd}', 'typed_data_in_graph', n, kd,
                             f"{n} {kd} edges hold data the {OWNED_ELSEWHERE['edge_kinds'][kd]} database owns")

            for (d2, t2), info in self.tables.items():
                if d2 != db or t2 in ('edges', 'nodes', 'facts', 'facts_history') or info['rows'] < 100 or not ekinds:
                    continue
                gcols = [c for c in info['cols'] if self.idkinds.get((d2, t2, c), (None, 0))[0] in GRAPH_KINDS + ('graph_mixed',)
                         and self.idkinds[(d2, t2, c)][1] >= 0.8 and info['cols'][c]['type'] == 'VARCHAR']
                for i, a in enumerate(gcols):
                    for b in gcols[i + 1:]:
                        for x1, x2 in ((a, b), (b, a)):
                            r2 = self.q(f'select count(*), count_if(e.src is not null), min(e.kind) from (select distinct {qi(x1)} s1, '
                                        f'{qi(x2)} s2 from {db}.{qi(t2)}) p left join (select distinct src, dst, kind from {db}.edges) e '
                                        f'on e.src = p.s1 and e.dst = p.s2')[0]
                            if r2[0] and r2[1] / r2[0] >= 0.5:
                                self.add(db, t2, f'{x1}, {x2}', 'repeated_fact', r2[1], f'edges kind {r2[2]}',
                                         f'{r2[1]} of {r2[0]} distinct ({x1}, {x2}) pairs are also {r2[2]} edges: one home')
            readers = {}
            for (d, v), x in self.views.items():
                sql = x['sql']
                if d not in (db, 'enforcement') or not re.search(r'json_extract|->>|->', sql) or 'attrs' not in sql:
                    continue
                if d == 'enforcement' and db != 'rules':
                    continue
                for kd in set(re.findall(r"kind\s*(?:=|in)\s*\(?\s*'([a-z_]+)'", sql)):
                    readers.setdefault(kd, set()).add(f'{d}.{v}')
            for kd, vs in sorted(readers.items()):
                for tb in ('nodes', 'edges'):
                    n = self.q(f'select count(*) from {db}.{tb} where kind = ?', [kd])[0][0]
                    if n:
                        self.add(db, tb, f'attrs ({kd})', 'typed_data_in_graph', n, ', '.join(sorted(vs)),
                                 f'{n} {kd} {tb} keep a record in JSON attrs that a view parses back into columns: ' +
                                 ', '.join(sorted(vs)))


    def check_build_log(self):
        for db in self.dbs:
            if (db, 'build_log') not in self.tables:
                continue
            r = self.q(f'select build_number, row_counts from {db}.build_log order by build_number desc limit 1')
            if not r or not r[0][1]:
                continue
            b, rc = r[0]
            rc = json.loads(rc) if isinstance(rc, str) else rc
            for t, n in (rc or {}).items():
                if not isinstance(n, int):
                    continue
                live = self.tables.get((db, t), {}).get('rows')
                if live is None:
                    if (db, t) not in self.views:
                        self.add(db, t, '', 'build_log_out_of_date', n, f'build {b}: {n}', f'build_log build {b} lists a table '
                                                                                         'that is not in the database')
                elif live != n:
                    self.add(db, t, '', 'build_log_out_of_date', abs(live - n), f'build {b}: {n}, live: {live}',
                             f'the table changed after build {b} with no build_log row')

    def check_file_size(self):
        for name, bs, total, used, free in self.q('select database_name, block_size, total_blocks, used_blocks, free_blocks '
                                                  'from pragma_database_size()'):
            if name in self.dbs and total and free / total >= 0.2:
                self.add(name, '', '', 'file_size_over_data', free * bs, f'{free} of {total} blocks free',
                         f'{free * bs / 1e6:.0f} MB of the file is free blocks: compact (rewrite) the file')

    def check_view_parity(self):
        byname = {}
        for (db, v), x in self.views.items():
            byname.setdefault(v, []).append((db, list(x['cols'])))
        for v, lst in byname.items():

            if v == 'id_changes':
                continue
            for i in range(len(lst)):
                for j in range(i + 1, len(lst)):
                    (d1, c1), (d2, c2) = lst[i], lst[j]
                    if c1 != c2:
                        diff = sorted(set(c1) ^ set(c2))
                        self.add(d1, v, ', '.join(diff[:8]), 'view_definitions_differ', len(diff) or 1, f'{d2}.{v}',
                                 f'columns differ from {d2}.{v}' + ('' if diff else ' (order)'))


    PRUNE = {'.git', '__pycache__', '.pytest_cache', '.venv', 'downloads'}

    def store_of(self, rel):
        parts = Path(rel).parts
        if parts[:1] == ('us',):
            return 'code'
        if parts[:1] == ('US',) and len(parts) > 1 and parts[1] in ('rules', 'reference', 'enforcement'):
            return parts[1]
        return 'tree'

    def walk(self):
        files, dirs = [], []
        if not self.root.exists():
            return files, dirs
        for top in sorted(os.listdir(self.root)):
            p = self.root / top
            if top in self.PRUNE or p.resolve() == self.tmp:
                continue
            if p.is_file():
                files.append(top)
                continue
            for dp, dn, fn in os.walk(p):
                had = bool(dn or fn)
                dn[:] = [d for d in dn if d not in self.PRUNE and (Path(dp) / d).resolve() != self.tmp]
                rel = os.path.relpath(dp, self.root)
                dirs.append((rel, list(dn), list(fn), had))
                files += [os.path.join(rel, f) for f in fn]
                if len(files) > 300000:
                    raise RuntimeError('The file count exceeded 300,000. Supply a smaller directory.')
        return files, dirs

    def check_tree(self):
        files, dirs = self.walk()
        self.say(f'tree: {len(files)} files')

        for rel, dn, fn, _had in dirs:
            for name in dn + fn:
                if name.startswith('.'):
                    continue
                stem = Path(name).stem if name in fn else name
                labs = version_labels(stem, name=True, code=name.endswith(('.py', '.sh', '.sql', '.mk')))
                if re.search(r'[_-]\d+$', stem) and not labs:
                    labs.append('number suffix')
                if re.match(r'^\d{4}-\d{2}-\d{2} ', name):
                    labs = []
                if name in dn and rel == 'us/answer_keys' and re.fullmatch(r'\d{4}-\d{2}-\d{2}', name):
                    labs = []
                if name in dn and rel == 'us/reads' and re.fullmatch(r'[a-z0-9-]+-\d{4}-\d{2}-\d{2}', name):
                    labs = []
                if labs:
                    path = os.path.join(rel, name)
                    self.add(self.store_of(path), path, '', 'version_label', 1, name, 'file or folder name carries ' +
                             ', '.join(repr(x) for x in labs))
        self._docs(files)
        self._scripts(files)
        self._layout(files, dirs)
        self._builders(files)

    def _docs(self, files):
        living = re.compile(r'(^|/)(README|DESIGN|SOURCES|AGENTS|COMMANDS|LAYOUT|INGEST_NOTES|method|METHOD|WORKER_DESIGN)\.md$')
        md = [f for f in files if living.search(f) and self.store_of(f) != 'site']
        count_rx = re.compile(r'(?<![\w.\-/])(\d{1,3}(?:,\d{3})+|\d{5,})(?![\w.\-/%])\s*(?:[a-z\-]+\s+){0,3}?(rows?|sections?|nodes?|edges?|'
                              r'facts?|actions?|charges?|tables?|tiers?|cases?|documents?|statutes?|entries|agencies|places|records|'
                              r'paragraphs?|links?|targets?|values?|ids)\b', re.I)
        build_rx = re.compile(r'\b(rules |reference |enforcement  )?build\s+\d+\b', re.I)
        for f in md:
            try:
                text = (self.root / f).read_text(encoding='utf-8', errors='replace')
            except OSError:
                continue
            hits = []
            for line in text.splitlines():
                m = count_rx.search(line)
                if m and not re.fullmatch(r'(19|20)\d{2}', m.group(1)):
                    hits.append(line.strip())
                elif build_rx.search(line):
                    hits.append(line.strip())
            if hits:
                self.add(self.store_of(f), f, '', 'doc_states_live_count', len(hits), hits[0][:200],
                         f'{len(hits)} lines state a count or a build number')

    def _scripts(self, files):
        scripts = [f for f in files if f.endswith(('.py', '.sh')) and '/archive/' not in f and os.path.basename(f) != '__init__.py']
        texts = {}
        for f in scripts + [f for f in files if os.path.basename(f) in ('Makefile',) or f.endswith('.mk')]:
            try:
                texts[f] = (self.root / f).read_text(encoding='utf-8', errors='replace')
            except OSError:
                texts[f] = ''
        by_stem = {}
        for f in scripts:
            by_stem.setdefault(os.path.splitext(os.path.basename(f))[0], []).append(f)
        by_module = {}
        for f in scripts:
            if f.startswith('us/') and f.endswith('.py'):
                by_module[f[:-3].replace('/', '.')] = f
        roots = [f for f in texts if os.path.basename(f) == 'Makefile' or f.endswith('.mk') or
                 re.match(r'run[_\w]*\.sh$', os.path.basename(f)) or f.endswith(('us/build/build.py', 'us/tests/unit/run.py',
                                                                                   'incremental/deps.py', 'incremental/run.py'))]
        roots += [f for f in scripts if re.search(r'us/tests/unit/test_\w+\.py$', f)]
        reach, stack = set(), list(roots)
        while stack:
            f = stack.pop()
            if f in reach:
                continue
            reach.add(f)
            text = texts.get(f, '')
            refs = set()
            for m in re.finditer(r'([\w./-]+)\.(py|sh)\b', text):
                refs.update(by_stem.get(os.path.basename(m.group(1)), []))
            for m in re.finditer(r'\b((?:store|jurisdictions|tests|site)(?:\.\w+)+)', text):
                mod = m.group(1)
                for cand in (mod, mod + '.__init__'):
                    if cand in by_module:
                        refs.add(by_module[cand])
                parts = mod.split('.')
                for i in range(len(parts), 1, -1):
                    if '.'.join(parts[:i]) in by_module:
                        refs.add(by_module['.'.join(parts[:i])])
                        break
            if f.endswith('.py'):
                try:
                    tree = ast.parse(text)
                except SyntaxError:
                    tree = None
                here = os.path.dirname(f)
                for node in ast.walk(tree) if tree else []:
                    names = []
                    if isinstance(node, ast.Import):
                        names = [a.name for a in node.names]
                    elif isinstance(node, ast.ImportFrom):
                        base = node.module or ''
                        if node.level:
                            pkg = here
                            for _ in range(node.level - 1):
                                pkg = os.path.dirname(pkg)
                            for a in node.names:
                                for cand in (os.path.join(pkg, *(base.split('.') if base else []), a.name + '.py'),
                                             os.path.join(pkg, *(base.split('.') if base else [])) + '.py'):
                                    if cand in texts:
                                        refs.add(cand)
                            continue
                        names = [base] + [base + '.' + a.name for a in node.names]
                    for nm in names:
                        if nm in by_module:
                            refs.add(by_module[nm])
                        local = os.path.join(here, nm.split('.')[0] + '.py')
                        if local in texts:
                            refs.add(local)
            else:
                for tok in set(re.findall(r'[A-Za-z_][\w]*', text)):
                    if tok in by_stem and len(tok) > 3:
                        refs.update(by_stem[tok])
            stack += [r for r in refs if r not in reach]
        docs = ' '.join((self.root / f).read_text(encoding='utf-8', errors='replace') for f in files
                        if f.endswith('.md') and '/archive/' not in f and (self.root / f).stat().st_size < 400000)
        for f in scripts:
            if f in reach or '/tests/' in f and 'test_' in f:
                continue
            named = os.path.basename(f) in docs or os.path.splitext(os.path.basename(f))[0] in docs
            self.add(self.store_of(f), f, '', 'unreachable_script', 1, os.path.basename(f),
                     'named only in a README or doc, run by hand' if named else 'named in no run list and no doc')

    def _layout(self, files, dirs):
        store_documents = {'README.md', 'SCHEMA.md', 'DESIGN.md', 'SOURCES.md', 'CHANGELOG.md',
                           'GAPS.md', 'AGENTS.md', 'LICENSE', 'DATA_LICENSE', 'COMPARISONS.md'}
        for rel, _, files_here, had_contents in dirs:
            parts = Path(rel).parts
            store = self.store_of(rel)
            for filename in files_here:
                location = os.path.join(rel, filename)
                if parts[:1] == ('us',) and filename.endswith('.duckdb'):
                    self.add(store, location, '', 'layout', 1, filename,
                             'a database is checked in with the federal support files')
                if parts[:1] == ('US',) and len(parts) <= 3 and filename.endswith('.md') and filename not in store_documents:
                    self.add(store, location, '', 'layout', 1, filename,
                             'the source folder holds a document outside the standard set')
            if not had_contents:
                self.add(store, rel, '', 'layout', 1, rel, 'an empty folder')
        jurisdiction = self.root / 'US'
        if jurisdiction.is_dir() and not (jurisdiction / 'reference').is_dir():
            relative = str(Path('US') / 'reference')
            self.add('reference', relative, '', 'layout', 1, '', 'no reference domain folder')
        heads = {}
        for f in files:
            if os.path.basename(f) == 'CHANGELOG.md':
                for line in (self.root / f).read_text(encoding='utf-8', errors='replace').splitlines():
                    if line.startswith('## '):
                        heads.setdefault(line.strip(), []).append(f)
        for h, fs in heads.items():
            if len(set(fs)) > 1:
                for f in sorted(set(fs))[1:]:
                    self.add(self.store_of(f), f, '', 'layout', 1, h[:120], 'the same CHANGELOG entry also in ' + sorted(set(fs))[0])

    def _builders(self, files):
        code = [f for f in files if f.endswith(('.py', '.sh', '.sql')) and '/archive/' not in f]
        texts = []
        for f in code:
            try:
                texts.append((self.root / f).read_text(encoding='utf-8', errors='replace'))
            except OSError:
                pass
        writers = '\n'.join(t for t in texts if re.search(r'(?i)create\s+(or\s+replace\s+)?(temp\s+)?table|write_table|to_parquet|'
                                                           r'insert\s+into', t))
        dynamic = set()
        if 'us/build/structural_cleanup.py' in code:
            dynamic.update(self.structural_tables())
            dynamic.update({('rules', 'source_records'), ('rules', 'source_policies'), ('reference', 'sources')})


        loaders = configured_path('RC_EF')
        if loaders and (loaders / 'table_shapes.py').is_file():
            text = (loaders / 'table_shapes.py').read_text(encoding='utf-8', errors='replace')
            dynamic.update(('enforcement', name) for name in
                           re.findall(r"(?m)^T\(\s*'[^']+',\s*'([\w]+)'", text))
            for pair_list in re.findall(r'(?m)^for _t, _n in (\(.*\)):', text):
                dynamic.update(('enforcement', new) for _, new in ast.literal_eval(pair_list))

        for (db, t), info in self.tables.items():
            if (db, t) in dynamic:
                continue
            rx = re.compile(r'(?i)(?:table\s+(?:if\s+not\s+exists\s+)?|into\s+|replace\s+)[\w."]*\b' + re.escape(t) + r'\b|'
                            r"""['"]""" + re.escape(t) + r"""['"/]""")
            if not rx.search(writers):
                self.add(db, t, '', 'table_without_builder', info['rows'], '', 'no script in the tree creates or writes this table')


    def run(self, only=None, tree=True):
        steps = [('profile', self.profile), ('types', self.check_types), ('names', self.check_names),
                 ('values', self.check_version_values), ('repetition', self.check_repetition), ('ids', self.check_ids),
                 ('reused', self.check_reused), ('spellings', self.check_retired_spellings), ('provenance', self.check_provenance),
                 ('models', self.check_model_registry), ('graph', self.check_graph), ('build_log', self.check_build_log),
                 ('file_size', self.check_file_size), ('views', self.check_view_parity)]
        if tree:
            steps.append(('tree', self.check_tree))
        for name, fn in steps:
            self.say(name)
            fn()
        rows = self.rows
        if only:
            rows = [r for r in rows if r['class'] in only]
        rows.sort(key=lambda r: (r['class'], r['store'], r['table_name'], r['column_name']))
        return rows


def default_fail():


    return ','.join(list(FAIL_CLASSES) + [f'{s}:{c}' for s, cs in CLEARED.items() for c in cs])


def parse_fail(spec):

    out = {}
    if not spec or spec == 'none':
        return out
    for x in spec.split(','):
        x = x.strip()
        if not x:
            continue
        store, _, cls = x.rpartition(':')
        out.setdefault(store or '*', set()).add(cls)
    return out


def read_baseline(path):


    base = {}
    if path and Path(path).exists():
        with open(path, newline='', encoding='utf-8') as fh:
            for r in csv.DictReader(fh):
                k = (r['store'], r['table_name'], r['column_name'], r['class'])
                base[k] = base.get(k, 0) + int(r['count'] or 0)
    return base


def failures(rows, fail_classes, baseline=None):


    fail = fail_classes if isinstance(fail_classes, dict) else {'*': set(fail_classes)}
    base = read_baseline(baseline)
    got, first = {}, {}
    for r in rows:
        if r['store'] in REPORT_ONLY or not (r['class'] in fail.get('*', ()) or r['class'] in fail.get(r['store'], ())):
            continue
        k = (r['store'], r['table_name'], r['column_name'], r['class'])
        got[k] = got.get(k, 0) + r['count']
        first.setdefault(k, r)
    out = []
    for k, n in got.items():
        if baseline and k in base and n <= base[k]:
            continue
        r = dict(first[k], count=n)
        if baseline and k in base:
            r['detail'] = f'grew from {base[k]} accepted to {n}: ' + r['detail']
        out.append(r)
    return out


def write_baseline(rows, fail_spec, path, reasons=None):


    reasons = reasons or {}
    fail = parse_fail(fail_spec)
    keep = {}
    for r in rows:
        if r['store'] in REPORT_ONLY or not (r['class'] in fail.get('*', ()) or r['class'] in fail.get(r['store'], ())):
            continue
        k = (r['store'], r['table_name'], r['column_name'], r['class'])
        keep.setdefault(k, [0, r['example']])[0] += r['count']
    with atomic_open(path, 'w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh, lineterminator='\n')
        w.writerow(['store', 'table_name', 'column_name', 'class', 'count', 'example', 'reason'])
        for k in sorted(keep):
            reason = reasons.get(k) or reasons.get((k[0], k[3])) or reasons.get((k[0], k[1], k[3])) or 'not reviewed'
            w.writerow([*k, keep[k][0], keep[k][1], reason])
    return len(keep)


def gate(rules_db, reference_db, previous_rules=None, enforcement_db=None, baseline=None, fail=None, out=None, log=True):


    from us.build.lib import refuse_live
    dbs = {'rules': Path(refuse_live(rules_db, 'the new rules database')),
           'reference': Path(refuse_live(reference_db, 'the new reference database'))}
    if enforcement_db:
        refuse_live(enforcement_db, 'the enforcement database')
    enf = Path(enforcement_db or DATABASES['enforcement'])
    if enf.exists():
        dbs['enforcement'] = enf
    previous = {'rules': Path(previous_rules)} if previous_rules and Path(previous_rules).exists() else {}
    rows = Check(dbs=dbs, previous=previous, log=log).run(tree=False)
    if out:
        write(rows, out)
    spec = fail or os.environ.get('RC_STANDARDS_FAIL') or default_fail()
    return failures(rows, parse_fail(spec), baseline or os.environ.get('RC_STANDARDS_BASELINE') or BASELINE)


def write(rows, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    cols = ['store', 'table_name', 'column_name', 'class', 'count', 'example', 'detail']
    with atomic_open(out / 'standards_check.csv', 'w', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
        atomic_call(pq.write_table, pa.Table.from_pylist(rows or [dict.fromkeys(cols, '')]), out / 'standards_check.parquet')
    except ImportError:
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--out')
    ap.add_argument('--fail', default=os.environ.get('RC_STANDARDS_FAIL', default_fail()))
    ap.add_argument('--baseline', default=os.environ.get('RC_STANDARDS_BASELINE') or (str(BASELINE) if BASELINE.exists() else None))
    ap.add_argument('--write-baseline', help='write the failing-class rows of this run to this CSV (reasons kept from --baseline)')
    ap.add_argument('--only')
    ap.add_argument('--skip-tree', action='store_true')
    ap.add_argument('--db', action='append', default=[], help='NAME=PATH')
    ap.add_argument('--root')
    a = ap.parse_args(argv)
    dbs = dict(DATABASES)
    for x in a.db:
        k, v = x.split('=', 1)
        dbs[k] = Path(v)
    fail = parse_fail(a.fail)
    unknown = sorted({c for cs in fail.values() for c in cs if c not in CLASSES})
    if unknown:
        ap.error('unknown classes: ' + ', '.join(unknown))
    only = set(a.only.split(',')) if a.only else None

    previous = dict(PREVIOUS)
    previous.update({k[len('previous_'):]: Path(v) for k, v in (x.split('=', 1) for x in a.db) if k.startswith('previous_')})
    for k in list(dbs):
        if k.startswith('previous_'):
            del dbs[k]


    from us.build.lib import is_live, live_ok
    named = {k for k in DATABASES if os.environ.get(f'RC_{k.upper()}_DB')} |             {x.split('=', 1)[0] for x in a.db}
    bad = [f'{k}={dbs[k]}' for k in named if k in dbs and is_live(dbs[k]) and not live_ok()]
    if bad:
        print('refused: live database files named without LIVE_OK=1: ' + ', '.join(bad) + ' (work on copies, or set LIVE_OK=1)')
        return 2
    rows = Check(dbs=dbs, root=a.root, previous=previous).run(only=only, tree=not a.skip_tree)
    if a.out:
        write(rows, a.out)
    if a.write_baseline:
        old = {}
        if a.baseline and Path(a.baseline).exists():
            with open(a.baseline, newline='', encoding='utf-8') as fh:
                old = {(r['store'], r['table_name'], r['column_name'], r['class']): r.get('reason') for r in csv.DictReader(fh)}
        n = write_baseline(rows, a.fail, a.write_baseline, old)
        print(f'baseline: {n} accepted rows written to {a.write_baseline}')
    summary = {}
    for r in rows:
        s = summary.setdefault(r['class'], {'rows': 0, 'count': 0})
        s['rows'] += 1
        s['count'] += r['count']
    for c in CLASSES:
        if c in summary:
            print(f"{c:28s} {summary[c]['rows']:6d} rows  {summary[c]['count']:14,d}")
    bad = failures(rows, fail, a.baseline)
    if bad:
        print(f'FAIL: {len(bad)} rows in failing classes ({", ".join(sorted(fail))})' + (' beyond the baseline' if a.baseline else ''))
        for r in bad[:20]:
            print(f"  {r['class']} {r['store']}.{r['table_name']}.{r['column_name']}: {r['count']} ({r['detail'][:100]})")
        return 1
    print('ok' + (f' (failing classes: {", ".join(sorted(fail))})' if fail else ' (report only)'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
