"""Read federal land rules and write their provisions, locations and restrictions."""


import hashlib, json, os, re
from collections import Counter
from pathlib import Path

PART = 'local_rule_reads'
LOAD_KEY = 'local-rules-read'
KEPT_SECTION_LOAD = 'local-rules'
GROUPS = ('park', 'fr', 'bcr', 'pages')
REFUSED_READS = ('compendia-read-2026-11-28', 'forest-refuge-read-2026-11-30', 'blm-corps-read-sol-2026-11', 'refuge-pages-read-sol-2026-11-30')
LEGACY_TRIAL_PATHS = {
    'afb6728e3a93254d26c6ae11f6f571cb398b58af1f6192dd2785304ff5412112',
    '809b38e99d66eae4409f010ae287d7e235efc69379a50956336fa26dd78dabb4',
    '3d0e553278ffc647bcc31da0f8901345c87af40009abb91c23961e026a2a4334',
    '9653f33113098de3cef4850eebe0b5d176507d00f9ccf1fd0faad61c7eafd16f',
}
OLD = {'park': "source_id = 'nps_compendia'",
       'fr': "(place_rule_id like 'us:pentry:fs-%' or place_rule_id like 'us:pentry:fws-%')",
       'bcr': "(place_rule_id like 'us:pentry:lr:fedreg_blmcr_%' or place_rule_id like 'us:pentry:lr:fedreg_blmsr_%' "
              "or place_rule_id like 'us:pentry:lr:cfr_place-usace_%')"}
FOLD = "id_kind = 'place_rule' and (old_id like 'us:pentry:lr:nps_%' or old_id like 'us:pentry:nps-%')"

_COMMON = {'place_rule_id': 'place_rule_id', 'title': "nullif(title, '')", 'text': "nullif(text, '')", 'source_url': 'source_url', 'source_id': 'source_id',
           'place_basis': 'place_basis', 'state_printed': 'null', 'issuing_agency_printed': 'issuing_agency_printed',
           'issuing_agency_id': 'issuing_agency_id', 'cfr_cite_printed': 'cfr_cite_printed', 'cfr_section_id': 'cfr_section_id',
           'restriction_type': 'null', 'effective_end_date': "try_cast(nullif(effective_end_date::varchar, '') as date)",
           'provenance_kind': 'provenance_kind', 'read_id': 'null', 'load_id': f"'{LOAD_KEY}'"}
SEL = {
    'park': dict(_COMMON, fetched_date="try_cast(nullif(fetched_date::varchar, '') as date)", place_name_printed='null',
                 effective_start_date='null', effective_start_date_precision='null',
                 fingerprint="substr(sha256(array_to_string(cast(json_extract(details, '$.units') as varchar[]), ' ') || chr(10) || coalesce(title, '') || chr(10) || coalesce(text, '')), 1, 16)",
                 details="json_merge_patch(details::json, json_object('paragraph_id', paragraph_id, 'cite_check', cite_check, 'entry_key', entry_key))"),
    'fr': dict(_COMMON, fetched_date='try_cast(fetched_date as date)', place_name_printed='place_name_printed',
               effective_start_date="try_cast(nullif(effective_start_date::varchar, '') as date)",
               effective_start_date_precision="case when nullif(effective_start_date::varchar, '') is not null then 'day' end",
               fingerprint="substr(sha256(coalesce(title, '') || chr(10) || coalesce(text, '')), 1, 16)",
               details="json_merge_patch(details::json, json_object('paragraph_id', paragraph_id, 'cite_check', cite_check, 'entry_key', entry_key))"),
    'pages': dict(_COMMON, fetched_date='try_cast(fetched_date as date)', place_name_printed='place_name_printed',
                  effective_start_date='null', effective_start_date_precision='null',
                  fingerprint="substr(sha256(coalesce(title, '') || chr(10) || coalesce(text, '')), 1, 16)",
                  details="json_merge_patch(details::json, json_object('cite_check', cite_check, 'entry_key', entry_key))"),
}
SEL['bcr'] = SEL['fr']

