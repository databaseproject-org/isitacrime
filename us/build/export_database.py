"""Read three federal snapshots and their checksums. Write the public DuckDB downloads and a checksum list."""

import argparse,hashlib,json,os,re,shutil,subprocess
from tempfile import TemporaryDirectory
from csv import DictReader
from pathlib import Path
import duckdb
from us.build.provenance import model_label
from us.build.older_findings import prepare_incorporation_evidence, projection as older_finding_projection
from us.build.designation_summary import build_designation_lists
from us.build.release_catalog import add_lineage
from us.build.charge_storage import share_action_keys
from us.build.enforcement_release import COURT_LOCATOR, DASHED_LOCATOR, NEUTRAL_ACTION_NUMBERS, category_expression, tiered_actions_query
from us.build.release_identifiers import identifier_projection, install_record_identifiers, source_record_locator
from us.build.release_letter_locators import install_letter_locators
from us.build.release_opinions import (
 docket_locator, evidence_kind, install_opinion_functions, neutral_opinion_url,
 read_caption_spans, read_verbatim_captions,
)
from us.build.register_locator_evidence import register_locator_columns
from us.build.release_source_notes import install_source_notes, method_definition_source, source_note_projection
from us.build.reviewed_enforcement_text import compile_read_review, prepare_read_review, reviewed_projection
from us.build.release_lineage import (
 BLM_WEB_CLASSIFIERS, BLM_WEB_LOAD, BLM_WEB_READ, BLM_WEB_CLASSIFICATION_TABLES,
 install_id_macros, record_registries, publish,
)
from us.build.release_fields import FRA_REPORT_URLS, install_text_functions, transform
from us.build.privacy import (
 COLUMN_NAMES, FR_DOCKET, PRINTED_LOCATORS, WITHHELD, contact_only_places,
 locator_predicate, withhold_private_email,
)

HERE=Path(__file__).resolve().parent
REGISTER_TITLE_CORRECTIONS = {
    '2026-15986': (
        'Air Plan Approval; Connecticut; Plan for Inclusion of a Consent Order No. '
        '8383 and Negative Declaration for Rubber Tire Manufacturing Sources'
    ),
    '77-14983': None,
    '77-20576': None,
    '77-24441': None,
    '77-24972': None,
    '77-26552': None,
    '77-35635': None,
    '78-11979': None,
    '78-17239': None,
    '78-27936': None,
    '78-30755': None,
    '78-3471': None,
    '78-9556': None,
    '79-20965': None,
    '80-6156': None,
    '83-12711': None,
    '83-24075': None,
    '86-11789': None,
    '88-7489': None,
    '89-9241': None,
    '90-24033': None,
    '91-1064': None,
    '92-14358': None,
    '93-12033': None,
    '93-13454': None,
    '93-22552': None,
    '93-3697': None,
    '93-7237': None,
}


def sha(path):
 h=hashlib.sha256()
 with path.open('rb') as f:
  for b in iter(lambda:f.read(8*1024*1024),b''):h.update(b)
 return h.hexdigest()

def q(s):return '"'+s.replace('"','""')+'"'
def lit(s):return "'"+s.replace("'","''")+"'"

def federal_reserve_url(url):

 return f"""CASE WHEN source_id = 'frb' THEN
  regexp_replace({url}, '^(https?://(www\\.)?federalreserve\\.gov)boarddocs/', '\\1/boarddocs/')
  ELSE {url} END"""


def public_dataset(dataset):

 return f"""CASE
  WHEN source_id='ed_clery' AND contains(lower({dataset}), 'final program review determination')
   THEN 'Clery Act final program review determinations'
  WHEN source_id='fcc' AND starts_with({dataset}, 'enforcement actions list:')
   THEN 'FCC enforcement actions list: forfeiture orders and notices of apparent liability'
  WHEN source_id='fdic' AND starts_with({dataset}, 'orders.fdic.gov export')
   THEN 'FDIC Enforcement Decisions and Orders'
  WHEN source_id='nrc' AND starts_with({dataset}, 'significant enforcement action pages')
   THEN 'NRC significant enforcement action pages'
  WHEN source_id='tsa_enforcement' AND starts_with({dataset}, 'Final decision and order')
   THEN 'TSA final decision and order under 49 CFR part 1503'
  ELSE {dataset} END"""


def source_scope(c,db,table,cols,where,allowed):
 base=f'(SELECT * FROM {q(db)}.{q(table)}'+(' WHERE '+' AND '.join(where) if where else '')+')'
 if table=='snap_case_type_provisions':
  return ['ecfr', 'fns_fad', 'uscode'], 'General authority by case type, with links to the law'
 if 'source_id' in cols:
  return sorted(r[0] for r in c.execute(f'SELECT DISTINCT source_id FROM {base} WHERE source_id IS NOT NULL').fetchall()),'Recorded row source identifiers'
 queries=[]
 if db=='federal_enforcement':
  for col in cols:
   if col=='action_id' or col.endswith('_action_id'):
    queries.append(f'SELECT DISTINCT p.source_id FROM {base} b JOIN federal_enforcement.agency_actions p ON b.{q(col)}=p.action_id')
   elif col=='charge_id' or col.endswith('_charge_id'):
    queries.append(f'SELECT DISTINCT p.source_id FROM {base} b JOIN federal_enforcement.charges p ON b.{q(col)}=p.charge_id')
   elif col=='document_id':
    queries.append(f'SELECT DISTINCT k.source_id FROM {base} b JOIN federal_enforcement.documents d ON b.document_id=d.document_id JOIN federal_enforcement.document_kinds k ON k.document_kind=d.document_kind')
   elif col=='case_id':
    queries.append(f'SELECT DISTINCT m.source_id FROM {base} b JOIN federal_enforcement.case_sources p ON b.case_id=p.case_id JOIN federal_enforcement.case_source_methods m ON m.method=p.method')
  if queries:
   ids=sorted({r[0] for r in c.execute(' UNION '.join(queries)).fetchall() if r[0] in allowed})
   return ids,'Sources reached through recorded parent links; this does not attribute every column or prove complete record coverage'
 if db=='federal_rules':ids=['uscode','ecfr','govinfo','fedreg']
 elif db=='federal_reference':ids=['agency_reference','designations','nps_compendia','fws_pages','fs_orders','ecfr','fedreg']
 else:
  ids=[x for x in allowed if x not in ['uscode','ecfr','govinfo','fedreg','agency_reference','designations','nps_compendia','fws_pages','fs_orders','cfr_place','blm_web_orders']]
  specific=[x for x in ids if table.startswith(x.split('_')[0]+'_')]
  if specific:ids=specific
 return ids,'Candidate publishers for this subject only; table and record attribution are not established'

