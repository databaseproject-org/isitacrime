"""Normalize identifiers and labels in the assembled federal databases and report unresolved values."""


import json
import re


SOURCES = {
    'pipeline:v7t': 'pipeline:after_triage',
    'pipeline:v8': 'pipeline:after_fixups',
    'pipeline:v8.4': 'pipeline:structured_text',
    'pipeline:v8.5': 'pipeline:ecfr_addresses',
    'pipeline:v8.6': 'pipeline:authority_and_history',
    'pipeline:v8.7': 'pipeline:rule_versions_and_coverage',
    'pipeline:v8.8': 'pipeline:agencies',
    'pipeline:v82_profile_tiers': 'pipeline:statute_links_profile_tiers',
    'pipeline:compendia_v4': 'pipeline:park_compendia',
    'pipeline:statutes_v7': 'pipeline:statute_table',
    'pipeline:usc_crimes_v1': 'pipeline:statute_crimes',
    'pipeline:caseload_v1': 'pipeline:caseload',
    'model:placetype_v2': 'model:place_types_catalogue',
    'layer:caselaw2': 'layer:caselaw_second_pass',
    'layer:overrides2': 'layer:overrides_second_round',
    'layer:enforcement_v2': 'layer:enforcement_summary',
    'baseline:v8.1': 'baseline',
    'v5_fix:fix1_statute_defined': 'exposure_fix:statute_defined',
    'v5_fix:fix2_cfr_stated': 'exposure_fix:cfr_stated',
    'sonnet_r2': 'sonnet_second_round',
    'rule:sonnet_r2_reading': 'rule:sonnet_second_round_reading',
    'rule:agency8': 'rule:agency_actor_duties',
    'rule:agency8_sentence': 'rule:agency_actor_sentence',
    'rule:agencyplus9': 'rule:agency_actor_duties_wider_list',
    'rule:content9': 'rule:filing_contents_only',
    'rule:defsec8': 'rule:definition_section_heading',
    'rule:draw8': 'rule:drawbridge_operating_rules',
    'rule:effl9': 'rule:legal_effect_lead',
    'rule:fund9b': 'rule:funding_benefit_conditions',
    'rule:fund9b_funding_benefit_conditions_narrow': 'rule:funding_benefit_conditions_narrow',
    'rule:nonduty8': 'rule:legal_effect_modal_not_a_duty',
    'rule:pointer8': 'rule:pointer_section',
    'rule:proc8_sentence': 'rule:procedure_sentence',
    'rule:rec9': 'rule:record_retention_duty',
    'rule:taxcomp9': 'rule:tax_computation',
    'rule:tech9c': 'rule:passive_technical_requirement',
    'rule:tech9c_passive_technical_v3': 'rule:passive_technical_requirement_narrow',
    'rule:thing8': 'rule:passive_equipment_requirement',
    'rule:fed_classify.conduct_rule_v4': 'rule:federal_classifier_conduct_rule_by_reviewer_error_types',
    'v8.6:authority': 'authority_and_history:authority_lines',
    'v8.6:uslm_119-120': 'authority_and_history:uslm_release_119-120',
    'v82': 'statute_links',
    'all_titles_v7t': 'main_table_after_triage',
    'all_titles_v8': 'main_table_after_fixups',
    'compendia_v4': 'park_compendia',
    'placetype_v2': 'place_types_catalogue',
    'usc_crimes_v1': 'statute_crimes',
    'overrides2': 'overrides_second_round',
    'build6_incorp_scan': 'incorporated_standards_check',
    'activity_mapping_r2': 'activity_mapping_second_round',
    'cloud_statute_read_2 2026-10-25': 'cloud_statute_read_second 2026-10-25',
    'cloud_statute_read_3 2026-10-25': 'cloud_statute_read_third 2026-10-25',
}

MODELS = {
    'sonnet_v2': 'sonnet (earlier reader instructions)',
    'sonnet_v3': 'sonnet (revised reader instructions)',
    'sonnet_v3_tiebreak': 'sonnet tie-break (revised reader instructions)',
}
AI_SOURCES = {
    'all_titles_v8 main table llm_verdict_json': 'recorded regulatory classification',
    'all_titles_v8 main table triage_claude_conduct': 'recorded regulatory duty classification',
}

PROHIBITION_RULES = {'distinct_v1': 'distinct_by_lead_in_lists'}
PROHIBITION_SOURCES = {'count_rules_v7': 'registry_counting_rules'}

