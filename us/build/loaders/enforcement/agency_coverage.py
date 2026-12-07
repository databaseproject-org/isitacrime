"""Build agency coverage and enforcement path tables from the enforcement and rules databases."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, connect_database, require_working_root
import argparse
import collections
import csv
import os
import shutil
import sys
from pathlib import Path
import duckdb
ROOT = str(working_root())
from us.build.loaders.enforcement import database as duck
from us.build.loaders.enforcement import paths as paths
from us.build.loaders.enforcement import penalty_links as pl
RULES = os.environ.get('RC_RULES_DB') or duck.RULES_DB
READ_PLAN = Path(os.environ.get('RC_READ_PLAN_DIR') or paths.READ_PLAN)
FLOOR_GB = float(os.environ.get('RC_FREE_FLOOR_GB', '8'))
TIERS = [
    'no_violation_found',
    'inspection_finding',
    'warning',
    'administrative_order',
    'administrative_penalty',
    'civil_judicial',
    'criminal',
    'exclusion_debarment',
    'other',
]
NOREG, NORULE = ('(no penalty section reaches these sections)', '(actions linked to no penalty section)')

def guard():
    f = shutil.disk_usage(ROOT).free / 2 ** 30
    if f < FLOOR_GB:
        sys.exit('STOP: free space %.1f GB under the %.0f GB floor (RC_FREE_FLOOR_GB)' % (f, FLOOR_GB))

def yr(col):
    return f'case when year({col}) between 1950 and 2026 then cast(year({col}) as integer) end'

def top(counter, n):
    return sorted(counter.items(), key=lambda kv: (-kv[1], str(kv[0])))[:n]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--db', default=pl.env_db() or duck.ENFORCEMENT_DB)
    a = ap.parse_args()
    guard()
    c = connect_database(a.db, config={'threads': int(os.environ.get('RC_THREADS', '4'))})
    c.execute(f"attach '{duck.REFERENCE_DB}' as federal_reference (read_only)")
    c.execute(f"attach '{RULES}' as federal_rules (read_only)")
    rb = c.execute('select max(build_number) from federal_rules.build_log').fetchone()[0]
    ag = {r[0]: r for r in c.execute('select agency_id, agency_name, mission_category, rollup_group, org_type from federal_reference.agencies').fetchall()}
    c.execute("""create or replace temp table sec as select sa.cfr_node_id node, sa.agency_id from federal_rules.section_agencies sa
                 join federal_rules.nodes n on n.id = sa.cfr_node_id and n.kind = 'cfr_section'""")
    REGIMES = """select r.cfr_section_id, sa.agency_id, r.penalty_statute_id as regime_statute_id, p.cite as regime_cite, arg_min(r.reach_status, case r.reach_status when 'settled' then 1 when 'unsettled' then 2 when 'disputed' then 3 else 4 end) as reach_status
                  from rule_penalty_sections r join {R}.section_agencies sa on sa.cfr_node_id = r.cfr_section_id
                  join {R}.nodes n on n.id = sa.cfr_node_id and n.kind = 'cfr_section'
                  join {R}.penalty_sections p on p.statute_id = r.penalty_statute_id group by 1, 2, 3, 4"""
    for old in ('section_penalty_regime', 'section_penalty_regimes'):
        if c.execute(f"select count(*) from duckdb_tables() where database_name = current_database() and table_name = '{old}'").fetchone()[0]:
            c.execute(f'drop table {old}')
    c.execute('drop view if exists section_penalty_regime')
    c.execute('create or replace view section_penalty_regimes as ' + REGIMES.replace('{R}', 'federal_rules'))
    c.execute('create or replace temp table section_penalty_regime as select cfr_section_id node, agency_id, regime_statute_id regime, regime_cite, reach_status from (' + REGIMES.replace('{R}', 'federal_rules') + ')')
    per = {(agid, k): dict(n=n, settled=st, unsettled=un, display=disp) for agid, k, disp, n, st, un in c.execute("""
        select agency_id, regime, regime_cite, count(*), count(*) filter (where reach_status = 'settled'), count(*) filter (where reach_status = 'unsettled')
        from section_penalty_regime group by 1, 2, 3""").fetchall()}
    noreg = dict(c.execute('select agency_id, count(*) from sec where node not in (select node from section_penalty_regime) group by 1').fetchall())
    sections = dict(c.execute('select agency_id, count(*) from sec group by 1').fetchall())
    reached = dict(c.execute('select agency_id, count(distinct node) from section_penalty_regime group by 1').fetchall())
    print('sections with a regime:', c.execute('select count(distinct node) from section_penalty_regime').fetchone()[0], 'regime rows', len(per), flush=True)
    guard()
    c.execute("""create or replace temp table ar as
                 select distinct ch.action_id, cs.statute_id regime from charges ch join charge_statutes cs on cs.charge_id = ch.charge_id
                 where ch.action_id is not null and cs.role in ('penalty', 'regulation')""")
    print('action-regime pairs:', c.execute('select count(*) from ar').fetchone()[0], flush=True)
    prac = collections.defaultdict(lambda: dict(t=collections.Counter(), src=collections.Counter(), y0=9999, y1=0))
    for eag, reg, tier, src, n, y0, y1 in c.execute(f"select a.agency_id, ar.regime, coalesce(a.enforcement_tier, 'other'), a.source_id, count(*),\n            min({yr('a.opened_date')}), max({yr('a.opened_date')}) from ar join tiered_agency_actions a on a.action_id = ar.action_id group by 1, 2, 3, 4").fetchall():
        e = prac[eag, reg]
        e['t'][tier] += n
        e['src'][src] += n
        if y0:
            e['y0'] = min(e['y0'], y0)
        if y1:
            e['y1'] = max(e['y1'], y1)
    court_docs = collections.defaultdict(lambda: dict(t=collections.Counter(), src=collections.Counter()))
    for ag_, reg_, tier_, srcname, n_ in c.execute("""select sr.agency_id, sr.regime, coalesce(d.enforcement_tier, 'other'), ch.source_id, count(distinct ch.document_id)
            from charges ch join section_penalty_regime sr on sr.node = ch.cfr_section_id join tiered_documents d on d.document_id = ch.document_id
            where ch.document_id is not null group by 1, 2, 3, 4""").fetchall():
        court_docs[ag_, reg_]['t'][tier_] += n_
        court_docs[ag_, reg_]['src'][srcname] += n_
    other = collections.defaultdict(lambda: dict(t=collections.Counter(), src=collections.Counter(), y0=9999, y1=0))
    for eag, tier, src, n, y0, y1 in c.execute(f"select a.agency_id, coalesce(a.enforcement_tier, 'other'), a.source_id, count(*), min({yr('a.opened_date')}), max({yr('a.opened_date')})\n            from tiered_agency_actions a anti join (select distinct action_id from ar) x on x.action_id = a.action_id group by 1, 2, 3").fetchall():
        e = other[eag]
        e['t'][tier] += n
        e['src'][src] += n
        if y0:
            e['y0'] = min(e['y0'], y0)
        if y1:
            e['y1'] = max(e['y1'], y1)
    cite = dict(c.execute('select statute_id, cite from federal_rules.penalty_sections').fetchall())
    keys = set(per) | set(prac) | set(court_docs) | {(k, NOREG) for k in noreg} | {(k, NORULE) for k in other}
    out = []
    for agid, k in sorted(keys, key=lambda t: (ag[t[0]][1] or t[0] if t[0] in ag else str(t[0]), t[1])):
        if agid is None:
            continue
        e = per.get((agid, k)) if k not in (NOREG, NORULE) else None
        pr = other[agid] if k == NORULE else prac.get((agid, k))
        cd = court_docs.get((agid, k))
        kind = 'no_statute' if k == NOREG else 'no_rule' if k == NORULE else 'regime'
        t = pr['t'] if pr else collections.Counter()
        prac_txt = ''
        prac_txt = []
        if pr and sum(t.values()):
            prac_txt = ['%s %s' % (x, format(t[x], ',')) for x in TIERS if t[x]] + ['%s to %s' % (pr['y0'] if pr['y0'] < 9999 else 'n/a', pr['y1'] or 'n/a')]
        ct = cd['t'] if cd else collections.Counter()
        if cd and sum(ct.values()):
            prac_txt.append('court documents citing its rules: criminal %s, civil %s, other %s' % (format(ct['criminal'], ','), format(ct['civil_judicial'], ','), format(sum((v for x, v in ct.items() if x not in ('criminal', 'civil_judicial'))), ',')))
        if e:
            src_txt = "on paper: %d CFR sections of the agency reached by this penalty section's regulation targets (%d settled, %d unsettled)" % (e['n'], e['settled'], e['unsettled'])
        elif k == NOREG:
            src_txt = "on paper: %d CFR sections of the agency that no penalty section's regulation target reaches" % noreg[agid]
        else:
            src_txt = ''
        if pr:
            src_txt += ('; ' if src_txt else '') + 'in practice: actions of the agency with a charge linked to the penalty section '
        out.append(dict(agency_id=agid, regime=e['display'] if e else cite.get(k, k), regime_statute_id=k if kind == 'regime' else None, path='criminal' if kind == 'regime' else None, summary_label='criminal (penalty map)' if kind == 'regime' else 'other', used_in_practice=prac_txt or None, source_note=src_txt or None, n_paper_sections=e['n'] if e else noreg[agid] if k == NOREG else 0, n_paper_sections_settled=e['settled'] if e else 0, n_paper_sections_unsettled=e['unsettled'] if e else 0, practice_sources=['%s %s' % (s, format(n, ',')) for s, n in (top(pr['src'], 5) if pr else [])] or None, practice_first_year=pr['y0'] if pr and pr['y0'] < 9999 else None, practice_last_year=pr['y1'] if pr and pr['y1'] else None, n_court_documents_criminal=ct['criminal'], n_court_documents_civil_judicial=ct['civil_judicial'], n_court_documents_other=sum((v for x, v in ct.items() if x not in ('criminal', 'civil_judicial'))), court_sources=['%s %s' % (s, format(n, ',')) for s, n in (top(cd['src'], 4) if cd else [])] or None, **{'n_' + x: t[x] for x in TIERS}, row_kind=kind))
    cols = list(out[0])
    c.execute('drop table if exists agency_enforcement_path')
    types = {k: 'integer' for k in cols if k.startswith('n_') or k in ('practice_first_year', 'practice_last_year')}
    types.update(used_in_practice='varchar[]', practice_sources='varchar[]', court_sources='varchar[]')
    c.execute('create or replace table agency_enforcement_paths(path_id integer primary key, ' + ', '.join((f'{k} {types.get(k, 'varchar')}' for k in cols)) + ')')
    c.executemany(f'insert into agency_enforcement_paths values ({','.join('?' * (len(cols) + 1))})', [(i + 1, *r.values()) for i, r in enumerate(out)])
    print('path rows', len(out), collections.Counter((r['row_kind'] for r in out)), flush=True)
    reg = c.execute('select source_id, agency_id, status, n_actions_loaded, agency_id_role from sources where agency_id is not null').fetchall()
    own = collections.defaultdict(list)
    for sid, agid, st, n, role in reg:
        if role == 'enforcing' and st in ('loaded', 'partial', 'complete') and ((n or 0) > 0):
            own[agid].append((sid, st, n))
    cited, court = (collections.defaultdict(collections.Counter), collections.Counter())
    for srcname, node_ag, kind_, n in c.execute('select ch.source_id, s.agency_id, ch.subject_kind, count(*) from charges ch join sec s on s.node = ch.cfr_section_id group by 1, 2, 3').fetchall():
        if kind_ == 'agency_action':
            cited[node_ag][srcname] += n
        else:
            court[node_ag] += n
    docs = collections.Counter((r[0] for r in c.execute("select k.agency_id from document_agencies d join document_agency_codes k using (code) where k.level = 'agency'").fetchall()))
    cov_rows = []
    for i, (_, name, kind, group, org_type) in sorted(ag.items()):
        o, ci = (own.get(i, []), cited.get(i, collections.Counter()))
        if o:
            cov, basis = ('agency data', 'own source')
        elif sum(ci.values()):
            cov, basis = ('agency data', "another agency's actions cite its rules")
        elif court.get(i) or docs.get(i):
            cov, basis = ('court only', 'court-sourced rows cite its rules or name it as investigating agency')
        else:
            cov, basis = ('none', None)
        cov_rows.append((i, name, kind, group, org_type, sections.get(i, 0), reached.get(i, 0), cov, basis, ['%s (%s, %s)' % (s, st, format(n, ',')) for s, st, n in o] or None, sum((n for _, _, n in o)), sum(ci.values()), ['%s %s' % (s, format(n, ',')) for s, n in top(ci, 6)] or None, court.get(i, 0), docs.get(i, 0)))
    c.execute('drop table if exists agency_coverage')
    c.execute("""create or replace table agency_coverages(agency_id varchar primary key, n_sections integer, n_sections_reached integer, coverage varchar,
                 coverage_basis varchar, own_sources varchar[], n_own_actions bigint, n_agency_source_charges_citing_its_rules bigint,
                 enforcing_sources_citing_its_rules varchar[], n_court_charges_citing_its_rules bigint, n_doj_releases_naming_it bigint)""")
    c.executemany('insert into agency_coverages values (' + ','.join('?' * 11) + ')', [(r[0],) + tuple(r[5:]) for r in cov_rows])
    print('coverage', collections.Counter((r[7] for r in cov_rows)), flush=True)
    pops = {'all agencies': lambda r: True, 'with sections': lambda r: r[5] > 0, 'with sections a penalty section reaches': lambda r: r[6] > 0}
    roll = []
    for dim, idx in (('department', 3), ('kind', 2), ('all', None)):
        for pop, fn in pops.items():
            g = collections.defaultdict(lambda: dict(n=0, a=0, c=0, z=0, p=0, pa=0, pc=0, pz=0))
            for r in cov_rows:
                if not fn(r):
                    continue
                e = g['all agencies' if idx is None else r[idx] or '(none recorded)']
                key = {'agency data': 'a', 'court only': 'c', 'none': 'z'}[r[7]]
                e['n'] += 1
                e['p'] += r[6]
                e[key] += 1
                e['p' + key] += r[6]
            for lab, e in sorted(g.items()):
                roll.append((dim, lab, pop, e['n'], e['a'], e['c'], e['z'], e['p'], e['pa'], e['pc'], e['pz'], round(e['a'] / e['n'], 4) if e['n'] else None, round(e['pa'] / e['p'], 4) if e['p'] else None))
    c.execute('drop table if exists agency_coverage_rollup')
    c.execute("""create or replace table agency_coverage_rollups(dimension varchar, label varchar, population varchar, n_agencies integer, n_agency_data integer,
                 n_court_only integer, n_none integer, n_sections_reached integer, n_sections_reached_agency_data integer, n_sections_reached_court_only integer,
                 n_sections_reached_none integer, share_agencies_agency_data double, share_sections_reached_agency_data double)""")
    c.executemany('insert into agency_coverage_rollups values (' + ','.join('?' * 13) + ')', roll)
    c.commit()
    READ_PLAN.mkdir(parents=True, exist_ok=True)
    for name, sql in (('coverage_by_agency.csv', 'select c.*, g.agency_name from agency_coverages c left join federal_reference.agencies g using (agency_id) order by n_sections_reached desc, agency_name'), ('coverage_rollup.csv', 'select * from agency_coverage_rollups order by dimension, population, n_agencies desc'), ('path_skeleton.csv', 'select * from agency_enforcement_paths order by agency_id, regime')):
        cur = c.execute(sql)
        tmp = READ_PLAN / (name + '.part')
        with open(tmp, 'w', newline='') as fh:
            w = csv.writer(fh)
            w.writerow([x[0] for x in cur.description])
            w.writerows(cur.fetchall())
        os.replace(tmp, READ_PLAN / name)
    c.close()
    print('done', flush=True)
if __name__ == '__main__':
    require_working_root()
    main()