def snapshot_policy(c, databases, metadata):

 source_rows = []
 for db in databases:
  source_rows.extend(c.execute(f'SELECT DISTINCT source_id, reuse_status FROM {q(db)}.sources').fetchall())
 actual = {}
 for source_id, status in source_rows:
  if source_id is None and status == 'terms_not_checked':
   continue
  if source_id is None or status is None or actual.setdefault(source_id, status) != status:
   raise ValueError('Missing or inconsistent source reuse status in the snapshot')
 expected = {row['source_id']: row.get('snapshot_reuse_status', row['reuse_status']) for row in metadata}
 if actual != expected:
  mismatch = set(actual) ^ set(expected) | {k for k in actual.keys() & expected.keys() if actual[k]!=expected[k]}
  raise ValueError(f'Source reuse status differs from the release policy for {len(mismatch)} registered sources')
 for row in metadata:
  dataset = row.get('approved_action_dataset')
  if dataset:
   source_id = row['source_id']
   other = c.execute('''
    SELECT count(*) FROM federal_enforcement.agency_actions
    WHERE source_id = ? AND dataset IS DISTINCT FROM ?
   ''', [source_id, dataset]).fetchone()[0]
   if other:
    raise ValueError(f'Unreviewed dataset for {source_id}')
 return {row['source_id']: row['reuse_status'] for row in metadata}

def snapshot_date(c):
 build, date = c.execute("SELECT build_number, try_cast(built_at AS DATE) FROM federal_rules.build_log ORDER BY build_number DESC LIMIT 1").fetchall()[0]
 return build, str(date)

RELEASE_LIMIT = 2 * 1024**3
SOURCE_FILES = ('federal_rules', 'federal_reference', 'federal_enforcement')


class InsufficientDisk(RuntimeError):
 pass


def confirm_disk(inputs, output_parent):


 largest_source = max((inputs / (db + '.duckdb')).stat().st_size for db in SOURCE_FILES)
 need = largest_source + 1_000_000_000 + 8_000_000_000
 free = shutil.disk_usage(output_parent).free
 if free < need:
  raise InsufficientDisk(f'{need - free:,} more bytes needed ({need:,} required, {free:,} free)')
 return need, free


RELEASE_BUILDER = 'us/build/export_database.py'
ARCHIVE_COLLECTIONS = {'fmcsa_closed_cases', 'phmsa_hazmat_penalty'}
FERC_PART_CITE = r'(?i)\bCFR parts?\b'
NUMBERED_PART_CITE = r'(?i)[0-9]{1,2} CFR parts? [0-9]+[a-z]*'
UNICODE_SPACES = r'[\s\p{Z}\x{0085}\x{000B}\x{001C}-\x{001F}]+'
CFR_ABBREVIATION = r'(?i)\bC\.? *F\.? *R\.? '
MATCHED_CFR_SECTION = r'[0-9]{1,2} CFR [0-9]+\.[0-9]+(?:-[0-9]+)?(?:\([a-z0-9]+\))*'


def normalized_citations(expression):
 spaces = f"regexp_replace({expression}, {lit(UNICODE_SPACES)}, ' ', 'g')"
 return f"regexp_replace({spaces}, {lit(CFR_ABBREVIATION)}, 'CFR ', 'g')"


def check_ferc_part_citations(connection, catalog):
 relations = {}
 for table, column, data_type in connection.execute("""
     SELECT table_name, column_name, data_type
     FROM information_schema.columns
     WHERE table_catalog = ? AND table_schema = 'main'
     ORDER BY table_name, ordinal_position
 """, [catalog]).fetchall():
  relations.setdefault(table, {})[column] = data_type
 public = q(catalog)
 charge_ids = [row[0] for row in connection.execute(
     f"SELECT charge_id FROM {public}.charges WHERE source_id = 'ferc'"
 ).fetchall()]
 charge_scope = 'FALSE'
 if charge_ids:
  ids = ', '.join(str(charge_id) for charge_id in charge_ids)
  charge_scope = f'charge_id BETWEEN {min(charge_ids)} AND {max(charge_ids)} AND charge_id IN ({ids})'
 for table, columns in relations.items():
  if not any('VARCHAR' in data_type for data_type in columns.values()):
   continue
  if table.startswith('ferc_'):
   scope = 'TRUE'
  elif 'source_id' in columns:
   scope = "source_id = 'ferc'"
  elif 'action_id' in columns:
   scope = "starts_with(action_id, 'ferc:')"
  elif 'charge_id' in columns:
   scope = charge_scope
  else:
   continue
  if connection.execute(f"""
      WITH commission_rows AS MATERIALIZED (
       SELECT record AS fields FROM {public}.{q(table)} AS record WHERE {scope}
      )
      SELECT EXISTS (SELECT 1 FROM commission_rows WHERE regexp_matches(
       regexp_replace({normalized_citations('CAST(fields AS VARCHAR)')}, ?, ' ', 'g'), ?
      ))
  """, [FERC_PART_CITE + r' [0-9]+', FERC_PART_CITE]).fetchone()[0]:
   raise ValueError(f'{table}: a Federal Energy Regulatory Commission part citation lacks its number.')


def archive_collection_url(origin, urls):
 replacements = ' '.join(f'WHEN {lit(source)} THEN {lit(urls[source])}'
                         for source in sorted(ARCHIVE_COLLECTIONS))
 return (f"CASE WHEN {origin} = 'https://web.archive.org/' "
         f"THEN CASE source_id {replacements} END ELSE {origin} END")


