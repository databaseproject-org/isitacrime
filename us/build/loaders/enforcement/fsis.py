"""Load food safety enforcement records from Food Safety and Inspection Service quarterly reports."""
from pathlib import Path
from us.build.loaders.enforcement import paths
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
import os as _os
_RC_ROOT = str(working_root())
import os
import sys
import json
import re
import csv
import collections
from us.build.loaders.enforcement import common as lib
from us.build.loaders.enforcement import cites as C
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/'
RAW = ROOT + 'raw/fsis_qer/'
TAG = 'agency:fsis_qer'
AS_OF = '2026-10-26'
INS = lib.INSERT_CHARGES
BASIS_CODE = {'ssop': 'SSOP', 'haccp': 'HACCP', 'sps': 'SPS', 'inh': 'INH', 'int': 'INT', 'other': 'Other'}

def basis_map_rows(ref):

    def has(sec):
        i = f'us:cfr:9:{sec}'
        return 'yes' if i in ref.cfr_ids and i not in ref.cfr_stubs else 'no'
    rows = [('SSOP', "Sanitation Standard Operating Procedures (the report's abbreviation key)", '9 CFR Part 416 (the SSOP sections 416.11 to 416.17)', 'part', 'part_only', '9 CFR 500.3(a)(3) names 416.11-416.12 (no written SSOP) and 500.4(b) names 416.13 through 416.16 (SSOP not implemented or maintained); 416.17 is FSIS verification', ', '.join((f'416.{n}={has('416.' + str(n))}' for n in range(11, 18)))), ('SPS', 'Sanitation performance standards', '9 CFR Part 416 (the sanitation performance standard sections 416.1 to 416.6)', 'part', 'part_only', '9 CFR 500.4(c) names 416.2-416.8 (sanitary conditions, multiple or recurring noncompliances); 500.3(a)(4) covers insanitary conditions that would adulterate product; 416.1 is the general standard', ', '.join((f'416.{n}={has('416.' + str(n))}' for n in range(1, 7)))), ('HACCP', 'Hazard Analysis and Critical Control Point', '9 CFR Part 417', 'part', 'part_only', '9 CFR 500.3(a)(2) names 417.2 (no HACCP plan) and 500.4(a) names 417.6 (inadequate HACCP system)', ', '.join((f'417.{n}={has('417.' + str(n))}' for n in range(1, 9)))), ('INH', 'Inhumane treatment or slaughter', '9 CFR 500.3 (section level; paragraph (b) is the one that names it)', 'section', 'exact', '9 CFR 500.3(b): FSIS may impose a suspension without prior notification because the establishment is handling or slaughtering animals inhumanely. 500.4 does not name it', f'500.3={has('500.3')}'), ('INT', 'Interference or assault', '9 CFR 500.3 (section level; paragraph (a)(6) is the one that names it)', 'section', 'exact', '9 CFR 500.3(a)(6): an operator, officer, employee or agent assaulted, threatened, intimidated or interfered with an FSIS employee. 500.4 does not name it', f'500.3={has('500.3')}'), ('Other', 'Other basis (a note in the report says what)', 'none from the code; explicit CFR cites inside the note are loaded as separate rows', 'text', 'basis_code', 'free text, for example 9 CFR 418.2 (notification of adulterated product in commerce) or a withholding action under 9 CFR 500.8', '')]
    return rows

