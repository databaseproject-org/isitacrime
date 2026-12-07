"""Retain source record identifiers and replace identifiers that carry private names."""

from csv import DictReader

from us.build.release_lineage import literal, quote

ACTION_CODES = (
    r'msha:violation:[0-9]+',
    r'epa:(?:air_viol|rcra_viol|sdwa_viol|icis):[A-Z0-9:#.-]+',
    r'fda:(?:class|insp|ca):[0-9:]+(?:#[0-9]+)?',
    r'fda:ir:[A-Z0-9]{3}-[0-9-]+/[0-9]+/[0-9]+[a-z0-9\[\]\\^_`]*',
    r'dol:(?:whd|osha):[0-9]+',
    r'fmcsa:closed_case:[A-Z0-9:-]+',
    r'cpsc:nov:[0-9]+',
    r'fec:mur:[0-9]+(?:R|-archived)?',
    r'ed:clery:[0-9-]+',
    r'bis:order:[A-Z0-9-]+',
    r'fdic:(?:[A-Za-z0-9]{15}(?:[A-Z0-9]{3})?|row[0-9]+)',
    r'fns:snap_decision:[A-Z][0-9]{6,8}',
    r'fra:enforcement:[0-9]{4}:[A-Z0-9]+:[A-Z0-9()-]+',
    r'ferc:civil_penalty:(?:[A-Z]{1,3}[0-9]+(?:-[A-Z0-9]+){1,4}|[0-9]+_FERC_[0-9]+_[0-9]+)',
    r'fincen:enforcement_actions:(?:[0-9]{4}-[0-9]+|MSB[0-9-]+|CAS-[0-9-]+|DI [0-9-]+)',
    r'cftc:enforcement_actions:[0-9-]+',
    r'fsis:admin_action:[A-Za-z0-9-]{1,12}:[0-9]{4}-[0-9]{2}-[0-9]{2}',
    r'noaa:[a-z_]+:[A-Z]{0,6}[0-9][A-Z0-9:.-]*(?::[a-z_]+)?',
    r'nrc:(?:(?:EA[A-Z]?|IA)(?:-[A-Za-z]{1,4})?-[0-9-]+(?:@[0-9-]+)?)',
    r'ofac:release:[0-9:]+',
    r'phmsa:(?:pipeline|hazmat_penalty):[A-Z0-9:-]+',
    r'sec:ap:(?:rel-)?[0-9]+(?:- ?[0-9]+)*',
    r'sec:lr:[0-9]+',
    r'tsa:(?:alj|case):[A-Z0-9-]+',
    r'uscg:deficiency:[0-9]+',
)
DOCUMENT_CODES = (
    r'cl-opinion:[0-9]+',
    r'doj:[0-9a-f-]{36}',
    r'lions:[a-z]{2,5}:[0-9A-Z]+',
    r'opinion:findlaw-[0-9]+',
    r'recap-doc:[0-9:.]+',
)
NATIVE_LOCATOR_CODES = {
    'cftc': r'[0-9]+-[0-9]+',
    'fda_dd_citations': r'[0-9]+',
    'fda_dd_classifications': r'[0-9]+:[0-9]+',
    'fda_dd_compliance': r'[0-9]+:[0-9]+(?:#[0-9]+)?',
    'fda_dd_refusals': r'[A-Z0-9]{3}-[0-9-]+/[0-9]+/[0-9]+[a-z0-9\[\]\\^_`]*',
    'ed_clery': r'[0-9-]+',
    'bis': r'[A-Z]{1,5}(?:-[A-Z0-9]+|[0-9]+)',
    'fns_fad': r'[A-Za-z][0-9]{6,8}',
    'fincen': r'(?:[0-9]{4}-[0-9]+|MSB[0-9-]+|CAS-[0-9-]+|DI [0-9-]+)',
    'nhtsa': r'(?:AQ|EA|PE|RQ|DP|ODI)[0-9]+-[0-9]+',
    'uscg': r'[0-9]+',
    'tsa_enforcement': r'(?:[0-9]{2}-TSA-[0-9]+|[0-9]{4}[A-Z]{2,4}[0-9]+)',
    'occ': r'[0-9]+(?:-[0-9]+)*',
    'fmcsa_closed_cases': r'[A-Z]{2}-[0-9]{4}-[0-9]{4}-[A-Z]{2}[0-9]{4}:[0-9-]+',
    'nrc': r'(?:EA[A-Z]?|IA)(?:-[A-Za-z]{1,4})?-[0-9-]+',
    'sec_admin_proceedings': r'[0-9]+(?:- ?[0-9]+)*',
    'sec_litigation': r'LR-[0-9]+',
    'epa_air': r'[0-9A-Z.]+',
    'epa_sdwa': r'[0-9A-Z:#+.-]+',
    'noaa': r'[A-Z]{0,6}[0-9][A-Z0-9:.-]*(?::[a-z_]+)?',
    'ferc': r'(?:[A-Z]{1,3}[0-9]+(?:-[A-Z0-9]+){1,4}|[0-9]+ FERC ¶ [0-9,]+)',
}


