"""Assemble federal rules and reference databases from supplied extracts. Write databases and a build report."""


try:
    from us.build.atomic import atomic_open, atomic_copy, own
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[2]))
    from us.build.atomic import atomic_open, atomic_copy, own
import argparse
from us.build.resources import connect, configured_path
import hashlib
import json
import os
import re
import shutil
import time
from pathlib import Path

import duckdb

from us.build.lib import BUILD, TYPED_TABLES, ROOT, RULES_DB, STAGING_DIR, STORE, TABLE_COLUMNS, cfr_part_level, write_table
from us.build import build_decisions, civil_routing, plain_values, reference, tidy, typed_tables
from us.build.views import create_views

STAGING = STAGING_DIR
BASELINE_STAGE = 'v8.1'
AUX_TABLES = {'history_nodes', 'fingerprints', 'ai_cache', 'facts_history'}
PARTS = ['cfr_tree', 'usc_tree', 'places', 'civil_case_law_and_enforcement', 'history', 'change_tracking', 'caseload', 'incorporated_standards', 'rule_versions_and_coverage', 'agencies', 'hierarchy', 'usc_penalties', 'cfr_authority', 'cfr_history', 'fr_lookup', 'authority_rank', 'cfr_amendments', 'linking', 'read_registry', 'code_cfr_map', 'usc_civil_penalties', 'usc_definitions', 'cfr_duty_map', 'cfr_successors', 'prohibition_read', 'usc_crimes']

TREE_REPLACED = {
    'sections_and_statutes': {'nodes__sections', 'nodes__paragraphs', 'nodes__statutes', 'sources__ecfr'},
    'structured_text': {'nodes__usc_paragraphs', 'facts__usc_address', 'facts__cfr_address', 'edges__refers_to', 'nodes__missing_cloud3'},
    'authority_and_history': {'nodes__all_sections', 'nodes__all_sections_usc_paragraphs', 'facts__all_sections_usc_address',
                              'nodes__public_laws', 'edges__history__00', 'facts__legislative_notes', 'sources__uslm_release'}
                             | {f'edges__authorizes__t{t}' for t in range(1, 51)},
    'statute_crimes': {'nodes'},
    'statute_links': {'nodes__charged', 'sources__uslm'},
    'registry_patch': {'nodes__missing_penalty'},
}

ARCHIVED = {
    'sections_and_statutes': {'artifacts', 'edges__makes_criminal', 'facts__derived', 'facts__main', 'facts__readings', 'facts__statutes',
                              'facts_archive__derived', 'facts_archive__main'},
    'statute_crimes': {'artifacts', 'edges', 'facts', 'sources'},
    'statute_links': {'artifacts__statute_id_map', 'edges__punished_by', 'edges__punished_by_cloud', 'edges__punished_by_cloud2',
                      'facts__cloud2', 'facts__cloud_breadth', 'facts__profile_flags',

                      'nodes__cfr41', 'sources__govinfo41'},
    'registry_patch': {'artifacts__statute_id_map_notes', 'edges__punished_by', 'edges__punished_by_cloud2', 'facts__cloud2_missing',
                       'nodes__cfr_stubs'},
    'structured_text': {'edges__element_of', 'edges__punished_by_cloud3', 'facts__cloud3'},
    'civil_case_law_and_enforcement': {'edges__changed_by', 'facts__civil_after_triage', 'facts__civil_current__00', 'facts__civil_current__01',
                                       'facts__civil_current__02', 'facts__civil_current__03', 'facts__enforcement_after_triage',
                                       'facts__enforcement_current', 'facts__meta', 'facts__overrides', 'facts__reach'},
    'agencies': {'facts__agency_figures', 'nodes__agency_figures_meta'},
    'change_tracking': {'ai_cache'},

    'authority_and_history': {'facts__chain_partial'},

    'usc_penalties': {'nodes__tiers', 'facts__tiers', 'edges__reach'},

    'history': {'events', 'history_nodes'},
}

REPLACED_BY = {
    'authority_rank': {'cfr_tree': ('edges__authorizes',), 'cfr_authority': ('edges__authority',)},
}


def _replaced(staging, lane, stem):
    for new_lane, olds in REPLACED_BY.items():
        if any(stem.startswith(pre) for pre in olds.get(lane, ())) and any((staging / new_lane).glob('*.parquet')):
            return new_lane
    return None


NORM = {
    'criminal_exposure': [('cfr-stated', 'cfr-stated'), ('statute-defined', 'statute-defined'), ('none', 'none found'),
                          ('yes', 'yes'), ('reserved', 'reserved'), ('unverified', 'unverified')],
    'conduct_rule': [('yes', 'yes'), ('no', 'no')],
    'mens_rea_category': [('none', 'none'), ('tiered', 'tiered'), ('willful', 'willful'), ('knowing', 'knowing'), ('other', 'other')],
    'penalty_class_category': [('felony', 'felony'), ('misdemeanor', 'misdemeanor'), ('infraction', 'infraction'),
                               ('aggravated', 'aggravated'), ('term not', 'term not stated')],
}


def con_(path=':memory:'):
    con = connect(own(str(path)))
    t = os.environ.get('TMPDIR') or str(ROOT / 'scratch')
    Path(t).mkdir(parents=True, exist_ok=True)
    con.execute(f"SET temp_directory='{t}'")
    con.execute("SET enable_progress_bar=false")
    con.execute("SET preserve_insertion_order=false")
    if os.environ.get('RC_THREADS'):
        con.execute(f"SET threads={int(os.environ['RC_THREADS'])}")
    return con


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def gather(staging, tables, lanes, link):

    if tables.exists():
        shutil.rmtree(tables)
    tables.mkdir(parents=True)
    placed = []
    for lane in lanes:
        d = staging / lane
        if not d.is_dir():
            continue
        for p in sorted(d.glob('*.parquet')):
            if p.is_symlink():
                continue
            if p.stem in ARCHIVED.get(lane, ()):
                print(f'  refused {lane}/{p.name} (input layout is unsupported)')
                continue
            if _replaced(staging, lane, p.stem):
                print(f'  refused {lane}/{p.name} (replaced by part {_replaced(staging, lane, p.stem)}, see REPLACED_BY)')
                continue
            if p.stem in TREE_REPLACED.get(lane, ()):
                print(f'  refused {lane}/{p.name} (supply the CFR and U.S. Code hierarchy extracts)')
                continue
            table, _, part = p.stem.partition('__')
            if lane == 'cfr_duty_map' and table == 'cfr_section_duty':
                replacement = d / p.name.replace('cfr_section_duty', 'cfr_section_duties', 1)
                if replacement.exists():
                    print(f'  refused {lane}/{p.name} (superseded by {replacement.name})')
                    continue

                table = 'cfr_section_duties'
            if table not in TABLE_COLUMNS and table not in AUX_TABLES and table not in TYPED_TABLES:
                print(f'  skipped {lane}/{p.name} (outside the database schema)')
                continue
            if table == 'facts' and lane == 'sections_and_statutes' and part == 'main':
                continue
            dest = tables / table / f'{lane}__{part or "all"}.parquet'
            dest.parent.mkdir(exist_ok=True)
            if link:
                os.link(p, dest)
            else:
                atomic_copy(shutil.copyfile, p, dest)
            placed.append((lane, table, dest))
    return placed