SIGNER_MODEL_COLUMNS = {
    'place_rule_signers': ('official_name_printed', 'official_title_printed', 'is_approving_official', 'signed_date_printed', 'signed_date',
                           'signed_date_precision', 'where_found', 'quote'),
    'place_rule_signer_gaps': ('not_printed_reason', 'looked_in')}
LOCAL_BASES = {
    'NPS unit code': (1, None), 'order place links (places loader)': (1, None), 'notice place links (places loader)': (1, None),
    'Corps section place links (places loader)': (1, None), 'refuge unit: stored rows': (1, None), 'refuge unit page (fws.gov) of the unit': (0, 1),
    'refuge unit: no place': (0, 0), 'Reclamation notice: no place row (the place is named in the title)': (0, 0)}
SCRIPT_COLUMNS = {'place_rule_id', 'n_counted_items', 'n_acts', 'read_id', 'is_cfr_text', 'in_headline_section', 'n_new_conduct_acts'}
TABLE_SOURCES = {
    'place_rule_readings': ('model read + script', 'one row per local place-rule entry read: the read\'s answers; acts by the headline\'s act '
                                                   'counter; n_new_conduct_acts the read\'s own count of new-conduct acts (us/build/local_rules.py)'),
    'place_rule_items': ('model read', 'one row per item the read found in an entry (us/build/local_rules.py)'),
    'place_rule_signers': ('official source + model read + script', 'one row per official printed as issuing a place-rule document: name, title and '
                                                                   'signed date as printed (us/build/local_rules.py)'),
    'place_rule_signer_gaps': ('official source + script', 'documents read for a signer that print none, with the source locations checked'),
}

NEGATIVES = {'us:activity:foraging': re.compile(r'\b(weed[- ]free|certified)\b|\b(hay|forage|feed|straw|pellet|grain)s?\b.{0,40}\b(horse|stock|livestock|pack animal|mule|llama)s?\b|\b(horse|stock|livestock|pack animal)s?\b.{0,40}\b(hay|forage|feed|straw)\b', re.I)}


def part_dir(staging):
    return Path(staging) / PART


def _sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def manifest(staging):

    d = part_dir(staging)
    if not (d / 'manifest.json').exists():
        return None
    m = json.loads((d / 'manifest.json').read_text())
    for rel, sha in m['files'].items():
        if _sha(d / rel) != sha:
            raise SystemExit(f'local_rule_reads: {rel} does not match the supplied checksum')
    bad = []
    for source in m.get('staged_from', []):
        parts = source.split('/')
        candidates = ('/'.join(parts[i:i + length]) for length in (3, 4) for i in range(len(parts) - length + 1))
        if any(hashlib.sha256(path.encode()).hexdigest() in LEGACY_TRIAL_PATHS for path in candidates):
            bad.append(source)
    if bad:
        raise SystemExit(f'local_rule_reads: The supplied land rules come from an unsupported input directory: {bad}')
    if set(m['groups']) - set(GROUPS):
        raise SystemExit(f"local_rules: unknown groups {set(m['groups']) - set(GROUPS)}")
    return m


def reads(staging):

    m = manifest(staging)
    if not m:
        return []
    return json.loads((part_dir(staging) / 'reads.json').read_text())


def _one(con, q, p=None):
    return con.execute(q, p or []).fetchone()[0]


CITE_FIXES = {
    'us:pentry:nps-compendium:goga:ee37a069abfb': 'us:cfr:36:2.21',
    'us:pentry:nps-compendium:goga:11bec82c80a0': 'us:cfr:36:2.21',
    'us:pentry:nps-compendium:tuai:f007e64a5145': 'us:cfr:36:2.52',
    'us:pentry:nps-compendium:tuin:a6fdfaa3fb8d': 'us:cfr:36:2.52',
    'us:pentry:nps-compendium:tuin:336a46c59d39': 'us:cfr:36:2.52',
}


