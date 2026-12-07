"""Load Justice Department caseload records from the Executive Office for United States Attorneys."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import connect_database, require_working_root
import collections
import csv
import io
import json
import os
import re
import subprocess
import sys
import time
import duckdb
from us.build.loaders.enforcement import database as duck
from us.build.loaders.enforcement import common as lib
from us.build.loaders.enforcement import paths as paths
from us.build.atomic import atomic_open, own
T0 = time.time()
RAW = paths.RAW + '/lions/fy2025'
CLD = os.environ.get('RC_CL_DOCKETS_DETAIL') or paths.CASELAW + '/opinions/raw/meta/dockets_fed_detail.tsv.zst'
FJC_ZIP = paths.CASELOAD + '/raw/fjc_idb/cr96on.zip'
FIRST = lib.FIRST_DOCKET_YEAR
SRC = 'eousa_lions'
TMP = os.environ.get('TMPDIR') or duck.TMP
STAGE = os.path.join(TMP, 'lions_stage.duckdb')
LAYOUT = {'gs_case': ('DISK01.ZIP', 'gs_case.txt', 383, [('district', 1, 10), ('caseid', 11, 20), ('class', 31, 31)]), 'gs_court_hist': ('DISK04.ZIP', 'gs_court_hist.txt', 274, [
    ('district', 1, 10),
    ('caseid', 11, 20),
    ('id', 31, 40),
    ('court', 41, 42),
    ('location', 43, 44),
    ('court_number', 47, 96),
    ('filing_date', 97, 107),
]), 'gs_part_court': ('DISK20.ZIP', 'gs_part_court.txt', 173, [('district', 1, 10), ('caseid', 11, 20), ('partid', 31, 40), ('crthisid', 41, 50)]), 'gs_part_count': ('DISK23.ZIP', 'gs_part_count.txt', 196, [
    ('district', 1, 10),
    ('caseid', 11, 20),
    ('partid', 31, 40),
    ('crthisid', 41, 50),
    ('charge', 61, 85),
    ('category', 86, 86),
    ('sealed', 114, 114),
])}
CTRL = re.compile('[' + ''.join((chr(c) for c in range(32))) + ']')
LEVEL = {'F': 'felony', 'M': 'misdemeanor', 'P': 'petty'}
MAX_LISTED = 5

def log(*a):
    print(f'[{time.time() - T0:6.0f}s]', *a, flush=True)

def stage(st):
    for t, (z, member, reclen, fields) in LAYOUT.items():
        tsv = STAGE + f'.{t}.tsv'
        proc = subprocess.Popen(['unzip', '-p', os.path.join(RAW, z), member], stdout=subprocess.PIPE)
        buf, n = ('', 0)
        with open(tsv, 'w', encoding='utf-8') as fo:
            for raw in proc.stdout:
                part = raw.decode('latin-1').rstrip('\r\n')
                buf = buf + ' ' + part if buf else part
                if len(buf) < reclen - 2:
                    continue
                line, buf = (buf, '')
                if line.strip():
                    fo.write('\t'.join((CTRL.sub(' ', line[a - 1:b]).strip() for _, a, b in fields)) + '\n')
                    n += 1
        if proc.wait() != 0:
            raise SystemExit(f'unzip {z} {member} failed')
        cols = ', '.join((f"'{f}': 'VARCHAR'" for f, _, _ in fields))
        st.execute(f"create or replace table {t} as select * from read_csv('{tsv}', delim='\\t', header=false, quote='', escape='', new_line='\\n', columns={{{cols}}}, all_varchar=true)")
        os.remove(tsv)
        log('staged', t, n)

def fjc_cases(st, idx_numbering):
    latest = {}
    proc = subprocess.Popen(['unzip', '-p', FJC_ZIP, 'cr96on.txt'], stdout=subprocess.PIPE)
    with proc.stdout as raw:
        rd = csv.reader(io.TextIOWrapper(raw, encoding='latin-1', newline=''), delimiter='\t')
        h = next(rd)
        ix = {k: i for i, k in enumerate(h)}
        need = max((ix[k] for k in ('FISCALYR', 'DISTRICT', 'OFFICE', 'DOCKET', 'TYPEREG', 'DEFLGKY', 'FILEDATE', 'FTITLE5')))
        for row in rd:
            if len(row) <= need or row[ix['TYPEREG']].strip().lower() != 'cr':
                continue
            d = row[ix['DOCKET']].strip()
            if len(d) != 7 or not d.isdigit():
                continue
            y = 2000 + int(d[:2]) if int(d[:2]) < 50 else 1900 + int(d[:2])
            if not FIRST <= y <= lib.THIS_YEAR:
                continue
            k, fy = (row[ix['DEFLGKY']], row[ix['FISCALYR']])
            if k in latest and latest[k][0] > fy:
                continue
            sts = [f'{int(m.group(1))}:{int(m.group(2))}' for m in (re.match('^(\\d+):(\\d+)', row[ix[f'FTITLE{i}']].strip()) for i in range(1, 6)) if m]
            latest[k] = (fy, lib.DIST.get(row[ix['DISTRICT']], '?'), row[ix['OFFICE']].strip(), y, int(d[2:]), row[ix['FILEDATE']].strip(), ' '.join(sts))
    tsv = STAGE + '.fjc.tsv'
    with open(tsv, 'w') as fh:
        for v in latest.values():
            fh.write('\t'.join((str(x) for x in v[1:])) + '\n')
    st.execute(f"create or replace table ls.fjc_def as select * from read_csv('{tsv}', delim='\\t', header=false, quote='', escape='',\n      columns={{'court': 'VARCHAR', 'office': 'VARCHAR', 'docket_year': 'BIGINT', 'num': 'BIGINT', 'filedate': 'VARCHAR', 'statutes': 'VARCHAR'}})")
    os.remove(tsv)
    st.execute(f"""create or replace table ls.fjc_cases as\n      select d.court || ':' || (case when n."mode" = 'office' then coalesce(nullif(d.office, ''), '-') else '-' end) || ':' || d.docket_year::varchar\n               || ':cr:' || printf('%05d', d.num) case_id, d.court, min(strptime(d.filedate, '%m/%d/%Y')::date) filed, count(*) n_def,\n             list_distinct(flatten(list(string_split(d.statutes, ' ')))) statutes\n      from ls.fjc_def d left join {idx_numbering} n on n.court = d.court and n.case_type = 'cr' and n.docket_year = d.docket_year\n      where try_strptime(d.filedate, '%m/%d/%Y') is not null group by all""")
    st.execute('drop table ls.fjc_def')
    log('FJC cases with a filing date', st.execute('select count(*) from ls.fjc_cases').fetchone()[0])

def subs(tail):
    return ''.join((f'({x})' for x in re.findall('[a-z]+|\\d+|[A-Z]+', tail or '')))

class Cites:

    def __init__(self, con, ref):
        self.ref = ref
        con.execute(f"attach '{duck.RULES_DB}' as rr (read_only)")
        self.usc = {r[0] for r in con.execute("select id from rr.nodes where kind = 'statute'").fetchall()}
        self.sections = {r[0] for r in con.execute("select id from rr.nodes where kind = 'cfr_section'").fetchall()}
        self.parts = {r[0] for r in con.execute("select id from rr.nodes where kind = 'cfr_part'").fetchall()}
        self.titles = {r[0] for r in con.execute("select id from rr.nodes where kind = 'cfr_title'").fetchall()}
        self.part_of = dict(con.execute("""select s.id, coalesce(case when p1.kind = 'cfr_part' then p1.id end, case when p2.kind = 'cfr_part' then p2.id end,
              case when p3.kind = 'cfr_part' then p3.id end, case when p4.kind = 'cfr_part' then p4.id end)
            from rr.nodes s left join rr.nodes p1 on p1.id = s.parent left join rr.nodes p2 on p2.id = p1.parent
            left join rr.nodes p3 on p3.id = p2.parent left join rr.nodes p4 on p4.id = p3.parent where s.kind = 'cfr_section' """).fetchall())
        con.execute('detach rr')
        self.corrections = {r['code']: r['corrected_code'] for r in csv.DictReader(open(os.path.join(paths.CODE_MAPS, 'lions_charge_code_corrections.csv'), newline=''))}

    def statute(self, title, code):
        has = lambda s: f'us:usc:{title}:{s}' in self.usc
        if re.match('^\\d+-\\d+-\\d+', code):
            return (None, None, None, 'other_law')
        five = code[:5] if len(code) >= 5 else code
        sec, tail = (five.lstrip('0') or '0', code[len(five):])
        mu = re.match('^([A-Z]+)(.*)$', tail)
        if mu and has(sec + mu.group(1)):
            sec, tail = (sec + mu.group(1), mu.group(2))
        bare = code.lstrip('0')
        if '-' in bare:
            for j in range(len(bare), 1, -1):
                if '-' in bare[:j] and (not bare[:j].endswith('-')) and has(bare[:j]):
                    sec, tail = (bare[:j], bare[j:])
                    break
        m = re.match('^0*(\\d+)(.*)$', code)
        if not has(sec) and m and has(m.group(1)):
            sec, tail = (m.group(1), m.group(2))
        p = f'{title} U.S.C. {sec}{subs(tail)}'
        sid, sub, meth = self.ref.statute_text(p)
        ml = re.match('^([a-z])(.*)$', tail)
        if meth == 'exact_stub' and ml and has(sec + ml.group(1)):
            sec, tail = (sec + ml.group(1), ml.group(2))
            p = f'{title} U.S.C. {sec}{subs(tail)}'
            sid, sub, meth = self.ref.statute_text(p)
        return (p, sid, sub, meth)

    def cfr(self, title, code):
        if f'us:cfr:{title}' not in self.titles:
            return (f'{title} CFR {code}', None, None, None, 'title_not_in_cfr')
        sec = tail = None
        m = re.match('^(\\d+(?:-\\d+)?)\\.(.+)$', code)
        if m:
            p, rest = (m.group(1), m.group(2))
            for i in range(len(rest), 0, -1):
                if f'us:cfr:{title}:{p}.{rest[:i]}' in self.sections and (not rest[:i].endswith('-')):
                    sec, tail = (f'{p}.{rest[:i]}', rest[i:])
                    break
            if sec is None:
                d = re.match('^(\\d+(?:-\\d+)?)(.*)$', rest)
                sec, tail = (f'{p}.{d.group(1)}', d.group(2)) if d else (None, None)
        else:
            d = re.match('^0*(\\d+)(.*)$', code)
            if not d:
                return (f'{title} CFR {code}', None, None, None, 'unparsed')
            digits, tail = (d.group(1), d.group(2))
            placed = [f'{digits[:i]}.{digits[i:]}' for i in range(1, len(digits)) if not digits[i:].startswith('0') and f'us:cfr:{title}:{digits[:i]}.{digits[i:]}' in self.sections]
            if not tail and f'us:cfr:{title}:{digits}' in self.parts:
                return (f'{title} CFR Part {digits}', f'us:cfr:{title}:{digits}', None, None, 'part_only')
            if len(placed) == 1:
                sec = placed[0]
            elif f'us:cfr:{title}:{digits}' in self.parts:
                return (f'{title} CFR Part {digits}', f'us:cfr:{title}:{digits}', None, subs(tail) or None, 'part_only')
            else:
                return (f'{title} CFR {code}', None, None, None, 'unparsed')
        printed = f'{title} CFR {sec}{subs(tail)}'
        rid, _part, _para, meth = self.ref.cfr_text(f'{title} CFR {sec}')
        part = self.part_of.get(rid) if rid else None
        if not part:
            lead = sec.split('.')[0]
            part = f'us:cfr:{title}:{lead}' if f'us:cfr:{title}:{lead}' in self.parts else None
        return (printed, part, rid, subs(tail) or None, meth)

    def read(self, code):
        code = self.corrections.get(code, code)
        m = re.match('^\\s*(\\d+)\\s*([A-Z]?)\\s*:\\s*(\\S+)', code or '')
        if not m:
            return (None, None, None, 'unparsed', None, None, None, None, None)
        title, law, sec = (int(m.group(1)), m.group(2), m.group(3))
        if law == '' and re.match('^\\d+\\.\\d', sec):
            law = 'R'
        if law == '':
            return (*self.statute(title, sec), None, None, None, None, None)
        if law == 'R':
            return (None, None, None, None, *self.cfr(title, sec))
        return (None, None, None, 'other_law', None, None, None, None, None)

def main():
    con = connect_database(own(duck.ENFORCEMENT_DB))
    if os.path.exists(STAGE):
        os.remove(STAGE)
    st = connect_database(STAGE)
    stage(st)
    st.close()
    con.execute(f"attach '{STAGE}' as ls")
    fjc_cases(con, 'case_number_schemes')
    con.execute(f"create or replace table ls.hist as\n      select h.district, h.caseid, h.id crthisid, h.court lions_court, lower(h.district) || 'd' court, h.court_number,\n             try_strptime(h.filing_date, '%d-%b-%Y')::date filed\n      from ls.gs_court_hist h join ls.gs_case c using (district, caseid)\n      where c.class = 'R' and h.court in ('DC', 'MG') and h.caseid <> '' and try_strptime(h.filing_date, '%d-%b-%Y')::date >= '{FIRST}-01-01' ")
    con.execute("""create or replace table ls.matters as select district, caseid, any_value(court) court, min(filed) first_filed,
      bool_or(lions_court = 'DC') reached_district_court from ls.hist group by all""")
    log('matters', con.execute('select count(*) from ls.matters').fetchone()[0])
    con.execute('create or replace table ls.hist_def as select district, caseid, crthisid, count(distinct partid) n_def from ls.gs_part_court group by all')
    con.execute("""create or replace table ls.hist_stat as
      select district, caseid, crthisid, list_distinct(list(try_cast(regexp_extract(charge, '^\\s*(\\d+)\\s*:', 1) as int)::varchar || ':' ||
             try_cast(regexp_extract(charge, '^\\s*\\d+\\s*:\\s*0*(\\d+)', 1) as int)::varchar) filter (where regexp_matches(charge, '^\\s*\\d+\\s*:\\s*\\d'))) statutes
      from ls.gs_part_count group by all""")
    con.execute("""create or replace table ls.num as
      select h.*, regexp_extract(upper(h.court_number), '^\\s*(?:(\\d{1,2})\\s*:\\s*)?(\\d{2}|\\d{4})\\s*-?\\s*(CR|MJ|PO|MG|M|R|P)\\s*-?\\s*(\\d{1,6})',
             ['ofc', 'yy', 'tt', 'nn']) p from ls.hist h where regexp_matches(h.court_number, '\\d')""")
    con.execute("""create or replace table ls.num2 as
      select district, caseid, crthisid, lions_court, court, court_number, nullif(p.ofc, '') as ofc,
             case when length(p.yy) = 4 then try_cast(p.yy as int) when length(p.yy) = 2 then 2000 + try_cast(p.yy as int) end as y,
             case p.tt when 'CR' then 'cr' when 'R' then 'cr' when 'MJ' then 'mj' when 'M' then 'mj' when 'MG' then 'mj' when 'PO' then 'po' when 'P' then 'po' end as t,
             try_cast(p.nn as bigint) as n from ls.num""")
    con.execute("""create or replace table ls.cand_num as
      select k.district, k.caseid, k.crthisid, k.lions_court, c.case_id, k.court_number
      from ls.num2 k join cases c on c.court = k.court and c.case_type = k.t and c.docket_year = k.y and c.docket_number = k.n
       and (k.ofc is null or c.office in (k.ofc, '-'))""")
    con.execute("""create or replace table ls.cand_fjc as
      select h.district, h.caseid, h.crthisid, f.case_id,
             4 + 3 * (len(list_intersect(coalesce(s.statutes, []), f.statutes)) > 0)::int
               + 2 * (len(coalesce(s.statutes, [])) > 0 and list_sort(s.statutes) = list_sort(f.statutes))::int + (coalesce(d.n_def, 0) = f.n_def)::int score,
             len(list_intersect(coalesce(s.statutes, []), f.statutes)) overlap
      from ls.hist h join ls.fjc_cases f on f.court = h.court and f.filed = h.filed
      left join ls.hist_stat s using (district, caseid, crthisid) left join ls.hist_def d using (district, caseid, crthisid)
      where h.lions_court = 'DC' """)
    con.execute(f"create or replace table ls.cl as\n      select court_id court, regexp_extract(docket_number, '^(?:(\\d+):)?(\\d{{2}})-(po|mj|cr)-(\\d+)', ['ofc', 'yy', 'tt', 'nn']) p, try_cast(date_filed as date) filed\n      from read_csv('{CLD}', delim='\\t', header=true, quote='', escape='', all_varchar=true, compression='zstd')\n      where regexp_matches(docket_number, '^(\\d+:)?\\d{{2}}-(po|mj|cr)-\\d+') and try_cast(date_filed as date) >= '{FIRST}-01-01' ")
    con.execute("""create or replace table ls.cl_cases as
      select c.court || ':' || (case when n.\"mode\" = 'office' then coalesce(nullif(c.p.ofc, ''), '-') else '-' end) || ':' || (2000 + c.p.yy::int)::varchar
               || ':' || c.p.tt || ':' || printf('%05d', c.p.nn::bigint) case_id, c.p.tt case_type, c.court, min(c.filed) filed
      from ls.cl c left join case_number_schemes n on n.court = c.court and n.case_type = c.p.tt and n.docket_year = 2000 + c.p.yy::int group by all""")
    con.execute("""create or replace table ls.cand_cl as
      select h.district, h.caseid, h.crthisid, k.case_id from ls.hist h join ls.cl_cases k on k.court = h.court and k.filed = h.filed
       and ((h.lions_court = 'DC' and k.case_type = 'cr') or (h.lions_court = 'MG' and k.case_type in ('po', 'mj')))
      where k.case_id in (select case_id from cases)""")
    con.execute("""create or replace table ls.resolution as
      with nm as (select district, caseid, count(distinct case_id) n, min(case_id) case_id, min(court_number) printed,
                         bool_or(lions_court = 'DC') dc from ls.cand_num group by all),
           nm_dc as (select district, caseid, count(distinct case_id) n, min(case_id) case_id, min(court_number) printed from ls.cand_num
                     where lions_court = 'DC' group by all),
           fr as (select *, row_number() over (partition by district, caseid, crthisid order by score desc, case_id) rk,
                         lead(score) over (partition by district, caseid, crthisid order by score desc, case_id) s2 from ls.cand_fjc),
           fj as (select district, caseid, count(distinct case_id) filter (where rk = 1 and overlap > 0 and (s2 is null or score - s2 >= 3)) n_ok,
                         min(case_id) filter (where rk = 1 and overlap > 0 and (s2 is null or score - s2 >= 3)) case_id,
                         count(distinct case_id) n_cand from fr group by all),
           cl as (select district, caseid, crthisid, count(distinct case_id) n, min(case_id) case_id from ls.cand_cl group by all),
           clm as (select district, caseid, count(*) filter (where n = 1) n_unique_hist, count(distinct case_id) filter (where n = 1) n_unique_cases,
                          min(case_id) filter (where n = 1) case_id, sum(n) n_cand from cl group by all)
      select m.district, m.caseid, m.court, m.first_filed,
             case when coalesce(nd.n, 0) = 1 then nd.case_id when nd.n is null and nm.n = 1 then nm.case_id
                  when fj.n_ok = 1 then fj.case_id end as case_id,
             case when coalesce(nd.n, 0) = 1 or (nd.n is null and nm.n = 1) then 'lions_court_number'
                  when fj.n_ok = 1 then 'lions_fjc_match'
                  when coalesce(nm.n, 0) > 1 or coalesce(fj.n_cand, 0) > 1 then 'lions_several_candidates'
                  when coalesce(clm.n_cand, 0) > 0 then 'lions_possible_court_number_duplicate'
                  else 'lions_unmatched' end as method,
             coalesce(nd.printed, nm.printed) as printed
      from ls.matters m left join nm using (district, caseid) left join nm_dc nd using (district, caseid)
      left join fj using (district, caseid) left join clm using (district, caseid)""")
    by = dict(con.execute('select method, count(*) from ls.resolution group by 1 order by 2 desc').fetchall())
    log('matters by outcome', by)
    con.execute("""create or replace table ls.cand as
      with r as (select district, caseid, court from ls.resolution where case_id is null and method <> 'lions_unmatched')
      select distinct 'lions:' || r.court || ':' || r.caseid document_id, x.case_id, x.basis from r join (
        select district, caseid, case_id, 'printed_court_number' basis from ls.cand_num
        union all select district, caseid, case_id, 'fjc_same_court_day' from ls.cand_fjc
        union all select district, caseid, case_id, 'courtlistener_same_court_day' from ls.cand_cl) x using (district, caseid)""")
    con.execute('create or replace table ls.cand_n as select document_id, count(distinct case_id) n from ls.cand group by 1')
    con.execute('alter table document_cases add column if not exists n_candidates bigint')
    cites = Cites(con, lib.Ref())
    con.execute('begin transaction')
    con.execute(f"delete from charges where source_id = '{SRC}'")
    con.execute("delete from document_cases where document_id like 'lions:%'")
    con.execute("delete from documents where document_id like 'lions:%'")
    con.execute("insert into document_kinds select 'usao_matter', ?, 'lions' where not exists (select 1 from document_kinds where document_kind = 'usao_matter')", [SRC])
    con.execute("""insert into documents (document_id, document_kind, source_url, document_date, document_date_precision, court, court_level)
      select 'lions:' || court || ':' || caseid, 'usao_matter', 'https://www.justice.gov/usao/resources/foia-library/national-caseload-data/2025',
             first_filed, 'day', court, 'district' from ls.resolution""")
    con.execute("""insert into document_cases (document_id, case_id, docket_printed, method, confidence, n_candidates)
      select 'lions:' || r.court || ':' || r.caseid, r.case_id, r.printed, r.method,
             case r.method when 'lions_court_number' then 'high' when 'lions_fjc_match' then 'medium' end,
             case when r.case_id is null then coalesce(n.n, 0) end
      from ls.resolution r left join ls.cand_n n on n.document_id = 'lions:' || r.court || ':' || r.caseid""")
    con.execute('create or replace table unresolved_case_candidates (document_id varchar, case_id varchar, basis varchar)')
    con.execute(f'insert into unresolved_case_candidates select c.document_id, c.case_id, c.basis from ls.cand c\n      join ls.cand_n n using (document_id) where n.n <= {MAX_LISTED} order by 1, 2, 3')
    con.execute("""create or replace temp table lc as
      select p.district, p.caseid, p.partid, p.charge, max(p.category) category, max(p.sealed) sealed
      from ls.gs_part_count p semi join ls.matters m using (district, caseid)
      where p.charge not in ('', '*') group by all""")
    codes = [r[0] for r in con.execute('select distinct charge from lc').fetchall()]
    rows = [(code, *cites.read(code)) for code in codes]
    con.execute("""create or replace temp table code_cites (charge varchar, statute_printed varchar, statute_id varchar, statute_sub varchar,
      statute_method varchar, cfr_printed varchar, cfr_part_id varchar, cfr_section_id varchar, cfr_paragraph varchar, cfr_method varchar)""")
    con.executemany('insert into code_cites values (?,?,?,?,?,?,?,?,?,?)', rows)
    base = con.execute('select coalesce(max(charge_id), 0) from charges').fetchone()[0]
    con.execute(f"insert into charges by name\n      select {base} + row_number() over (order by m.court, lc.caseid, lc.partid, lc.charge) charge_id, 'document' subject_kind,\n             'lions:' || m.court || ':' || lc.caseid document_id, 'lions:' || m.court || ':' || lc.partid party_key, '{SRC}' source_id,\n             m.court || ':' || lc.caseid || ':' || lc.partid source_record_id, 'charged' stage,\n             row_number() over (partition by lc.district, lc.caseid, lc.partid order by lc.charge) seq,\n             k.statute_printed, k.statute_id, k.statute_sub, k.statute_method, k.cfr_printed, k.cfr_part_id, k.cfr_section_id, k.cfr_paragraph,\n             k.cfr_method, lc.charge charge_text, {'case lc.category ' + ' '.join((f"when '{a}' then '{b}'" for a, b in LEVEL.items())) + ' end'} offense_level,\n             m.first_filed charge_date, 'day' charge_date_precision, 'filed' charge_date_kind,\n             case when r.case_id is null then r.method end case_link_method\n      from lc join ls.matters m using (district, caseid) join ls.resolution r using (district, caseid) left join code_cites k using (charge)")
    presidio_rule(con, 'charges')
    n_ch = con.execute(f"select count(*) from charges where source_id = '{SRC}'").fetchone()[0]
    con.execute("delete from method_definitions where table_name in ('document_cases', 'charges') and (method like 'lions_%' or method in ('other_law', 'title_not_in_cfr'))")
    defs = [('document_cases', 'lions_court_number', 'LIONS matter: a court history prints a docket the index holds as exactly one case (release of the court number per the 2024 Vaughn Index); high confidence (justice_caseload.py)'), ('document_cases', 'lions_fjc_match', 'LIONS matter: a district-court history filed the same day in the same court as exactly one FJC case, sharing a U.S. Code section, with no second candidate within 3 points; medium confidence'), ('document_cases', 'lions_several_candidates', 'LIONS matter not tied to a case: two or more candidate cases (printed number in several offices, or tied FJC cases); candidates in unresolved_case_candidates'), ('document_cases', 'lions_possible_court_number_duplicate', 'LIONS matter not tied to a case: CourtListener dockets of that court and day are its only candidates, so it probably duplicates one of those court numbers (unresolved_case_candidates); one same-day docket is not enough to tie'), ('document_cases', 'lions_unmatched', 'LIONS matter not tied to a case: no candidate')]
    defs += [('charges', 'title_not_in_cfr', 'cfr_method of a LIONS charge whose CFR title does not exist (57 CFR 27.31): the printed cite is kept, no id')]
    defs += [('charges', 'other_law', 'statute_method of a LIONS charge under state, D.C. or territorial law (a letter after the title: S, D, T); no federal cite')]
    defs += [('charges', m, 'case_link_method of a LIONS charge whose matter is not tied to a case: ' + m.replace('lions_', '').replace('_', ' ')) for m in ('lions_several_candidates', 'lions_possible_court_number_duplicate', 'lions_unmatched')]
    cols = [r[0] for r in con.execute("select column_name from duckdb_columns() where database_name = current_database() and table_name = 'method_definitions' order by column_index").fetchall()]
    con.executemany(f'insert into method_definitions ({', '.join(cols[:3])}) values (?, ?, ?)', defs)
    con.execute('commit')
    stats = {'matters': sum(by.values()), 'matters_by_outcome': by, 'charge_rows': n_ch, 'charge_rows_by_level': dict(con.execute(f"select coalesce(offense_level, 'none'), count(*) from charges where source_id = '{SRC}' group by 1").fetchall()), 'cfr_charge_rows': con.execute(f"select count(*) from charges where source_id = '{SRC}' and cfr_printed is not null").fetchone()[0], 'candidates': dict(con.execute('select basis, count(*) from unresolved_case_candidates group by 1').fetchall())}
    con.execute('detach ls')
    con.close()
    os.remove(STAGE)
    os.makedirs(paths.LOAD_STATS, exist_ok=True)
    json.dump(stats, atomic_open(os.path.join(paths.LOAD_STATS, 'lions_load.json'), 'w'), indent=1)
    log(json.dumps(stats))
CITE_COLS = ('statute_printed', 'statute_id', 'statute_sub', 'statute_method', 'cfr_printed', 'cfr_part_id', 'cfr_section_id', 'cfr_paragraph', 'cfr_method')

def cites_only():
    con = connect_database(own(duck.ENFORCEMENT_DB))
    cites = Cites(con, lib.Ref())
    codes = [r[0] for r in con.execute(f"select distinct charge_text from charges where source_id = '{SRC}' and charge_text is not null").fetchall()]
    con.execute('create or replace temp table code_cites (charge varchar, ' + ', '.join((f'{c} varchar' for c in CITE_COLS)) + ')')
    con.executemany('insert into code_cites values (' + ','.join('?' * (len(CITE_COLS) + 1)) + ')', [(c, *cites.read(c)) for c in codes])
    con.execute(f"create or replace temp table _want as select c.charge_id, c.source_id, c.document_id, {', '.join((f'k.{x}' for x in CITE_COLS))}\n      from charges c join code_cites k on k.charge = c.charge_text where c.source_id = '{SRC}' ")
    presidio_rule(con, '_want')
    diff = ' or '.join((f'c.{x} is distinct from k.{x}' for x in CITE_COLS))
    n = con.execute(f'update charges c set {', '.join((f'{x} = k.{x}' for x in CITE_COLS))}, link_level = null, link_basis = null, rule_version_id = null\n      from _want k where c.charge_id = k.charge_id and ({diff})').fetchone()[0]
    by = con.execute(f"select cfr_method, count(*) from charges where source_id = '{SRC}' and cfr_method like 'presidio%' group by 1 order by 1").fetchall()
    con.close()
    log('LIONS codes read again', len(codes), '| charge rows changed', n, '| Presidio rule', by)
PRESIDIO = '^us:cfr:36:100[1-5]\\.'

def presidio_rule(con, table):
    rows = list(csv.DictReader(open(os.path.join(paths.CODE_MAPS, 'presidio_park_service_twins.csv'), newline='')))
    con.execute('create or replace temp table _ptwin (presidio varchar, park varchar)')
    con.executemany('insert into _ptwin values (?, ?)', [(r['presidio_cfr_section_id'], r['park_service_cfr_section_id'] or None) for r in rows])
    where = f"t.source_id = '{SRC}' and split_part(t.document_id, ':', 2) <> 'cand' and regexp_matches(t.cfr_section_id, '{PRESIDIO}')"
    con.execute(f"update {table} t set cfr_section_id = p.park, cfr_part_id = split_part(p.park, '.', 1),\n                     cfr_method = 'presidio_code_recoded_to_park_service'\n                   from _ptwin p where p.presidio = t.cfr_section_id and p.park is not null and {where}")
    con.execute(f"update {table} t set cfr_section_id = null, cfr_part_id = null, cfr_method = 'presidio_code_outside_district'\n                   where {where}")
if __name__ == '__main__':
    require_working_root()
    if '--cites' in sys.argv:
        cites_only()
    else:
        main()