def norm_sql(field, expr):
    pairs = NORM.get(field)
    if not pairs:
        return f"lower(trim({expr}))"
    cases = ' '.join(f"when lower({expr}) like '{a}%' then '{b}'" for a, b in pairs)
    return f"case {cases} else lower(trim({expr})) end"


LEDGER_KIND = """case when {s} like 'claude:%' then 'claude_ruling' when {s} like 'person:%' then 'person'
     when {s} like 'rule:%' or {s} like 'post_review_rule:%' or {s} like 'v5_fix:%' or {s} like 'caselaw_fix:%' then 'rule'
     when {s} like 'model:%' or {s} like 'sonnet%' or {s} like 'gemini%' or {s} like 'triage:%' then 'model'
     else 'rule' end"""


def apply_live(con, tables, staging):

    rows = con.execute(f"""select c.seq, c.jurisdiction, c.node, c.field, coalesce(c.old_value, ''), coalesce(c.new_value, ''), c.source,
                                  {LEDGER_KIND.format(s='c.source')}, c.stage, c.evidence, c.date, coalesce(c.fingerprint, ''),
                                  coalesce(n.fingerprint, '')
                           from read_parquet('{tables}/corrections/*.parquet', union_by_name=true) c
                           left join read_parquet('{tables}/nodes/*.parquet', union_by_name=true) n on n.id = c.node
                           where c.kind = 'value' and coalesce(c.node, '') <> '' order by c.seq""").fetchall()
    out = {'live_corrections': len(rows), 'live_applied': 0, 'live_lapsed': 0, 'live_conflicts': 0}
    if not rows:
        return out
    log = []
    for seq, j, node, field, old, new, src, kind, stage, ev, date, fp, node_fp in rows:
        if fp and fp != node_fp:
            out['live_lapsed'] += 1
            log.append((seq, 'lapsed'))
            continue
        cur = con.execute("select coalesce(value, ''), stage from fm where node = ? and field = ? and chosen and role = 'value'",
                          [node, field]).fetchall()
        current_value = cur[0][0] if cur else ''
        if current_value != old:
            current_value = re.sub(r'registry limit in [a-z_]+\.json', 'scope of the cited statute', current_value)
            current_value = re.sub(r'mechanism registry \([a-z_/]+\.json\)', 'scope of the cited statute', current_value)
        if current_value != old:
            out['live_conflicts'] += 1
            log.append((seq, 'conflict'))
            continue
        prov = json.dumps({'pass': stage or '', 'seq': seq, 'live': True}, sort_keys=True, separators=(',', ':'))
        if cur:
            con.execute("""insert into fm by name select * exclude (role, chosen, source, source_kind, status, provenance),
                             'reading' as role, false as chosen, 'baseline:' || stage as source, 'pipeline' as source_kind,
                             null as status, provenance from fm where node = ? and field = ? and chosen and role = 'value'""", [node, field])
            con.execute("""update fm set value = ?, source = ?, source_kind = ?, evidence = ?, date = ?, fingerprint = ?, provenance = ?
                           where node = ? and field = ? and chosen and role = 'value'""",
                        [new, src, kind, ev, date, node_fp or fp, prov, node, field])
        else:
            con.execute("""insert into fm by name select ? as jurisdiction, ? as node, ? as field, ? as value, ? as source,
                             ? as source_kind, ? as evidence, ? as date, ? as stage, true as chosen, 'value' as role,
                             ? as fingerprint, ? as provenance""",
                        [j or 'us', node, field, new, src, kind, ev, date, BASELINE_STAGE, node_fp or fp, prov])
        out['live_applied'] += 1
        log.append((seq, 'applied'))
    json.dump(log, atomic_open(Path(tables).parent / 'live_corrections_log.json', 'w'))
    return out