def main():
    recs = [json.loads(l) for l in open(RAW + 'parsed_actions.jsonl')]
    con = lib.found()
    con.execute('pragma synchronous=off')
    ref = lib.Ref()
    st = collections.Counter()
    con.execute('delete from charge_paragraph where charge_id in (select charge_id from charge where source=?)', (TAG,))
    con.execute('delete from charge where source=?', (TAG,))
    con.execute("delete from agency_action where action_id like 'fsis:%'")
    for t in ('fsis_admin_action', 'fsis_notice', 'fsis_court_action', 'fsis_report_fact', 'report_check_fsis_report_totals', 'fsis_basis_code_map'):
        con.execute(f'drop table if exists {t}')
    con.execute("""create table fsis_admin_action(action_id text primary key, est_no text, location text, size text, noie text, deferral text, susp_effect text, susp_abeyance text, closure_low text,
        closure_loi text, basis_marks text, report_note text, first_report text, last_report text, n_reports integer, report_table integer)""")
    con.execute('create table fsis_notice(action_id text primary key, table_no text, firm text, city text, state text, notice_date text, first_report text, last_report text, n_reports integer)')
    con.execute('create table fsis_court_action(action_id text primary key, table_no text, firm text, location text, summary text, dates_json text, first_report text, last_report text, n_reports integer)')
    con.execute('create table fsis_report_fact(report_file text, fiscal_year integer, quarter integer, page integer, table_no text, table_title text, row_label text, col_label text, value_text text, value_num real)')
    con.execute('create table fsis_basis_code_map(basis_code text, meaning text, charge_level text, level text, cfr_method text, evidence_in_rules_of_practice text, sections_in_store text)')
    acts, kinds, charges = ([], [], [])
    proh = {}
    seen = set()
    for d in recs:
        aid = d['action_id']
        if aid in seen:
            st['duplicate_action_id'] += 1
            continue
        seen.add(aid)
        ind = lib.respondent_is_individual(d.get('respondent'))
        st['respondent_is_individual_' + ind] += 1
        acts.append((aid, d['agency'], d['dataset'], str(d['native_id']), d.get('action_type'), {'no': 'organization', 'yes': 'individual', 'unknown': 'unknown'}[ind], d.get('respondent'), d.get('state'), None, None, None, None, d.get('date'), d.get('closed_date'), None, d.get('penalty_assessed_hint') or d.get('penalty_assessed'), d.get('penalty_paid'), d.get('url'), AS_OF, ind))
        kinds.append((aid, d['kind'], 'fsis_qer'))
        st['kind_' + d['kind']] += 1
        det = d.get('detail') or {}
        if aid.startswith('fsis:admin_action:'):
            con.execute('insert into fsis_admin_action values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (aid, det['est_no'], det['location'], det['size'], det['noie'], det['deferral'], det['susp_effect'], det['susp_abeyance'], det['low'], det['loi'], det['basis'], det['notes'], det['first_report'], det['last_report'], det['n_reports'], det['table']))
        elif aid.startswith(('fsis:pan:', 'fsis:now:')):
            con.execute('insert into fsis_notice values (?,?,?,?,?,?,?,?,?)', (aid, det['table'], d['respondent'], det['city'], d['state'], d['date'], det['first_report'], det['last_report'], det['n_reports']))
        else:
            con.execute('insert into fsis_court_action values (?,?,?,?,?,?,?,?,?)', (aid, det['table'], d['respondent'], det['location'], det['summary'], json.dumps(det['dates']), det['first_report'], det['last_report'], det['n_reports']))
        cs = d.get('cites') or []
        bs = d.get('bases') or []
        ts = d.get('charge_texts') or []
        items = list(zip(cs, bs, ts)) if cs else []
        if not items:
            items = [(None, 'none', ts[0] if ts else 'No basis marked in the report')]
        seq = 0
        for raw, basis, text in items:
            seq += 1
            sid = ssub = sm = craw = cpart = rid = cpar = cm = pid = pm = sraw = None
            if basis in ('ssop', 'sps', 'haccp'):
                sraw, sm = (BASIS_CODE[basis], 'basis_code')
                part = '416' if basis in ('ssop', 'sps') else '417'
                craw, cpart, cm = (f'9 CFR Part {part}', f'9 CFR Part {part}', 'part_only')
                st['basis_' + basis] += 1
            elif basis in ('inh', 'int'):
                sraw, sm = (BASIS_CODE[basis], 'basis_code')
                rid, cm = ref.cfr('9', '500.3')
                craw, cpart = ('9 CFR 500.3', '9 CFR Part 500')
                if cm in C.LINKED_CFR:
                    k = (rid, None)
                    if k not in proh:
                        proh[k] = ref.prohibition(rid, None)[:2]
                    pid, pm = proh[k]
                st['basis_' + basis] += 1
            elif basis == 'other':
                sraw, sm = ('Other', 'basis_code')
                st['basis_other'] += 1
            elif basis == 'act_level':
                sraw, sm = (raw, 'act_level')
                st['act_level'] += 1
            elif basis in ('note_cite', 'summary_cite'):
                found = C.find(raw)
                if found and found[0]['kind'] == 'cfr':
                    c = C.resolve(found[0], ref)
                    craw, cpart, rid, cpar, cm = (c['raw'], f'{int(c['title'])} CFR Part {c['part']}', c['id'], c['para'], c['method'])
                    if cm in C.LINKED_CFR:
                        k = (rid, cpar)
                        if k not in proh:
                            proh[k] = ref.prohibition(rid, cpar)[:2]
                        pid, pm = proh[k]
                    st['text_cite_cfr_' + cm] += 1
                elif found and found[0]['kind'] == 'cfr_part':
                    c = found[0]
                    craw, cpart, cm = (c['raw'], f'{int(c['title'])} CFR Part {c['part']}', 'part_only')
                    st['text_cite_cfr_part_only'] += 1
                elif found and found[0]['kind'] == 'usc':
                    c = C.resolve(found[0], ref)
                    sraw, sid, ssub, sm = (c['raw'], c['id'], c['sub'], c['method'])
                    st['text_cite_usc_' + sm] += 1
                else:
                    sraw, sm = (raw, 'other_body_rule')
            else:
                sm = 'no_cite'
                st['no_cite'] += 1
            charges.append(('agency_action', None, aid, None, None, TAG, aid if len(items) == 1 else f'{aid}#{seq}', 'cited', seq, sraw, sid, ssub, sm, craw, cpart, rid, cpar, cm, text, None, d.get('charge_disposition'), d.get('charge_disposition_code'), None, None, None, None, d.get('date'), 'action_date'))
            st['charge_rows'] += 1
    con.executemany(lib.INSERT_ACTIONS, acts)
    lib.set_action_kinds(con, kinds)
    con.executemany(INS, charges)
    facts = [json.loads(l) for l in open(RAW + 'facts.jsonl')]
    if os.environ.get('RC_FSIS_EARLY', '1') != '0' and os.path.exists(RAW + 'early/facts.jsonl'):
        facts += [json.loads(l) for l in open(RAW + 'early/facts.jsonl')]
    con.executemany('insert into fsis_report_fact values (?,?,?,?,?,?,?,?,?,?)', [(f['file'], f['fy'], f['q'], f['page'], f['table'], f['title'], f['row_label'], f['col_label'], f['value_text'], f['value_num']) for f in facts])
    st['fact_rows'] = len(facts)
    tie = list(csv.DictReader(open(RAW + 'admin_tie.csv')))
    qn = {1: 'First Quarter', 2: 'Second Quarter', 3: 'Third Quarter', 4: 'Fourth Quarter'}
    lists = [json.loads(l) for l in open(RAW + 'lists_rows.jsonl')]
    lc = collections.Counter(((r['file'], r['table']) for r in lists))
    con.execute("""create table report_check_fsis_report_totals(report_file text, fiscal_year integer, quarter integer, admin_table_rows_parsed integer, admin_establishment_entries integer, table7_total_establishments integer,
        notices_of_warning_parsed integer, table20a_total_this_quarter integer, prohibited_notices_parsed integer, table6a_total_this_quarter integer)""")
    for t in tie:
        fn, q = (t['file'], int(t['quarter']))

        def tot(tb):
            r = con.execute("select value_num from fsis_report_fact where report_file=? and table_no=? and upper(trim(row_label)) like 'TOTAL%' and col_label like ? and value_num is not null limit 1", (fn, tb, f'%{qn[q]}%')).fetchone()
            return int(r[0]) if r else None
        con.execute('insert into report_check_fsis_report_totals values (?,?,?,?,?,?,?,?,?,?)', (fn, int(t['fy']), q, int(t['table_rows_parsed']), int(t['establishment_entries_parsed']), int(t['table7_total_establishments']) if t['table7_total_establishments'] else None, lc.get((fn, '20b'), 0), tot('20a'), lc.get((fn, '6b'), 0), tot('6a')))
    lib.move_check_to_out(con, 'report_check_fsis_report_totals')
    rows = basis_map_rows(ref)
    con.executemany('insert into fsis_basis_code_map values (?,?,?,?,?,?,?)', rows)
    with open(str(Path(paths.DOCS) / 'code_maps' / 'fsis_basis_code_map.csv'), 'w', newline='') as fh:
        w = csv.writer(fh)
        w.writerow([
            'basis_code',
            'meaning',
            'charge_level',
            'level',
            'cfr_method',
            'evidence_in_rules_of_practice (store text of 9 CFR 500.3 and 500.4)',
            'sections_in_store (yes = node with text)',
        ])
        w.writerows(rows)
    con.commit()
    q = lambda s: con.execute(s, (TAG,)).fetchone()[0]
    LK = "('exact','suffix_trimmed','letter_trimmed')"
    st = dict(st)
    st['actions'] = len(acts)
    st['charge_rows_linked_to_cfr_section_with_text'] = q(f'select count(*) from charge where source=? and cfr_method in {LK}')
    st['charge_rows_part_only'] = q("select count(*) from charge where source=? and cfr_method='part_only'")
    st['charge_rows_linked_to_statute_in_store'] = q("select count(*) from charge where source=? and statute_method in ('exact','paragraph_only_in_store','prefix_subsection')")
    st['actions_with_any_link'] = q(f"select count(distinct action_id) from charge where source=? and (cfr_method in {LK} or statute_method in ('exact','paragraph_only_in_store','prefix_subsection'))")
    json.dump(st, open(ROOT + 'work/load_stats/fsis_qer_load.json', 'w'), indent=1)
    print(json.dumps(st, indent=1))
if __name__ == '__main__':
    require_working_root()
    main()