def lookup(mapping):
    def find(value):
        return mapping.get(value)

    return find


def install_record_identifiers(connection, mapping_path):
    domains = {'action': {}, 'document': {}, 'event': {}, 'letter': {},
               'classification': {}, 'key': {}, 'locator': {}}
    with mapping_path.open(newline='') as handle:
        for row in DictReader(handle, delimiter='\t'):
            domain, old, new = row['kind'], row['original'], row['public']
            mapping = domains[domain]
            if old in mapping or not old or not new:
                raise ValueError('Invalid or duplicate source identifier mapping')
            mapping[old] = new

    for kind, mapping in domains.items():
        if kind in {'action', 'document', 'event', 'letter', 'classification'}:
            if len(mapping.values()) != len(set(mapping.values())):
                raise ValueError('Public identifier collision in ' + kind)
    for kind, codes in (('action', ACTION_CODES), ('document', DOCUMENT_CODES)):
        mapping = domains[kind]
        connection.create_function(f'mapped_{kind}_id', lookup(mapping), ['VARCHAR'], 'VARCHAR',
                                   null_handling='special')
        pattern = literal('(?:' + '|'.join(codes) + ')')
        connection.execute(f'''
            CREATE TEMP MACRO public_{kind}_id(value) AS
            CASE WHEN value IS NULL THEN NULL
                 WHEN regexp_full_match(value, {pattern}) THEN coalesce(mapped_{kind}_id(value), value)
                 ELSE coalesce(mapped_{kind}_id(value), error('Missing public {kind} identifier')) END
        ''')
    for kind in ('event', 'letter', 'classification', 'key', 'locator'):
        connection.create_function(f'mapped_{kind}_id', lookup(domains[kind]), ['VARCHAR'], 'VARCHAR',
                                   null_handling='special')
        expression = f"coalesce(mapped_{kind}_id(value), error('Missing public {kind} identifier'))"
        if kind == 'key':
            expression = 'coalesce(mapped_key_id(value), value)'
        if kind == 'locator':
            expression = 'mapped_locator_id(value)'
        connection.execute(f'''CREATE TEMP MACRO public_{kind}_id(value) AS
            CASE WHEN value IS NOT NULL THEN {expression} END
        ''')


def identifier_projection(column, dtype):
    field = quote(column)
    if column == 'member_id':
        return f"""CASE member_kind WHEN 'agency_action' THEN public_action_id({field})
                      WHEN 'document' THEN public_document_id({field})
                      WHEN 'fda_wl_list_row' THEN public_letter_id({field}) ELSE {field} END"""
    if dtype == 'VARCHAR' and column == 'event_id':
        return f'public_event_id({field})'
    if dtype == 'VARCHAR' and column == 'fdic_document_id':
        code = literal(r'[A-Za-z0-9]{15}(?:[A-Z0-9]{3})?')
        return f"CASE WHEN regexp_full_match({field}, {code}) THEN {field} ELSE public_key_id({field}) END"
    if dtype == 'VARCHAR[]' and column == 'action_ids':
        return f'list_transform({field}, lambda id: public_action_id(id))'
    if dtype == 'VARCHAR':
        for kind in ('action', 'document'):
            suffix = f'{kind}_id'
            if column == suffix or column.endswith('_' + suffix):
                if column != 'change_fr_document_id':
                    return f'public_{kind}_id({field})'
    return None


def source_record_locator(existing_sources, existing_pattern):
    checks = dict.fromkeys(existing_sources, existing_pattern)
    checks.update(NATIVE_LOCATOR_CODES)
    options = ' '.join(
        f'WHEN {literal(source)} THEN regexp_full_match(trim(native_id), {literal(pattern)})'
        for source, pattern in sorted(checks.items())
    )
    return f'CASE WHEN CASE source_id {options} ELSE false END THEN trim(native_id) END'