def status_and_attribution(con, staging, tables):

    src = staging / 'sections_and_statutes' / 'facts__main.parquet'
    if not src.exists() or 'facts__main' in ARCHIVED.get('sections_and_statutes', ()):
        return {'confidence_status': 'not run: the main-table facts it rates were archived 2026-11-07'}
    con.execute(f"create or replace table fm as select * from '{src}'")
    have_ledger = (tables / 'corrections').is_dir()
    have_archive = (tables / 'corrections_archive').is_dir()
    if con.execute("select count(*) from fm where stage = 'v8' limit 1").fetchone()[0]:
        raise SystemExit('staging sections_and_statutes/facts__main.parquet still holds v8 layer rows: run python -m us.build.baseline.squash first '
                         '(the core loader writes the pre-baseline layers; see docs/COMMANDS.md, Baselines)')
    ext = check_external(staging)

    main_table = EXTERNAL['v8_table']
    if main_table is None or not main_table.is_file():
        raise SystemExit('Confidence status requires RC_HISTORICAL_MAIN_TABLE to name the historical CFR table')
    quoted = str(main_table).replace("'", "''")
    con.execute(f"create or replace view v8w as select * from '{quoted}'")
    con.execute("""
      create or replace table adj as
      select distinct 'us:cfr:' || split_part(cfr_cite, ' CFR ', 1) || ':' || split_part(cfr_cite, ' CFR ', 2) node, f field from (
        select cfr_cite, unnest(string_split(replace(replace(replace(replace(adj_fields, 'exposure', 'criminal_exposure'),
               'mens_rea', 'mens_rea_category'), 'class', 'penalty_class_category'), 'criminal_criminal', 'criminal'), '+')) f
        from v8w where coalesce(adj_fields, '') <> ''
        union all select cfr_cite, 'conduct_rule' from v8w where coalesce(triage_claude_conduct, '') <> ''
        union all select cfr_cite, 'conduct_rule' from v8w where v8fix like 'claude check%')""")
    s2 = EXTERNAL['rulings_s2check']
    if s2 is not None and s2.exists():
        con.execute(f"""insert into adj select distinct 'us:cfr:' || split_part(cfr_cite, ' CFR ', 1) || ':' || split_part(cfr_cite, ' CFR ', 2),
                        field from read_csv('{s2}', all_varchar=true)""")
    for t in (['corrections'] if have_ledger else []) + (['corrections_archive'] if have_archive else []):
        con.execute(f"""insert into adj select distinct node, field from read_parquet('{tables}/{t}/*.parquet', union_by_name=true)
                        where kind = 'value' and (source like 'claude:%' or source like 'person:%') and coalesce(node, '') <> ''""")
    con.execute("create or replace table adj2 as select distinct * from adj")

    con.execute(f"""
      create or replace table rd as
      select node, field, value, source from read_parquet('{tables}/facts/*.parquet', union_by_name=true)
      where role = 'reading' and source not like 'pipeline:before_adjudication'
      union all
      select 'us:cfr:' || split_part(cfr_cite, ' CFR ', 1) || ':' || split_part(cfr_cite, ' CFR ', 2), 'conduct_rule', conduct_rule, 'model:sonnet-r2'
      from v8w where v8fix like 'sonnet r2%'""")
    con.execute(f"""
      insert into rd select f.node, 'conduct_rule', f.value, 'pipeline:v7t' from fm f
      join v8w on f.node = 'us:cfr:' || split_part(v8w.cfr_cite, ' CFR ', 1) || ':' || split_part(v8w.cfr_cite, ' CFR ', 2)
      where f.field = 'conduct_rule' and f.stage = 'v7t' and v8w.v8fix = 'sonnet r2 corrected'""")
    live = apply_live(con, tables, staging) if have_ledger else {'live_corrections': 0}

    judged = list(NORM)
    con.execute(f"""
      create or replace table cur as select node, field, coalesce(value, '') as value from fm
      where chosen and role = 'value' and field in ({', '.join("'" + f + "'" for f in judged)})""")
    con.execute("""create or replace table expo as select node, value from cur where field = 'criminal_exposure'""")
    parts = []
    for f in judged:
        parts.append(f"""select c.node, c.field,
            case when a.node is not null then 'settled'
                 when count(r.value) = 0 then 'probable'
                 when bool_and({norm_sql(f, 'r.value')} = {norm_sql(f, 'c.value')}) then 'settled'
                 else 'uncertain' end as status
          from cur c left join adj2 a on a.node = c.node and a.field = c.field
          left join rd r on r.node = c.node and r.field = c.field
          {"join expo e on e.node = c.node and e.value = 'yes'" if f in ('mens_rea_category', 'penalty_class_category') else ''}
          where c.field = '{f}' group by c.node, c.field, a.node""")
    con.execute("create or replace table st as " + ' union all '.join(parts))
    cols = TABLE_COLUMNS['facts']
    sel = []
    for c in cols:
        if c == 'status':
            sel.append("case when fm.chosen then st.status else fm.status end as status")
        else:
            sel.append(f"fm.{c}")
    dest = tables / 'facts' / 'core__main.parquet'
    con.execute(f"""copy (select {', '.join(sel)} from fm
                 left join st on st.node = fm.node and st.field = fm.field
                 order by fm.node, fm.field, fm.stage) to '{dest}' (format parquet, compression zstd)""")
    res = con.execute("select field, status, count(*) from st group by 1, 2 order by 1, 2").fetchall()
    return {'external_inputs': ext, 'status': [list(r) for r in res], 'adjudicated_pairs': con.execute("select count(*) from adj2").fetchone()[0],
            'attributed': con.execute("select count(*) from fm where chosen and provenance is not null "
                                      "and json_extract_string(provenance, '$.pass') <> 'pipeline'").fetchone()[0], **live}


PARAGRAPH_ID_LEDGER = configured_path('RC_PARAGRAPH_ID_LEDGER')
historical_table = os.environ.get('RC_HISTORICAL_MAIN_TABLE')
EXTERNAL = {
    'v8_table': Path(historical_table).expanduser().resolve() if historical_table else None,
    'rulings_s2check': configured_path('RC_CONDUCT_RULINGS'),
}


def check_external(staging):


    got = {k: (sha(v) if v is not None and v.is_file() else None) for k, v in EXTERNAL.items()}
    pin = staging / 'sections_and_statutes' / 'external_inputs.json'
    if pin.exists():
        want = json.load(open(pin))
        bad = {k: (want.get(k), got.get(k)) for k in EXTERNAL if want.get(k) != got.get(k)}
        if bad:
            raise SystemExit(f'files outside staging changed since they were pinned in {pin} (pinned, now): {bad}')
    return {'files': {k: str(v) if v is not None else None for k, v in EXTERNAL.items()}, 'sha256': got, 'pinned': pin.exists()}


def fill_fingerprints(con, tables, table='corrections', sources=None):


    d = tables / table
    if not d.is_dir():
        return 0
    for p in sorted(d.glob('*.parquet')):
        real = p.resolve()
        if sources is not None:
            sources[f'{table}/{p.name}'] = sha(real)
        empty = con.execute(f"select count(*) from '{real}' where coalesce(fingerprint, '') = '' and coalesce(node, '') <> ''").fetchone()[0]
        if empty == 0:
            if table == 'corrections_archive' and not p.is_symlink():
                os.chmod(p, 0o444)
            continue
        tmp = p.with_suffix('.tmp.parquet')
        con.execute(f"""copy (select c.* replace (coalesce(nullif(c.fingerprint, ''), n.fingerprint) as fingerprint)
                     from '{real}' c left join read_parquet('{tables}/nodes/*.parquet', union_by_name=true) n on n.id = c.node
                     order by c.seq) to '{tmp}' (format parquet, compression zstd)""")
        if p.is_symlink():
            p.unlink()
        os.replace(tmp, p)
        if table == 'corrections_archive':
            os.chmod(p, 0o444)
    return con.execute(f"select count(*) from read_parquet('{d}/*.parquet') where coalesce(fingerprint, '') <> ''").fetchone()[0]


def part_dirs(store, tables, staging=None, lanes=()):


    root = store / 'parts'
    if root.exists():
        shutil.rmtree(root)
    for lane in lanes:
        d = Path(staging) / lane if staging else None
        if d and d.is_dir():
            for p in d.glob('*.json'):
                if p.stat().st_size < 5_000_000:
                    (root / lane).mkdir(parents=True, exist_ok=True)
                    atomic_copy(shutil.copyfile, p, root / lane / p.name)
    for p in sorted(tables.rglob('*.parquet')):
        lane, _, part = p.stem.partition('__')
        d = root / lane
        d.mkdir(parents=True, exist_ok=True)
        name = f'{p.parent.name}__{part}.parquet' if part != 'all' else f'{p.parent.name}.parquet'
        os.link(p, d / name)


