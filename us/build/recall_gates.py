"""Check recall scores against published answer keys and return the results."""


import argparse
from us.build.lib import refuse_live
from us.build.resources import connect
import csv
import json
import math
import random
import re
import secrets
import sys
from pathlib import Path

import duckdb

BRIEF = '../tests/scoring/recall_checker_brief.md'
LIVE_RULES = 'role = \'conduct\' and penalty_kind = \'criminal\' and reach_status in (\'settled\', \'unsettled\', \'disputed\')'


def _con(path):
    return connect(refuse_live(path), read_only=True)


def _published(c, path):
    c.execute(f"""create or replace temp table pub as
        select distinct 'us:cfr:' || split_part(cfr_cite, ' CFR ', 1) || ':' || split_part(cfr_cite, ' CFR ', 2) as cfr_section_id,
               'us:usc:' || split_part(prov, ' U.S.C. ', 1) || ':' || split_part(prov, ' U.S.C. ', 2) as statute_id
        from (select cfr_cite, unnest(string_split(penalty_provisions, '; ')) as prov from read_parquet('{path}')
              where conduct_rule = 'yes' and criminal_exposure = 'yes')
        where prov like '% U.S.C. %'""")


def _yes_col(c, db='main'):
    dbn = c.execute('select current_database()').fetchone()[0] if db == 'main' else db
    cols = {r[0] for r in c.execute(f"select column_name from duckdb_columns() where database_name = '{dbn}' and table_name = 'prohibition_route_answers'").fetchall()}
    return 'is_reached' if 'is_reached' in cols else 'reaches'


def _counted(c, db):


    y = _yes_col(c, db)
    return f"""(with s as (select cfr_section_id from {db}.prohibition_section_reaches
                          where has_conduct and criminal_reach in ('settled route', 'read yes')),
                 dead as (select cfr_section_id, statute_id from {db}.regulation_reaches where role = 'conduct' and penalty_kind = 'criminal'
                          group by all having bool_and(reach_status = 'excluded'))
            select distinct r.cfr_section_id, r.statute_id from {db}.regulation_reaches r join s using (cfr_section_id)
            where r.role = 'conduct' and r.penalty_kind = 'criminal' and r.reach_status = 'settled'
            union
            select distinct a.cfr_section_id, a.statute_id from {db}.prohibition_route_answers a join s using (cfr_section_id)
            where a.asked_as = 'open' and a.{y} and a.penalty_kind = 'criminal'
              and (a.cfr_section_id, a.statute_id) not in (select (cfr_section_id, statute_id) from dead))"""


def zero_route(a):
    c = _con(a.new)
    c.execute(f"attach '{a.prev}' as prev (read_only)")
    _published(c, a.published)
    gaps = '\n'.join(open(g, encoding='utf-8').read() for g in a.gaps)
    rows = c.execute(f"""
        with tiered as (select distinct statute_id from penalty_tiers),
             prev_r as (select distinct statute_id from prev.regulation_reaches where {LIVE_RULES}),
             pub_r as (select distinct statute_id from pub),
             now_r as (select distinct statute_id from regulation_reaches where {LIVE_RULES})
        select t.statute_id, p.statute_id is not null as in_prev, o.statute_id is not null as in_published
        from tiered t left join prev_r p using (statute_id) left join pub_r o using (statute_id)
        where (p.statute_id is not null or o.statute_id is not null) and t.statute_id not in (select statute_id from now_r)
        order by 1""").fetchall()
    out = []
    for sid, in_prev, in_pub in rows:
        _, _, title, sec = sid.split(':', 3)
        cite = f'{title} U.S.C. {sec}'
        named = re.search(rf'(?<![0-9]){re.escape(cite)}(?![0-9A-Za-z-])', gaps) is not None
        out.append({'statute_id': sid, 'cite': cite, 'reached in the previous build': in_prev, 'reached in the October data': in_pub,
                    'named by a GAPS line': named})
    failing = [r for r in out if not r['named by a GAPS line']]
    res = {'statutes with a criminal tier that reached regulations before and reach none now': len(out), 'named by GAPS': len(out) - len(failing),
           'failing (not named)': failing, 'all': out, 'held': not failing}
    Path(a.out).mkdir(parents=True, exist_ok=True)
    json.dump(res, open(Path(a.out) / 'zero_route_gate.json', 'w'), indent=1)
    print(json.dumps({k: v for k, v in res.items() if k != 'all'}, indent=1)[:4000])
    return 0 if res['held'] else 1