def apply_reference(con, R, staging):

    m = manifest(staging)
    if not m:
        return {'loaded': False, 'why': 'no local_rule_reads part in the staging folder'}
    d = part_dir(staging)
    P = lambda g, n: str(d / g / f'{n}.parquet')
    groups = [g for g in GROUPS if g in m['groups']]
    info = {'loaded': True, 'groups': groups, 'held': m.get('held', {})}

    for g in groups:
        bad = con.execute(f"select read_id, count(*) from read_parquet('{P(g, 'place_rule_readings')}') where read_id in {REFUSED_READS} group by 1").fetchall()
        if bad:
            raise SystemExit(f'local_rule_reads: {g} carries rows of a refused read: {bad}')

    old_where = ' or '.join(OLD[g] for g in groups if g in OLD) or 'false'
    con.execute(f"create or replace temp table local_rules_old as select place_rule_id from {R}.place_rules where {old_where}")
    con.execute(f"create or replace temp table local_rules_map as select * from read_parquet('{d / 'id_map.parquet'}') where grp in ({', '.join(repr(g) for g in groups)})")
    diff = _one(con, "select count(*) from (select place_rule_id from local_rules_old except select old_id from local_rules_map "
                     "union all select old_id from local_rules_map except select place_rule_id from local_rules_old)")
    if diff:
        raise SystemExit(f'local_rule_reads: {diff} existing place rules disagree with the supplied identifier map')
    info['old_place_rules'] = _one(con, 'select count(*) from local_rules_old')
    new_ids = ' union all '.join(f"select place_rule_id from read_parquet('{P(g, 'place_rules')}')" for g in groups)
    clash = _one(con, f"select count(*) from ({new_ids}) n where place_rule_id in (select place_rule_id from {R}.place_rules "
                      f"where place_rule_id not in (select place_rule_id from local_rules_old))")
    dup = _one(con, f"select count(*) - count(distinct place_rule_id) from ({new_ids})")
    if clash or dup:
        raise SystemExit(f'local_rule_reads: new ids clash with kept rows ({clash}) or repeat ({dup})')
    deleted = {}
    for t in ('place_rules', 'place_rule_places', 'place_rule_types', 'activity_matches'):
        deleted[t] = _one(con, f"select count(*) from {R}.{t} where place_rule_id in (select place_rule_id from local_rules_old)")
        con.execute(f"delete from {R}.{t} where place_rule_id in (select place_rule_id from local_rules_old)")
    if 'park' in groups:
        deleted['id_changes (old compendium folds)'] = _one(con, f"select count(*) from {R}.id_changes where {FOLD}")
        con.execute(f"delete from {R}.id_changes where {FOLD}")


    have = {r[0] for r in con.execute("select table_name from duckdb_tables() where database_name = current_database()").fetchall()}
    if 'facts' in have:
        deleted['rules graph facts'] = _one(con, 'select count(*) from facts where node in (select place_rule_id from local_rules_old)')
        con.execute('delete from facts where node in (select place_rule_id from local_rules_old)')
    if 'edges' in have:
        deleted['rules graph edges'] = _one(con, 'select count(*) from edges where src in (select place_rule_id from local_rules_old) '
                                                 'or dst in (select place_rule_id from local_rules_old)')
        con.execute('create or replace table edges as select * from edges where src not in (select place_rule_id from local_rules_old) '
                    'and dst not in (select place_rule_id from local_rules_old)')
    info['deleted'] = deleted

    cols = [c for (c,) in con.execute(f"select column_name from duckdb_columns() where database_name = '{R}' and table_name = 'place_rules' order by column_index").fetchall()]
    for g in groups:
        missing = [c for c in cols if c not in SEL[g]]
        if missing:
            raise SystemExit(f'local_rule_reads: place_rules has columns the {g} rows do not fill: {missing}')
        con.execute(f"insert into {R}.place_rules ({', '.join(cols)}) select {', '.join(SEL[g][c] for c in cols)} from read_parquet('{P(g, 'place_rules')}')")
    for pid, sid in CITE_FIXES.items():
        if _one(con, f"select count(*) from {R}.place_rules where place_rule_id = ?", [pid]) != 1:
            raise SystemExit(f'local_rule_reads: cite fix entry {pid} is not in place_rules')
        con.execute(f"update {R}.place_rules set cfr_section_id = ? where place_rule_id = ?", [sid, pid])
    info['printed cite fixes'] = len(CITE_FIXES)
    links = Counter()
    for g in groups:
        if g == 'park':
            con.execute(f"""insert into {R}.place_rule_places select distinct u.place_rule_id, a.place_id, 'NPS unit code', u.unit_code, 'local rules load (compendium unit)'
                           from read_parquet('{P(g, 'place_rule_units')}') u join (select distinct place_id, lower(alias) alias from {R}.place_aliases
                           where alias_kind = 'NPS unit code') a on a.alias = lower(u.unit_code)""")
            links['park by unit code'] = _one(con, f"select count(*) from {R}.place_rule_places where link_source = 'local rules load (compendium unit)'")
            info['park units with no place'] = _one(con, f"""select count(distinct u.unit_code) from read_parquet('{P(g, 'place_rule_units')}') u where not exists
                (select 1 from {R}.place_aliases a where a.alias_kind = 'NPS unit code' and lower(a.alias) = lower(u.unit_code))""")

            con.execute(f"""insert into {R}.place_rule_places select distinct u.place_rule_id, l.child_place_id, 'parent compendium names the unit', u.unit_code,
                           'local rules load (compendium coverage check 2026-11-29)'
                           from read_parquet('{P(g, 'place_rule_units')}') u join read_parquet('{P(g, 'place_rule_parent_links')}') l on lower(l.parent_unit_code) = lower(u.unit_code)
                           where l.child_place_id in (select place_id from {R}.places)
                             and not exists (select 1 from {R}.place_rule_places x where x.place_rule_id = u.place_rule_id and x.place_id = l.child_place_id)""")
            links['park parent links'] = _one(con, f"select count(*) from {R}.place_rule_places where link_basis = 'parent compendium names the unit'")
            info['park parent-linked units'] = _one(con, f"select count(distinct place_id) from {R}.place_rule_places where link_basis = 'parent compendium names the unit'")
        else:
            n0 = _one(con, f'select count(*) from {R}.place_rule_places')
            con.execute(f"insert into {R}.place_rule_places select place_rule_id, place_id, link_basis, matched_text, link_source from read_parquet('{P(g, 'place_rule_places')}')")
            links[g] = _one(con, f'select count(*) from {R}.place_rule_places') - n0
    info['place links added'] = dict(links)
    for t in ('place_rule_readings', 'place_rule_items'):
        srcs = ', '.join(f"'{P(g, t)}'" for g in groups if os.path.exists(P(g, t)))
        con.execute(f"create or replace table {R}.{t} as select * from read_parquet([{srcs}], union_by_name = true)")
    con.execute(f"""update {R}.place_rule_readings set n_new_conduct_acts = 0 where n_new_conduct_acts is null and cfr_relation <> 'new conduct'""")
    nulls = _one(con, f"select count(*) from {R}.place_rule_readings where n_new_conduct_acts is null")
    if nulls:
        raise SystemExit(f'local_rule_reads: {nulls} new-conduct readings have no n_new_conduct_acts')
    con.execute(f"""insert into {R}.id_changes (old_id, new_id, id_kind, old_name, evidence_text, note, build_number)
                   select old_id, new_id, 'place_rule', null, null, note, null from local_rules_map""")

    for t in ('place_rule_signers', 'place_rule_signer_gaps'):
        if (d / f'{t}.parquet').exists():
            con.execute(f"create or replace table {R}.{t} as select * replace ('{LOAD_KEY}' as load_id) from read_parquet('{d / f'{t}.parquet'}')")

    info['activity_matches'] = _activities(con, R)

    con.execute(f"""create or replace view {R}.place_rule_counts as
        select p.source_id, coalesce(g.is_cfr_text, false) as is_cfr_text, g.cfr_relation, count(*) as n_place_rules,
               sum(g.n_counted_items) as n_counted_items, sum(g.n_acts) as n_acts, sum(g.n_new_conduct_acts) as n_new_conduct_acts,
               sum(case when g.in_headline_section then g.n_acts else 0 end) as n_acts_already_in_headline,
               count(distinct p.cfr_section_id) as n_cfr_sections
        from place_rule_readings g join place_rules p using (place_rule_id) group by 1, 2, 3 order by 1, 2, 3""")
    info['place_rule_counts'] = [list(r) for r in con.execute(f'select * from {R}.place_rule_counts').fetchall()]
    con.execute(f'create or replace view {R}.local_rule_slices as {SLICE_VIEW}')
    info['local_rule_slices'] = [list(r) for r in con.execute(f'select * from {R}.local_rule_slices').fetchall()]
    q = lambda s: _one(con, s)
    chk = {'readings with no place rule': q(f"select count(*) from {R}.place_rule_readings g where not exists (select 1 from {R}.place_rules p where p.place_rule_id = g.place_rule_id)"),
           'new place rules with no reading': q(f"select count(*) from {R}.place_rules p where p.load_id = '{LOAD_KEY}' and not exists (select 1 from {R}.place_rule_readings g where g.place_rule_id = p.place_rule_id)"),
           'place links pointing at no place': q(f"select count(*) from {R}.place_rule_places x where not exists (select 1 from {R}.places p where p.place_id = x.place_id)"),
           'place links pointing at no place rule': q(f"select count(*) from {R}.place_rule_places x where not exists (select 1 from {R}.place_rules p where p.place_rule_id = x.place_rule_id)"),
           'retired ids live again': q(f"select count(*) from {R}.id_changes c join {R}.place_rules p on p.place_rule_id = c.old_id where c.id_kind = 'place_rule'"),
           'old rows left': q(f"select count(*) from {R}.place_rules where ({old_where}) and load_id is distinct from '{LOAD_KEY}'"),
           'items with no reading': q(f"select count(*) from {R}.place_rule_items i where not exists (select 1 from {R}.place_rule_readings g where g.place_rule_id = i.place_rule_id)")}
    info['new place rules with no place link'] = q(f"select count(*) from {R}.place_rules p where p.load_id = '{LOAD_KEY}' and not exists (select 1 from {R}.place_rule_places x where x.place_rule_id = p.place_rule_id)")
    info['checks'] = chk
    bad = {k: v for k, v in chk.items() if v}
    if bad:
        raise SystemExit(f'local_rule_reads: checks failed: {bad}')
    return info