def fill_prohibition_category(con, tables):

    d = tables / 'prohibitions'
    if not d.is_dir() or not any((tables / 'facts').glob('rule_categories__*.parquet')):
        return {}


    con.execute(f"""create or replace table cat as
                    with f as (select node, value, stage from read_parquet('{tables}/facts/rule_categories__*.parquet', union_by_name=true)
                               where field = 'rule_category' and chosen)
                    select v8.node, v8.value v8_value, v7t.value v7t_value from f v8
                    left join f v7t on v7t.node = v8.node and v7t.stage = 'v7t' where v8.stage = 'v8'""")
    for p in sorted(d.glob('*.parquet')):
        real = p.resolve()
        tmp = p.with_name(p.stem + '.tmp.parquet')
        cols = ', '.join("coalesce(case when not list_contains(cast(json_extract(p.attrs, '$.stages') as varchar[]), 'v8') "
                        "then coalesce(c.v7t_value, c.v8_value) else c.v8_value end, p.category) as category"
                        if c == 'category' else f'p.{c}' for c in TABLE_COLUMNS['prohibitions'])
        con.execute(f"copy (select {cols} from '{real}' p left join cat c on c.node = p.section) to '{tmp}' (format parquet, compression zstd)")
        if p.is_symlink():
            p.unlink()
        os.replace(tmp, p)
    return dict(con.execute(f"select coalesce(category, '(none)'), count(*) from read_parquet('{d}/*.parquet') group by 1 order by 1").fetchall())


STUB_KIND = {'cfr': 'cfr_section', 'usc': 'statute', 'pentry': 'place_entry', 'place': 'place', 'case': 'case',
             'rtype': 'restriction_type', 'activity': 'activity', 'meta': 'meta', 'wss': 'statute'}


def add_stubs(tables):


    con = con_()
    T = str(tables)
    con.execute(f"create table ids as select distinct id from read_parquet('{T}/nodes/*.parquet', union_by_name=true)")
    refs = []
    for table, cols in (('edges', ['src', 'dst']), ('facts', ['node']), ('events', ['node']), ('corrections', ['node']),
                        ('corrections_archive', ['node']), ('facts_archive', ['node'])):
        if (tables / table).is_dir():
            for c in cols:
                refs.append(f"select distinct jurisdiction, {c} as id, '{table}.{c}' as ref from read_parquet('{T}/{table}/*.parquet', union_by_name=true) where coalesce({c}, '') <> ''")
    con.execute(f"create table refs as {' union all '.join(refs)}")
    rows = con.execute("""select jurisdiction, id, list(distinct ref order by ref) from refs where id not in (select id from ids)
                          group by 1, 2 order by 2""").fetchall()
    out = []
    known = {l.strip() for l in open(Path(__file__).with_name('known_part_level_stubs.txt')) if l.strip() and not l.startswith('#')}
    new_part = []
    for j, nid, used in rows:
        parts = nid.split(':')
        kind = STUB_KIND.get(parts[1] if len(parts) > 1 else '', 'meta')
        attrs = {'stub': True, 'referenced_by': used}
        if kind == 'cfr_section' and len(parts) >= 4 and cfr_part_level(':'.join(parts[3:])):

            attrs['part_level'] = True
            if nid not in known:
                new_part.append((nid, used))
        label = nid
        if parts[1:2] == ['cfr'] and len(parts) >= 4:
            label = f'{parts[2]} CFR {":".join(parts[3:])}'
        elif parts[1:2] == ['usc'] and len(parts) >= 4:
            label = f'{parts[2]} U.S.C. {":".join(parts[3:])}'
        out.append({'jurisdiction': j, 'id': nid, 'kind': kind, 'label': label, 'attrs': attrs})
    if new_part:
        raise SystemExit('CFR part or subpart cites referenced as sections (record them on the part, or fix the cite; the known '
                         'baseline set is us/build/known_part_level_stubs.txt):\n' + '\n'.join(f'  {i} <- {u}' for i, u in new_part[:50]))
    if out:
        write_table(out, 'nodes', tables / 'nodes' / 'build__stubs.parquet')
    by = {}
    for r in out:
        by[r['kind']] = by.get(r['kind'], 0) + 1
    return by


def statute_variants(con):


    from us.build.lib import usc_section_id
    keys, para, para_only, bad = {}, 0, 0, 0
    ids = {r[0] for r in con.execute("select id from nodes where kind = 'statute' and id like 'us:usc:%'").fetchall()}
    low = {x.lower() for x in ids}
    from us.build.loaders.usc_ranges import is_range
    ranges = 0
    for i in ids:
        _, _, t, sec = i.split(':', 3)
        if is_range(sec):
            ranges += 1
            continue
        try:
            k, sub = usc_section_id(f'{t} U.S.C. {sec}')
        except ValueError:
            bad += 1
            continue
        keys.setdefault(k, set()).add(i)
        if sub:
            para += 1
            para_only += k.lower() not in low
    return {'case_or_paragraph_groups': sum(1 for v in keys.values() if len(v) > 1),
            'case_only_pairs': sum(1 for v in keys.values() if len({x.lower() for x in v}) < len(v)),
            'paragraph_ids': para, 'paragraph_ids_without_section_node': para_only, 'unparsed': bad, 'range_placeholders': ranges}


def parent_cycles(con):


    parent = dict(con.execute("select id, parent from nodes where parent is not null").fetchall())
    state, bad = {}, []
    for start in parent:
        if start in state:
            continue
        path, cur = [], start
        while cur is not None and cur not in state:
            state[cur] = 1
            path.append(cur)
            cur = parent.get(cur)
        if cur is not None and state.get(cur) == 1:
            bad.extend(path[path.index(cur):])
        for x in path:
            state[x] = 2
    return bad