IDS = {'us:pentry:nps-sapu:v6_24239': 'us:pentry:nps-sapu:compendium-row-24239'}
LANES = {'V82': 'statute_links', 'V83': 'registry_patch', 'V84': 'structured_text', 'V85': 'ecfr_addresses', 'V86': 'authority_and_history',
         'V87': 'rule_versions_and_coverage', 'V88': 'agencies'}
BUILD_OF = {'2': 'statute_links', '3': 'registry_patch', '4': 'structured_text', '5': 'ecfr_addresses', '6': 'authority_and_history',
            '7': 'rule_versions_and_coverage', '8': 'agencies'}

ATTRS = [
    (r'"lane":"V8([2-8])"', lambda m: f'"lane":"{LANES["V8" + m.group(1)]}"'),
    (r'"added_by":"v8([2-8]) step', lambda m: f'"added_by":"{BUILD_OF[m.group(1)]} build step'),
    (r'no node in v8\.([2-8])', lambda m: f'no node in the {BUILD_OF[m.group(1)]} build'),
    (r'"restate_v6":', '"restates_in_compendium_snapshot":'),
    (r'"v6_criminal_conduct_rule":', '"criminal_conduct_rule_in_compendium_snapshot":'),
    (r'"v6_prohibitions":', '"prohibitions_in_compendium_snapshot":'),
    (r'"compendium_row_id":"v6_([0-9]+)"', r'"compendium_row_id":"\1"'),
    (r'the v6 compendium snapshot', 'the compendium source snapshot'),
    (r'"source":"placetype_v2_subentry"', '"source":"place_types_subentry"'),
    (r'"address_v84":', '"address_in_structured_text_build":'),
    (r'"v7t":\{', '"after_triage":{'),
    (r'"placetype_v2":\{', '"place_types":{'),
    (r'catalogue v2 \(placetype_v2\)', 'place types catalogue'),
    (r'"stage":"v7t"', '"layer":"after_triage"'),
    (r'"stage":"v8"', '"layer":"after_fixups"'),
    (r'"stage":"placetype_v2"', '"layer":"place_types"'),
    (r'(haiku\+)?sonnet_v3_tiebreak', lambda m: (m.group(1) or '') + 'sonnet tie-break (revised reader instructions)'),
    (r'(haiku\+)?sonnet_v3', lambda m: (m.group(1) or '') + 'sonnet (revised reader instructions)'),
    (r'(haiku\+)?sonnet_v2', lambda m: (m.group(1) or '') + 'sonnet (earlier reader instructions)'),
    (r'v6_24239', 'compendium-row-24239'),
    (r'"stages":\[([^\]]*)\]', lambda m: '"layers":[' + m.group(1).replace('"v7t"', '"after_triage"').replace('"v8"', '"after_fixups"') + ']'),
    (r'section_table_v8\.reserved', 'sections_main_table.reserved'),
    (r' at stage v8 ', ' in the current layer '),
]

FACT_VALUES = [
    (r'"v6_criminal_conduct_rule"', '"criminal_conduct_rule_in_compendium_snapshot"'),
    (r'"v6_prohibitions"', '"prohibitions_in_compendium_snapshot"'),
    (r'the v6 compendium snapshot', 'the compendium source snapshot'),
    (r'db_conduct_rule_v2', 'db_conduct_rule_by_duty_language'),
]

CODE_COLUMNS = {
    'facts': ['source', 'layer'], 'facts_history': ['source', 'layer', 'reason'], 'readings': ['source', 'layer'], 'edges': ['source', 'kind', 'route'],
    'corrections': ['source', 'correction_pass'], 'corrections_archive': ['source', 'correction_pass'], 'ai_cache': ['model', 'source'],
    'prohibitions': ['source'], 'artifacts': ['name', 'layer', 'note'], 'fingerprints': ['source_file'], 'nodes': ['kind'],
    'events': ['kind', 'source'], 'sources': ['kind', 'id'],

    'place_rule_types': ['method'], 'activity_matches': ['method'], 'place_rules': ['source_id'], 'places': ['list_source'],
    'place_rule_type_methods': ['method', 'route'], 'activity_match_methods': ['method', 'route'],
}
JSON_COLUMNS = {'nodes': ['attrs'], 'edges': ['attrs'], 'sources': ['attrs'], 'place_rules': ['details'], 'places': ['details'],
                'restriction_types': ['details'], 'activities': ['details'], 'place_rule_types': ['details'], 'activity_matches': ['details']}


ID_COLUMNS = {'nodes': ['id', 'parent'], 'edges': ['src', 'dst'], 'prohibitions': ['id', 'rule'], 'facts': ['node'], 'place_rules': ['place_rule_id'],
              'place_rule_places': ['place_rule_id', 'place_id'],
              'place_rule_types': ['place_rule_id'], 'activity_matches': ['place_rule_id', 'restriction_type_id']}