def database_metadata(c, db, public, source_file, tables, lineage):
 c.execute(f"""CREATE TABLE {public}.sources AS
  SELECT source_id, publisher, url, reuse_status, terms_url,
         try_cast(terms_read_date AS DATE) AS terms_read_date,
         use_restriction_kind, use_restriction_text, use_restriction_cite,
         use_restriction_barred_uses::VARCHAR[] AS use_restriction_barred_uses, pointer_kind
  FROM read_json_auto({lit(str(source_file))}) ORDER BY source_id""")
 extra_metadata={}
 if db=='federal_rules':
  c.execute(f"""CREATE TABLE {public}.source_editions AS
   SELECT DISTINCT source_id,id AS source_edition_id,kind,label,as_of_date
   FROM {q(db)}.sources
   WHERE source_id IN (SELECT source_id FROM {public}.sources) AND id IS NOT NULL""")
  extra_metadata['source_editions']=c.execute(f'SELECT count(*) FROM {public}.source_editions').fetchone()[0]
 c.execute(f"""CREATE TABLE {public}.build_log AS
  SELECT build_number, CAST(built_at AS DATE) AS build_date,
         NULL::VARCHAR AS what_changed, NULL::JSON AS row_counts
  FROM {q(db)}.build_log WHERE false""")
 release = c.execute(f"""SELECT build_number, CAST(built_at AS DATE)
  FROM {q(db)}.build_log ORDER BY built_at DESC NULLS LAST, build_number DESC LIMIT 1""").fetchone()
 if db == 'federal_rules':
  c.execute(f"""INSERT INTO {public}.build_log
   SELECT build_number, CAST(built_at AS DATE), NULL, NULL
   FROM {q(db)}.build_log WHERE build_number IN (67, 68, 69) AND build_number <> ?
   ORDER BY build_number""", [release[0]])
 c.execute(f'INSERT INTO {public}.build_log VALUES (?, ?, ?, ?)',
           [*release, 'Federal public release with restored legal, enforcement and source information.',
            json.dumps({m['table']:m['rows'] for m in tables})])
 publish(c, db, public, lineage, tables, str(release[1]))
 c.execute(f'USE {public}')
 add_lineage(c,db,HERE.parents[1],json.loads(source_file.read_text()),lineage[2])
 c.execute('USE memory')
 counts = {table:c.execute(f'SELECT count(*) FROM {public}.{table}').fetchone()[0]
           for table in ('build_log', 'sources', 'table_sources', 'column_sources', 'reads', 'loads', 'load_inputs')}
 counts.update(extra_metadata)
 c.execute(f'UPDATE {public}.build_log SET row_counts = ? WHERE build_number = ?',
           [json.dumps({**{m['table']:m['rows'] for m in tables}, **counts}), release[0]])
 return [{'table':table, 'rows':counts[table]} for table in counts]


def release_count(connection, table, table_name, db=None):
 if table_name in {'count_groups','offense_groups'}:
  key='count_group_id' if table_name=='count_groups' else 'offense_group_id'
  parent=(db+'.' if db else '')+'charges'
  return connection.execute(f'SELECT count(DISTINCT {key}) FROM {parent}').fetchone()[0]
 try:
  return connection.execute(f'SELECT count(*) FROM {table}').fetchone()[0]
 except duckdb.OutOfMemoryException:
  if table_name not in {'charge_penalty_tiers','charge_penalty_rungs','charge_branches','charge_statutes'}:
   raise
  parent=(db+'.' if db else '')+'charges'
  low,high=connection.execute(f'SELECT min(charge_id),max(charge_id) FROM {parent}').fetchone()
  if low is None:
   return 0
  width=500_000
  return sum(connection.execute(
      f'SELECT count(*) FROM {table} WHERE charge_id >= ? AND charge_id < ?', [lo,lo+width]
  ).fetchone()[0] for lo in range(low,high+1,width))


def package(raw):
 archive = raw.with_suffix('.duckdb.zst')
 subprocess.run(['zstd','-q','-6','-T2','-o',str(archive),str(raw)],check=True)
 if archive.stat().st_size >= RELEASE_LIMIT:
  archive.unlink()
  raise ValueError('The archive exceeds the attachment limit. Export source detail to a separate database.')
 raw.unlink()


def release_policy(rules_build):
 policy=json.loads((HERE/'table_allowlist.json').read_text())
 for name, table in list(policy['federal_rules'].items()):
  if rules_build < table.get('since_rules_build', 0):
   del policy['federal_rules'][name]
   continue
  column_builds=table.get('columns_since_rules_build', {})
  table['columns']=[col for col in table['columns'] if rules_build >= column_builds.get(col, 0)]
 return policy


