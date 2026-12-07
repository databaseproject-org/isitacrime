"""Build additional tables from election enforcement, transportation security and campus safety records."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import require_working_root
import os
import sys
import json
from us.build.loaders.enforcement import derived as D
from us.build.loaders.enforcement import common as lib
from us.build.loaders.enforcement import paths as paths

def main():
    con = D.connect()
    tsa = [(r['action_id'], r['report_year'], r['source_file'], r['case_as_printed'], r['violation'], '; '.join(r['cfr']), r['penalty_printed'], r['proposed'], r['assessed'], r['outcome'], r['is_final_row']) for r in json.load(open(f'{paths.RAW}/tsa_enforcement/summary_rows.json'))]
    con.execute('create or replace table tsa_summary_row(action_id varchar, report_year bigint, source_file varchar, case_as_printed varchar, violation varchar, cfr varchar, penalty_printed varchar, penalty_proposed double, penalty_assessed double, outcome varchar, is_final_row bigint)')
    con.executemany('insert into tsa_summary_row values (?,?,?,?,?,?,?,?,?,?,?)', tsa)
    resp = [(r['action_id'], r['respondent'], lib.respondent_is_individual(r['respondent']), r['disposition'], r['penalty']) for r in json.load(open(f'{paths.RAW}/fec_mur/respondent_rows.json'))]
    con.execute('create or replace table fec_mur_respondent(action_id varchar, respondent varchar, respondent_is_individual varchar, disposition varchar, penalty_as_printed double)')
    D.temp_table(con, 'fr_in', [('action_id', 'text'), ('respondent', 'text'), ('respondent_is_individual', 'text'), ('disposition', 'text'), ('penalty_as_printed', 'real')], resp)
    con.execute('insert into fec_mur_respondent select * from fr_in')
    det = []
    for line in open(f'{paths.RAW}/fec_mur/parsed_actions.jsonl'):
        a = json.loads(line)
        det.append((a['action_id'], a['mur_type'], a['outcome'], a['n_respondents'], int(a['knowing_willful_mention']), a['n_docs'], ' '.join(a['docs'][:40])))
    con.execute('create or replace table fec_mur_detail(action_id varchar primary key, mur_type varchar, outcome varchar, n_respondents bigint, knowing_willful_mention bigint, n_documents bigint, document_urls varchar)')
    con.executemany('insert into fec_mur_detail values (?,?,?,?,?,?,?)', det)
    docs = []
    for line in open(f'{paths.RAW}/ed_clery/parsed_actions.jsonl'):
        a = json.loads(line)
        for d, u in a.get('doc_urls') or []:
            docs.append((a['action_id'], a['list_year'], d, u, int(d in (a.get('fine_docs') or []))))
    con.execute('create or replace table ed_clery_document(action_id varchar, list_year bigint, document varchar, url varchar, is_fine_document bigint)')
    con.executemany('insert into ed_clery_document values (?,?,?,?,?)', docs)
    for t, m in (('tsa_summary_row', 'every printed row of the TSA annual summaries (docket TSA-2009-0024), including cases printed in more than one year; is_final_row marks the row the action uses (latest report year)'), ('fec_mur_respondent', 'respondents of each MUR with the disposition as the API prints it. penalty_as_printed repeats the agreement amount on every conciliated respondent: do not sum'), ('fec_mur_detail', 'MUR type (current or archived), top outcome, respondent count, document URLs (first 40)'), ('ed_clery_document', 'documents listed for each Clery list row, with the studentaid.gov URL')):
        D.method_def(con, t, [('definition', m)])
    con.execute('checkpoint')
    print({t: con.execute(f'select count(*) from {t}').fetchone()[0] for t in ('tsa_summary_row', 'fec_mur_respondent', 'fec_mur_detail', 'ed_clery_document')})
if __name__ == '__main__':
    require_working_root()
    main()
