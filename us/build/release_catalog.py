"""Attach public dataset references and input relationships to the release catalogs."""

from collections import defaultdict
import re

from us.build.release_lineage import BLM_WEB_CLASSIFIERS, quote
from us.build.source_load_catalog import identify_loaders

ENFORCEMENT_SOURCES = {
    'bis':('bis',), 'cpsc':('cpsc',), 'epa':('epa_air','epa_icis_fec','epa_rcra','epa_sdwa','epa_npdes'), 'fda':('fda_dd_citations','fda_dd_classifications','fda_dd_compliance','fda_dd_refusals','fda_warning_letters_list'),
    'fdic':('fdic',), 'fec':('fec_mur',), 'ferc':('ferc',), 'fmcsa':('fmcsa_closed_cases','fmcsa_counts'),
    'fns':('fns_fad',), 'fra':('fra',), 'fsis':('fsis',), 'msha':('msha',),
    'nhtsa':('nhtsa',), 'noaa':('noaa',), 'nrc':('nrc',), 'ofac':('ofac',),
    'phmsa':('phmsa_pipeline','phmsa_hazmat_penalty'), 'sec':('sec_admin_proceedings',), 'tsa':('tsa_enforcement',),
    'uscg':('uscg',), 'ed':('ed_clery',), 'court':('caselaw','caselaw2','caselaw_key','courtlistener_bulk','courtlistener_recap','fjc_civil','fjc_criminal','eousa_lions','pacer_wy'),
}
REFERENCE_INPUTS = {
    'agency-lists': ('Federal Register and General Services Administration','Federal agency directories','https://www.federalregister.gov/agencies','https://www.usa.gov/agency-index'),
    'designation-lists': ('U.S. Treasury, Commerce and State Departments','Federal designation lists, October 14, 2026 edition','https://ofac.treasury.gov/sanctions-list-service','https://www.bis.gov/entity-list','https://www.pmddtc.state.gov/ddtc_public'),
    'place-lists': ('National Park Service, Fish and Wildlife Service and U.S. Forest Service','Federal land unit directories','https://www.nps.gov/findapark/index.htm','https://www.fws.gov/visit-us','https://www.fs.usda.gov/'),
    'places-loader': ('National Park Service, Fish and Wildlife Service and U.S. Forest Service','Federal land rules and unit directories','https://www.nps.gov/','https://www.fws.gov/','https://www.fs.usda.gov/'),
    'standard-lists': ('Office of the Federal Register','Standards incorporated by reference in the Code of Federal Regulations','https://www.ecfr.gov/'),
}
REFERENCE_LOAD_SOURCES = {
    'agency-lists': ('agency_reference', 'agency_reference'),
    'designation-lists': ('designations', 'designations', 'designations'),
    'place-lists': ('nps_compendia', 'fws_pages', 'fs_orders'),
    'places-loader': ('nps_compendia', 'fws_pages', 'fs_orders'),
    'standard-lists': ('ecfr',),
}
RULES_INPUTS = {
    'usc-tree': ('Office of the Law Revision Counsel','United States Code XML edition','https://uscode.house.gov/download/download.shtml'),
    'cfr-tree': ('Office of the Federal Register and Government Publishing Office','Electronic Code of Federal Regulations snapshot','https://www.ecfr.gov/developers/documentation/api/v1'),
    'cfr-history': ('Office of the Federal Register and Government Publishing Office','Electronic Code of Federal Regulations historical editions','https://www.ecfr.gov/developers/documentation/api/v1'),
    'cfr-amendments': ('Office of the Federal Register','Federal Register amendments','https://www.federalregister.gov/developers/documentation/api/v1'),
    'fr-lookup': ('Office of the Federal Register','Federal Register document index','https://www.federalregister.gov/developers/documentation/api/v1'),
    'fr-index': ('Office of the Federal Register','Federal Register document index','https://www.federalregister.gov/developers/documentation/api/v1'),
    'uslm': ('Office of the Law Revision Counsel','United States Code XML edition','https://uscode.house.gov/download/download.shtml'),
    'ecfr': ('Office of the Federal Register and Government Publishing Office','Electronic Code of Federal Regulations snapshot','https://www.ecfr.gov/developers/documentation/api/v1'),
}
RULES_PRODUCERS = {
    'reach_routes':'build_decisions.py', 'reach_decisions':'build_decisions.py',
    'reach_subject_terms':'build_decisions.py', 'section_civil_penalties':'civil_routing.py',
    'cfr_incorporations':'ibr.py', 'incorporated_standards':'ibr.py',
}
EXPORT='us/build/export_database.py'