def fill_scope_basis(con):


    have = {r[0] for r in con.execute("select table_name from duckdb_tables()").fetchall()}
    if not {'penalty_scopes', 'penalty_targets'} <= have:
        return {'filled': 0, 'note': 'no linking part'}

    known = "select target_id from penalty_targets" + (" union all select target_id from civil_penalty_targets" if 'civil_penalty_targets' in have else '')
    bad = con.execute(f"""select count(*) from (select unnest(target_ids) t from penalty_scopes) s
                         where t not in ({known})""").fetchone()[0]
    twice = con.execute("""select count(*) from (select unnest(target_ids) t from penalty_scopes) s group by t having count(*) > 1""").fetchall()
    orphan = con.execute("""select count(*) from penalty_scope_sections where scope_id not in (select scope_id from penalty_scopes)""").fetchone()[0]
    gbad = con.execute(f"""select count(*) from grant_unit_checks where target_id not in ({known})""").fetchone()[0] \
        if 'grant_unit_checks' in have else 0
    if bad or twice or orphan or gbad:
        raise SystemExit(f'linking tables do not match the penalty map: {bad} scope targets missing, {len(twice)} targets in two '
                         f'decisions, {orphan} scope sections without a decision, {gbad} grant answers on a missing target')
    con.execute("""update penalty_targets set scope_basis = s.scope_basis
                   from (select unnest(target_ids) as target_id, scope_basis from penalty_scopes) s
                   where penalty_targets.target_id = s.target_id""")
    out = {'filled': con.execute("select count(*) from penalty_targets where scope_basis is not null").fetchone()[0], 'corrected': 0}


    if 'penalty_target_corrections' in have:
        fields = {r[0] for r in con.execute("select distinct field from penalty_target_corrections").fetchall()}
        if fields - {'target_node'}:
            raise SystemExit(f'penalty_target_corrections names fields the build does not apply: {sorted(fields - {"target_node"})}')
        stale = con.execute("""select c.target_id, c.old_value, t.target_node from penalty_target_corrections c
                               left join penalty_targets t using (target_id)
                               where t.target_id is null or t.target_node is distinct from c.old_value""").fetchall()
        if stale:
            raise SystemExit(f'The penalty map needs corrections that match its current targets: {stale[:10]}')
        con.execute("""update penalty_targets set target_node = c.new_value,
                         provenance_kind = case when penalty_targets.provenance_kind like '%script%' then penalty_targets.provenance_kind
                                                else penalty_targets.provenance_kind || ' + script' end,
                         provenance = penalty_targets.provenance || '; target_node corrected by the linking layer (rule ' || c.rule
                                      || ', penalty_target_corrections): was ' || c.old_value
                       from penalty_target_corrections c where penalty_targets.target_id = c.target_id and c.field = 'target_node'""")
        out['corrected'] = con.execute("select count(*) from penalty_target_corrections").fetchone()[0]
    return out


REFERENCE_COLUMNS = [('edges', 'src', 'node'), ('edges', 'dst', 'node'), ('nodes', 'parent', 'node'),
                     ('penalty_sections', 'statute_id', 'node'), ('penalty_tiers', 'statute_id', 'node'),
                     ('penalty_targets', 'target_statute_id', 'node'), ('penalty_targets', 'target_usc_node_id', 'node'),
                     ('penalty_targets', 'target_paragraph_id', 'node'), ('penalty_targets', 'issued_under_statute_ids', 'node'),
                     ('penalty_enhancements', 'statute_id', 'node'), ('penalty_tier_retirements', 'statute_id', 'node'), ('law_units', 'law_id', 'law'), ('law_units', 'statute_id', 'node'),
                     ('law_units', 'usc_node_id', 'node'), ('penalty_scopes', 'statute_id', 'node'), ('penalty_scopes', 'scope_statute_id', 'node'),
                     ('penalty_scopes', 'scope_usc_node_id', 'node'), ('penalty_scopes', 'law_id', 'law'), ('penalty_scope_sections', 'statute_id', 'node'),
                     ('grant_unit_checks', 'cfr_part_id', 'node'), ('penalty_target_corrections', 'new_target_usc_node_id', 'node'),
                     ('usc_title_summaries', 'usc_node_id', 'node'), ('usc_unit_summaries', 'usc_node_id', 'node'),
                     ('cfr_unit_summaries', 'cfr_node_id', 'node'), ('cfr_part_duty_labels', 'cfr_part_id', 'node'),
                     ('cfr_section_changes', 'cfr_node_id', 'node'), ('cfr_section_changes', 'fr_document_id', 'fr'),
                     ('cfr_amendment_dates', 'cfr_node_id', 'node'), ('usc_amendments', 'statute_id', 'node'), ('usc_amendments', 'paragraph_id', 'node'),
                     ('usc_amendments', 'law_id', 'law'), ('rule_versions', 'cfr_section_id', 'node'), ('section_agencies', 'cfr_node_id', 'node'),
                     ('section_agencies', 'agency_id', 'agency'), ('place_rule_sections', 'place_rule_id', 'place_rule'),
                     ('place_rule_sections', 'cfr_section_id', 'node'), ('restriction_type_sections', 'restriction_type_id', 'restriction_type'),
                     ('restriction_type_sections', 'cfr_section_id', 'node'), ('cfr_incorporations', 'cfr_section_id', 'node'),
                     ('cfr_incorporations', 'standard_id', 'standard'), ('statute_notes', 'statute_id', 'node'),
                     ('stale_authority_cites', 'cfr_section_id', 'node'), ('fingerprints', 'cfr_section_id', 'node'),
                     ('fingerprints', 'statute_id', 'node'), ('fingerprints', 'place_rule_id', 'place_rule'),
                     ('regulation_reaches', 'cfr_section_id', 'node'), ('regulation_reaches', 'grant_statute_id', 'node'),
                     ('penalty_chains', 'statute_id', 'node'), ('penalty_chains', 'prohibition_statute_id', 'node'),
                     ('penalty_chains', 'penalty_statute_id', 'node'), ('reach_routes', 'grant_statute_id', 'node'), ('reach_routes', 'cfr_node_id', 'node'),
                     ('civil_penalty_sections', 'statute_id', 'node'), ('civil_penalties', 'statute_id', 'node'),
                     ('civil_penalties', 'paragraph_id', 'node'), ('civil_penalty_pointers', 'statute_id', 'node'),
                     ('civil_penalty_pointers', 'penalty_statute_id', 'node'), ('civil_penalty_targets', 'statute_id', 'node'),
                     ('civil_penalty_targets', 'target_statute_id', 'node'), ('civil_penalty_targets', 'target_paragraph_id', 'node'),
                     ('statute_definitions', 'statute_id', 'node'), ('statute_definitions', 'paragraph_id', 'node'),
                     ('statute_definitions', 'scope_node_ids', 'node'), ('statute_definitions', 'using_statute_ids', 'node'),
                     ('cfr_section_duties', 'cfr_section_id', 'node'),

                     ('prohibition_sections', 'cfr_section_id', 'node'), ('prohibition_items', 'cfr_section_id', 'node'),
                     ('prohibition_items', 'paragraph_id', 'node'), ('prohibition_route_answers', 'cfr_section_id', 'node'),
                     ('prohibition_route_answers', 'statute_id', 'node'), ('prohibition_link_sample_checks', 'cfr_section_id', 'node'),
                     ('prohibition_link_sample_checks', 'statute_id', 'node')]