ID_VERSION = r'[:!_][vV][0-9]'
VERSION = r"(^|[^A-Za-z0-9])[vV][0-9]|(^|[^A-Za-z])(build|stage|round|work|data|site|batch|run|pass)_?[0-9]|_r[0-9]($|[^0-9])"

JSON_VERSION = r'"[A-Za-z_]*(_v[0-9][A-Za-z0-9_]*|[vV][0-9]+[a-z]?)":|[:\[,]"([vV][0-9][A-Za-z0-9_.]*|[A-Za-z]+_[vV][0-9][A-Za-z0-9_.]*)"'


def _case(col, mapping):
    if not mapping:
        return col
    w = ' '.join("when '%s' then '%s'" % (k.replace("'", "''"), v.replace("'", "''")) for k, v in mapping.items())
    return f'case {col} {w} else {col} end'


def _cols(db, table):
    return [r[0] for r in db.execute("select column_name from duckdb_columns() where table_name = ? and database_name = current_database() order by column_index",
                                     [table]).fetchall()]


def _rewrite(db, table, exprs):

    cols = _cols(db, table)
    if not cols:
        return
    sel = ', '.join(f'{exprs[c]} as "{c}"' if c in exprs else f'"{c}"' for c in cols)
    db.execute(f'create or replace table "{table}" as select {sel} from "{table}"')


def _json_sql(col):

    expr = col
    for rx, rep in ATTRS:
        if callable(rep):
            continue
        expr = f"regexp_replace({expr}, '{rx.replace(chr(39), chr(39) * 2)}', '{rep.replace(chr(92) + '1', chr(92) + '1').replace(chr(39), chr(39) * 2)}', 'g')"
    return expr


def _expand_callables(db, table, col):

    out = {}
    for rx, rep in ATTRS:
        if not callable(rep):
            continue
        for (v,) in db.execute(f'select distinct "{col}" from "{table}" where regexp_matches("{col}", ?)', [rx]).fetchall():
            out[v] = re.sub(rx, rep, out.get(v, v))
    return out


def apply(db):

    have = {r[0] for r in db.execute("select table_name from duckdb_tables() where database_name = current_database()").fetchall()}
    out = {}

    def count(t, c, cond):
        n = db.execute(f'select count(*) from "{t}" where {cond}').fetchone()[0]
        if n:
            out[f'{t}.{c}'] = n

    for t in ('facts', 'facts_history', 'readings', 'edges', 'corrections', 'corrections_archive'):
        if t in have and 'source' in _cols(db, t):
            keys = ', '.join("'%s'" % k.replace("'", "''") for k in SOURCES)
            count(t, 'source', f'source in ({keys})')
            _rewrite(db, t, {'source': _case('source', SOURCES)})
    if 'ai_cache' in have:
        count('ai_cache', 'model', 'model in (%s)' % ', '.join(f"'{k}'" for k in MODELS))
        count('ai_cache', 'source', 'source in (%s)' % ', '.join(f"'{k}'" for k in AI_SOURCES))
        _rewrite(db, 'ai_cache', {'model': _case('model', MODELS), 'source': _case('source', AI_SOURCES)})
    if 'prohibitions' in have:
        count('prohibitions', 'rule/source/id', "rule in ('distinct_v1') or source in ('count_rules_v7')")
        _rewrite(db, 'prohibitions', {'rule': _case('rule', PROHIBITION_RULES), 'source': _case('source', PROHIBITION_SOURCES),
                                      'id': "replace(id, '!distinct_v1:', '!distinct_by_lead_in_lists:')"})

    main = [r[0] for r in db.execute("select distinct column_name from column_lists where list_name = 'main_columns'").fetchall()] if 'column_lists' in have else []
    keep = "field in (%s) or %s" % (', '.join("'%s'" % m for m in main) or "''", ' or '.join(f"starts_with(field, '{m}.')" for m in main) or 'false')
    for t in ('facts', 'facts_history', 'facts_after_triage'):
        if t in have and 'value' in _cols(db, t):
            e = 'value'
            for rx, rep in FACT_VALUES:
                e = f"regexp_replace({e}, '{rx}', '{rep}', 'g')"
            cond = ' or '.join(f"regexp_matches(value, '{rx}')" for rx, _ in FACT_VALUES)
            n = db.execute(f'select count(*) from "{t}" where not ({keep}) and ({cond})').fetchone()[0]
            if n:
                _rewrite(db, t, {'value': f'case when ({keep}) then value else {e} end'})
                out[f'{t}.value'] = n

    for old, new in IDS.items():
        for t, c in (('nodes', 'id'), ('nodes', 'parent'), ('edges', 'src'), ('edges', 'dst'), ('facts', 'node'), ('facts_history', 'node'),
                     ('facts_after_triage', 'node'), ('readings', 'node'), ('events', 'node'), ('fingerprints', 'id'), ('history_nodes', 'node')):
            if t in have and c in _cols(db, t):
                n = db.execute(f'select count(*) from "{t}" where "{c}" = ?', [old]).fetchone()[0]
                if n:
                    db.execute(f'update "{t}" set "{c}" = ? where "{c}" = ?', [new, old])
                    out[f'{t}.{c} (id)'] = out.get(f'{t}.{c} (id)', 0) + n

    for t, cs in JSON_COLUMNS.items():
        if t not in have:
            continue
        for c in cs:
            if c not in _cols(db, t):
                continue
            n = db.execute(f'select count(*) from "{t}" where regexp_matches("{c}", ?)', [JSON_VERSION + '|lane":"V8|added_by":"v8|no node in v8|all_titles_v3|the v6 compendium|"stages":|section_table_v8| at stage v8 ']).fetchone()[0]
            ex = _expand_callables(db, t, c)
            if ex:
                db.execute("create or replace temp table attrs_map (old varchar, new varchar)")
                db.executemany("insert into attrs_map values (?, ?)", list(ex.items()))
                cols = _cols(db, t)
                sel = ', '.join(f'coalesce(m.new, x."{k}") as "{k}"' if k == c else f'x."{k}"' for k in cols)
                db.execute(f'create or replace table "{t}" as select {sel} from "{t}" x left join attrs_map m on m.old = x."{c}"')
            _rewrite(db, t, {c: _json_sql(f'"{c}"')})
            if n:
                out[f'{t}.{c}'] = n
    return out