def baseline(a):
    c = _con(a.new)
    c.execute(f"attach '{a.prev}' as prev (read_only)")
    _published(c, a.published)
    c.execute(f"create temp table cn as {_counted(c, 'main')}")
    c.execute(f"create temp table cp as {_counted(c, 'prev')}")
    c.execute("""create temp table bs as
        with k as (select statute_id from pub union select statute_id from cp union select statute_id from cn)
        select k.statute_id, (select count(distinct cfr_section_id) from pub where pub.statute_id = k.statute_id) as n_october,
               (select count(distinct cfr_section_id) from cp where cp.statute_id = k.statute_id) as n_previous,
               (select count(distinct cfr_section_id) from cn where cn.statute_id = k.statute_id) as n_new from k""")
    title = lambda t: f"""select split_part(cfr_section_id, ':', 3) as cfr_title, count(distinct cfr_section_id) as n from {t} group by 1"""
    c.execute(f"""create temp table bt as select coalesce(o.cfr_title, p.cfr_title, n.cfr_title) as cfr_title, coalesce(o.n, 0) as n_october,
                  coalesce(p.n, 0) as n_previous, coalesce(n.n, 0) as n_new
                  from ({title('pub')}) o full join ({title('cp')}) p using (cfr_title) full join ({title('cn')}) n using (cfr_title)""")
    drop = lambda a_, b_: a_ > 0 and (a_ - b_) / a_ > 0.10
    res = {'totals': dict(zip(['october sections', 'previous sections', 'new sections'], c.execute(
        "select (select count(distinct cfr_section_id) from pub), (select count(distinct cfr_section_id) from cp), (select count(distinct cfr_section_id) from cn)").fetchone())),
           'statutes': {}, 'titles': {}}
    Path(a.out).mkdir(parents=True, exist_ok=True)
    for name, t, key in (('statutes', 'bs', 'statute_id'), ('titles', 'bt', 'cfr_title')):
        rows = c.execute(f"select * from {t} order by n_october + n_previous desc").fetchall()
        with open(Path(a.out) / f'baseline_{name}.csv', 'w', newline='') as fh:
            w = csv.writer(fh)
            w.writerow([key, 'n_october', 'n_previous', 'n_new', 'drop_over_10pct_vs_october', 'drop_over_10pct_vs_previous'])
            for r in rows:
                w.writerow(list(r) + [drop(r[1], r[3]), drop(r[2], r[3])])
        res[name] = {'rows': len(rows), 'drops over 10% against the previous build': [list(r) for r in rows if drop(r[2], r[3])],
                     'drops over 10% against October': len([r for r in rows if drop(r[1], r[3])])}
    json.dump(res, open(Path(a.out) / 'baseline_compare.json', 'w'), indent=1)
    print(json.dumps({'totals': res['totals'], 'statute drops vs previous': len(res['statutes']['drops over 10% against the previous build']),
                      'title drops vs previous': len(res['titles']['drops over 10% against the previous build'])}, indent=1))
    return 0