def activity_patterns(acts):

    out = []
    for aid, name, syn in acts:
        words = sorted({s.strip().lower() for s in (syn or []) if s and len(s.strip()) >= 4}, key=len, reverse=True)
        if not words:
            continue
        stems = {w[:5] for w in re.findall(r'[a-z]{4,}', (aid.split(':')[-1] + ' ' + (name or '')).lower())}
        out.append((aid, stems, re.compile(r'\b(' + '|'.join(re.escape(w) for w in words) + r')\b', re.I)))
    return out


def match_activities(pats, text, heading=''):


    out = []
    for aid, stems, rx in pats:
        found = [m.lower() for m in rx.findall(text)]
        if not found:
            continue
        hits = Counter(found)
        multi = [w for w in hits if ' ' in w or '-' in w]
        own = [w for w in hits if w[:5] in stems or any(s.startswith(w[:4]) for s in stems)]
        if not (multi or own or len(hits) >= 2):
            continue
        if aid in NEGATIVES and NEGATIVES[aid].search(text):
            continue
        nt = sum(hits.values())
        nh = len(rx.findall(heading))
        ev = f"{aid.split(':')[-1]}/L text x{nt}" + (f"; {aid.split(':')[-1]}/L heading x{nh}" if nh else '')
        out.append((aid, ev, nt + nh))
    return out


