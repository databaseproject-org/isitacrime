"""Load opinion and citation records from CourtListener metadata and reviewed case tables."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
import os as _os
_RC_ROOT = str(working_root())
import os as _os
import sys as _sys
from us.build.loaders.enforcement import database as duck
import csv
import re
import duckdb
from us.build.loaders.enforcement import common as lib
from us.build.loaders.enforcement import paths as paths
R = paths.CASELAW + '/'

def main():
    con = lib.found()
    keys = lib.Keys(con)
    ref = lib.Ref()
    store_cases = {r[0] for r in lib.store().execute("select id from nodes where kind='case'").fetchall()}
    meta = duck.connect(R + 'opinions/work/courtlistener_metadata.duckdb', read_only=True)
    known = set()

    def cluster_of(url, fallback):
        m = re.search('/opinion/(\\d+)/', url or '')
        if m:
            return m.group(1)
        return str(fallback) if str(fallback or '').strip().isdigit() else None
    REPORTER = re.compile("(\\d+\\s+(?:U\\.S\\.|S\\.\\s?Ct\\.|L\\.\\s?Ed\\.(?:\\s?2d)?|F\\.(?:\\s?(?:2d|3d|4th))?|F\\.\\s?Supp\\.(?:\\s?(?:2d|3d))?|F\\.\\s?App\\'x|M\\.J\\.|C\\.M\\.A\\.|Fed\\.\\s?Cl\\.|B\\.R\\.)\\s+\\d+)")

    def reporter(citation, reporter_cites=None):
        for s in (reporter_cites or '', citation or ''):
            m = REPORTER.search(s)
            if m:
                return m.group(1)
        return None
    docs = {}

    def add_doc(cid, court, level, year, rep):
        if cid is None:
            cid = 'nocl-' + re.sub('[^0-9A-Za-z]+', '-', rep or 'unknown')
        d = f'cl-opinion:{cid}'
        if d in docs:
            return d
        docs[d] = (d, 'opinion', 'courtlistener', f'https://www.courtlistener.com/opinion/{cid}/' if str(cid).isdigit() else None, str(year or '') or None, court or None, level or None, rep, None, None, None, None, f'us:case:cl-{cid}' if f'us:case:cl-{cid}' in store_cases else None)
        return d
    rows = []

    def add_charges(doc, source, rec, stage, provisions, cfrs, text, year):
        provs = [p.strip() for p in re.split(';', provisions or '') if p.strip()]
        cits = [c.strip() for c in re.split(';', cfrs or '') if c.strip()]
        if not provs and (not cits):
            return
        if len(provs) == 1 and cits:
            pairs = [(provs[0], c) for c in cits]
        else:
            pairs = [(p, None) for p in provs] + [(None, c) for c in cits]
        for k, (p, c) in enumerate(pairs):
            sid = sub = sm = None
            if p and ';' not in p:
                sid, sub, sm = ref.statute_text(p)
            elif p:
                sm = 'several_provisions'
            rid = part = para = cm = pid = pm = None
            if c:
                rid, part, para, cm = ref.cfr_text(c if 'CFR' in c.upper() else c)
                pid, pm, _ = ref.prohibition(rid, para) if rid else (None, None, 0)
            rows.append(('document', None, None, doc, None, source, rec, stage, k + 1, p, sid, sub, sm, c, part, rid, para, cm, text, None, None, None, None, None, None, None, str(year or '') or None, 'decided (year)'))
    for src, cf, hf, cl, hl in (('caselaw', 'opinions/out/cases.csv', 'opinions/out/holdings.csv', 'caselaw/out/cases.csv', 'caselaw/out/holdings.csv'), ('caselaw2', 'second_pass/out/cases2.csv', 'second_pass/out/holdings2.csv', 'caselaw2/out/cases2.csv', 'caselaw2/out/holdings2.csv')):
        for r in csv.DictReader(open(R + cf)):
            cid = cluster_of(r['url'], r['case_id'])
            d = add_doc(cid, r['court'], r['court_level'], r['year'], reporter(r['citation'], r['reporter_cites']))
            add_charges(d, src, f'{cl}#{r['case_id']}', 'opinion_cite', r['provisions'], r['cfr_cited'], f'relevance {r['relevance']}; criminal case {r['is_criminal_case']}', r['year'])
        for i, r in enumerate(csv.DictReader(open(R + hf))):
            cid = cluster_of(r['url'], r['case_id'])
            d = add_doc(cid, None, r['court_level'], r['year'], reporter(r['citation']))
            txt = '; '.join((x for x in (f'question {r['question']}', r['challenge_type'] and f'challenge {r['challenge_type']}', r['outcome'] and f'outcome {r['outcome']}', r['holding_or_dicta'] and r['holding_or_dicta']) if x))
            add_charges(d, src, f'{hl}#{i}', 'holding', r['provision'], r['cfr_sections'], txt, r['year'])
    for i, r in enumerate(csv.DictReader(open(R + 'answer_key/out/key_evidence.csv'))):
        cid = cluster_of(r['url'], r['op_id'])
        d = add_doc(cid, r['court'], r['level'], r['year'], reporter(r['citation']))
        txt = f'answer key: {r['field']} = {r['value']} ({r['kind']}; route {r['route']})'
        add_charges(d, 'caselaw_key', f'key_evidence.csv#{i}', 'answer_key', r['statute'], r['section'], txt, r['year'])
    links = []
    for d in docs:
        if not d.split(':')[1].isdigit():
            links.append((d, None, None, 'no_courtlistener_id', None))
            continue
        cid = int(d.split(':')[1])
        row = meta.execute('select d.court_id, d.docket_number from clusters c join dockets d on d.id=c.docket_id where c.id=?', (cid,)).fetchone()
        if not row:
            links.append((d, None, None, 'cluster_not_in_metadata', None))
            continue
        court, dn = row
        p = lib.docket_parse(dn or '')
        if not p or not court or (not court.endswith('d')) or (court in ('scotus',)):
            links.append((d, None, dn, 'not_a_district_docket' if p is None or not (court or '').endswith('d') else 'unparsed', None))
            continue
        off, y, t, n = p
        u = keys.uid(court, off, t, y, n)
        hit = con.execute('select 1 from case_index where case_uid=?', (u,)).fetchone()
        meth, conf = ('docket_number', 'high') if hit else ('docket_before_index' if y < lib.FIRST_DOCKET_YEAR else 'docket_not_in_index', None)
        if not hit and off is None:
            c2 = con.execute('select case_uid from case_index where court=? and case_type=? and year=? and num=?', (court, t, y, n)).fetchall()
            if len(c2) == 1:
                u, hit, meth, conf = (c2[0][0], True, 'docket_number_unique_office', 'medium')
            elif len(c2) > 1:
                meth = 'ambiguous_office'
        links.append((d, u if hit else None, dn, meth, conf))
    con.executemany('insert into document(document_id, kind, source, source_url, date, court, court_level, reporter_cite, stage, regulatory, n_individuals, n_organizations, store_case_node) values (' + ','.join('?' * 13) + ')', docs.values())
    con.executemany('insert into document_case values (?,?,?,?,?)', links)
    con.executemany(lib.INSERT_CHARGES, rows)
    con.commit()
    print('opinions', len(docs), 'charge rows', len(rows))
    print(con.execute("select method, count(*) from document_case where document_id like 'cl-opinion:%' group by 1").fetchall())
    print(con.execute("select source, stage, count(*), sum(rule_node_id is not null), sum(cfr_method='exact') from charge where subject_kind='document' and document_id like 'cl-opinion:%' group by 1,2").fetchall())
if __name__ == '__main__':
    require_working_root()
    main()
