"""Create public read and load registers from shipped artifacts and source records."""

from collections import defaultdict
from hashlib import sha256
import re

from us.build.provenance import effort_label, model_label

EXPORT_SCRIPT = 'us/build/export_database.py'
PROMPT_NOTE = 'prompt not available: the records used for this release did not include a copy.'
DATABASES = ('federal_rules', 'federal_reference', 'federal_enforcement')
BLM_WEB_READ = 'blm-web-orders-classifier-2026-12-06'
BLM_WEB_LOAD = 'blm-web-orders-classifier-2026-12-07'
BLM_WEB_CLASSIFIERS = (BLM_WEB_LOAD, BLM_WEB_READ)
BLM_WEB_SCRIPT = 'us/build/blm_web_order_classifier.py'
BLM_WEB_CLASSIFICATION_TABLES = {'place_rule_items', 'place_rule_readings'}


def quote(value):
    return '"' + value.replace('"', '""') + '"'


def literal(value):
    return "'" + value.replace("'", "''") + "'"


def read_artifacts(repo, source_read_ids):
    mapping = {}
    for guide in sorted((repo / 'us' / 'reads').glob('*/README.md')):
        body = guide.read_text()
        folder = guide.parent.relative_to(repo).as_posix()
        paths = [path for path in sorted(guide.parent.iterdir()) if path.is_file()]
        def artifacts(pattern):
            return [f'{folder}/{path.name}' for path in paths if re.match(pattern, path.name)]
        prompts = artifacts(r'prompt(?:[_.-]|$)')
        grades = artifacts(r'grading(?:[_.-]|$)')
        builders = artifacts(r'pack_builder(?:[_.-]|$)')
        answers = artifacts(r'(?:answers|results|decisions|case_links|followup_results)(?:[_.-]|$)')
        count = re.search(r'^\| Items read \| ([0-9,]+)', body, re.M)
        record = (guide.parent.name, folder, prompts[0], prompts, grades, builders, answers,
                  int(count[1].replace(',', '')) if count else None)
        digests = re.findall(r'`record:([0-9a-f]{64})`', body)
        mapping.update((digest, record) for digest in digests)
        mapping[sha256(guide.parent.name.encode()).hexdigest()] = record
    for digest, public_id in source_read_ids.items():
        record = mapping[sha256(public_id.encode()).hexdigest()]
        if digest in mapping and mapping[digest] != record:
            raise ValueError('Source read identifier has conflicting public records')
        mapping[digest] = record
    return mapping


def public_load_id(source_id, description, index):
    if re.fullmatch(r'[a-z][a-z0-9]*(?:-[a-z0-9]+)*', source_id) and not re.search(
        r'(^|[-])(?:site|structural|derivation|cleanup|build|fix|lane|round|stage|full)(?:-|$)', source_id
    ):
        return source_id
    return f'{description}-import-{index}'