def script_path(script, scripts):
    return [scripts[name][0] for name in re.findall(r'[\w.-]+\.py\b',script or '') if len(scripts.get(name,[]))==1]

def safe_note(note):
    if not note:
        return None
    normalized = note.strip()
    if re.search(r'http|[/\\@]|[0-9]{4,}|\b(?:hand|fix|round|lane|script|build|review|source file|input file)\b',normalized,re.I):
        return None
    if normalized in ('as the table:','official source','model read','as printed','per row'):
        return None
    if len(normalized)>160:
        return None
    words=set(re.findall(r'[a-z]+',normalized.lower()))
    allowed=set('as the table official source published data model read text kept quote quoted derives derivation from per row and joins join to in for evidence report for data column reference table columns what where recorded for url load of supplied legal law section or determined use this whether calculated number name printed copy main a match based on party private contacts without withheld as text counts court code date rule action agencies group links same government agency information statute full exact citation primary summary value policy source title document values direct original historical field version current previous table load identifier list public record reason kind jurisdiction estimate units dollars records dataset branch'.split())
    return normalized if words and words <= allowed else None

def read_status(c):
    c.execute('ALTER TABLE reads ADD COLUMN grading_status VARCHAR')
    c.execute('ALTER TABLE reads ADD COLUMN model_details_status VARCHAR')
    c.execute("""
       UPDATE reads SET grading_status=CASE WHEN len(grading_files)>0 THEN 'Grading files available'
             WHEN read_id LIKE 'opinion-%' OR read_id LIKE '%caselaw%' THEN 'Ungraded'
             ELSE 'Grading record unavailable' END,
             model_details_status=CASE WHEN coalesce(model,'not recorded') ILIKE '%not recorded%'
                 AND coalesce(effort,'not recorded') ILIKE '%not recorded%' THEN 'Model details and effort incomplete or unrecorded'
               WHEN coalesce(model,'not recorded') ILIKE '%not recorded%' THEN 'Model details incomplete or unrecorded'
               WHEN coalesce(effort,'not recorded') ILIKE '%not recorded%' THEN 'Effort unrecorded'
               ELSE 'Model and effort recorded' END
    """)