def respell_dash_ids(con):


    out, left = {}, {}
    have = {r[0] for r in con.execute("select table_name from duckdb_tables() where database_name = current_database()").fetchall()}
    for t, c, home in REFERENCE_COLUMNS:
        if home != 'node' or t not in have:
            continue
        typ = dict(con.execute(f"select column_name, data_type from duckdb_columns() where database_name = current_database() and table_name = '{t}'").fetchall()).get(c)
        if typ is None:
            continue
        if typ.endswith('[]'):
            n = con.execute(f"select count(*) from {t} where list_has_any(list_transform({c}, x -> contains(x, '–') and starts_with(x, 'us:usc:')), [true])").fetchone()[0]
            if n:
                left[f'{t}.{c}'] = n
            continue
        n = con.execute(f"select count(*) from {t} where starts_with({c}, 'us:usc:') and contains({c}, '–')").fetchone()[0]
        if not n:
            continue
        con.execute(f"""update {t} set {c} = m.new_id from node_id_changes m
                        where m.old_id = {t}.{c} and m.kind like 'usc_%' and starts_with({t}.{c}, 'us:usc:') and contains({t}.{c}, '–')""")
        out[f'{t}.{c}'] = n
        k = con.execute(f"select count(*) from {t} where starts_with({c}, 'us:usc:') and contains({c}, '–')").fetchone()[0]
        if k:
            left[f'{t}.{c}'] = k
    if left:
        raise SystemExit(f'U.S. Code ids with an en dash that node_id_changes does not map: {left}')
    return out


def integrity(con):


    out = {}
    have = {r[0] for r in con.execute("select table_name from duckdb_tables() where database_name = current_database()").fetchall()}
    R = reference.ALIAS if reference.ALIAS in {r[0] for r in con.execute("select database_name from duckdb_databases()").fetchall()} else None
    homes = {'node': "select id from nodes", 'law': "select law_id from acts" if 'acts' in have else None,
             'fr': "select fr_document_id from fr_documents" if 'fr_documents' in have else None,
             'standard': "select standard_id from incorporated_standards" if 'incorporated_standards' in have else None}
    if R:
        cols = {r[0] for r in con.execute(f"select column_name from duckdb_columns() where database_name = '{R}' and table_name = 'place_rules'").fetchall()}
        homes['agency'] = f"select agency_id from {R}.agencies"
        homes['place_rule'] = f"select {'place_rule_id' if 'place_rule_id' in cols else 'entry_id'} from {R}.place_rules"
        homes['restriction_type'] = f"select restriction_type_id from {R}.restriction_types"
    checks = REFERENCE_COLUMNS
    for t, c, home in checks:
        if t not in have or not homes.get(home):
            continue
        tcols = {r[0]: r[1] for r in con.execute(f"select column_name, data_type from duckdb_columns() where database_name = current_database() and table_name = '{t}'").fetchall()}
        if c not in tcols:
            continue
        x = f"unnest({c})" if tcols[c].endswith('[]') else c
        rows = con.execute(f"""select split_part(x, ':', 1) || ':' || split_part(x, ':', 2) pre, count(*) from
                               (select distinct {x} as x from {t}) q where x is not null and x not in ({homes[home]}) group by 1 order by 2 desc""").fetchall()
        out[f'{t}.{c}'] = {p: n for p, n in rows}
    return out


PART_ORDER = ['places', 'civil_case_law_and_enforcement', 'corrections', 'prohibitions', 'scores', 'rule_categories', 'history',
              'change_tracking', 'incorporated_standards', 'caseload', 'statute_crimes', 'statute_links', 'registry_patch',
              'structured_text', 'authority_and_history', 'rule_versions_and_coverage', 'agencies', 'hierarchy', 'usc_penalties', 'cfr_authority', 'build', 'cfr_tree', 'usc_tree', 'cfr_history',
              'cfr_amendments', 'sections_and_statutes']
def part_files(d, keep):

    fs = [p for p in d.glob('*.parquet') if keep(p.stem.partition('__')[0])]
    rank = {n: i for i, n in enumerate(PART_ORDER)}
    return sorted(fs, key=lambda p: (rank.get(p.stem.partition('__')[0], len(rank)), p.name))


def load_tables(db, tables, keep, label='federal'):


    n = {}
    for d in sorted(p for p in tables.iterdir() if p.is_dir()):
        fs = part_files(d, keep)
        if not fs:
            continue
        lst = ', '.join("'" + str(f.resolve()) + "'" for f in fs)
        db.execute(f"create table {d.name} as select * from read_parquet([{lst}], union_by_name=true)")
        if d.name == 'penalty_tier_retirements':

            from us.build.structural_cleanup import COLUMN_NAMES
            available = {r[0] for r in db.execute('describe penalty_tier_retirements').fetchall()}
            for old, new in COLUMN_NAMES['rules'][d.name].items():
                if old in available and new not in available:
                    db.execute(f'alter table {d.name} rename column {old} to {new}')
                elif old in available:
                    disagreement = db.execute(f'select count(*) from {d.name} where {old} is not null and {new} is not null '
                                              f'and {old} is distinct from {new}').fetchone()[0]
                    if disagreement:
                        raise ValueError(f'{d.name}: {disagreement} rows have different values for {old} and {new}')
                    db.execute(f'update {d.name} set {new} = {old} where {new} is null')
                    db.execute(f'alter table {d.name} drop column {old}')
        n[d.name] = db.execute(f"select count(*) from {d.name}").fetchone()[0]
    return n, {}


def side_tables(db, staging):

    db.execute("create table column_lists (list_name varchar, list_key varchar, position integer, column_name varchar)")
    for name in ('main_columns', 'statute_columns'):
        if 'facts__main' in ARCHIVED.get('sections_and_statutes', ()):
            break
        p = staging / 'sections_and_statutes' / f'{name}.json'
        if not p.exists():
            continue
        obj = json.load(open(p))
        items = obj.items() if isinstance(obj, dict) else [('', obj)]
        for key, cols in items:
            db.executemany("insert into column_lists values (?, ?, ?, ?)", [(name, key, i + 1, c) for i, c in enumerate(cols)])
    db.execute("""create table build_log (build_number integer primary key, build_label varchar, built_at timestamp, what_changed varchar,
                  row_counts json, job varchar, seconds double, details json)""")
    db.execute("create table build_inputs (build_number integer, kind varchar, name varchar, path varchar, n_bytes bigint, sha256 varchar)")


def carry_history(db, old_db, seed):

    if old_db.exists():
        db.execute(f"attach '{old_db}' as prev (read_only)")
        have = {r[0] for r in db.execute("select table_name from duckdb_tables() where database_name = 'prev'").fetchall()}
        if 'build_log' in have:
            db.execute("""insert into build_log select build_number, nullif(build_label, ''), try_cast(built_at as timestamp), what_changed,
                          row_counts, job, seconds, details from prev.build_log""")
        if 'build_inputs' in have:
            pc = {r[0] for r in db.execute("select column_name from duckdb_columns() where database_name = 'prev' and table_name = 'build_inputs'").fetchall()}
            nb = 'n_bytes' if 'n_bytes' in pc else 'bytes'
            db.execute(f"insert into build_inputs select build_number, kind, name, nullif(path, ''), {nb}, sha256 from prev.build_inputs")
        db.execute("detach prev")
    if not db.execute("select count(*) from build_log").fetchone()[0] and seed.exists():
        for r in json.load(open(seed)):
            db.execute("insert into build_log values (?, ?, ?, ?, ?, ?, ?, ?)",
                       [r['build_number'], r['build_label'] or None, r['built_at'], r['what_changed'], json.dumps(r.get('row_counts') or {}),
                        r['job'], r.get('seconds'), json.dumps(r.get('details') or {})])
    return (db.execute("select max(build_number) from build_log").fetchone()[0] or 0) + 1