def record_registries(connection, repo, sources, source_read_ids=None):
    artifacts = read_artifacts(repo, source_read_ids or {})
    paths = defaultdict(list)
    for path in (repo / 'us').rglob('*.py'):
        paths[path.name].append(path.relative_to(repo).as_posix())

    read_ids, read_rows = {}, {}
    load_ids, load_rows = {}, {}
    sources_by_id = {row['source_id']: row for row in sources}
    for db in DATABASES:
        item_count = 'items_read' if db == 'federal_rules' else 'NULL'
        for old, model, effort, date, items in connection.execute(
            f'SELECT read_id,model,effort,read_date,{item_count} FROM {db}.reads'
        ).fetchall():
            if db == 'federal_reference' and old == BLM_WEB_READ:
                digest, = connection.execute('SELECT prompt_sha256 FROM federal_reference.reads WHERE read_id = ?',
                                             [old]).fetchone()
                if digest != '418fb4b6d215f6cf238215ef8f4c4624c11c2be07a23c68ff907f3f2b61d58d3':
                    raise ValueError('The Bureau of Land Management classifier does not match the recorded script')
                source = sources_by_id['blm_web_orders']
                load_rows[old] = (old, BLM_WEB_SCRIPT, source['publisher'], 'Bureau of Land Management web order classifications',
                                  source['url'], date)
                continue
            item = artifacts.get(sha256(old.encode()).hexdigest())
            if item:
                read_id, folder, prompt, prompts, grades, builders, answers, guide_items = item
                items = items if items is not None else guide_items
            else:
                read_id = old
                if not re.fullmatch(r'[a-z][a-z-]+-\d{4}-\d\d-\d\d', old):
                    raise ValueError('A read without a prompt needs a public identifier')
                folder, prompt, prompts, grades, builders, answers = None, PROMPT_NOTE, [], [], [], []
            read_ids[old] = read_id
            read_rows[read_id] = (read_id, folder, prompt, model_label(model), effort_label(effort),
                                  date, items, grades[0] if grades else None, prompts, grades, builders, answers,
                                  sha256((repo / prompt).read_bytes()).hexdigest() if item else None)
        load_tables = defaultdict(set)
        for table, old in connection.execute(f'SELECT table_name,load_id FROM {db}.table_sources WHERE load_id IS NOT NULL').fetchall():
            load_tables[old].add(table)
        for table, old in connection.execute(f'SELECT DISTINCT table_name,load_id FROM {db}.column_sources WHERE load_id IS NOT NULL').fetchall():
            load_tables[old].add(table)
        for index, (old, script) in enumerate(connection.execute(
            f'SELECT load_id,script FROM {db}.loads ORDER BY load_id'
        ).fetchall(), 1):
            if db == 'federal_reference' and old == BLM_WEB_LOAD:
                source = sources_by_id['blm_web_orders']
                load_ids[old] = old
                load_rows[old] = (old, BLM_WEB_SCRIPT, source['publisher'],
                                  'Bureau of Land Management web order classifications',
                                  source['url'], old[-10:])
                continue
            public_id = public_load_id(old, db.removeprefix('federal_'), index)
            if old in load_ids:
                continue
            scripts = {paths[name][0] for name in re.findall(r'[A-Za-z0-9_.-]+\.py\b', script or '')
                       if len(paths.get(name, ())) == 1}
            tables = sorted(load_tables[old])
            dataset = ', '.join(t.replace('_', ' ') for t in tables[:3]) or None
            if public_id.startswith(('usc-tree-', 'uslm-')):
                source = sources_by_id['uscode']
            elif public_id.startswith(('cfr-tree-', 'ecfr-')):
                source = sources_by_id['ecfr']
            elif public_id.startswith(('fr-index-', 'fr-lookup-')):
                source = sources_by_id['fedreg']
            else:
                source = {}
            load_ids[old] = public_id
            load_rows[public_id] = (public_id, next(iter(scripts)) if len(scripts) == 1 else None,
                                    source.get('publisher'), dataset, source.get('url'), None)
    return read_ids, read_rows, load_ids, load_rows


def install_id_macros(connection, read_ids, load_ids):
    for kind, ids in (('read', read_ids), ('load', load_ids)):
        connection.execute(f'CREATE TEMP TABLE {kind}_identifiers(original VARCHAR, public VARCHAR)')
        connection.executemany(f'INSERT INTO {kind}_identifiers VALUES (?,?)', sorted(ids.items()))
        connection.execute(f'''CREATE TEMP MACRO public_{kind}_id(value) AS
          (SELECT public FROM {kind}_identifiers WHERE original=value)''')