def mapping():

    return {'sources': SOURCES, 'models': MODELS, 'ai_cache_sources': AI_SOURCES, 'prohibition_rules': PROHIBITION_RULES,
            'prohibition_sources': PROHIBITION_SOURCES, 'ids': IDS,
            'lanes': LANES, 'attrs_patterns': [rx for rx, _ in ATTRS]}


def check(db, database=None):

    dbn = database or db.execute("select current_database()").fetchone()[0]
    have = {r[0] for r in db.execute("select table_name from duckdb_tables() where database_name = ?", [dbn]).fetchall()}
    bad = []
    for t, cs in CODE_COLUMNS.items():
        if t not in have:
            continue
        cols = {r[0] for r in db.execute("select column_name from duckdb_columns() where database_name = ? and table_name = ?", [dbn, t]).fetchall()}
        for c in cs:
            if c in cols:

                for (v,) in db.execute(f'select distinct "{c}" from "{dbn}"."{t}" where regexp_matches("{c}", ?) and not contains("{c}", \'/archive/\') limit 5',
                                       [VERSION]).fetchall():
                    bad.append(f'{t}.{c} = {v!r}')
    for t in ('facts', 'facts_history', 'facts_after_triage'):
        if t in have:
            for (v,) in db.execute(f'select distinct field from "{dbn}"."{t}" where field like \'%source_file\' and regexp_matches(value, \'all_titles_v\') limit 5').fetchall():
                bad.append(f'{t}.value of {v} holds an old path')
    for t, cs in ID_COLUMNS.items():
        if t in have:
            tcols = {r[0] for r in db.execute("select column_name from duckdb_columns() where database_name = ? and table_name = ?", [dbn, t]).fetchall()}
            for c in [x for x in cs if x in tcols]:
                for (v,) in db.execute(f'select distinct "{c}" from "{dbn}"."{t}" where regexp_matches("{c}", ?) limit 5', [ID_VERSION]).fetchall():
                    bad.append(f'{t}.{c} id {v!r}')
    for t, cs in JSON_COLUMNS.items():
        if t not in have:
            continue
        tcols = {r[0] for r in db.execute("select column_name from duckdb_columns() where database_name = ? and table_name = ?", [dbn, t]).fetchall()}
        for c in [x for x in cs if x in tcols]:

            col = f'''regexp_replace(cast("{c}" as varchar), '"term":"[^"]*"', '', 'g')'''
            for (v,) in db.execute(f'select regexp_extract({col}, ?) from "{dbn}"."{t}" where regexp_matches({col}, ?) limit 5', [JSON_VERSION, JSON_VERSION]).fetchall():
                bad.append(f'{t}.{c} holds {v!r}')
    return bad


def finish_federal(db, kind):

    from us.build.structural_cleanup import apply

    return apply(db, kind)