def refuse_superseded_duty_rows(db):


    from us.build.views import DUTY_FROM_READ
    have = {r[0] for r in db.execute("select table_name from duckdb_tables() where database_name = current_database()").fetchall()}
    if DUTY_FROM_READ and {'cfr_section_duties', 'prohibition_sections'} <= have:
        n = db.execute("select count(*) from cfr_section_duties where cfr_section_id in (select cfr_section_id from prohibition_sections)").fetchone()[0]
        if n:
            raise SystemExit(f'cfr_section_duties holds {n} sections the prohibition read covered in both inputs. Prepare the duty classification using  ')


def log_build(db, num, counts, seconds, info, inputs):
    db.execute("insert into build_log values (?, ?, ?, ?, ?, ?, ?, ?)",
               [num, os.environ.get('RC_BUILD_LABEL') or None, time.strftime('%Y-%m-%d %H:%M:%S'),
                os.environ.get('RC_BUILD_NOTE', 'rebuilt from the staging folder (the assembly command)'), json.dumps(counts),
                os.environ.get('RC_JOB', 'the assembly command'), round(seconds, 1), json.dumps(info, default=str)])
    db.executemany("insert into build_inputs (build_number, kind, name, path, n_bytes, sha256) values (?, ?, ?, ?, ?, ?)",
                   [[num] + [r[0], r[1], r[2] or None, r[3], r[4]] for r in inputs])
    if db.execute("select count(*) from duckdb_tables() where table_name = 'loads' and database_name = current_database()").fetchone()[0]:
        db.execute("update loads set build_number = ?", [num])


def structural_counts(db):
    tables = db.execute("""select table_name from duckdb_tables()
                            where database_name = current_database() and schema_name = 'main'
                            and table_name not in ('build_log', 'build_inputs', 'column_lists') order by 1""").fetchall()
    return {table: db.execute(f'select count(*) from main."{table}"').fetchone()[0] for (table,) in tables}


def refresh_build_counts(db):
    db.execute("update build_log set row_counts = ? where build_number = (select max(build_number) from build_log)",
               [json.dumps(structural_counts(db))])


def compact(path, reference_db=None):


    con = con_()
    if reference_db:
        reference.attach(con, reference_db)
    con.execute(f"attach '{path}' as src (read_only)")
    total, free = con.execute("select total_blocks, free_blocks from pragma_database_size() where database_name = 'src'").fetchone()
    if not total or free / total < 0.2:
        return
    out = Path(str(path) + '.compact')
    if out.exists():
        out.unlink()
    con.execute(f"attach '{out}' as dst")
    con.execute("copy from database src to dst")
    con.execute("detach dst")
    con.execute("detach src")
    con.close()
    os.replace(out, path)