def project(inputs,out,root,metadata_dir=None,only=None,public_reach_bases=None,previous_enforcement=None):
 if duckdb.__version__ != '1.5.6':
  raise RuntimeError('The release export requires DuckDB 1.5.6')
 root=root.resolve(); scratch=root/'scratch';scratch.mkdir(parents=True,exist_ok=True)
 out=out.resolve();out.mkdir(parents=True,exist_ok=True)
 expected={}
 for line in (inputs/'SHA256SUMS').read_text().splitlines():
  digest,name=line.split(maxsplit=1);name=name.lstrip('*')
  if Path(name).name!=name:raise ValueError('Snapshot manifest must use basenames')
  expected[name]=digest
 for name in ['federal_rules.duckdb','federal_reference.duckdb','federal_enforcement.duckdb']:
  if name not in expected or sha(inputs/name)!=expected[name]:raise ValueError('Snapshot checksum failed: '+name)
 sources=json.loads((HERE/'source_policy.json').read_text())
 c=duckdb.connect(':memory:',config={'temp_directory':str(scratch),'memory_limit':'6GB','max_temp_directory_size':'4GB','threads':'2','preserve_insertion_order':'false'})
 urls={row['source_id']:row['url'] for row in sources if row['source_id'] in ARCHIVE_COLLECTIONS}
 for db in SOURCE_FILES:c.execute(f'ATTACH {lit(str(inputs/(db+".duckdb")))} AS {q(db)} (READ_ONLY)')
 build,date=snapshot_date(c)
 policy=release_policy(build)
 source_read_ids=inputs/'source_read_ids.json'
 lineage=record_registries(c,HERE.parents[1],sources,
                           json.loads(source_read_ids.read_text()) if source_read_ids.is_file() else None)
 blm_classifier=next((key for key in BLM_WEB_CLASSIFIERS if key in lineage[3]), None)
 install_id_macros(c,lineage[0],lineage[2])
 install_text_functions(c)
 replacements={}
 install_record_identifiers(c, inputs/'record_identifiers.tsv')
 if only in (None,'federal_enforcement'):
  if previous_enforcement is not None:
   if not previous_enforcement.is_file():
    raise ValueError('Supply the previous enforcement DuckDB file.')
   c.execute(f'ATTACH {lit(str(previous_enforcement.resolve()))} AS previous_enforcement (READ_ONLY)')
  install_opinion_functions(c, read_caption_spans(inputs/'opinion_caption_name_spans.tsv'),
                            read_verbatim_captions(inputs/'caption-no-private-party.tsv'))
  install_source_notes(c,sources)
  install_letter_locators(c, inputs/'fda_warning_letter_locators.tsv')
  decisions, text_sources = prepare_read_review(c, inputs/'enforcement_text_review')
  c.execute(f"""
      CREATE TEMP TABLE opinion_dockets AS
      SELECT document_id,
             string_agg(DISTINCT docket, '; ' ORDER BY docket) AS docket_printed
      FROM (SELECT d.document_id, coalesce(public_opinion_docket(d.docket_printed), ca.docket_display) AS docket
            FROM federal_enforcement.document_cases d
            LEFT JOIN federal_enforcement.cases ca USING(case_id)
            JOIN federal_enforcement.opinions o USING(document_id))
      WHERE docket IS NOT NULL
      GROUP BY document_id
  """)
 if only in (None,'federal_rules'):
  if public_reach_bases is None:
   raise ValueError('Supply the approved reach evidence for the input snapshots')
  c.execute('CREATE TEMP TABLE prepared_reach_bases(original_digest VARCHAR PRIMARY KEY, public_text VARCHAR)')
  with public_reach_bases.open(newline='') as prepared:
   rows = [(row['original_digest'],row['public_text'] or None) for row in DictReader(prepared)]
  c.executemany('INSERT INTO prepared_reach_bases VALUES (?,?)',rows)
  missing = c.execute("""
   SELECT count(*) FROM federal_rules.reach_decisions r WHERE r.reach_basis IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM prepared_reach_bases p WHERE p.original_digest=sha256(r.reach_basis))
  """).fetchone()[0]
  if missing:
   raise ValueError(f'Approved reach evidence is missing for {missing:,} rows')
 if only in (None,'federal_rules'):
  prepare_incorporation_evidence(c)
 actual=snapshot_policy(c,policy,sources)
 allowed=sorted(k for k,v in actual.items() if v in {'public_may_republish','public_attribution_required'})
 ins='('+','.join(map(lit,allowed))+')'
 c.create_function('model_label',model_label,['VARCHAR'],'VARCHAR')

 feed=next(r for r in sources if r['source_id']=='feeds')
 approved_feed_urls=feed['approved_url_prefixes']
 feed_test='('+' OR '.join('starts_with(coalesce(source_url,\'\'),'+lit(prefix)+')' for prefix in approved_feed_urls)+')'
 c.execute('CREATE TEMP TABLE railroad_reports(fiscal_year BIGINT, report_url VARCHAR)')
 c.executemany('INSERT INTO railroad_reports VALUES (?,?)', list(FRA_REPORT_URLS.items()))
 c.execute('''CREATE TEMP TABLE railroad_pointers(
     railroad_action_id VARCHAR PRIMARY KEY, railroad_report_url VARCHAR, railroad_report_page BIGINT)''')
 c.execute('''INSERT INTO railroad_pointers
     SELECT action_id, report_url, report_page
     FROM federal_enforcement.fra_cases JOIN railroad_reports USING(fiscal_year)''')
 c.execute(f'CREATE TEMP VIEW allowed_actions AS SELECT action_id FROM federal_enforcement.agency_actions WHERE source_id IN {ins}')
 c.execute(f'CREATE TEMP VIEW allowed_charges AS SELECT charge_id FROM federal_enforcement.charges WHERE source_id IN {ins}')
 c.execute(f'CREATE TEMP VIEW allowed_documents AS SELECT document_id FROM federal_enforcement.documents JOIN federal_enforcement.document_kinds USING(document_kind) WHERE source_id IN {ins}')
 c.create_function('withhold_private_email', withhold_private_email, ['VARCHAR'], 'VARCHAR')
 c.execute('CREATE TEMP TABLE contact_entries(place_rule_id VARCHAR PRIMARY KEY)')
 with (HERE/'place_contact_entries.csv').open(newline='') as contact_file:
  c.executemany('INSERT INTO contact_entries VALUES (?)',
                [(row['place_rule_id'],) for row in DictReader(contact_file)])
 contact_only = contact_only_places('federal_reference.place_rules',
                                    'federal_reference.place_rule_items', 'contact_entries')
 c.execute(f"CREATE TEMP VIEW allowed_places AS SELECT place_rule_id FROM federal_reference.place_rules WHERE source_id IN {ins} AND ((source_id='feeds' AND {feed_test}) OR (source_id<>'feeds' AND regexp_matches(coalesce(source_url,''),'^https?://[^/]+\\.(gov|mil)(/|$)'))) AND NOT regexp_matches(lower(coalesce(source_url,'')),'municode|civicplus') AND place_rule_id NOT IN ({contact_only})")
 public_views=json.loads((HERE/'enforcement_views.json').read_text())
 if only in (None,'federal_enforcement'):
  public_views={'tiered_agency_actions': tiered_actions_query(c), **public_views}
 manifest=[]
 metadata={}
 for db,tables in policy.items():
  if only is not None and db != only:
   continue
  file=out/(db+'.duckdb')
  alias='public_'+db
  public=q(alias)
  c.execute(f'ATTACH {lit(str(file))} AS {public}')
  release_tables=[]
  for table,item in tables.items():
   if table == 'designation_lists' or db == 'federal_enforcement' and table in public_views:
    continue
   cols=item['columns']; qualified=f'{q(db)}.{q(table)}'; where=[]
   restore=item.get('restore', {})
   if db=='federal_enforcement':
    review_counts=compile_read_review(c,table,decisions,text_sources)
    replacements.update({'.'.join(key): value for key,value in review_counts.items()})
   if 'source_id' in cols:where.append(f'source_id IN {ins}')
   if db=='federal_enforcement':
    for parent_col in cols:
     if parent_col.endswith('_action_id') or parent_col=='action_id' and table!='agency_actions':where.append(f'({q(parent_col)} IS NULL OR {q(parent_col)} IN (SELECT action_id FROM allowed_actions))')
     if parent_col.endswith('_charge_id'):where.append(f'({q(parent_col)} IS NULL OR {q(parent_col)} IN (SELECT charge_id FROM allowed_charges))')
    if 'document_id' in cols:where.append('(document_id IS NULL OR document_id IN (SELECT document_id FROM allowed_documents))')
    if 'charge_id' in cols and table!='charges':where.append('charge_id IN (SELECT charge_id FROM allowed_charges)')
    if table=='event_group_members':where.append("(member_kind='agency_action' AND member_id IN (SELECT action_id FROM allowed_actions)) OR member_kind='case_index' OR (member_kind='document' AND member_id IN (SELECT document_id FROM allowed_documents))")
    if table=='entities':where.append('entity_id IN (SELECT entity_id FROM federal_enforcement.agency_actions WHERE action_id IN (SELECT action_id FROM allowed_actions))')
   if where:where=['('+w+')' for w in where]
   if 'place_rule_id' in cols:
    rule_filter='place_rule_id IN (SELECT place_rule_id FROM allowed_places)'
    if table=='place_rule_types':
     rule_filter=f"({rule_filter} OR read_id='places-tree-orders-2026-10-16')"
    where.append(rule_filter)

   expressions=[]
   wording_joins=[]
   if table=='agency_actions':
    wording_joins.append(f'LEFT JOIN railroad_pointers ON railroad_action_id={qualified}.action_id')
   types={r[0]:r[1] for r in c.execute(f'DESCRIBE SELECT * FROM {qualified}').fetchall()}
   names=COLUMN_NAMES.get(f'{db}.{table}', {})
   withheld=WITHHELD.get(f'{db}.{table}', set())
   locators=PRINTED_LOCATORS.get(f'{db}.{table}', set())
   transformations={}
   uniform_load_id=None
   if 'load_id' in cols:
    load_values = c.execute(f'SELECT DISTINCT load_id FROM {qualified} WHERE load_id IS NOT NULL LIMIT 2').fetchall()
    if len(load_values) < 2:
     cols = [col for col in cols if col != 'load_id']
     if load_values:
      uniform_load_id=lineage[2].get(load_values[0][0])
   for col in cols:
    id_expr=identifier_projection(col,types[col]) if db=='federal_enforcement' else None
    reviewed=reviewed_projection(table,col,qualified) if db=='federal_enforcement' else None
    source_note=source_note_projection(table,col) if db=='federal_enforcement' else None
    expr=q(col)
    if col in withheld:
     expr=f'CAST(NULL AS {types[col]})'
     transformations[col]='Withheld in full'
    elif id_expr is not None:
     expr=id_expr
    elif source_note is not None:
     expr=source_note
    elif reviewed is not None:
     wording, join = reviewed
     wording_joins.append(join)
     if table=='action_case_links' and col=='evidence':
      internal=r'(?i)\b(vps|dell|onedrive|codex|claude|tracker|rerun|re-run|staging|scratch|our build|build [0-9]+|approved copying|review machine)\b'
      expr=f"CASE WHEN NOT regexp_matches({q(col)}, {lit(internal)}) THEN {wording} END"
     else:
      expr=wording
     transformations[col]='Source wording retained where available. Private-party names are withheld.'
    elif db=='federal_reference' and table=='place_rules' and col in {'title', 'text'}:
     expr=f"CASE WHEN contains({q(col)}, '@') THEN withhold_private_email({q(col)}) ELSE {q(col)} END"
     transformations[col]='Private email addresses withheld. Government contact lines retained.'
    elif db=='federal_enforcement' and table in {'agency_actions', 'action_datasets', 'enforcement_tier_rules'} and col=='dataset':
     expr=public_dataset(q(col))
     transformations[col]='Publisher and dataset description.'
    elif db=='federal_enforcement' and table=='id_changes' and col in {'old_id','new_id'}:
     opinion_id=f'public_document_id({q(col)})' if col=='new_id' else f'public_key_id({q(col)})'
     expr=(f"CASE id_kind WHEN 'action' THEN public_action_id({q(col)}) "
           f"WHEN 'court opinion' THEN {opinion_id} ELSE {q(col)} END")
    elif db=='federal_enforcement' and table=='id_changes' and col=='why':
     expr="""CASE id_kind
       WHEN 'action' THEN 'Removed an empty segment from the source identifier.'
       WHEN 'court case' THEN 'For 2010 through 2014, CourtListener records show whether courts numbered cases by office or across the court, by case type and year. The earlier approach used Federal Judicial Center records.'
       WHEN 'court opinion' THEN 'The earlier case identifier now points to the opinion record.' END"""
    elif db=='federal_rules' and table=='prohibition_sections' and col=='reader_notes':
     note=('Paragraph (e) makes violating a closure or restriction order issued under paragraph (a) punishable '
           'under 43 U.S.C. 1733(a). That statute supplies the penalty for violating a regulation issued under the '
           'Federal Land Policy and Management Act. The section binds the public to orders as 36 CFR 1.5(f) '
           'binds park visitors to closures.')
     reviewed_note='d1ab514e1519caf9cb05a4b8beadda78f5b6e8d1ce69c83c4037fe606c4339d6'
     expr=(f"CASE WHEN cfr_section_id='us:cfr:43:8364.1' AND sha256({q(col)})={lit(reviewed_note)} "
           f'THEN {lit(note)} ELSE {q(col)} END')
    elif db=='federal_rules' and col=='term_basis':
     expr=rf"regexp_replace({q(col)}, ' \(hand fix ([0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}), [A-Z]{{2,4}}-[0-9]+\)', ' (reviewed \1)', 'g')"
     transformations[col]='Legal basis and review date.'
    elif table=='fr_documents' and col=='title':
     corrected = ' '.join(
      f"WHEN {lit(document)} THEN {lit(replacement) if replacement is not None else 'NULL'}"
      for document, replacement in REGISTER_TITLE_CORRECTIONS.items()
     )
     expr=("CASE WHEN doc_type IN ('Rule','Proposed Rule','Correction','Presidential Document') "
           f"THEN CASE document_number {corrected} ELSE title END END")
     transformations[col]='Titles of rules, proposed rules, corrections and presidential documents. Unrelated source text and names of enforcement subjects are withheld.'
    elif db in {'federal_reference','federal_rules'} and col in {
       'place_rule_id','standard_id','document_id','cfr_node_id','old_id','new_id',
       'id','src','dst','parent_id'} and types[col]=='VARCHAR':
     value=q(col)
     agency_identifier=r'^us:cfr:.*ECFR[0-9a-f]{12,}(?:#[A-Za-z0-9]+)?$'
     expr=(f"CASE WHEN regexp_matches({value}, '[0-9a-f]{{12,}}') AND "
           f"NOT regexp_full_match({value}, {lit(agency_identifier)}) "
           f"THEN public_key_id({value}) ELSE {value} END")
    elif table=='opinions' and col in ('caption','cite_printed'):
     projector='public_opinion_caption' if col=='caption' else 'public_opinion_citation'
     expr=f"{projector}({q(col)}, document_id)"
     transformations[col]='The government parties, citation, court and year are retained where supplied. Private-party names are withheld.'
    elif table in ('opinion_links','dropped_opinion_links') and col=='printed_with_link':
     parent=f"federal_enforcement.opinions o WHERE o.document_id={qualified}.document_id"
     marked_published=("lower(coalesce(printed_with_link.published,'')) NOT IN ('false','no','0','unpublished') "
       f"AND EXISTS (SELECT 1 FROM {parent} AND o.is_published)")
     neutral_url=neutral_opinion_url('printed_with_link.url')
     parent_url=f"(SELECT {neutral_opinion_url('o.source_url')} FROM {parent})"
     expr=f"""CASE WHEN printed_with_link IS NOT NULL THEN struct_pack(
       url := coalesce({neutral_url}, {parent_url}),
       caption := coalesce(public_opinion_caption(printed_with_link.caption, document_id),
                   (SELECT public_opinion_caption(o.caption, o.document_id) FROM {parent})),
       cite := coalesce(public_opinion_citation(printed_with_link.cite, document_id),
                   (SELECT public_opinion_citation(o.cite_printed, o.document_id) FROM {parent})),
       published := CASE WHEN {marked_published} THEN printed_with_link.published ELSE 'false' END,
       "year" := coalesce(printed_with_link.year, (SELECT o.decision_year::VARCHAR FROM {parent})),
       court := coalesce(printed_with_link.court,
         (SELECT public_opinion_court(o.court_printed, o.cite_printed, o.source_url) FROM {parent}))) END"""
    elif table=='opinions' and col=='court_printed':
     expr='public_opinion_court(court_printed, cite_printed, source_url)'
    elif table=='documents' and col in {'reporter_cite','court'}:
     parent=f"federal_enforcement.opinions o WHERE o.document_id={qualified}.document_id"
     if col=='reporter_cite':
      expr=(f"CASE WHEN EXISTS (SELECT 1 FROM {parent}) THEN "
            f"coalesce(public_opinion_citation(reporter_cite, document_id), "
            f"(SELECT public_opinion_citation(o.cite_printed, o.document_id) FROM {parent})) ELSE reporter_cite END")
     else:
      expr=(f"coalesce(court, (SELECT public_opinion_court(o.court_printed, o.cite_printed, o.source_url) "
            f"FROM {parent}))")
    elif table=='document_cases' and col=='docket_printed':
     expr=(f"CASE WHEN EXISTS (SELECT 1 FROM federal_enforcement.opinions o WHERE o.document_id={qualified}.document_id) "
           f"THEN public_opinion_docket(docket_printed) ELSE coalesce({docket_locator(q(col))}, "
           f"nullif(regexp_extract(docket_printed,{lit('(?i)'+COURT_LOCATOR)}),''), "
           f"CASE WHEN {locator_predicate(q(col))} THEN trim(docket_printed) END) END")
    elif table=='ferc_actions' and col=='subject':
     expr='NULL::VARCHAR'
     transformations[col]='Private parties withheld.'
    elif table=='ferc_actions' and col=='action_key':
     expr="public_action_id(action_id)"
    elif table=='enforcement_tier_rules' and col=='instrument_key':
     expr=q(col)
    elif table=='opinion_panels' and col=='panel_key':
     expr=q(col)
    elif table=='agency_actions' and col=='action_type':
     expr=category_expression('source_id',q(col))
    elif table=='enforcement_tier_rules' and col=='record_type':
     category=category_expression('source_id',q(col))
     expr=f"CASE WHEN record_table='agency_actions' THEN {category} WHEN record_table='cases' THEN 'Court case' ELSE 'Document' END"
    elif table=='archive_files' and col=='archive_url':
     archive_path=r'^https?://web[.]archive[.]org/web/[0-9]+[a-z_]*/https?://[A-Za-z0-9.-]+[.](?:gov|mil)(?:/|$)'
     expr=f"CASE WHEN regexp_matches({q(col)},{lit(archive_path)}) AND NOT regexp_matches({q(col)},'[@%]|[[:space:]]') THEN {q(col)} END"
    elif col in locators:
     locator=locator_predicate(q(col),'source_id' if table=='agency_actions' else None)
     expr=f"CASE WHEN {locator} THEN {q(col)} END"
     transformations[col]='Structured locator kept as recorded. Captions and notes withheld in full.'
    elif table=='fr_documents' and col in ('html_url','json_url'):
     prefix='https://www.federalregister.gov/d/' if col=='html_url' else 'https://www.federalregister.gov/api/v1/documents/'
     suffix='' if col=='html_url' else '.json'
     expr=f"CASE WHEN {q(col)} IS NOT NULL AND regexp_full_match(document_number,'[0-9]{{2,4}}-[0-9]+') THEN {lit(prefix)} || document_number || {lit(suffix)} END"
    elif table=='fr_documents' and col=='docket_ids':
     expr=f"list_filter({q(col)}, lambda entry: regexp_full_match(trim(entry),{lit(FR_DOCKET)}))"
     transformations[col]='Retained docket codes. Entries with other text are withheld in full.'
    elif types[col] == 'VARCHAR' and col.endswith('read_id'):
     expr=f'public_read_id({q(col)})'
    elif types[col] == 'VARCHAR' and col.endswith('load_id'):
     expr=f'public_load_id({q(col)})'
    elif table=='cfr_incorporations' and col=='evidence':
     expr=f"""CASE WHEN read_id='incorporation-reads-2026-10-17' THEN (
        SELECT v.evidence FROM verified_incorporations v WHERE
        v.cfr_section_id={qualified}.cfr_section_id AND v.standard_id={qualified}.standard_id
     ) ELSE {q(col)} END"""
    elif db=='federal_rules' and col=='reach_basis':
     expr=f'(SELECT public_text FROM prepared_reach_bases WHERE original_digest=sha256({qualified}.{q(col)}))'
    elif table in {'ferc_cite_bases', 'ferc_procedure_cites'} and col=='cite_text':
     normalized = normalized_citations(q(col))
     expr=f"CASE WHEN regexp_full_match(trim({normalized}), {lit(NUMBERED_PART_CITE)}) THEN trim({q(col)}) ELSE legal_locator({q(col)}) END"
    elif restore.get(col) == 'docket':
     predicate=locator_predicate('entry' if types[col]=='VARCHAR[]' else q(col))
     expr=f'list_filter({q(col)}, lambda entry: {predicate})' if types[col]=='VARCHAR[]' else f'CASE WHEN {predicate} THEN {q(col)} END'
    elif col in restore:
     expr=transform(table,col,types[col],types,db,restore[col])
    elif table=='federal_crime_counts' and col=='reach_group':
     expr=f"replace({q(col)}, 'prohibition_counts', 'federal_crime_counts')"
    elif col=='model':
     expr=f'{col}_label({q(col)})'
    elif table in {'case_source_methods','case_sources'} and col=='method':
     expr=f"CASE WHEN starts_with({q(col)}, 'Case Locator page bought') THEN 'PACER Case Locator' ELSE {q(col)} END"
    elif table=='snap_decision_outcomes' and col=='outcome_raw_values':
     expr="list_filter(outcome_raw_values, lambda value: value IN ('Sustained', 'Reversed', 'Modified'))"
    elif table=='snap_decision_outcomes' and col=='outcome':
     expr="CASE WHEN outcome IN ('sustained', 'reversed', 'modified') THEN outcome END"
    elif table=='snap_case_type_provisions' and col=='source_url':
     legal_url = (r'https://(?:uscode[.]house[.]gov/us/usc/[0-9-]+/t7/s[0-9]+/'
                  r'|www[.]ecfr[.]gov/current/title-7/[A-Za-z0-9./-]+)')
     expr=f"CASE WHEN regexp_full_match({q(col)}, {lit(legal_url)}) THEN {q(col)} END"
    elif col in ['url','source_url','access_url']:

     url=federal_reserve_url(q(col)) if table=='agency_actions' and col=='source_url' else q(col)
     origin=f"nullif(regexp_extract({url}, '^https?://[A-Za-z0-9.-]+([/?#]|$)', 0), '')"
     origin=f"regexp_replace({origin}, '[/?#]$', '') || '/'"
     if db=='federal_enforcement':
      expr=origin
      if table in {'opinions','documents'}:
       expr=f"coalesce({neutral_opinion_url(q(col))}, {origin})"
      if table=='sec_admin_documents':
       official_release=r'https://www[.]sec[.]gov/(?:files/)?litigation/(?:admin|opinions|adjudic)/(?:[0-9]{4}/)?[a-z0-9-]*[0-9][a-z0-9-]*[.](?:pdf|htm|html)'
       expr=f"CASE WHEN regexp_full_match(lower({q(col)}), {lit(official_release)}) THEN {q(col)} ELSE {origin} END"
      if table=='agency_actions' and col=='source_url':
       expr=archive_collection_url(expr, urls)
       approved_collections = ' '.join(
        f"WHEN source_id={lit(row['source_id'])} AND {q(col)}={lit(row['url'])} THEN {q(col)}"
        for row in sources if row.get('approved_action_dataset')
       )
       expr=f"CASE WHEN source_id='fra' THEN railroad_report_url {approved_collections} ELSE {expr} END"
     else:
      safe_route = (r'^https://(www\.)?(ecfr\.gov/(current/)?title-[0-9]+[-a-z0-9/.:]+|'
       r'govinfo\.gov/(content/pkg|app/details)/[A-Z0-9-]+([/][A-Z0-9.-]+)*|'
       r'uscode\.house\.gov/view\.xhtml\?req=granuleid:USC-[a-z0-9-]+(&num=[0-9]+&edition=[a-z0-9]+)?)$')
      official=f"regexp_matches(coalesce({q(col)},''),'^https?://[^/]+\\.(gov|mil)(/|$)')"
      feed_url=feed_test.replace('source_url',q(col))
      if table=='place_rules':
       exact=f"{official} AND regexp_full_match({q(col)},'https?://[^[:space:]@]+') AND NOT regexp_matches(lower({q(col)}),'%40|municode|civicplus')"
       expr=f"CASE WHEN {exact} THEN {q(col)} WHEN {feed_url} THEN {origin} END"
      else:
       expr=f"CASE WHEN regexp_full_match({q(col)},{lit(safe_route)}) THEN {q(col)} WHEN ({official} OR {feed_url}) AND NOT regexp_matches(lower({q(col)}),'municode|civicplus') THEN {origin} END"
     transformations[col]='Publisher address. Railroad records keep their report and page citation.'
    expressions.append(f'{expr} AS {q(names.get(col,col))}')
   if table=='agency_actions':
    category_code=f"public_classification_id(to_json(['agency_actions',source_id,{public_dataset(q('dataset'))},action_type])::VARCHAR)"
    url=next(expr.rsplit(' AS ',1)[0] for expr in expressions if expr.endswith(' AS "source_url"'))
    expressions.extend([
     f'{category_code} AS enforcement_classification_id',
     f"coalesce({source_record_locator(NEUTRAL_ACTION_NUMBERS,DASHED_LOCATOR)}, "
     "public_locator_id(action_id)) AS source_record_locator",
     f"CASE WHEN source_id='fra' THEN railroad_report_page END AS report_page",
     f"CASE WHEN ({url}) IS NULL THEN NULL WHEN source_id='fra' THEN 'Report edition' ELSE 'Collection' END AS source_url_kind",
    ])
   if table=='enforcement_tier_rules':
    expressions.append(
       f"public_classification_id(to_json([record_table,source_id,{public_dataset(q('dataset'))},record_type])::VARCHAR) AS enforcement_classification_id")
   if table=='opinions':
    expressions.append("nullif(regexp_extract(source_url,'(?i)/opinion/([0-9]+)',1),'') AS opinion_locator")
    expressions.append(
     f"coalesce((SELECT d.docket_printed FROM opinion_dockets d WHERE d.document_id={qualified}.document_id), "
     "nullif(regexp_extract(source_url,'/docket/docketfiles/html/public/([0-9]+-[0-9]+)[.]html',1),''), "
     "public_opinion_citation_docket(cite_printed)) "
     "AS docket_printed")

   if table in {'opinion_links','dropped_opinion_links'}:
    expressions.append(evidence_kind()+' AS evidence_kind')
   if table in {'fda_warning_letters','fda_warning_letter_subjects'}:
    expressions.append(f"(SELECT r.report_row FROM warning_letter_locators r WHERE r.letter_id={qualified}.letter_id) AS report_row")
   if table=='fr_documents':
    expressions.extend(register_locator_columns())
   if table=='place_rules':
    url=next(expr.rsplit(' AS ',1)[0] for expr in expressions if expr.endswith(' AS "source_url"'))
    expressions.append(f"CASE WHEN regexp_matches(({url}),'^https?://[^/]+/?$') THEN 'Collection' WHEN ({url}) IS NOT NULL THEN 'Source page' END AS source_url_kind")
   if db=='federal_reference' and table in BLM_WEB_CLASSIFICATION_TABLES and blm_classifier:
    is_web_classification = f'read_id = {lit(BLM_WEB_READ)}'
    if blm_classifier == BLM_WEB_LOAD:
     is_web_classification = ("EXISTS (SELECT 1 FROM federal_reference.place_rules p "
                              f"WHERE p.place_rule_id={qualified}.place_rule_id "
                              "AND p.source_id='blm_web_orders')")
    expressions.extend([
     f'CASE WHEN {is_web_classification} THEN {lit(blm_classifier)} END AS load_id',
     f"CASE WHEN {is_web_classification} THEN 'script' WHEN read_id IS NOT NULL THEN 'model read' END AS provenance_kind",
    ])
    if table == 'place_rule_readings':
     matched = ("(SELECT json_extract_string(p.details, '$.matched_cfr_section') "
                f"FROM federal_reference.place_rules p WHERE p.place_rule_id={qualified}.place_rule_id "
                "AND p.source_id='blm_web_orders')")
     citation_list = MATCHED_CFR_SECTION + f'(?:; {MATCHED_CFR_SECTION})*'
     expressions.append(f"CASE WHEN {is_web_classification} AND regexp_full_match({matched}, "
                        f"{lit(citation_list)} ) THEN {matched} END AS matched_cfr_section")
   older=older_finding_projection(table)
   if older:
    expressions.append(older.replace('finding.',qualified+'.')+' AS is_unverified')
   if table=='fra_report_facts':
    where.append('entity IS NULL AND subject IS NULL')
   if table=='fda_warning_letter_subjects':
    where.append('statute_id IS NOT NULL OR product_class IS NOT NULL')
   source=method_definition_source(qualified) if table=='method_definitions' else ' '.join([qualified, *wording_joins])
   query=f'SELECT {", ".join(expressions)} FROM {source}'+(' WHERE '+' AND '.join(where) if where else '')
   relation=f'{public}.{q(table)}'
   c.execute(f'CREATE TABLE {relation} AS {query}')
   n=c.execute(f'SELECT count(*) FROM {relation}').fetchone()[0]
   total=c.execute(f'SELECT count(*) FROM {qualified}').fetchone()[0]
   schema=[{'name':r[0],'type':r[1]} for r in c.execute(f'DESCRIBE {relation}').fetchall()]
   source_ids,precision=source_scope(c,db,table,cols,where,allowed)
   source_rows=[r for r in sources if r['source_id'] in source_ids]
   dates=[]
   for col in cols:
    if types[col]=='DATE':
     lo,hi=c.execute(f'SELECT min({q(col)}),max({q(col)}) FROM {relation}').fetchone();dates.append({'column':col,'first':str(lo) if lo else None,'last':str(hi) if hi else None})
   md={'file':file.name,'database':db,'table':table,'rows':n,'source_column_names':{target:source for source,target in names.items()},'uniform_load_id':uniform_load_id,'source_rows':total,'omitted_rows':total-n,'schema':schema,'provenance_precision':precision,'source_ids':source_ids,'source_urls':sorted({r['url'] for r in source_rows if r.get('url')}),'source_dates':{r['source_id']:r.get('data_date') for r in source_rows},'date_ranges':dates,'snapshot_sha256':expected[db+'.duckdb'],'snapshot_date':date,'snapshot_build':build,'license':'CC BY 4.0 for the compilation; source terms remain applicable','use_restrictions':'CourtListener-derived data must not be used for FCRA eligibility decisions or consumer reports.' if db=='federal_enforcement' else None,'excluded_columns':sorted(set(types) - set(cols)),'filters':where,'withheld_text':transformations}
   md['provenance']={'release_builder': RELEASE_BUILDER}
   release_tables.append(md)
   print(db,table,n,flush=True)
  if db=='federal_enforcement':
   c.execute(f'USE {public}')
   previous_actions = 'previous_enforcement.agency_action_records' if previous_enforcement is not None else None
   share_action_keys(c, previous_actions)
   for item in release_tables:
    if item['table']=='agency_actions':
     item['schema']=[{'name':r[0],'type':r[1]} for r in c.execute('DESCRIBE agency_actions').fetchall()]
   for name, query in public_views.items():
    table=f'{public}.{q(name)}'
    renames=COLUMN_NAMES.get(f'{db}.{name}', {})
    columns=', '.join(f'{q(col)} AS {q(renames.get(col,col))}' for col in tables[name]['columns'] if col!='native_id')
    if name=='tiered_agency_actions':
     columns+=', source_url_kind, source_record_locator, report_page'
    c.execute(f'CREATE OR REPLACE VIEW {table} AS SELECT {columns} FROM ({query})')
    n=release_count(c,table,name,public)
    schema=[{'name':r[0],'type':r[1]} for r in c.execute(f'DESCRIBE {table}').fetchall()]
    release_tables.append({'table':name,'rows':n,'source_column_names':{v:k for k,v in renames.items()},'schema':schema})
    print(db,name,n,flush=True)
   c.execute('USE memory')
  if db=='federal_reference':
   build_designation_lists(c,public)
   release_tables.append({'table':'designation_lists', 'rows':c.execute(f'SELECT count(*) FROM {public}.designation_lists').fetchone()[0],
                          'source_column_names': {}, 'schema':[{'name':r[0],'type':r[1]} for r in c.execute(f'DESCRIBE {public}.designation_lists').fetchall()]})
  metadata[db]=database_metadata(c,db,public,HERE/'source_policy.json',release_tables,lineage)
  if db=='federal_enforcement':
   check_ferc_part_citations(c, alias)
  c.execute(f'CHECKPOINT {q(alias)}')
  c.execute(f'DETACH {q(alias)}')

  with duckdb.connect(str(file),read_only=True,config={'temp_directory':str(scratch),
       'memory_limit':'6GB','max_temp_directory_size':'4GB','threads':'2'}) as check:
   for row in release_tables+metadata[db]:
    actual=release_count(check,q(row["table"]),row["table"])
    if actual!=row['rows']:
     raise RuntimeError(f"{db}.{row['table']}: expected {row['rows']} rows, found {actual}")
  package(file)
  manifest.extend(release_tables)
 c.close()
 files=sorted(f for f in out.iterdir() if f.name != 'SHA256SUMS')
 (out/'SHA256SUMS').write_text(''.join(f'{sha(f)}  {f.name}\n' for f in files))
 if metadata_dir:
  metadata_dir.mkdir(parents=True,exist_ok=True)
  (metadata_dir/'name_replacements.json').write_text(json.dumps(dict(replacements),indent=2)+'\n')
  (metadata_dir/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
  (metadata_dir/'metadata_tables.json').write_text(json.dumps(metadata,indent=2)+'\n')

def run(inputs, out, root, metadata_dir=None, public_reach_bases=None, previous_enforcement=None):

 out = out.resolve()
 if out == inputs or out in inputs.parents or inputs in out.parents or out == root:
  raise ValueError('Use a separate export destination')
 out.parent.mkdir(parents=True, exist_ok=True)
 if out.exists() and any(out.iterdir()):
  ledger = out / 'SHA256SUMS'
  existing = {p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file()}
  expected = {line.split(maxsplit=1)[1] for line in ledger.read_text().splitlines()} if ledger.is_file() else set()
  if existing != expected | {'SHA256SUMS'}:
   raise ValueError('The destination must be empty or hold a complete export')
 needed,free=confirm_disk(inputs,out.parent)
 print(f'Disk check: {free:,} bytes free, {needed:,} required including reserve',flush=True)
 with TemporaryDirectory(prefix='.export-', dir=out.parent) as work:
  stage = Path(work) / 'data'
  project(inputs, stage, root, metadata_dir, public_reach_bases=public_reach_bases,
          previous_enforcement=previous_enforcement)
  prior = Path(work) / 'previous'
  if out.exists():
   out.rename(prior)
  try:
   stage.rename(out)
  except OSError:
   if prior.exists():
    prior.rename(out)
   raise

if __name__=='__main__':
 parser=argparse.ArgumentParser()
 parser.add_argument('--inputs',type=Path,required=True)
 parser.add_argument('--out',type=Path,default=Path('downloads'))
 parser.add_argument('--metadata-dir',type=Path)
 parser.add_argument('--public-reach-bases',type=Path,required=True)
 parser.add_argument('--previous-enforcement',type=Path,help='previous public enforcement DuckDB file')
 args=parser.parse_args()
 if not os.environ.get('RC_ROOT'):
  parser.error('Set RC_ROOT to an isolated working folder')
 try:
  run(args.inputs.resolve(),args.out,Path(os.environ['RC_ROOT']),args.metadata_dir,args.public_reach_bases,
      args.previous_enforcement)
 except InsufficientDisk as error:
  parser.exit(3,f'{error}\n')
