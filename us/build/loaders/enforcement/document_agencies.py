"""Identify agencies from court metadata and Justice Department releases."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, input_folder, require_working_root
import csv
import re
import os
import datetime
import collections
import hashlib
from us.build.loaders.enforcement import common as lib
RTYPE = {'no': 'organization', 'yes': 'individual', 'unknown': 'unknown'}
R = str(working_root()) + '/'
S = input_folder('RC_PHMSA_SAMPLES_DIR', working_root() / 'US/enforcement/agency_actions/raw/samples') + '/'

def main():
    con = lib.found()
    keys = lib.Keys(con)
    ref = lib.Ref()
    INS = lib.INSERT_CHARGES

    def mdy(s):
        s = (s or '').strip()
        for f in ('%m/%d/%y', '%m/%d/%Y'):
            try:
                return datetime.datetime.strptime(s, f).date().isoformat()
            except ValueError:
                pass
        return None

    def money(s):
        try:
            return float(str(s).replace(',', '').replace('$', ''))
        except ValueError:
            return None

    def recap_id(r):
        url = r['document_url'] or ''
        m = re.search('gov\\.uscourts\\.[a-z0-9]+\\.\\d+\\.(\\d+)\\.(\\d+)\\.pdf$', url)
        if m:
            return f'recap-doc:{r['cl_docket_id']}:{m.group(1)}.{m.group(2)}'
        if url:
            return f'recap-doc:{r['cl_docket_id']}:u{hashlib.sha1(url.encode()).hexdigest()[:12]}'
        return f'recap-doc:{r['cl_docket_id']}:{re.sub('[^0-9a-z]+', '-', (r['document'] or '').lower()).strip('-') or 'no-url'}'
    st = collections.Counter()
    docs, links, rows = ({}, [], [])
    for i, r in enumerate(csv.DictReader(open(required_path('RC_RECAP_CITATIONS')))):
        did = recap_id(r)
        p = lib.docket_parse(r['docket_number'] or '')
        u, method, conf = (None, 'docket_not_in_index', None)
        if p:
            off, y, t, n = p
            u = keys.uid(r['court'], off, t, y, n)
            method, conf = ('docket_number', 'high')
            if not con.execute('select 1 from case_index where case_uid=?', (u,)).fetchone():
                u, method, conf = (None, 'docket_not_in_index', None)
                if not off:
                    c2 = con.execute('select case_uid from case_index where court=? and case_type=? and year=? and num=?', (r['court'], t, y, n)).fetchall()
                    if len(c2) == 1:
                        u, method, conf = (c2[0][0], 'docket_number_unique_office', 'medium')
                    elif len(c2) > 1:
                        method = 'ambiguous_office'
        if did not in docs:
            url = r['document_url'] if 'storage.courtlistener.com/recap/' in (r['document_url'] or '') else None
            docs[did] = (did, 'court_filing', 'recap', url, None, r['court'], 'district', None, r['document_kind_guess'], None, None, None, None)
            links.append((did, u, r['docket_number'], method, conf))
            st['docs'] += 1
            st['docs_linked'] += bool(u)
            for k, s in enumerate([x for x in (r['usc_cites_in_doc'] or '').split(';') if x]):
                sid, sub, sm = ref.statute_text(s)
                rows.append(('case' if u else 'document', u, None, did, None, 'recap_doc', f'{did}#usc{k}', 'charging_document', None, s, sid, sub, sm, None, None, None, None, None, None, None, None, None, None, None, None, None, None, None))
        rid, part, para, cm = ref.cfr_text(r['cfr_cite'] + (r['paragraph'] or ''))
        pid, pm, _ = ref.prohibition(rid, para) if rid else (None, None, 0)
        rows.append(('case' if u else 'document', u, None, did, None, 'recap_doc', f'cfr_from_court_docs.csv#{i}', 'charging_document', None, None, None, None, None, r['raw'] or r['cfr_cite'], part, rid, para, cm, None, None, None, None, None, None, None, None, None, None))
    con.executemany('insert into document(document_id, kind, source, source_url, date, court, court_level, reporter_cite, stage, regulatory, n_individuals, n_organizations, store_case_node) values (' + ','.join('?' * 13) + ')', docs.values())
    con.executemany('insert into document_case values (?,?,?,?,?)', links)
    con.executemany(INS, rows)
    print('recap', dict(st), 'rows', len(rows))
    acts, rows = ([], [])
    TOK = re.compile('^(\\d{2,3})\\.(\\d+[a-z]?)((?:\\([0-9A-Za-z]+\\))*)$')
    with open(S + 'phmsa/pipeline_enforcement_raw.txt', encoding='latin-1', newline='') as fh:
        for r in csv.DictReader(fh, delimiter='\t'):
            aid = f'phmsa:pipeline:{r['CPF_Number']}'
            nm = (r['Operator_Name'] or '').strip() or None
            ind = lib.respondent_is_individual(nm)
            acts.append((aid, 'PHMSA', 'pipeline enforcement', r['CPF_Number'], r['Case_Type'], RTYPE[ind], nm, None, None, None, None, None, mdy(r['Opened_Date']), mdy(r['Closed_Date']), money(r['Proposed_Penalties']), money(r['Assessed_Penalties']), money(r['Collected_Penalties']), 'https://primis.phmsa.dot.gov/enforcement-documents/PHMSA%20Pipeline%20Enforcement%20Raw%20Data.txt', (r['Data_as_of'] or '')[:10] or None, ind))
            for k, tok in enumerate([t.strip() for t in (r['Cited_Regulations'] or '').split(',') if t.strip()]):
                m = TOK.match(tok.replace(' ', ''))
                if m and m.group(1) in ('190', '191', '192', '193', '194', '195', '196', '197', '198', '199'):
                    rid, cm = ref.cfr('49', f'{m.group(1)}.{m.group(2)}')
                    para = m.group(3) or None
                    pid, pm, _ = ref.prohibition(rid, para)
                    rows.append(('agency_action', None, aid, None, None, 'agency:phmsa', f'{aid}#{k}', 'cited', k + 1, None, None, None, None, tok, f'49 CFR Part {m.group(1)}', rid, para, cm, r['Violation_Category'] or None, None, r['Case_Status'] or None, None, None, None, None, None, mdy(r['Opened_Date']), 'opened'))
                elif re.match('^601\\d\\d', tok):
                    sid, sub, sm = ref.statute('49', tok)
                    rows.append(('agency_action', None, aid, None, None, 'agency:phmsa', f'{aid}#{k}', 'cited', k + 1, '49 U.S.C. ' + tok, sid, sub, sm, None, None, None, None, None, r['Violation_Category'] or None, None, r['Case_Status'] or None, None, None, None, None, None, mdy(r['Opened_Date']), 'opened'))
                else:
                    rows.append(('agency_action', None, aid, None, None, 'agency:phmsa', f'{aid}#{k}', 'cited', k + 1, None, None, None, None, tok, None, None, None, 'unparsed', r['Violation_Category'] or None, None, r['Case_Status'] or None, None, None, None, None, None, mdy(r['Opened_Date']), 'opened'))
    con.executemany(lib.INSERT_ACTIONS, acts)
    con.executemany(INS, rows)
    print('phmsa actions', len(acts), 'rows', len(rows))
    con.commit()
if __name__ == '__main__':
    require_working_root()
    main()