def promote(new, dest):

    prev = BUILD / 'previous_database' if dest in (RULES_DB, reference.REFERENCE_DB) else dest.parent / 'previous_database'
    if dest.exists():
        prev.mkdir(parents=True, exist_ok=True)
        os.replace(dest, prev / dest.name)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(new), str(dest))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--staging', default=os.environ.get('RC_STAGING'), required=not os.environ.get('RC_STAGING'))
    ap.add_argument('--store', default=str(STORE), help='destination for the assembled inputs')
    ap.add_argument('--db', default=os.environ.get('RC_RULES_DB'), required=not os.environ.get('RC_RULES_DB'), help='federal rules database to write')
    ap.add_argument('--reference-db', default=os.environ.get('RC_REFERENCE_DB'), required=not os.environ.get('RC_REFERENCE_DB'), help='federal reference database to write (agencies, places, place rules, restriction types, activities)')
    ap.add_argument('--parts', default=','.join(PARTS), help='directory of inputs to assemble')
    ap.add_argument('--link', action='store_true', help='reuse the supplied input files with hard links')
    ap.add_argument('--pin-external', action='store_true', help='write the checksums for the external inputs')
    ap.add_argument('--history-from', default=None, help='federal database whose build_log to carry (default: the one being replaced)')
    a = ap.parse_args()
    staging, store = Path(a.staging), Path(a.store)
    from us.tests.scoring.guard import assert_private_key_isolated

    assert_private_key_isolated(Path(__file__).resolve().parents[2], (staging, store))
    if a.pin_external:
        got = check_external(staging)['sha256']
        json.dump(got, atomic_open(staging / 'sections_and_statutes' / 'external_inputs.json', 'w'), indent=1)
        print('pinned', got)
        return
    tables = store / 'tables'
    store.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    con = con_()
    placed = gather(staging, tables, a.parts.split(','), a.link)
    ledger_sources = {}
    info = {'fingerprints_filled': fill_fingerprints(con, tables, sources=ledger_sources),
            'archive_fingerprints_filled': fill_fingerprints(con, tables, 'corrections_archive', sources=ledger_sources)}
    (tables / 'facts').mkdir(exist_ok=True)
    info.update(status_and_attribution(con, staging, tables))
    info['prohibition_category'] = fill_prohibition_category(con, tables)
    info['stub_nodes'] = add_stubs(tables)
    part_dirs(store, tables, staging, a.parts.split(','))
    con.close()

    inputs = [('assembled_part', str(p.relative_to(store)), str(p.resolve()), p.stat().st_size, sha(p)) for p in sorted(tables.rglob('*.parquet'))]
    if 'external_inputs' in info:
        for k, f in EXTERNAL.items():
            inputs.append(('external_file', k, str(f) if f is not None else None,
                           f.stat().st_size if f is not None and f.is_file() else None,
                           info['external_inputs']['sha256'].get(k)))
    for k, v in ledger_sources.items():
        inputs.append(('ledger_file_from_staging', k, '', None, v))
    if PARAGRAPH_ID_LEDGER is not None and PARAGRAPH_ID_LEDGER.exists():
        inputs.append(('external_file', 'retired_paragraph_ids', str(PARAGRAPH_ID_LEDGER), PARAGRAPH_ID_LEDGER.stat().st_size, sha(PARAGRAPH_ID_LEDGER)))
    work = Path(os.environ.get('RC_BUILD_WORK', BUILD / 'database_building'))
    work.mkdir(parents=True, exist_ok=True)
    seed = Path(__file__).with_name('build_history.json')
    built = {}
    target, hist = Path(a.db), a.history_from
    label = 'federal'
    keep = lambda part: part in PARTS or part in PART_ORDER
    tmp = work / target.name
    for f in (tmp, Path(str(tmp) + '.wal')):
        if f.exists():
            f.unlink()
    db = con_(tmp)
    counts, moved = load_tables(db, tables, keep, label)
    side_tables(db, staging)
    t1 = time.time()
    tidy_info = {'facts': tidy.facts_and_history(db, label), 'stage_columns': tidy.stage_columns(db)}
    tidy_info['structure'] = tidy.structure(db, staging)
    tidy_info['statute_stubs'] = tidy.statute_stubs(db, staging)
    tidy_info['paragraph_ids'] = tidy.paragraph_ids(db)
    tidy_info['implied_paragraphs'] = tidy.implied_paragraphs(db)
    tidy_info['paragraph_id_changes'] = tidy.paragraph_id_changes(db, Path(hist) if hist else target, PARAGRAPH_ID_LEDGER)
    tidy_info['unit_id_history'] = tidy.unit_id_history(db, Path(hist) if hist else target)
    reuse = tidy.paragraph_id_reuse(db)
    if reuse:
        raise SystemExit(f'CFR paragraph ids reused or malformed: {json.dumps(reuse)[:3000]}')
    tidy_info['paragraph_id_reuse'] = 'none'
    tidy_info['plain_values'] = plain_values.apply(db)

    db.execute("drop table if exists facts_after_triage")
    if db.execute("select count(*) from duckdb_tables() where table_name = 'readings'").fetchone()[0] \
            and not db.execute("select count(*) from readings").fetchone()[0]:
        db.execute("drop table readings")
    tidy_info['seconds'] = round(time.time() - t1, 1)
    info['tidy'] = tidy_info
    counts = {t: db.execute(f'select count(*) from "{t}"').fetchone()[0]
              for (t,) in db.execute("select table_name from duckdb_tables() where table_name not in ('build_log', 'build_inputs', 'column_lists') order by 1").fetchall()}

    ref_tmp = work / Path(a.reference_db).name
    info['plain_values_map'] = plain_values.mapping()
    info['reference'] = reference.build(db, ref_tmp, previous=Path(a.reference_db))
    with con_(ref_tmp) as ref:
        ref.execute('BEGIN')
        info['reference']['structural_cleanup'] = plain_values.finish_federal(ref, 'reference')
        refresh_build_counts(ref)
        ref.execute('COMMIT')
    info['reference'].update(reference.remove_from_rules(db))
    counts = {t: db.execute(f'select count(*) from "{t}"').fetchone()[0]
              for (t,) in db.execute("select table_name from duckdb_tables() where database_name = current_database() and table_name not in ('build_log', 'build_inputs', 'column_lists') order by 1").fetchall()}
    reference.attach(db, ref_tmp)
    bad = tidy.version_label_check(db, database=reference.ALIAS) + plain_values.check(db, database=reference.ALIAS)
    if bad:
        raise SystemExit(f'version labels left in the reference database: {bad[:20]}')
    cols = {}
    for k, c in db.execute("select list_key, column_name from column_lists where list_name = 'main_columns' order by list_key, position").fetchall():
        cols.setdefault(k, []).append(c)
    info['linking'] = fill_scope_basis(db)

    info['typed_tables'] = typed_tables.apply(db, reference.ALIAS, staging_dates=typed_tables.staging_dates(staging),
                                               inputs=[r for r in inputs if r[0] == 'assembled_part'])
    from us.build import local_rules
    info['local_rules'] = local_rules.apply_rules(db, staging)
    info['dash_ids_respelled'] = respell_dash_ids(db)
    info['civil_targets'] = civil_routing.fold(db)
    info['build_decisions'] = build_decisions.apply(db)
    refuse_superseded_duty_rows(db)
    create_views(db)
    counts = {t: db.execute(f'select count(*) from "{t}"').fetchone()[0]
              for (t,) in db.execute("select table_name from duckdb_tables() where database_name = current_database() and table_name not in ('build_log', 'build_inputs', 'column_lists') order by 1").fetchall()}
    info['dangling_ids'] = integrity(db)
    info['statute_id_variants'] = statute_variants(db)
    db.execute('BEGIN')
    info['structural_cleanup'] = plain_values.finish_federal(db, 'rules')
    db.execute('COMMIT')
    counts = structural_counts(db)

    if not cols:
        db.execute("drop table column_lists")
    num = carry_history(db, Path(hist) if hist else target, seed)
    bad = tidy.version_label_check(db) + plain_values.check(db)
    if bad:
        raise SystemExit(f'version labels left in the {label} database: {bad[:20]}')
    loops = parent_cycles(db)
    if loops:
        raise SystemExit(f'{len(loops)} nodes in the {label} database are their own parent or sit in a loop of parents: {loops[:20]}')
    log_build(db, num, counts, time.time() - t0, info, inputs)
    db.execute("checkpoint")
    db.close()

    compact(ref_tmp)
    compact(tmp, ref_tmp)
    if os.environ.get('RC_STANDARDS_GATE', 'on') != 'off':


        from us.build import standards_check
        gate_out = work / 'standards_gate'
        bad = standards_check.gate(tmp, ref_tmp, previous_rules=target, out=gate_out)
        info['standards_gate'] = {'failing_rows': len(bad), 'rows': str(gate_out / 'standards_check.csv')}
        if bad:
            for r in bad[:30]:
                print(f"  {r['class']} {r['store']}.{r['table_name']}.{r['column_name']}: {r['count']} ({r['detail'][:120]})")
            raise SystemExit(f'standards gate: {len(bad)} failing rows (all rows: {gate_out}/standards_check.csv); nothing '
                             f'was promoted, the new files are in {work}. Fix them, or accept a row in '
                             f'us/build/standards_baseline.csv with its reason')

    promote(ref_tmp, Path(a.reference_db))
    built['reference'] = {'database': a.reference_db, **info['reference']}
    promote(tmp, target)
    built[label] = {'database': str(target), 'build_number': num, 'rows': counts}
    if target.resolve() == RULES_DB.resolve():

        c = connect(str(target), read_only=True)
        if PARAGRAPH_ID_LEDGER is not None:
            built['paragraph_id_ledger_rows'] = tidy.export_paragraph_id_history(c, PARAGRAPH_ID_LEDGER)
        c.close()
    print(json.dumps({'built': built, 'info': info}, indent=1, default=str))


if __name__ == '__main__':
    main()