def _section_packet(c, sid):
    n = c.execute("select json_extract_string(attrs, '$.heading'), text from nodes where id = ?", [sid]).fetchone()
    txt = (n[1] or '') if n else ''
    if len(txt) < 200:
        txt += '\n' + '\n'.join(r[0] or '' for r in c.execute("select text from nodes where parent = ? and kind <> 'rule_version' order by id", [sid]).fetchall())
    part = c.execute("""with recursive u(id, parent, kind) as (select id, parent, kind from nodes where id = ? union all
                         select n.id, n.parent, n.kind from nodes n join u on n.id = u.parent)
                        select json_extract_string(n.attrs, '$.heading') from u join nodes n using (id) where u.kind = 'cfr_part'""", [sid]).fetchone()
    auth = [r[0] for r in c.execute("""select distinct src from edges where kind = 'authorizes' and dst = ? and src like 'us:usc:%' order by 1""", [sid]).fetchall()]
    chap = sorted({r[0] for r in c.execute("select parent from nodes where list_contains(?, id)", [auth]).fetchall() if r[0]})
    pens = c.execute("""select t.statute_id, any_value(json_extract_string(n.attrs, '$.heading')), list(distinct left(t.act_quote, 300) order by left(t.act_quote, 300))
                        from penalty_tiers t join nodes n on n.id = t.statute_id
                        where n.parent in (select unnest(?)) group by 1 order by 1 limit 12""", [chap]).fetchall()
    cite = lambda s: s.replace('us:usc:', '').replace(':', ' U.S.C. ', 1)
    return {'section': {'cite': sid.replace('us:cfr:', '').replace(':', ' CFR ', 1), 'heading': n[0] if n else None, 'part_heading': part[0] if part else None,
                        'text': txt[:6000] + (' [...cut]' if len(txt) > 6000 else '')},
            'authority_statutes (issued under)': [cite(s) for s in auth][:25],
            'criminal_penalty_sections_in_the_same_code_chapters': [{'statute': cite(p[0]), 'heading': p[1], 'acts punished (quotes)': p[2][:6]} for p in pens]}


def recall_draw(a):
    from us.tests.scoring.guard import assert_private_key_isolated

    out = Path(a.out)
    assert_private_key_isolated(Path(__file__).resolve().parents[2], key=out)
    c = _con(a.new)
    pop = [r[0] for r in c.execute("select cfr_section_id from prohibition_section_reaches where has_conduct and criminal_reach is null order by 1").fetchall()]
    seed = a.seed if a.seed is not None else secrets.randbits(63)
    pick = random.Random(seed).sample(pop, a.n)
    out.mkdir(parents=True, exist_ok=True)
    items = [dict(_section_packet(c, s), item=f'R{i + 1:02d}') for i, s in enumerate(pick)]
    json.dump({'population': len(pop), 'definition': 'prohibition_section_reaches: has_conduct and criminal_reach is null', 'seed': seed, 'n': a.n,
               'sections': dict(zip([x['item'] for x in items], pick))}, open(out / 'recall_sample.json', 'w'), indent=1)
    json.dump(items, open(out / 'recall_packet.json', 'w'), indent=1)
    (out / 'checker_brief.md').write_text((Path(__file__).resolve().parent / BRIEF).read_text())
    print(json.dumps({'population': len(pop), 'drawn': len(pick)}))
    return 0


def wilson(k, n, z=1.96):
    if not n:
        return [None, None]
    p = k / n
    d = 1 + z * z / n
    c_ = p + z * z / (2 * n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round((c_ - m) / d, 4), round((c_ + m) / d, 4)]


