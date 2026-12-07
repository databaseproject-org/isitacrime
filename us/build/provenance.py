"""Read lineage records and format model labels for the published data."""

import hashlib,re
from pathlib import PurePosixPath

def quote(value):
    return '"' + value.replace('"', '""') + '"'

def opaque(value):
    return 'record:' + hashlib.sha256(value.encode()).hexdigest() if value else None

def model_label(value):

    if not value or value == 'not recorded':
        return 'not recorded'
    gpt = re.match(r'GPT-\d+(?:\.\d+)?-[A-Za-z]+', value)
    if gpt:
        return gpt.group() + (' (attribution uncertain)' if 'inferred' in value else '')
    names = re.findall(r'Claude (?:Opus|Sonnet|Haiku)(?: \d+(?:\.\d+)?)?', value)
    if not names and re.search(r'\bhaiku\b', value, re.I):
        names = ['Claude Haiku'] + (['Claude Sonnet'] if re.search(r'\bsonnet\b', value, re.I) else [])
    if names:
        return '; '.join(dict.fromkeys(n if re.search(r'\d',n) else n+' (version not recorded)' for n in names))
    return 'not recorded'

def effort_label(value):
    if not value:
        return 'not recorded'
    match = re.match(r'^(low|medium|high|default|not recorded)\b', value)
    if match:
        return match.group()
    if re.fullmatch(r'GPT-\d+(?:\.\d+)?-[A-Za-z]+ (?:low|medium|high)(?:, GPT-\d+(?:\.\d+)?-[A-Za-z]+ (?:low|medium|high))*', value):
        return value
    return 'not recorded'

def table_provenance(connection, database, table):
    db = quote(database)
    table_rows = connection.execute(f'SELECT provenance_kind,load_id,read_id,is_per_row FROM {db}.table_sources WHERE table_name=?', [table]).fetchall()
    column_rows = connection.execute(f'SELECT column_name,provenance_kind,load_id,read_id FROM {db}.column_sources WHERE table_name=?', [table]).fetchall()
    kinds = set(r[0] for r in table_rows if r[0]) | set(r[1] for r in column_rows if r[1])
    load_ids = set(r[1] for r in table_rows if r[1]) | set(r[2] for r in column_rows if r[2])
    read_ids = set(r[2] for r in table_rows if r[2]) | set(r[3] for r in column_rows if r[3])
    columns = {r[0] for r in connection.execute(f'DESCRIBE {db}.{quote(table)}').fetchall()}
    for name, target in [('load_id', load_ids), ('read_id', read_ids), ('provenance_kind', kinds)]:
        if name in columns and table not in ['reads','loads','table_sources','column_sources']:
            target.update(r[0] for r in connection.execute(f'SELECT DISTINCT {name} FROM {db}.{quote(table)} WHERE {name} IS NOT NULL').fetchall())
    models = []
    for ident in sorted(read_ids):
        records = connection.execute(f'SELECT model,read_date FROM {db}.reads WHERE read_id=?', [ident]).fetchall()
        models.append({'read_id':opaque(ident),'models':[{'model':model_label(r[0]), 'read_date':str(r[1]) if r[1] else None, 'source_label_sha256':hashlib.sha256((r[0] or '').encode()).hexdigest()} for r in records], 'resolved':bool(records)})
    builders = []
    for ident in sorted(load_ids):
        records = connection.execute(f'SELECT script FROM {db}.loads WHERE load_id=?', [ident]).fetchall()
        scripts = sorted({name for r in records if r[0] for name in re.findall(r'(?<![A-Za-z0-9_.-])([A-Za-z0-9_][A-Za-z0-9_.-]*\.(?:py|sh))\b',r[0])})
        inputs = sorted({name.strip() for r in records if r[0] and r[0].startswith('rows of ') for name in r[0][8:].split(',') if re.fullmatch(r'[a-z_][a-z_0-9]*',name.strip())})
        builders.append({'load_id':opaque(ident),'scripts':scripts,'input_tables':inputs,'script_not_identified':not scripts and not inputs,'source_label_sha256':[hashlib.sha256((r[0] or '').encode()).hexdigest() for r in records],'resolved':bool(records)})
    object_type=connection.execute('SELECT table_type FROM information_schema.tables WHERE table_catalog=? AND table_schema=\'main\' AND table_name=?',[database,table]).fetchone()[0]
    registries={'table_sources','column_sources','reads','loads','sources','build_log','build_inputs','database_notes'}
    derivation=None
    if object_type=='VIEW':
        definition=connection.execute('SELECT sql FROM duckdb_views() WHERE database_name=? AND view_name=?',[database,table]).fetchone()[0]
        derivation={'kind':'script','definition_sha256':hashlib.sha256(definition.encode()).hexdigest(),'input_relations':sorted(set(re.findall(r'(?i)(?:FROM|JOIN)\s+([a-zA-Z_][a-zA-Z0-9_.]*)',definition)))}
        kinds.add('script')
    return {'object_type':object_type,'registry_exempt':table in registries,'derivation':derivation,'provenance_kinds':sorted(kinds), 'models':models, 'loads':builders,
            'registered':bool(table_rows), 'column_coverage':len({r[0] for r in column_rows}),
            'release_builder':'us/build/export_database.py',
            'scope':'Lineage recorded in the source snapshot. Missing model identities and unresolved identifiers remain explicit.'}
