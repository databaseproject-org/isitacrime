"""Build the source register and calculate coverage from the enforcement database."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
from us.build.atomic import atomic_open, atomic_write_text
import os as _os
_RC_ROOT = str(working_root())
import duckdb
import os as _os
import sys as _sys
from us.build.loaders.enforcement import database as duck
import argparse
import csv
import datetime
import os
import sys
import time
from pathlib import Path
HERE = Path(__file__).resolve().parent
from us.build.loaders.enforcement.source_catalog import SEED
ACTION_LIKE = {r['source_id']: r['action_like'] for r in SEED if r.get('action_like')}
SEED_GAPS = {r['source_id']: r['gaps'] for r in SEED if r.get('gaps')}
COLS = [
    'source_id',
    'agency_or_court',
    'what_it_is',
    'access_route',
    'access_url',
    'date_pulled',
    'period_first',
    'period_last',
    'actions_loaded',
    'charges_loaded',
    'link_cfr_pct',
    'link_statute_pct',
    'link_paragraph_pct',
    'enforcement_kind',
    'status',
    'gaps_left',
    'why',
    'deeper_route',
    'deeper_how',
    'scope_note_path',
    'db_charge_source',
    'db_source_label',
    'counts_refreshed',
    'agency_id',
    'agency_id_role',
]
EXTRA_CHARGE_SOURCES = {'nrc': ['agency:nrc_adams_search']}
CFR_OK = ('exact', 'suffix_trimmed', 'letter_trimmed', 'exact_tail_dropped')
DOCUMENT_SOURCES = {'eousa_lions': 'usao_matter'}
STAT_OK = ('exact', 'prefix_subsection', 'mine_act_section_to_usc:exact')

def pct(a, b):
    return round(100.0 * a / b, 1) if b else None

def iso(v):
    return v if v and len(v) >= 4 and v[:4].isdigit() else None

def refresh(con):
    now = time.strftime('%Y-%m-%d %H:%M')
    q = ','.join('?' * len(CFR_OK))
    s = ','.join('?' * len(STAT_OK))
    agg = {}
    for src, n, ncfr, lcfr, nst, lst, npar in con.execute(f'select source, count(*), sum(cfr_raw is not null), sum(cfr_method in ({q})), sum(statute_raw is not null), sum(statute_method in ({s})), sum(cfr_paragraph is not null or statute_sub is not null)\n                from charge group by source', CFR_OK + STAT_OK):
        agg[src] = [n, ncfr or 0, lcfr or 0, nst or 0, lst or 0, npar or 0]
    par = dict(con.execute('select c.source, count(distinct p.charge_id) from charge_paragraph p join charge c using(charge_id) group by 1').fetchall())
    act = {a: (n, o1, o2, c1, c2) for a, n, o1, o2, c1, c2 in con.execute("select source_label, count(*), min(nullif(opened_date,'')), max(nullif(opened_date,'')), min(nullif(closed_date,'')), max(nullif(closed_date,'')) from agency_action group by 1")}
    for sid, cs, ag, cases in con.execute('select source_id, db_charge_source, db_source_label, (select 1) from source_register').fetchall():
        a = agg.get(cs) if cs else None
        if a and sid in EXTRA_CHARGE_SOURCES:
            for x in EXTRA_CHARGE_SOURCES[sid]:
                if x in agg:
                    a = [u + v for u, v in zip(a, agg[x])]
        row = {
            'actions_loaded': None,
            'charges_loaded': None,
            'link_cfr_pct': None,
            'link_statute_pct': None,
            'link_paragraph_pct': None,
            'period_first': None,
            'period_last': None,
        }
        if a:
            row['charges_loaded'] = a[0]
            row['link_cfr_pct'] = pct(a[2], a[1])
            row['link_statute_pct'] = pct(a[4], a[3])
            row['link_paragraph_pct'] = pct(par.get(cs, 0) + sum((par.get(x, 0) for x in EXTRA_CHARGE_SOURCES.get(sid, []))), a[5])
        if sid in ACTION_LIKE:
            n, o1, o2, c1, c2 = con.execute("select count(*), min(nullif(opened_date,'')), max(nullif(opened_date,'')), min(nullif(closed_date,'')), max(nullif(closed_date,'')) from agency_action where action_id like ?", (ACTION_LIKE[sid],)).fetchone()
            row['actions_loaded'] = n
            dates = [d for d in (iso(o1), iso(o2), iso(c1), iso(c2)) if d]
            if dates:
                row['period_first'], row['period_last'] = (min(dates), max(dates))
        elif ag and ag in act:
            n, o1, o2, c1, c2 = act[ag]
            row['actions_loaded'] = n
            dates = [d for d in (iso(o1), iso(o2), iso(c1), iso(c2)) if d]
            if dates:
                row['period_first'], row['period_last'] = (min(dates), max(dates))
        elif cs and cs not in ('fjc_criminal',):
            d = con.execute("select count(distinct coalesce(case_uid, document_id)), min(nullif(date,'')), max(nullif(date,'')) from charge where source=?", (cs,)).fetchone()
            row['actions_loaded'] = d[0]
            row['period_first'], row['period_last'] = (iso(d[1]), iso(d[2]))
        elif cs == 'fjc_criminal':
            d = con.execute("select count(distinct case_uid) from charge where source='fjc_criminal'").fetchone()
            row['actions_loaded'] = d[0]
            y = con.execute("select min(year), max(year) from case_index where fjc_verified=1 and case_type in ('cr','mj')").fetchone()
            row['period_first'], row['period_last'] = (str(y[0]) if y[0] else None, str(y[1]) if y[1] else None)
        row['counts_refreshed'] = now
        row = {k: v for k, v in row.items() if v is not None}
        sets = ', '.join((f'{k}=?' for k in row))
        con.execute(f'update source_register set {sets} where source_id=?', list(row.values()) + [sid])
    extra = {'fmcsa_counts': ("select count(*), min(year), max(year) from charge_count where source like 'fmcsa%'", 'charge_count'), 'fjc_civil': ("select count(*), min(substr(filedate,7,4)||'-'||substr(filedate,1,2)||'-'||substr(filedate,4,2)), max(substr(filedate,7,4)||'-'||substr(filedate,1,2)||'-'||substr(filedate,4,2)) from civil_cases_us_party where filedate like '__/__/____'", 'civil_cases_us_party'), 'courtlistener_bulk': ('select count(*), min(year), max(year) from case_index where src_courtlistener=1', 'case_index')}
    extra['fda_warning_letters_list'] = ('select count(*), min(issue_date), max(issue_date) from fda_warning_letter', 'fda_warning_letter')
    for sid, (sql, _t) in extra.items():
        try:
            n, a, b = con.execute(sql).fetchone()
        except duckdb.Error:
            continue
        con.execute('update source_register set actions_loaded=?, period_first=?, period_last=?, counts_refreshed=? where source_id=?', (n, str(a) if a else None, str(b) if b else None, now, sid))
    con.commit()

def build(con):
    con.execute('drop view if exists source_register_summary')
    con.execute('drop table if exists source_register')
    con.execute(f'create table source_register({', '.join((c + (' integer' if c in ('actions_loaded', 'charges_loaded') else ' real' if c.endswith('_pct') else ' text') for c in COLS))}, primary key(source_id))')
    for r in SEED:
        vals = [
            r['source_id'],
            r['agency'],
            r['what'],
            r['route'],
            r['url'],
            r['pulled'],
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            r['kind'],
            r['status'],
            r['gaps'],
            r['why'],
            r['deeper'],
            r['deeper_how'],
            r['scope'],
            r.get('charge_source'),
            r.get('agency_key'),
            None,
            r.get('agency_id'),
            r.get('agency_id_role'),
        ]
        con.execute(f'insert into source_register values ({','.join('?' * len(COLS))})', vals)
    con.execute("""create view source_register_summary as
        select source_id, agency_or_court, status, enforcement_kind, access_route, date_pulled, period_first, period_last, actions_loaded, charges_loaded,
               link_cfr_pct, link_statute_pct, link_paragraph_pct, gaps_left, why, deeper_route, deeper_how, scope_note_path, counts_refreshed
        from source_register order by case status when 'loaded' then 1 when 'partial' then 2 when 'blocked' then 3 when 'terms bar' then 4 when 'no file' then 5 else 6 end, source_id""")
    con.commit()

def export(con, out):
    out.mkdir(parents=True, exist_ok=True)
    rows = con.execute(f"select {', '.join(COLS)} from source_register order by case status when 'loaded' then 1 when 'partial' then 2 when 'blocked' then 3 when 'terms bar' then 4 when 'no file' then 5 else 6 end, source_id").fetchall()
    with atomic_open(out / 'source_register.csv', 'w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh)
        w.writerow(COLS)
        w.writerows(rows)
    d = [dict(zip(COLS, r)) for r in rows]
    n = lambda v: f'{v:,}' if isinstance(v, int) else '' if v is None else str(v)
    lines = ['# Enforcement source register', '', 'The register lists the sources and the share of citations that link to the corresponding law or rule.', '']
    by = {}
    for r in d:
        by.setdefault(r['status'], []).append(r)
    for st in ('loaded', 'partial', 'blocked', 'terms bar', 'no file', 'not checked'):
        if st not in by:
            continue
        lines += [f'## Status: {st} ({len(by[st])})', '']
        for r in by[st]:
            para = [f'**{r['source_id']}** ({r['agency_or_court']}). {r['what_it_is']}. Route: {r['access_route']}, {r['access_url']}; pulled {r['date_pulled']}. Kind: {r['enforcement_kind'] or 'not stated'}.']
            if r['actions_loaded'] is not None or r['charges_loaded'] is not None:
                p = f'Loaded: {n(r['actions_loaded'])} actions or cases, {n(r['charges_loaded'])} charge rows'
                if r['period_first']:
                    p += f', {r['period_first']} to {r['period_last']}'
                links = [f'{lab} {r[k]}%' for lab, k in (('CFR', 'link_cfr_pct'), ('statute', 'link_statute_pct'), ('paragraph', 'link_paragraph_pct')) if r[k] is not None]
                if links:
                    p += '; links: ' + ', '.join(links)
                para.append(p + '.')
            if r['gaps_left']:
                para.append('Gaps: ' + r['gaps_left'])
            if r['why']:
                para.append('Why: ' + r['why'])
            if r['deeper_route']:
                para.append(f'Deeper: {r['deeper_route']}' + (f' ({r['deeper_how']}).' if r['deeper_how'] else '.'))
            lines += [' '.join((x if x.endswith(('.', ')')) else x + '.' for x in para)), '']
    atomic_write_text(out / 'SOURCE_REGISTER.md', '\n'.join(lines), encoding='utf-8')
    return len(rows)

def source_layout(con):
    columns = {name for name, *_ in con.execute("""
        SELECT column_name FROM duckdb_columns()
        WHERE database_name = current_database() AND schema_name = 'main' AND table_name = 'sources'
    """).fetchall()}
    if 'status' in columns:
        return 'snapshot'
    if {'source_id', 'publisher', 'url'} <= columns:
        return 'release'
    return 'legacy'

def build_published(con):
    from us.build.loaders.enforcement import table_layout as ts
    build(con)
    sh = ts.TABLES['source_register']
    body = ', '.join((f'{c.sql} as "{c.name}"' for c in sh.cols))
    con.execute('drop view if exists source_register_summary')
    con.execute('drop view if exists source_summaries')
    con.execute('drop table if exists sources')
    con.execute(f'create table sources as select {body} from source_register o order by source_id')
    con.execute('drop table source_register')
    con.commit()

def refresh_published(con):
    NOW = datetime.datetime.now().replace(microsecond=0)
    q = ','.join((f"'{x}'" for x in CFR_OK))
    s_ = ','.join((f"'{x}'" for x in STAT_OK))
    agg = {r[0]: r[1:] for r in con.execute(f'select source_id, count(*), count(cfr_printed), count(*) filter (where cfr_method in ({q})),\n            count(statute_printed), count(*) filter (where statute_method in ({s_})), count(*) filter (where cfr_paragraph is not null or statute_sub is not null)\n            from charges group by 1').fetchall()}
    par = dict(con.execute("""select c.source_id, count(distinct p.charge_id) from charge_paragraphs p join charges c using (charge_id)
                              where c.cfr_paragraph is not null or c.statute_sub is not null group by 1""").fetchall())
    act = {r[0]: r[1:] for r in con.execute("""select source_id, count(*), least(min(opened_date), min(closed_date)),
            greatest(max(opened_date), max(closed_date)) from agency_actions group by 1""").fetchall()}
    court = {r[0]: r[1:] for r in con.execute("""select source_id, count(distinct coalesce(case_id, document_id)), min(charge_date), max(charge_date)
            from charges where subject_kind <> 'agency_action' group by 1""").fetchall()}
    for sid, in con.execute('select source_id from sources').fetchall():
        row = {}
        a = agg.get(sid)
        if a:
            n, ncfr, lcfr, nst, lst, npar = a
            row.update(n_charges_loaded=n, link_cfr_pct=pct(lcfr, ncfr), link_statute_pct=pct(lst, nst), link_paragraph_pct=pct(par.get(sid, 0), npar))
        if sid in act:
            n, first, last = act[sid]
            row.update(n_actions_loaded=n, period_first_date=first, period_first_date_precision='day' if first else None, period_last_date=last, period_last_date_precision='day' if last else None)
        elif sid == 'fjc_criminal':
            n = con.execute("select count(distinct case_id) from charges where source_id = 'fjc_criminal'").fetchone()[0]
            y0, y1 = con.execute("select min(docket_year), max(docket_year) from cases where is_fjc_verified and case_type in ('cr', 'mj')").fetchone()
            row.update(n_actions_loaded=n, period_first_date=f'{y0}-01-01' if y0 else None, period_first_date_precision='year' if y0 else None, period_last_date=f'{y1}-01-01' if y1 else None, period_last_date_precision='year' if y1 else None)
        elif sid in DOCUMENT_SOURCES:
            n = con.execute('select count(*) from documents where document_kind = ?', [DOCUMENT_SOURCES[sid]]).fetchone()[0]
            first, last = court.get(sid, (None, None, None))[1:]
            row.update(n_actions_loaded=n, period_first_date=first, period_first_date_precision='day' if first else None, period_last_date=last, period_last_date_precision='day' if last else None)
        elif sid in court:
            n, first, last = court[sid]
            row.update(n_actions_loaded=n, period_first_date=first, period_first_date_precision='day' if first else None, period_last_date=last, period_last_date_precision='day' if last else None)
        row = {k: v for k, v in row.items() if v is not None}
        if sid in SEED_GAPS:
            row['gaps_left'] = SEED_GAPS[sid]
        row['counts_refreshed_at'] = NOW
        sets = ', '.join((f'{k} = ?' for k in row))
        con.execute(f'update sources set {sets} where source_id = ?', list(row.values()) + [sid])
    extra = {'fmcsa_counts': ('select count(*), min(calendar_year), max(calendar_year) from charge_counts', 'year'), 'fjc_civil': ('select count(*), min(filed_date), max(filed_date) from us_party_civil_cases', 'day'), 'courtlistener_bulk': ('select count(*), min(docket_year), max(docket_year) from cases where n_courtlistener_records > 0', 'year'), 'fda_warning_letters_list': ('select count(*), min(issued_date), max(issued_date) from fda_warning_letters', 'day')}
    for sid, (sql, prec) in extra.items():
        try:
            n, a, b = con.execute(sql).fetchone()
        except duckdb.Error:
            continue
        a, b = (f'{a}-01-01' if a else None, f'{b}-01-01' if b else None) if prec == 'year' else (a, b)
        con.execute("""update sources set n_actions_loaded = ?, period_first_date = ?, period_first_date_precision = ?, period_last_date = ?,
                       period_last_date_precision = ?, counts_refreshed_at = ? where source_id = ?""", [n, a, prec if a else None, b, prec if b else None, NOW, sid])
    con.execute('drop view if exists source_register_summary')
    con.execute("""create or replace view source_summaries as
        select source_id, agency_name, status, enforcement_kind, access_route, pulled_date, period_first_date, period_last_date, n_actions_loaded,
               n_charges_loaded, link_cfr_pct, link_statute_pct, link_paragraph_pct, gaps_left, why, deeper_route, deeper_how, scope_note_path,
               counts_refreshed_at
        from sources order by case status when 'loaded' then 1 when 'partial' then 2 when 'blocked' then 3 when 'terms bar' then 4
                                          when 'no file' then 5 else 6 end, source_id""")
    con.commit()

def export_published(con, out, *, released=False):
    out.mkdir(parents=True, exist_ok=True)
    if released:
        cur = con.execute("""
            SELECT summary.*, publisher.publisher, publisher.url AS access_url
            FROM source_summaries AS summary LEFT JOIN sources AS publisher USING (source_id)
            ORDER BY CASE summary.status
                WHEN 'Records available' THEN 1 WHEN 'Partial coverage' THEN 2
                WHEN 'Published totals only' THEN 3 ELSE 4 END, summary.source_id
        """)
    else:
        cur = con.execute("""select * from sources order by case status when 'loaded' then 1 when 'partial' then 2 when 'blocked' then 3
                             when 'terms bar' then 4 when 'no file' then 5 else 6 end, source_id""")
    cols = [x[0] for x in cur.description]
    rows = cur.fetchall()
    with atomic_open(out / 'source_register.csv', 'w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        w.writerows(rows)
    d = [dict(zip(cols, r)) for r in rows]
    n = lambda v: f'{v:,}' if isinstance(v, int) else '' if v is None else str(v)
    lines = ['# Enforcement source register', '', 'The register lists the sources and the share of citations that link to the corresponding law or rule.', '']
    by = {}
    for r in d:
        by.setdefault(r['status'], []).append(r)
    statuses = by if released else ('loaded', 'partial', 'blocked', 'terms bar', 'no file', 'not checked', 'aggregates only', 'complete', 'FOIA filed', 'not found')
    for st in statuses:
        if st not in by:
            continue
        lines += [f'## Status: {st} ({len(by[st])})', '']
        for r in by[st]:
            pulled = r.get('pulled_date_note') or r['pulled_date']
            if released:
                name = r['agency_name'] or r['publisher'] or 'Enforcement source'
                link = r['access_url'] or r['deeper_route']
                para = [f'**[{name}]({link})**.' if link else f'**{name}**.']
                if r['enforcement_kind']:
                    para.append(r['enforcement_kind'])
                if pulled:
                    para.append(f'Source consulted on {pulled}.')
            else:
                para = [f'**{r['source_id']}** ({r['agency_name']}). {r['what_it_is']}. Route: {r['access_route']}, {r['access_url']}; pulled {pulled}. Kind: {r['enforcement_kind'] or 'not stated'}.']
            counts = [f'{n(r[key])} {label}' for key, label in (
                ('n_actions_loaded', 'actions or cases'), ('n_charges_loaded', 'charge rows')
            ) if r[key] is not None]
            if counts:
                p_ = 'Loaded: ' + ', '.join(counts)
                if r['period_first_date']:
                    p_ += f', {r['period_first_date']} to {r['period_last_date']}'
                links = [f'{lab} {r[k]}%' for lab, k in (('CFR', 'link_cfr_pct'), ('statute', 'link_statute_pct'), ('paragraph', 'link_paragraph_pct')) if r[k] is not None]
                if links:
                    p_ += '; links: ' + ', '.join(links)
                para.append(p_ + '.')
            if r['gaps_left']:
                para.append('Gaps: ' + r['gaps_left'])
            if r['why']:
                para.append('Why: ' + r['why'])
            if r['deeper_route'] and not released:
                para.append(f'Deeper: {r['deeper_route']}' + (f' ({r['deeper_how']}).' if r['deeper_how'] else '.'))
            lines += [' '.join((x if x.endswith(('.', ')')) else x + '.' for x in para)), '']
    atomic_write_text(out / 'SOURCE_REGISTER.md', '\n'.join(lines), encoding='utf-8')
    return len(rows)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['build', 'refresh', 'export'])
    ap.add_argument('--db', default=str(duck.ENFORCEMENT_DB))
    from us.build.loaders.enforcement import paths as paths
    ap.add_argument('--out', default=paths.SOURCE_REGISTER)
    a = ap.parse_args()
    con = duck.connect(a.db, read_only=a.mode == 'export')
    layout = source_layout(con.db)
    if layout == 'release':
        if a.mode != 'export':
            ap.error('Use export for a release download. Build and refresh require an enforcement snapshot.')
        n = export_published(con.db, Path(a.out), released=True)
    elif layout == 'snapshot':
        if a.mode == 'build':
            build_published(con)
        if a.mode in ('build', 'refresh'):
            refresh_published(con.db)
        n = export_published(con.db, Path(a.out))
    else:
        if a.mode == 'build':
            build(con)
        if a.mode in ('build', 'refresh'):
            refresh(con)
        n = export(con, Path(a.out))
    print(a.mode, 'ok:', n, 'sources; wrote source_register.csv and SOURCE_REGISTER.md to', a.out)
if __name__ == '__main__':
    require_working_root()
    main()