def publish(connection, db, public, lineage, records, export_date):
    read_ids, read_rows, load_ids, load_rows = lineage
    c = connection
    c.execute(f'''CREATE TABLE {public}.reads(
        read_id VARCHAR PRIMARY KEY, folder VARCHAR, prompt_file VARCHAR, model VARCHAR,
        effort VARCHAR, read_date DATE, n_items BIGINT, grading_file VARCHAR,
        prompt_files VARCHAR[], grading_files VARCHAR[], pack_builders VARCHAR[],
        answers_files VARCHAR[], prompt_sha256 VARCHAR)''')
    c.execute(f'''CREATE TABLE {public}.loads(
        load_id VARCHAR PRIMARY KEY, script VARCHAR, publisher VARCHAR, dataset VARCHAR,
        source_url VARCHAR, fetched_date DATE)''')
    c.execute(f'''CREATE TABLE {public}.table_sources(
        table_name VARCHAR PRIMARY KEY, provenance_kind VARCHAR, load_id VARCHAR,
        read_id VARCHAR, script VARCHAR, note VARCHAR)''')
    c.execute(f'''CREATE TABLE {public}.column_sources(
        table_name VARCHAR, column_name VARCHAR, provenance_kind VARCHAR, read_id VARCHAR,
        load_id VARCHAR, script VARCHAR, note VARCHAR)''')
    catalog = defaultdict(list)
    for table, col in c.execute('''SELECT table_name,column_name FROM information_schema.columns
                                   WHERE table_catalog=? AND table_schema='main'
                                   ORDER BY table_name,ordinal_position''',
                                [public.strip('"')]).fetchall():
        catalog[table].append(col)
    reverse_maps = {row['table']:row['source_column_names'] for row in records}
    uniform_loads = {row['table']:row.get('uniform_load_id') for row in records}
    old_ts = {r[0]:r[1:] for r in c.execute(
        f'SELECT table_name,provenance_kind,load_id,read_id FROM {db}.table_sources').fetchall()}
    old_cs = defaultdict(set)
    for table,col,kind,load,read in c.execute(
        f'SELECT table_name,column_name,provenance_kind,load_id,read_id FROM {db}.column_sources').fetchall():
        old_cs[table,col].add((kind,load,read))
    wanted_reads = {read_ids[row[0]] for row in c.execute(f'SELECT read_id FROM {db}.reads').fetchall()
                    if db != 'federal_reference' or row[0] != BLM_WEB_READ}
    wanted_loads = set()
    export_id = f'{db.removeprefix("federal_")}-release-export-{export_date}'
    load_rows = dict(load_rows, **{export_id:(export_id, EXPORT_SCRIPT, None, None, None, None)})
    t_rows, c_rows = [], []
    registers = {'reads','loads','table_sources','column_sources','build_log'}
    for table, columns in catalog.items():
        known = old_ts.get(table) if table not in registers else None
        per_row_keys = [col for col in columns if col.endswith(('read_id','load_id'))]
        for col in per_row_keys if table not in registers else []:
            wanted = wanted_reads if col.endswith('read_id') else wanted_loads
            wanted.update(row[0] for row in c.execute(
                f'SELECT DISTINCT {quote(col)} FROM {public}.{quote(table)} WHERE {quote(col)} IS NOT NULL'
            ).fetchall())
        kind, old_load, old_read = known or ('script',None,None)
        web_classification = None
        if db == 'federal_reference' and table in BLM_WEB_CLASSIFICATION_TABLES:
            web_classification = next((key for key in BLM_WEB_CLASSIFIERS if key in wanted_loads), None)
        if web_classification:
            kind = 'model read + script'
        load, read = uniform_loads.get(table) or load_ids.get(old_load), read_ids.get(old_read)
        if not load and not read and not per_row_keys:
            load = export_id
        if load:
            wanted_loads.add(load)
        if read:
            wanted_reads.add(read)
        script = load_rows[load][1] if load and load_rows[load][1] else EXPORT_SCRIPT
        t_rows.append((table, kind, load, read, script,
                       'Follow the row’s source identifiers where present.' if per_row_keys else None))
        for col in columns:
            original = reverse_maps.get(table, {}).get(col,col)
            old = old_cs[table,original] if table not in registers else ()
            traces = {(k,load_ids.get(l),read_ids.get(r)) for k,l,r in old}
            if not traces:
                traces = {(kind,load,read)}
            if web_classification and col != 'read_id':
                traces.add(('script', web_classification, None))
                if col in {'load_id', 'provenance_kind', 'matched_cfr_section'}:
                    traces = {('script', web_classification, None)}
            for k,l,r in sorted(traces, key=lambda row: tuple(part or '' for part in row)):
                if l:
                    wanted_loads.add(l)
                if r:
                    wanted_reads.add(r)
                script = load_rows[l][1] if l and load_rows[l][1] else EXPORT_SCRIPT
                c_rows.append((table,col,k,r,l,script,None))
    if wanted_reads - read_rows.keys() or wanted_loads - load_rows.keys():
        raise ValueError('A public provenance identifier has no registry record')
    c.executemany(f'INSERT INTO {public}.reads VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                  [read_rows[r] for r in sorted(wanted_reads)])
    c.executemany(f'INSERT INTO {public}.loads VALUES (?,?,?,?,?,?)',
                  [load_rows[r] for r in sorted(wanted_loads)])
    c.executemany(f'INSERT INTO {public}.table_sources VALUES (?,?,?,?,?,?)', t_rows)
    c.executemany(f'INSERT INTO {public}.column_sources VALUES (?,?,?,?,?,?,?)', c_rows)
