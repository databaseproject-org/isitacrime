"""Load federal court and sentencing counts from supplied tabulations."""


try:
    from us.build.atomic import atomic_open
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_open
import csv
from us.build.resources import connect, required_path
import json
import re
import sys
from pathlib import Path

import duckdb

from us.build.lib import ROOT, STORE, usc_id, write_table

STAGE = 'caseload_v1'
DATE = '2026-10-17'
FJC_FYS = range(2015, 2027)
USSC_FYS = range(2015, 2026)
csv.field_size_limit(10 ** 9)

GENERAL = {'21 U.S.C. 841', '18 U.S.C. 924', '21 U.S.C. 960', '21 U.S.C. 848', '21 U.S.C. 853', '21 U.S.C. 854', '21 U.S.C. 858',
           '21 U.S.C. 881', '21 U.S.C. 970', '18 U.S.C. 844', '18 U.S.C. 2257', '18 U.S.C. 2257A', '31 U.S.C. 5324'}


def rd(p):
    with open(p, encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def node(cite):
    return usc_id(cite)


def by_fy(s):
    out = {}
    for part in (s or '').split(';'):
        if ':' in part:
            y, n = part.split(':', 1)
            out[int(y)] = n
    return out


def registry():

    con = connect(':memory:')
    p = STORE / 'tables/nodes'
    rows = con.execute(f"""select id, label from read_parquet('{p}/*.parquet', union_by_name=true)
                           where kind = 'statute' and attrs like '%"penalty_provision%' and id like 'us:usc:%'""").fetchall()
    return {i: l for i, l in rows}


def main(outdir):
    reports = required_path('RC_CASELOAD_REPORTS')
    counts = required_path('RC_CASELOAD_COUNTS')
    outdir = Path(outdir)
    facts = []

    def add(n, field, value, src, kind, ev=''):
        if value in (None, ''):
            return
        facts.append({'jurisdiction': 'us', 'node': n, 'field': field, 'value': str(value), 'source': src, 'source_kind': kind,
                      'evidence': ev, 'date': DATE, 'stage': STAGE, 'chosen': True, 'status': '', 'role': 'value'})

    FJC = 'layer:fjc_idb'
    USSC = 'layer:ussc_individual'
    ev_f = 'FJC IDB cr96on, defendants filed FY2015 to Jun 2026, counted once per defendant, by U.S. Code section'
    ev_u = 'USSC individual datafile FY2015 to FY2025, offenders sentenced under the guidelines, any statute of conviction'


    for r in rd(reports / 'fjc_counts_by_section.csv'):
        n = node(r['usc_cite'])
        for k in ('charged', 'charged_lead', 'terminated', 'convicted', 'charged_petty', 'charged_misd', 'charged_felony',
                  'convicted_petty', 'convicted_misd', 'convicted_felony'):
            add(n, 'caseload.fjc.' + k, r[k], FJC, 'layer', ev_f)
        for y, v in by_fy(r['charged_by_fy']).items():
            add(n, f'caseload.fjc.charged.fy{y}', v, FJC, 'layer', ev_f)
        for y, v in by_fy(r['convicted_by_fy']).items():
            add(n, f'caseload.fjc.convicted.fy{y}', v, FJC, 'layer', ev_f)

    for r in rd(counts / 'fjc_sentences_by_provision.csv'):
        n = node(r['usc_cite'])
        e = ev_f + '; whole-case sentence of defendants convicted on this provision'
        add(n, 'caseload.fjc.filed_cr', int(float(r['filed_cr'])), FJC, 'layer', ev_f)
        add(n, 'caseload.fjc.filed_mj', int(float(r['filed_mj'])), FJC, 'layer', ev_f)
        for k in ('prison', 'probation_only', 'fine_only', 'no_sentence', 'sealed', 'unknown'):
            add(n, 'caseload.fjc.conv_' + k, int(float(r['conv_' + k])), FJC, 'layer', e)
        add(n, 'caseload.fjc.conv_sentence_total', int(float(r['convicted'])), FJC, 'layer',
            e + '; base differs slightly from caseload.fjc.convicted (this one reads the latest snapshot of each defendant)')

    u10 = {r['usc_section']: r for r in rd(reports / 'ussc_counts_by_section.csv')}
    for r in rd(counts / 'ussc_caseload_by_section.csv'):
        n = node(r['usc_cite'])
        add(n, 'caseload.ussc.offenders_any', r['offenders_any'], USSC, 'layer', ev_u)
        add(n, 'caseload.ussc.offenders_sole', r['offenders_sole'], USSC, 'layer', ev_u)
        for y in USSC_FYS:
            add(n, f'caseload.ussc.offenders.fy{y}', r[f'fy{y}'], USSC, 'layer', ev_u)
        for k in ('prison', 'probation_only', 'fine_only', 'other', 'unknown'):
            add(n, 'caseload.ussc.all_' + k, r['all_' + k], USSC, 'layer', ev_u)
            add(n, 'caseload.ussc.sole_' + k, r['sole_' + k], USSC, 'layer', ev_u)
        o = u10.get(r['usc_cite'])
        if o:
            add(n, 'caseload.ussc.any_prison_share', o['any_prison_share'], USSC, 'layer', ev_u)
            add(n, 'caseload.ussc.median_prison_months', o['median_prison_months_if_imprisoned'], USSC, 'layer', ev_u)
            add(n, 'caseload.ussc.mean_fine_if_fined', o['mean_fine_if_fined'], USSC, 'layer', ev_u)


    reg = registry()
    ranked = {r['usc_cite']: r for r in rd(required_path('RC_CASELOAD_PENALTY_RANKS'))}
    fj = {r['usc_cite']: r for r in rd(reports / 'fjc_penalty_join.csv')}
    us = {r['usc_cite']: r for r in rd(reports / 'ussc_penalty_join.csv')}
    fjs = {r['usc_cite']: r for r in rd(reports / 'fjc_counts_by_section.csv')}
    uss = {r['usc_cite']: r for r in rd(counts / 'ussc_caseload_by_section.csv')}
    reg_rows = []
    for nid, label in sorted(reg.items()):
        cite = label
        rk = ranked.get(cite, {})
        cls = rk.get('misdemeanor_felony', '')


        if cite in fj:
            ch, cv = int(fj[cite]['charged']), int(fj[cite]['convicted'])
        else:
            ch = int(fjs[cite]['charged']) if cite in fjs else 0
            cv = int(fjs[cite]['convicted']) if cite in fjs else 0
        if cite in us:
            su = int(us[cite]['offenders_any_statute'])
        else:
            su = int(uss[cite]['offenders_any']) if cite in uss else 0
        petty_class = bool(re.match(r'(misdemeanor \(Class [BC]\)|infraction)', cls))
        found = (ch or 0) > 0 or (su or 0) > 0
        if found:
            st = 'cases_found'
        elif petty_class:
            st = 'none_found_outside_scope'
        else:
            st = 'none_found_in_scope'
        notes = []
        if petty_class:
            notes.append('Class B or C misdemeanor or infraction: sentencing-commission data exclude these, and magistrate petty offenses are not in the court-system data')
        if cite in fj and fj[cite].get('parent_or_family_charged_context'):
            notes.append('cases are charged under a parent or related section: ' + fj[cite]['parent_or_family_charged_context'])
        if cite in GENERAL:
            notes.append('a general criminal statute: most of its cases are not about violating a regulation')
        if not cls:
            notes.append('not in the ranked penalty list')
        add(nid, 'caseload.status', st, 'pipeline:caseload_v1', 'pipeline')
        if notes:
            add(nid, 'caseload.scope_note', '; '.join(notes), 'pipeline:caseload_v1', 'pipeline')
        reg_rows.append({'node': nid, 'cite': cite, 'class': cls, 'fjc_charged': ch, 'fjc_convicted': cv, 'ussc_offenders': su,
                         'status': st})

    outdir.mkdir(parents=True, exist_ok=True)
    write_table(facts, 'facts', outdir / 'facts.parquet')
    srcs = [
        {'jurisdiction': 'us', 'id': 'layer:fjc_idb', 'kind': 'dataset', 'label': 'Federal Judicial Center, Integrated Database, criminal (cr96on)',
         'url': 'https://www.fjc.gov/research/idb', 'date': '2026-08-27',
         'sha256': 'a6dd344058c06f9114d4341787d3055707fd57753b42a7308932ed29a794ef1f', 'attrs': ''},
        {'jurisdiction': 'us', 'id': 'layer:ussc_individual', 'kind': 'dataset', 'label': 'U.S. Sentencing Commission, individual offender datafiles FY2015 to FY2025',
         'url': 'https://www.ussc.gov/research/datafiles/commission-datafiles', 'date': '2026-04-29', 'sha256': '', 'attrs': ''},
    ]
    write_table(srcs, 'sources', outdir / 'sources__caseload.parquet')
    with atomic_open(outdir / 'caseload_registry.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(reg_rows[0]))
        w.writeheader()
        w.writerows(reg_rows)
    info = {'facts': len(facts), 'nodes': len({x['node'] for x in facts}), 'registry': len(reg_rows)}
    json.dump(info, atomic_open(outdir / 'build_info.json', 'w'))
    print(info)


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else required_path('RC_STAGING') / 'caseload')