def add_lineage(c,db,repo,source_policies,load_ids):
    source_database=quote(db)
    scripts=defaultdict(list)
    for path in sorted((repo/'us').rglob('*.py')):
        scripts[path.name].append(path.relative_to(repo).as_posix())
    sources_by_id={row['source_id']:row for row in source_policies}
    read_status(c)
    c.execute("ALTER TABLE loads ADD COLUMN source_urls VARCHAR[]")
    c.execute("ALTER TABLE loads ADD COLUMN input_load_ids VARCHAR[]")
    c.execute("ALTER TABLE loads ADD COLUMN input_read_ids VARCHAR[]")
    c.execute("ALTER TABLE loads ADD COLUMN input_edition VARCHAR")
    c.execute("ALTER TABLE loads ADD COLUMN loader_status VARCHAR")
    c.execute("ALTER TABLE loads ADD COLUMN loader_scripts VARCHAR[]")
    c.execute("CREATE TABLE load_inputs(load_id VARCHAR, source_id VARCHAR, publisher VARCHAR, dataset VARCHAR, source_url VARCHAR)")
    table_loads = dict(c.execute('SELECT table_name,load_id FROM table_sources').fetchall())
    original = {}
    for old,script in c.execute(f'SELECT load_id,script FROM {source_database}.loads ORDER BY load_id').fetchall():
        original[load_ids[old]]=(old,script)
    source_tables=defaultdict(set)
    for t,k in table_loads.items():
        if k: source_tables[k].add(t)
    attach_sources=c.execute("SELECT source_id,publisher,replace(source_id,'_',' '),url FROM sources").fetchall()
    actual_sources={x[0]:x for x in attach_sources}
    reads={x[0] for x in c.execute('SELECT read_id FROM reads').fetchall()}
    load_rows=c.execute('SELECT load_id,script,publisher,dataset,source_url FROM loads ORDER BY load_id').fetchall()
    ids={r[0] for r in load_rows}
    dated_loads = {re.sub(r'-\d{4}-\d\d-\d\d$', '', lid): lid for lid in sorted(ids)}
    inputs=[]
    load_updates=[]
    for lid,repo_script,publisher,dataset,url in load_rows:
        old,source_script=original.get(lid,(lid,None))
        precise_scripts=script_path(source_script,scripts)
        actual_source_ids=[]
        prefix=re.sub(r'-\d{4}-\d\d-\d\d$','',old)
        main_input=None
        default_dependencies=[]
        table_labels=sorted(source_tables[lid])
        if source_script and source_script.startswith('rows of '):
            table_labels=source_script[8:].split(', ')
        if db=='federal_rules':
            main_input=RULES_INPUTS.get(prefix)
            if not main_input:
                prec=[RULES_PRODUCERS[t] for t in table_labels if t in RULES_PRODUCERS]
                if not prec and any(t.startswith(('penalty_','reach_','grant_')) for t in table_labels):
                    prec=['usc_penalties.py']
                precise_scripts=precise_scripts or [p for name in sorted(set(prec)) for p in scripts[name]]
                default_dependencies=[k for k in ('usc-tree-2026-11-24','cfr-tree-2026-11-12') if k!=lid]
        elif db=='federal_reference':
            if lid in BLM_WEB_CLASSIFIERS:
                actual_source_ids = ['blm_web_orders']
                precise_scripts = [repo_script]
            else:
                main_input=REFERENCE_INPUTS.get(prefix)
            if not main_input and not actual_source_ids:
                default_dependencies=[dated_loads[k] for k in ('agency-lists','places-loader','place-lists')
                                      if k in dated_loads]
        else:
            category=prefix.split('-')[0]
            actual_source_ids=list(ENFORCEMENT_SOURCES.get(category,()))
            if category in {'case','cases','caseload','cfr','charge','charges','cite','cited','court','document','documents','dropped','magistrate','opinion','opinions','statute','unresolved','us'}:
                actual_source_ids=list(ENFORCEMENT_SOURCES['court'])
                if category in {'opinion','opinions','dropped'}:
                    actual_source_ids=['caselaw','caselaw2','caselaw_key','courtlistener_bulk']
            if prefix in {'charges','agency-actions','sources','source-coverage-years','enforcement-benchmarks'}:
                actual_source_ids=[sid for sid in actual_sources if sid != 'blm_web_orders']
            if not actual_source_ids or prefix in {'action-case-links','charge-paragraphs','charge-wrapper-objects','case-relevances','case-relevance-reasons','document-agencies','statute-caseloads','opinion-links','opinion-links-dropped','event-group-members','enforcement-tier-rules'}:
                default_dependencies=[dated_loads[k] for k in ('agency-actions','charges','documents')
                                      if k in dated_loads]
        urls=[]
        input_rows=[]
        if main_input:
            publisher,dataset,*urls=main_input
            url=urls[0]
            source_keys=REFERENCE_LOAD_SOURCES.get(prefix, (None,)*len(urls))
            input_rows=[(lid,sid,publisher,dataset,u) for sid,u in zip(source_keys,urls,strict=True)]
        else:
            for sid in actual_source_ids:
                x=actual_sources.get(sid)
                if not x:
                    policy=sources_by_id.get(sid)
                    x=(sid,policy.get('publisher'),policy.get('name') or policy.get('dataset'),policy.get('url')) if policy else None
                if x and x[-1]:
                    input_rows.append((lid,*x))
            urls=sorted({x[-1] for x in input_rows})
            if input_rows:
                publisher=input_rows[0][2] if len({r[2] for r in input_rows})==1 else 'Publishers listed in the source register'
                url=urls[0] if len(urls)==1 else None
        inputs.extend(input_rows)
        deps=sorted(set(default_dependencies) & ids - {lid})
        if not urls and not deps:
            deps=sorted(k for k in ids if k!=lid and (k.startswith(('usc-tree-','cfr-tree-','agency-lists-','places-loader-')) or k==dated_loads.get('sources')))
        if 'release-export' in lid:
            precise_scripts=[EXPORT]
        status='Original script linked' if precise_scripts else 'Public export script linked. Original ingestion script unavailable in this release.'
        script=(precise_scripts or [repo_script or EXPORT])[0]
        detail=dataset or ', '.join(t.replace('_',' ') for t in table_labels) or prefix.replace('-',' ')
        model_refs=sorted({r for t in table_labels for (r,) in c.execute('SELECT DISTINCT read_id FROM column_sources WHERE table_name=? AND read_id IS NOT NULL',[t]).fetchall()} & reads)
        date=re.search(r'\d{4}-\d\d-\d\d$',old)
        edition=(f'{detail}, snapshot dated {date[0]}' if date else f'{detail}, December 2026 federal snapshots')
        load_updates.append((script,publisher,detail,url,urls,deps,model_refs,edition,status,precise_scripts or [script],lid))
    c.executemany('UPDATE loads SET script=?,publisher=?,dataset=?,source_url=?,source_urls=?,input_load_ids=?,input_read_ids=?,input_edition=?,loader_status=?,loader_scripts=? WHERE load_id=?',load_updates)
    if inputs:
        c.executemany('INSERT INTO load_inputs VALUES (?,?,?,?,?)',inputs)
    identify_loaders(c,db,repo,original)
    c.execute('UPDATE table_sources t SET script=l.script FROM loads l WHERE l.load_id=t.load_id')
    c.execute('UPDATE column_sources t SET script=l.script FROM loads l WHERE l.load_id=t.load_id')
    notes=[]
    for t,col,note in c.execute(f"SELECT table_name,column_name,note FROM {source_database}.column_sources WHERE note IS NOT NULL").fetchall():
        note=safe_note(note)
        if note:
            notes.append((note,t,col))
    if notes:
        c.executemany('UPDATE column_sources SET note=? WHERE table_name=? AND column_name=?',notes)
    c.execute("""
        UPDATE column_sources AS cs SET note=CASE WHEN cs.load_id IN (SELECT unnest(?)) THEN 'See the rule-based method.'
          WHEN t.read_id IS NOT NULL
          THEN 'See the model read record.' WHEN t.load_id IS NOT NULL THEN 'See the source load record.'
          ELSE 'See the source recorded for each row.' END
        FROM table_sources t WHERE cs.table_name=t.table_name AND cs.note IS NULL
    """, [list(BLM_WEB_CLASSIFIERS)])
    for table in ('load_inputs',):
        load=c.execute("SELECT load_id FROM loads WHERE load_id LIKE '%release-export%'").fetchone()[0]
        c.execute('INSERT INTO table_sources VALUES (?,?,?,?,?,?)',
                  [table,'script',load,None,EXPORT,'Source references for recorded loads.'])
    for table in ('loads','reads','load_inputs'):
        known={row[0] for row in c.execute('SELECT column_name FROM column_sources WHERE table_name=?',[table]).fetchall()}
        for column,*_ in c.execute(f'DESCRIBE {quote(table)}').fetchall():
            if column not in known:
                c.execute('INSERT INTO column_sources VALUES (?,?,?,?,?,?,?)',
                          [table,column,'script',None,load,EXPORT,'See the source for this field.'])