def recall_score(a):
    out = Path(a.out)
    smp = json.load(open(out / 'recall_sample.json'))
    keys = [json.load(open(p)) for p in sorted((out / 'recall_keys').glob('*.json'))]
    settled = json.load(open(out / 'recall_settled.json')) if (out / 'recall_settled.json').exists() else []
    st = {x['item']: x for x in settled}
    res, missed, decided = [], [], 0
    for item in smp['sections']:
        ans = [next((x for x in k if x['item'] == item), {}) for k in keys]
        v = [x.get('any_criminal_penalty') for x in ans]
        agreed = len(set(v)) == 1 and v[0] in ('yes', 'no')
        final = v[0] if agreed else (st.get(item, {}).get('any_criminal_penalty') or 'unsettled')
        if final in ('yes', 'no'):
            decided += 1
        if final == 'yes':
            missed.append({'item': item, 'cfr_section_id': smp['sections'][item],
                           'statute': (st.get(item) or ans[0]).get('which_statute'), 'basis': (st.get(item) or ans[0]).get('basis')})
        res.append({'item': item, 'cfr_section_id': smp['sections'][item], 'keys': v, 'final': final, 'settled_by_third': not agreed})
    k, n = len(missed), decided
    share = k / n if n else None
    r = {'population': smp['population'], 'drawn': len(smp['sections']), 'decided (yes or no)': n, 'missed (a criminal penalty reaches it)': k,
         'missed share': round(share, 4) if share is not None else None, 'interval 95% (Wilson)': wilson(k, n),
         'limit': a.limit, 'held': share is not None and share <= a.limit, 'misses': missed, 'items': res,
         'unsettled items': [x['item'] for x in res if x['final'] not in ('yes', 'no')]}
    json.dump(r, open(out / 'recall_score.json', 'w'), indent=1)
    print(json.dumps({x: y for x, y in r.items() if x != 'items'}, indent=1)[:4000])
    return 0 if r['held'] else 1


AUTH_SQL = """
    with l as (select cfr_section_id, statute_id, any_value(cfr_part_id) as cfr_part_id,
                      bool_or(role = 'authorization' and reach_status = 'settled') as is_auth,
                      bool_or(role <> 'authorization' and reach_status = 'settled') as is_other
               from regulation_reaches where penalty_kind = 'criminal' group by all),
         a as (select l.*, n.parent as parent_id from l left join nodes n on n.id = l.cfr_section_id where is_auth and not is_other),
         d as (select distinct statute_id, cfr_node_id, node_level, decision_id from reach_decisions
               where action = 'keep' or (action in ('set', 'ensure') and reach_status = 'settled'))
    select a.statute_id, a.cfr_section_id,
           (select min(d.decision_id) from d where d.statute_id = a.statute_id and d.node_level in ('section', 'part', 'other')
              and d.cfr_node_id in (a.cfr_section_id, a.cfr_part_id, a.parent_id)) as decision_id
    from a order by 1, 2"""


def auth_links(a):
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    c = _con(a.new)
    rows = c.execute(AUTH_SQL).fetchall()
    per, unnamed = {}, []
    for st, sec, did in rows:
        p = per.setdefault(st, {'links': 0, 'named by a decision line': 0, 'unnamed': 0, 'decision lines': set()})
        p['links'] += 1
        if did:
            p['named by a decision line'] += 1
            p['decision lines'].add(did)
        else:
            p['unnamed'] += 1
            unnamed.append({'statute_id': st, 'cfr_section_id': sec})
    for p in per.values():
        p['decision lines'] = sorted(p['decision lines'])[:20]
    r = {'settled criminal links resting only on an authorization clause': len(rows), 'per statute': per,
         'unnamed': len(unnamed), 'unnamed examples': unnamed[:50], 'held': not unnamed}
    json.dump(r, open(out / 'auth_links_gate.json', 'w'), indent=1)
    print(json.dumps({x: y for x, y in r.items() if x != 'unnamed examples'}, indent=1)[:4000])
    return 0 if r['held'] else 1


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name in ('zero-route', 'baseline', 'recall-draw', 'recall-score', 'auth-links'):
        p = sub.add_parser(name)
        p.add_argument('--out', required=True)
        if name != 'recall-score':
            p.add_argument('--new', required=True)
        if name in ('zero-route', 'baseline'):
            p.add_argument('--prev', required=True)
            p.add_argument('--published', required=True)
        if name == 'zero-route':
            p.add_argument('--gaps', nargs='+', required=True)
        if name == 'recall-draw':
            p.add_argument('--n', type=int, default=40)
            p.add_argument('--seed', type=int)
        if name == 'recall-score':
            p.add_argument('--limit', type=float, default=0.15)
    a = ap.parse_args()
    sys.exit({'zero-route': zero_route, 'baseline': baseline, 'recall-draw': recall_draw, 'recall-score': recall_score,
              'auth-links': auth_links}[a.cmd](a))


if __name__ == '__main__':
    main()
