"""Link older public loads to their loaders and identify their published editions."""

from csv import DictReader
from hashlib import sha256
import re

RULES_LOADERS = {
    'agencies-2026-11-27': ('us/build/steps/agencies.py', 'Agencies issuing federal regulations', 'agency_reference'),
    'authority-rank-2026-11-27': ('us/build/loaders/authority_rank.py', 'Federal regulation authority citations', 'ecfr'),
    'cfr-authority-2026-11-07': ('us/build/loaders/cfr_authority.py', 'Authority citations in the Code of Federal Regulations', 'ecfr'),
    'ecfr-title-xml': ('us/build/loaders/cfr_tree.py', 'Electronic Code of Federal Regulations title XML', 'ecfr'),
    'govinfo-lsa-compilation-1986-2000-2026-11-08': ('us/build/loaders/cfr_amendments.py', 'List of CFR Sections Affected, 1986 to 2000 compilation', 'govinfo-lsa'),
    'local-rules': ('us/build/local_rules.py', 'Federal land rule readings and citations', None),
    'rule-versions-and-coverage-2026-11-18': ('us/build/loaders/cfr_history.py', 'Historical Code of Federal Regulations section text and coverage', 'ecfr'),
    'rule-versions-recovered-2026-11-18': ('us/build/loaders/cfr_history.py', 'Recovered Code of Federal Regulations section editions', 'ecfr'),
    'tree': ('us/build/typed_tables.py', 'Restriction types linked to federal regulations', None),
    'uslm-119-142': ('us/build/loaders/usc_tree.py', 'United States Code XML, public law update 119-142', 'uscode'),
}
RULES_SOURCE_LOADERS = {
    '4135997bb60f2ca2a33cce9bade8848eca45a0e72bd83d3761519bc3146ba4ff': ('us/build/loaders/fr_lookup.py', 'Federal Register issues, 1936 to 1993', 'govinfo'),
    'd2a1152732276039a4e96a2085bbd2eeeceb5bceff8a7170ce7fc1f22087d8da': ('us/build/loaders/ibr.py', 'Standards incorporated by reference in the Code of Federal Regulations', 'ecfr'),
}
REFERENCE_SOURCE_LOADERS = {
    'aa4dd1850b392a3b37929008576c8fa4e6209e98e5363ddffef8e6a1fa12f568': ('us/build/structural_cleanup.py', 'Reference source and identifier tables', None),
}
ADDRESSES = {
    'agency_reference': ('Office of the Federal Register', 'https://www.federalregister.gov/agencies'),
    'ecfr': ('Office of the Federal Register and Government Publishing Office','https://www.ecfr.gov/developers/documentation/api/v1'),
    'govinfo-lsa': ('Government Publishing Office','https://www.govinfo.gov/app/collection/lsa'),
    'govinfo': ('Government Publishing Office','https://www.govinfo.gov/app/collection/fr'),
    'uscode': ('Office of the Law Revision Counsel','https://uscode.house.gov/download/download.shtml'),
}


def identify_loaders(connection, database, repository, source_loads):
    if database == 'federal_enforcement':
        identify_enforcement_loaders(connection, repository, source_loads)
        return
    mapping = RULES_LOADERS.copy() if database == 'federal_rules' else {}
    reviewed = RULES_SOURCE_LOADERS if database == 'federal_rules' else REFERENCE_SOURCE_LOADERS
    for public, (source_id, _) in source_loads.items():
        fingerprint = sha256(source_id.encode()).hexdigest()
        if fingerprint in reviewed:
            mapping[public] = reviewed[fingerprint]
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


def identify_enforcement_loaders(connection, repository, source_loads):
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
    script_map = {re.sub(r'-\d{4}-\d\d-\d\d$', '', row['load_id']): row for row in loads}
    if len(script_map) != len(loads):
        raise ValueError('An enforcement load has conflicting script mappings')
    script_map['enforcement-release-export'] = {'script': 'us/build/export_database.py', 'related_scripts': ''}
    updates = []
    used = set()
    for load_id in sorted(published):
        key = re.sub(r'-\d{4}-\d\d-\d\d$', '', load_id)
        original, _ = source_loads.get(load_id, (load_id, None))
        if sha256(original.encode()).hexdigest() in REFERENCE_SOURCE_LOADERS:
            key = 'rules-import-786'
        if key not in script_map:
            raise ValueError('An enforcement load is missing its reviewed script mapping')
        used.add(key)
        row = script_map[key]
        script = row['script']
        related = (row['related_scripts'] or '').split(',')
        scripts = list(dict.fromkeys(path.strip() for path in [script, *related] if path.strip()))
        for path in scripts:
            if not (repository / path).is_file():
                raise FileNotFoundError(path)
        status = 'Public export script linked' if script == 'us/build/export_database.py' else 'Original loader linked'
        updates.append((script, scripts, status, load_id))
    if script_map.keys() - used - {'dropped-opinion-links'}:
        raise ValueError('An enforcement script mapping has no matching load')
    connection.executemany('UPDATE loads SET script=?, loader_scripts=?, loader_status=? WHERE load_id=?', updates)
