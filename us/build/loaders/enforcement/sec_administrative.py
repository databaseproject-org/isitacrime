"""Load SEC administrative orders and link related litigation releases."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, connect_database, require_working_root
from us.build.atomic import atomic_open, own
import os as _os
_RC_ROOT = str(working_root())
import os
import re
import sys
import json
import csv
import subprocess
import collections
import duckdb
HERE = os.path.dirname(os.path.abspath(__file__))
RAW = _RC_ROOT + '/US/enforcement/agency_actions/raw/sec_admin_proceedings/'
from us.build.loaders.enforcement import database as duck
DB = duck.ENFORCEMENT_DB
SEC = 'securities-and-exchange-commission'
DOCKET = re.compile('(?:\\b(\\d{1,2}):)?\\b(\\d{2})-(cv|cr|mc|md)-(\\d{1,6})\\b', re.I)
LR_RAW = _RC_ROOT + '/US/enforcement/agency_actions/raw/sec/lr/'
STOP = set("""llc inc corp corporation company co ltd lp llp plc trust fund funds group holdings holding capital management asset assets advisors advisers
advisory partners securities investments investment financial services international global america american the and of a an et al cpa esq jr sr ii iii
wealth associates bank limited partnership respondent respondents also known aka""".split())

def name_words(s):
    return {w for w in re.findall('[a-z]+', (s or '').lower()) if len(w) >= 3 and w not in STOP}

def lr_text(lr_id):
    import gzip
    import html
    if not _LR_FILES:
        _LR_FILES.update({re.sub('\\D', '', f.split('.')[0]): f for f in os.listdir(LR_RAW)})
    f = _LR_FILES.get(re.sub('\\D', '', lr_id.split(':')[-1]))
    if not f:
        return ''
    return html.unescape(re.sub('<[^>]+>', ' ', gzip.open(LR_RAW + f, 'rt', errors='replace').read())).lower()

def order_names_respondent_in_case(texts, w):
    for t in texts:
        for m in DOCKET.finditer(t):
            seg = t[max(0, m.start() - 600):m.end()]
            if re.search('(?:against|enjoining|enjoined|charged|charging|convicted|named)\\s+(?:the\\s+)?(?:Respondents?|him|her|them)\\b', seg) or (any((re.search('\\b' + x + '\\b', seg.lower()) for x in w)) and re.search('judgment|enjoin|complaint|convicted|guilty|indict', seg, re.I)):
                return True
    return False

def same_matter(p, lr_id, lr_resp, texts):
    w = name_words(p['respondents_listing'])
    if w & name_words(lr_resp):
        return True
    t = lr_text(lr_id)
    if w and any((re.search('\\b' + x + '\\b', t) for x in w)):
        return True
    return order_names_respondent_in_case(texts, w)

def jl(name):
    return [json.loads(l) for l in open(RAW + name)]
_LR_FILES = {}

def main():
    global _LR_FILES
    _LR_FILES = {}
    env = dict(os.environ, RC_ENFORCEMENT_DB=DB, AS_OF='2026-10-28')
    r = subprocess.run([sys.executable, '-m', 'us.build.loaders.enforcement.parsed_actions', 'sec_admin_proceedings'], env=env, capture_output=True, text=True)
    print(r.stdout[-1500:], r.stderr[-1500:])
    if r.returncode:
        sys.exit('27_load_parsed failed')
    con = connect_database(own(DB))
    con.execute("update agency_action set agency_id = ?, event_primary = 1, tier = case when coalesce(penalty_assessed, 0) > 0 then 'administrative_penalty' else 'administrative_order' end, penalty_kind = case when penalty_assessed > 0 then 'text_pattern' end, penalty_best = penalty_assessed, penalty_best_basis = case when penalty_assessed > 0 then 'assessed' end, penalty_best_year = case when penalty_assessed > 0 then try_cast(substr(opened_date, 1, 4) as bigint) end where action_id like 'sec:ap:%'", [SEC])
    fac = dict(con.execute("select penalty_best_year, median(penalty_best_2025usd / penalty_best) from agency_action where penalty_best > 0 and penalty_best_2025usd is not null and action_id not like 'sec:ap:%' group by 1").fetchall())
    for y, f in fac.items():
        con.execute("update agency_action set penalty_best_2025usd = penalty_best * ? where action_id like 'sec:ap:%' and penalty_best_year = ?", [f, y])
    P = jl('parsed_proceedings.jsonl')
    D = jl('parsed_documents.jsonl')
    mf = {}
    for row in csv.DictReader(open(RAW + 'MANIFEST.tsv'), delimiter='\t'):
        mf[row['file']] = row
    con.execute('drop table if exists sec_admin_proceeding')
    con.execute("""create table sec_admin_proceeding (
        action_id varchar primary key, file_number varchar, in_agency_action boolean, proceeding_type varchar, sec_category varchar, settlement varchar,
        order_date varchar, index_date varchar, fiscal_year bigint, first_document_title varchar, document_count bigint, release_numbers varchar,
        has_initial_decision boolean, has_commission_opinion boolean, respondent_count_listing bigint, caption_plural boolean, respondents_listing varchar,
        civil_penalty_amounts varchar, disgorgement_amounts varchar, prejudgment_interest_amounts varchar, cite_count bigint)""")
    for p in P:
        con.execute('insert or replace into sec_admin_proceeding values (' + ','.join(['?'] * 21) + ')', [
            p['action_id'],
            p['file_number'],
            p['in_agency_action'],
            p['proceeding_type'],
            p['sec_category'],
            p['settlement'],
            p['order_date'],
            p['index_date'],
            p['fiscal_year'],
            p['first_document_title'],
            p['document_count'],
            p['release_numbers'],
            p['has_initial_decision'],
            p['has_commission_opinion'],
            p['respondent_count_listing'],
            p['caption_plural'],
            p['respondents_listing'],
            json.dumps(p['civil_penalty_amounts']),
            json.dumps(p['disgorgement_amounts']),
            json.dumps(p['prejudgment_interest_amounts']),
            p['cite_count'],
        ])
    con.execute('drop table if exists sec_admin_document')
    con.execute("""create table sec_admin_document (action_id varchar, release_no varchar, order_date varchar, index_date varchar, title varchar, doc_type varchar,
        pages bigint, source_url varchar, local_file varchar, sha256 varchar, bytes bigint)""")
    con.executemany('insert into sec_admin_document values (?,?,?,?,?,?,?,?,?,?,?)', [(d['action_id'], d['release'], d['order_date'], d['index_date'], d['title'], d['doc_type'], d['pages'], d['url'], d['file'], (mf.get(d['file']) or {}).get('sha256'), int((mf.get(d['file']) or {}).get('bytes') or 0)) for d in D])
    lr = collections.defaultdict(list)
    lr_resp = {}
    for aid, dk, cu, ro in con.execute("select action_id, docket_raw, case_uid, respondent_org from agency_action where action_id like 'sec:lr:%'").fetchall():
        lr_resp[aid] = ro
        for m in DOCKET.finditer(dk or ''):
            yy = int(m.group(2))
            lr[(1900 if yy >= 70 else 2000) + yy, m.group(3).lower(), int(m.group(4))].append((aid, m.group(1), cu))
    import gzip
    docs_of = collections.defaultdict(list)
    for d in D:
        docs_of[d['action_id']].append(d['file'])
    con.execute('drop table if exists sec_admin_litigation_link')
    con.execute('create table sec_admin_litigation_link (admin_action_id varchar, lr_action_id varchar, docket varchar, method varchar)')
    st = collections.Counter()
    linked_admin = {}
    for p in P:
        if not p['in_agency_action']:
            continue
        got = {}
        for d in p['court_dockets']:
            c = lr.get((d['year'], d['type'], d['number']), [])
            if d['office']:
                c2 = [x for x in c if x[1] == d['office']]
                c = c2 or c
                meth = 'office_year_type_number' if c2 else 'year_type_number'
            else:
                meth = 'year_type_number'
            dk = f'{(d['office'] + ':' if d['office'] else '')}{str(d['year'])[2:]}-{d['type']}-{d['number']}'
            if len(c) == 1:
                got[c[0][0]] = (dk, meth + '_unique', c[0][2])
            elif len(c) > 1:
                st['ambiguous_docket'] += 1
        texts = None
        for lid in list(got):
            if texts is None:
                texts = []
                for f in docs_of[p['action_id']]:
                    try:
                        texts.append(re.sub('\\s+', ' ', gzip.open(RAW + 'text/' + f + '.txt.gz', 'rt').read()))
                    except FileNotFoundError:
                        pass
            if not same_matter(p, lid, lr_resp.get(lid), texts):
                del got[lid]
                st['link_dropped_respondent_not_in_case'] += 1
        for lid, (dk, meth, cu) in got.items():
            con.execute('insert into sec_admin_litigation_link values (?,?,?,?)', [p['action_id'], lid, dk, meth])
            linked_admin.setdefault(p['action_id'], (cu, lid))
    for aid, (cu, lid) in linked_admin.items():
        if cu:
            con.execute("update agency_action set case_uid = ?, case_link_method = 'order_names_docket_of_litigation_release', case_link_confidence = 'medium' where action_id = ?", [cu, aid])
    st['proceedings_linked'] = len(linked_admin)
    st['links'] = con.execute('select count(*) from sec_admin_litigation_link').fetchone()[0]
    st['litigation_releases_linked'] = con.execute('select count(distinct lr_action_id) from sec_admin_litigation_link').fetchone()[0]
    st['proceedings_with_docket_named'] = sum((1 for p in P if p['in_agency_action'] and p['court_dockets']))
    con.commit()
    con.close()
    json.dump(dict(st), atomic_open(_RC_ROOT + '/US/enforcement/agency_actions/work/load_stats/sec_admin_link_stats.json', 'w'), indent=1)
    print(json.dumps(dict(st)))
if __name__ == '__main__':
    require_working_root()
    main()