def _activities(con, R):

    pats = activity_patterns(con.execute(f"select activity_id, name, synonyms from {R}.activities").fetchall())
    rows = []
    for pid, title, text in con.execute(f"select place_rule_id, title, text from {R}.place_rules where load_id = '{LOAD_KEY}'").fetchall():
        for aid, ev, score in match_activities(pats, text or '', title or ''):
            rows.append((pid, None, aid, 'activity keywords', ev, json.dumps({'matcher': 'us/build/local_rules.py match_activities', 'score': score}),
                         'script', None, LOAD_KEY))
    cols = [c for (c,) in con.execute(f"select column_name from duckdb_columns() where database_name = '{R}' and table_name = 'activity_matches' order by column_index").fetchall()]
    want = ['place_rule_id', 'restriction_type_id', 'activity_id', 'method', 'evidence', 'details', 'provenance_kind', 'read_id', 'load_id']
    if cols != want:
        raise SystemExit(f'local_rule_reads: activity_matches columns changed: {cols}')
    con.executemany(f"insert into {R}.activity_matches values (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    return {'matches': len(rows), 'entries matched': len({r[0] for r in rows}), 'by activity': dict(Counter(r[2] for r in rows).most_common())}


def apply_rules(con, staging):


    have = {r[0] for r in con.execute("select table_name from duckdb_tables() where temporary").fetchall()}
    if 'local_rules_old' not in have:
        return {'loaded': False}
    m = json.loads((Path(staging) / PART / 'manifest.json').read_text())
    d = Path(staging) / PART
    info = {}
    for t in ('place_rule_sections', 'fingerprints'):
        info[f'{t} rows of old ids'] = _one(con, f"select count(*) from {t} where place_rule_id in (select place_rule_id from local_rules_old)")
        con.execute(f"delete from {t} where place_rule_id in (select place_rule_id from local_rules_old)")
    n0 = _one(con, 'select count(*) from place_rule_sections')

    pcols = [c for (c,) in con.execute("select column_name from duckdb_columns() where database_name = current_database() and table_name = 'place_rule_sections' order by column_index").fetchall()]
    cite = {'place_rule_id': 'place_rule_id', 'cfr_section_id': 'cfr_section_id::varchar', 'link_route': "'cfr_cite'", 'cite_printed': 'cfr_cite_printed',
            'source_column': "'cfr_cite_printed'", 'details': 'null', 'load_id': f"'{LOAD_KEY}'"}
    read = {'place_rule_id': 'g.place_rule_id', 'cfr_section_id': 'g.read_cfr_section_id', 'link_route': "'read_section'", 'cite_printed': 'null',
            'source_column': 'null', 'details': "json_object('read_id', g.read_id)", 'load_id': f"'{LOAD_KEY}'"}


    restored = []
    if 'details' not in pcols:
        con.execute('alter table place_rule_sections add column details json')
        restored.append('details')
    if 'load_id' not in pcols:
        con.execute('alter table place_rule_sections add column load_id varchar')
        con.execute(f"update place_rule_sections set load_id = '{KEPT_SECTION_LOAD}' where load_id is null")
        restored.append('load_id')
    if restored:
        ccols = [c for (c,) in con.execute("select column_name from duckdb_columns() where database_name = current_database() and table_name = 'column_sources' order by column_index").fetchall()]
        for c in restored:
            row = {'table_name': 'place_rule_sections', 'column_name': c, 'provenance_kind': 'script', 'read_id': None, 'load_id': None,
                   'note': 'us/build/local_rules.py: restored after settle_columns dropped it (local place-rule load)'}
            if ccols and not _one(con, "select count(*) from column_sources where table_name = 'place_rule_sections' and column_name = ?", [c]):
                con.execute(f"insert into column_sources ({', '.join(x for x in ccols if x in row)}) values ({', '.join('?' for x in ccols if x in row)})",
                            [row[x] for x in ccols if x in row])
        pcols = [c for (c,) in con.execute("select column_name from duckdb_columns() where database_name = current_database() and table_name = 'place_rule_sections' order by column_index").fetchall()]
    info['place_rule_sections columns restored'] = restored
    unknown = [c for c in pcols if c not in cite]
    if unknown:
        raise SystemExit(f'local_rule_reads: place_rule_sections has columns the load does not fill: {unknown}')
    info['place_rule_sections columns'] = pcols
    for g in [g for g in GROUPS if g in m['groups']]:
        S = lambda n: str(d / g / f'{n}.parquet')
        con.execute(f"""insert into place_rule_sections ({', '.join(pcols)}) select {', '.join(cite[c] for c in pcols)}
                       from read_parquet('{S('place_rules')}') where cfr_section_id::varchar is not null""")
        con.execute(f"""insert into place_rule_sections ({', '.join(pcols)}) select {', '.join(read[c] for c in pcols)}
                       from read_parquet('{S('place_rule_readings')}') g join read_parquet('{S('place_rules')}') p using (place_rule_id)
                       where g.read_cfr_section_id is not null and g.read_cfr_section_id::varchar is distinct from p.cfr_section_id::varchar""")
    for pid, sid in CITE_FIXES.items():
        con.execute("delete from place_rule_sections where place_rule_id = ? and (link_route = 'cfr_cite' or cfr_section_id = ?)", [pid, sid])
        row = {'place_rule_id': pid, 'cfr_section_id': sid, 'link_route': 'cfr_cite', 'source_column': 'cfr_cite_printed', 'details': None,
               'load_id': LOAD_KEY, 'cite_printed': con.execute(
                   "select max(cfr_cite_printed) from read_parquet(?) where place_rule_id = ?",
                   [str(d / 'park' / 'place_rules.parquet'), pid]).fetchone()[0]}
        con.execute(f"insert into place_rule_sections ({', '.join(pcols)}) values ({', '.join('?' for _ in pcols)})", [row[c] for c in pcols])
    info['place_rule_sections added'] = _one(con, 'select count(*) from place_rule_sections') - n0
    from us.build import reference
    if _one(con, f"select count(*) from duckdb_views() where database_name = '{reference.ALIAS}' and view_name = 'local_rule_slices'"):
        con.execute(f'create or replace view local_rule_slices as select * from {reference.ALIAS}.local_rule_slices')
    info['new section links pointing at no CFR node'] = _one(con, f"select count(*) from place_rule_sections s where s.load_id = '{LOAD_KEY}' and not exists (select 1 from nodes n where n.id = s.cfr_section_id)")
    if info['new section links pointing at no CFR node']:
        raise SystemExit(f"local_rules: {info['new section links pointing at no CFR node']} new section links point at no CFR node")

    lcols = [c for (c,) in con.execute("select column_name from duckdb_columns() where database_name = current_database() and table_name = 'loads' order by column_index").fetchall()]
    if lcols:
        row = {'load_id': LOAD_KEY, 'script': 'Place rules matched to the CFR sections they cite',
               'inputs': json.dumps([{'file': f'{PART}/{k}', 'sha256': v} for k, v in sorted(m['files'].items())]),
               'note': 'Links from published place rules to the regulations they cite'}
        if not _one(con, 'select count(*) from loads where load_id = ?', [LOAD_KEY]):
            con.execute(f"insert into loads ({', '.join(c for c in lcols if c in row)}) values ({', '.join('?' for c in lcols if c in row)})",
                        [row[c] for c in lcols if c in row])
    return info


SLICE_VIEW = """
    select 'local place rules: entries read as new conduct (park compendia, forest orders, BLM notices, refuge pages and brochures)' as reach_group,
           1 as sort_order, 'all' as source, count(*) as n_place_rules, sum(g.n_new_conduct_acts) as n_new_conduct_acts
    from place_rule_readings g where g.cfr_relation = 'new conduct' and not coalesce(g.is_cfr_text, false)
    union all
    select 'local place rules: ' || case p.source_id when 'nps_compendia' then 'park compendia' when 'fs_orders' then 'Forest Service orders'
                                                      when 'fws_pages' then 'refuge pages and brochures'
                                                      when 'fedreg' then 'BLM notices' else p.source_id end,
           case p.source_id when 'nps_compendia' then 2 when 'fs_orders' then 3 when 'fedreg' then 4 when 'fws_pages' then 5 else 6 end,
           p.source_id, count(*), sum(g.n_new_conduct_acts)
    from place_rule_readings g join place_rules p using (place_rule_id)
    where g.cfr_relation = 'new conduct' and not coalesce(g.is_cfr_text, false) group by p.source_id
    order by sort_order"""
