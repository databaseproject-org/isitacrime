"""Summarize the federal designation lists without publishing any entries."""

RULES = {
    'ofac_sdn': (
        ['50 U.S.C. 1701–1708'],
        'The sanctions program and its legal authority control the effect. Blocking programs freeze property and interests in property within U.S. jurisdiction. U.S. persons generally need authorization to deal in blocked property.'
    ),
    'bis_entity_list': (
        ['50 U.S.C. 4801–4826', '15 CFR 744.11', '15 CFR part 744, supplement 4'],
        'The applicable entry specifies when a license is required for exports, reexports or transfers within a country and the policy for reviewing applications.'
    ),
    'bis_denied_persons': (
        ['50 U.S.C. 4801–4826', '15 CFR 764.3'],
        'A denial order restricts the export privileges specified in the order. The order governs the prohibited activities and transactions.'
    ),
    'bis_meu': (
        ['50 U.S.C. 4801–4826', '15 CFR 744.21', '15 CFR part 744, supplements 2 and 7'],
        'A license is required for covered items. The license application and review rules are in 15 CFR 744.21(d) and (e).'
    ),
    'bis_unverified': (
        ['50 U.S.C. 4801–4826', '15 CFR 744.15', '15 CFR part 744, supplement 6'],
        'License exceptions are unavailable. When a license is unnecessary, a covered transaction generally requires a statement from the listed party.'
    ),
    'itar_debarment': (
        ['22 U.S.C. 2778', '22 CFR 127.7'],
        'A debarred person is barred from covered activities under the International Traffic in Arms Regulations as specified in the applicable debarment.'
    ),
}


def build_designation_lists(connection, public):
    connection.execute('CREATE TEMP TABLE designation_rules(list_code VARCHAR, authorities VARCHAR[], legal_effect VARCHAR)')
    connection.executemany('INSERT INTO designation_rules VALUES (?,?,?)',
                           [(key, *value) for key, value in RULES.items()])
    connection.execute(f'''CREATE TABLE {public}.designation_lists AS
        WITH by_type AS (
            SELECT list_code, COALESCE(entity_type, 'Not recorded') AS category, count(*) AS n_entries
            FROM federal_reference.designations GROUP BY ALL
        ), by_program AS (
            SELECT list_code, program AS category, count(*) AS n_entries
            FROM (
                SELECT DISTINCT list_code, designation_id, unnest(programs) AS program
                FROM federal_reference.designations
            )
            WHERE program IS NOT NULL AND program <> ''
            GROUP BY ALL
        ), type_counts AS (
            SELECT list_code, list(struct_pack(entity_type:=category, n_entries:=n_entries) ORDER BY category) AS entity_type_counts
            FROM by_type GROUP BY list_code
        ), program_counts AS (
            SELECT list_code, list(struct_pack(program:=category, n_entries:=n_entries) ORDER BY category) AS program_counts
            FROM by_program GROUP BY list_code
        )
        SELECT l.list_code, l.list_name, l.list_publisher, r.authorities, r.legal_effect,
               coalesce(t.entity_type_counts, []) AS entity_type_counts,
               coalesce(p.program_counts, []) AS program_counts, l.fetched_date AS as_of_date, l.list_page_url
        FROM federal_reference.designation_lists l JOIN designation_rules r USING(list_code)
        LEFT JOIN type_counts t USING(list_code) LEFT JOIN program_counts p USING(list_code)
        ORDER BY l.list_code''')
