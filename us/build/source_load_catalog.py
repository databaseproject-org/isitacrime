"""Link older public loads to their loaders and identify their published editions."""

from csv import DictReader

RULES_LOADERS = {
    'agencies-2026-11-27': ('us/build/steps/agencies.py', 'Agencies issuing federal regulations', 'agency_reference'),
    'authority-rank-2026-11-27': ('us/build/loaders/authority_rank.py', 'Federal regulation authority citations', 'ecfr'),
    'cfr-authority-2026-11-07': ('us/build/loaders/cfr_authority.py', 'Authority citations in the Code of Federal Regulations', 'ecfr'),
    'ecfr-title-xml': ('us/build/loaders/cfr_tree.py', 'Electronic Code of Federal Regulations title XML', 'ecfr'),
    'govinfo-lsa-compilation-1986-2000-2026-11-08': ('us/build/loaders/cfr_amendments.py', 'List of CFR Sections Affected, 1986 to 2000 compilation', 'govinfo-lsa'),
    'local-rules': ('us/build/local_rules.py', 'Federal land rule readings and citations', None),
    'rule-versions-and-coverage-2026-11-18': ('us/build/loaders/cfr_history.py', 'Historical Code of Federal Regulations section text and coverage', 'ecfr'),
    'rule-versions-recovered-2026-11-18': ('us/build/loaders/cfr_history.py', 'Recovered Code of Federal Regulations section editions', 'ecfr'),
    'rules-import-767': ('us/build/loaders/fr_lookup.py', 'Federal Register issues, 1936 to 1993', 'govinfo'),
    'rules-import-785': ('us/build/loaders/ibr.py', 'Standards incorporated by reference in the Code of Federal Regulations', 'ecfr'),
    'tree': ('us/build/typed_tables.py', 'Restriction types linked to federal regulations', None),
    'uslm-119-142': ('us/build/loaders/usc_tree.py', 'United States Code XML, public law update 119-142', 'uscode'),
}
REFERENCE = {
    'rules-import-786': ('us/build/structural_cleanup.py', 'Reference source and identifier tables', None),
}
ADDRESSES = {
    'agency_reference': ('Office of the Federal Register', 'https://www.federalregister.gov/agencies'),
    'ecfr': ('Office of the Federal Register and Government Publishing Office','https://www.ecfr.gov/developers/documentation/api/v1'),
    'govinfo-lsa': ('Government Publishing Office','https://www.govinfo.gov/app/collection/lsa'),
    'govinfo': ('Government Publishing Office','https://www.govinfo.gov/app/collection/fr'),
    'uscode': ('Office of the Law Revision Counsel','https://uscode.house.gov/download/download.shtml'),
}


def identify_loaders(connection, database, repository):
    if database == 'federal_enforcement':
        identify_enforcement_loaders(connection, repository)
        return
    mapping=RULES_LOADERS if database=='federal_rules' else REFERENCE if database=='federal_reference' else {}
    for load,(script,description,source) in mapping.items():
        if not (repository/script).is_file():
            raise FileNotFoundError(script)
        if not connection.execute('SELECT 1 FROM loads WHERE load_id=?',[load]).fetchone():
            continue
        connection.execute("""UPDATE loads SET script=?,dataset=?,loader_scripts=?,
                              loader_status='Original script linked' WHERE load_id=?""",
                           [script,description,[script],load])
        if source:
            publisher,url=ADDRESSES[source]
            connection.execute("""UPDATE loads SET publisher=?,source_url=?,source_urls=?
                                  WHERE load_id=?""",[publisher,url,[url],load])
            if not connection.execute('SELECT 1 FROM load_inputs WHERE load_id=? AND source_url=?',[load,url]).fetchone():
                connection.execute('INSERT INTO load_inputs VALUES (?,?,?,?,?)',[load,'govinfo' if source=='govinfo-lsa' else source,publisher,description,url])
        for table in ('table_sources','column_sources'):
            connection.execute(f'UPDATE {table} SET script=? WHERE load_id=?',[script,load])


def identify_enforcement_loaders(connection, repository):
    mapping_file = repository / 'us/build/loaders/enforcement/load_scripts.tsv'
    with mapping_file.open(newline='') as handle:
        loads = list(DictReader(handle, delimiter='\t'))
    published = {row[0] for row in connection.execute('SELECT load_id FROM loads').fetchall()}
    export_ids = connection.execute("""
        SELECT load_id FROM loads
        WHERE regexp_full_match(load_id, 'enforcement-release-export-[0-9]{4}-[0-9]{2}-[0-9]{2}')
    """).fetchall()
    if len(export_ids) != 1:
        raise ValueError('Expected one enforcement release export load')
    loads.append({'load_id': export_ids[0][0], 'script': 'us/build/export_database.py', 'related_scripts': ''})
    mapped = {row['load_id'] for row in loads}
    if len(mapped) != len(loads) or published != mapped:
        raise ValueError(f'Enforcement loader mapping differs from the load catalog ({len(published - mapped)} missing, {len(mapped - published)} extra)')
    updates = []
    for row in loads:
        script = row['script']
        scripts = list(dict.fromkeys(path.strip() for path in [script, *row['related_scripts'].split(',')] if path.strip()))
        for path in scripts:
            if not (repository / path).is_file():
                raise FileNotFoundError(path)
        status = 'Public export script linked' if script == 'us/build/export_database.py' else 'Original loader linked'
        updates.append((script, scripts, status, row['load_id']))
    connection.executemany('UPDATE loads SET script=?, loader_scripts=?, loader_status=? WHERE load_id=?', updates)
