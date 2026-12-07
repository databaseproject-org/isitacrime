"""Resolve charge citations using the federal rules database and historical legal texts."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, connect_database, require_working_root
from us.build.atomic import atomic_open, own
import collections
import json
import os
import re
import sys
import time
import duckdb
ROOT = str(working_root())
from us.build.loaders.enforcement import cite_resolution as cr
from us.build.loaders.enforcement import database as duck
from us.build.loaders.enforcement import paths as paths
from us.build.loaders.enforcement import penalty_links as pl
from us.build.lib import usc_section_id
T0 = time.time()
DB = pl.env_db() or duck.ENFORCEMENT_DB
RULES = duck.RULES_DB
AMEND = paths.CFR_AMENDMENTS
USLM = paths.USLM_XML
NOT_NODE = 'not in (select id from federal_rules.nodes)'
FORMER_SECTION_SUCCESSORS = {'us:usc:40:318c': 'us:usc:40:1315', 'us:usc:31:1081': 'us:usc:31:5313'}

def log(*a):
    print('%5.0fs' % (time.time() - T0), *a, flush=True)

def respell(sid):
    if not sid.startswith('us:usc:') or sid.count(':') < 3:
        return sid
    _, _, t, s = sid.split(':', 3)
    try:
        return usc_section_id(f'{t} U.S.C. {s}')[0]
    except ValueError:
        return sid

def main():
    con = connect_database(own(DB), config={'threads': int(os.environ.get('RC_THREADS', '4'))})
    con.execute(f"attach '{RULES}' as federal_rules (read_only)")
    rb = con.execute('select max(build_number) from federal_rules.build_log').fetchone()[0]
    log('enforcement', DB, '| rules', RULES, 'build', rb)
    tree = cr.Tree(con, 'federal_rules.')
    stats = collections.OrderedDict(rules_build=rb)

    def dangling_counts(tag):
        cfr = con.execute(f'select count(distinct cfr_section_id), count(*) from charges where cfr_section_id is not null and cfr_section_id {NOT_NODE}').fetchone()
        ids = [r[0] for r in con.execute("select distinct statute_id from charges where statute_id is not null and statute_id <> ''").fetchall()]
        con.execute('create or replace temp table _resp(old_id varchar, statute_id varchar)')
        con.executemany('insert into _resp values (?, ?)', [(i, respell(i)) for i in ids])
        st = collections.Counter(dict(con.execute(f'select m.statute_id, count(*) from charges c join _resp m on m.old_id = c.statute_id\n                                                      where m.statute_id {NOT_NODE} group by 1').fetchall()))
        stats[tag] = dict(cfr_ids=cfr[0], cfr_rows=cfr[1], statute_ids=len(st), statute_rows=sum(st.values()))
        log(tag, stats[tag])
        return st
    st0 = dangling_counts('before')
    fix = []
    for rid, in con.execute(f"select distinct cfr_section_id from charges where cfr_section_id like 'us:cfr:%' and cfr_section_id {NOT_NODE}").fetchall():
        _, _, t, sec = rid.split(':', 3)
        new, rule = cr.correct_cfr(tree, t, sec)
        if new:
            npart = new.split(':')[3].split('.')[0] if new in tree.cfr else None
            npart = f'us:cfr:{int(t)}:{npart}' if npart and npart != sec.split('.')[0] else None
            fix.append((rid, new, rule, npart))
    con.execute('create or replace temp table _fix_cfr(cited varchar, new varchar, rule varchar, new_part varchar)')
    if fix:
        con.executemany('insert into _fix_cfr values (?,?,?,?)', fix)
    by_rule = dict(con.execute('select f.rule, count(*) from charges c join _fix_cfr f on c.cfr_section_id = f.cited group by 1').fetchall())
    n = con.execute("""update charges set cfr_section_id = f.new, cfr_method = f.rule,
                       cfr_part_id = coalesce(f.new_part, charges.cfr_part_id)
                       from _fix_cfr f where charges.cfr_section_id = f.cited""").fetchone()[0]
    stats['cfr_corrected'] = dict(ids=len(fix), rows=n, ids_by_rule=dict(collections.Counter((r[2] for r in fix))), rows_by_rule=by_rule)
    log('CFR corrections', stats['cfr_corrected'])
    fix = []
    for rid, printed, para in con.execute("""select distinct cfr_section_id, coalesce(cfr_printed, ''), cfr_paragraph from charges
                                             where cfr_section_id in (select unnest(?::varchar[]))""", [sorted(tree.stub)]).fetchall():
        _, _, t, sec = rid.split(':', 3)
        new, rule = cr.correct_cfr_stub(tree, t, sec, printed, para)
        if new:
            fix.append((rid, printed, para, new, rule))
    con.execute('create or replace temp table _fix_stub(cited varchar, printed varchar, para varchar, new varchar, rule varchar)')
    if fix:
        con.executemany('insert into _fix_stub values (?,?,?,?,?)', fix)
    n = con.execute("""update charges set cfr_section_id = f.new, cfr_method = f.rule from _fix_stub f
                       where charges.cfr_section_id = f.cited and coalesce(charges.cfr_printed, '') = f.printed
                       and charges.cfr_paragraph is not distinct from f.para""").fetchone()[0]
    stats['cfr_corrected_on_stubs'] = dict(ids=len({x[0] for x in fix}), rows=n, pairs=[[x[0], x[3]] for x in fix])
    log('CFR corrections on stubs', stats['cfr_corrected_on_stubs'])
    fix = []
    for sid, raw in con.execute("select distinct statute_id, coalesce(statute_printed, '') from charges where statute_id like 'us:usc:%'").fetchall():
        rs = respell(sid)
        if rs not in st0 or rs.count(':') != 3:
            continue
        _, _, t, sec = rs.split(':', 3)
        printed = cr.raw_usc_section(raw) or sec
        new, rule = cr.correct_usc(tree, t, printed)
        if not new and printed != sec:
            new, rule = cr.correct_usc(tree, t, sec)
        if new:
            fix.append((sid, raw, new, rule))
    con.execute('create or replace temp table _fix_usc(old varchar, raw varchar, new varchar, rule varchar)')
    if fix:
        con.executemany('insert into _fix_usc values (?,?,?,?)', fix)
    by_rule = dict(con.execute("""select f.rule, count(*) from charges c join _fix_usc f on c.statute_id = f.old
                                  and coalesce(c.statute_printed, '') = f.raw group by 1""").fetchall())
    n = con.execute("""update charges set statute_id = f.new, statute_method = f.rule from _fix_usc f
                       where charges.statute_id = f.old and coalesce(charges.statute_printed, '') = f.raw""").fetchone()[0]
    stats['statute_corrected'] = dict(ids=len({r[0] for r in fix}), rows=n, ids_by_rule=dict(collections.Counter((rule for _, rule in {(x[0], x[3]) for x in fix}))), rows_by_rule=by_rule)
    log('U.S.C. corrections', stats['statute_corrected'])
    st = dangling_counts('after_reading_corrections')
    left = [s for s in st if s.startswith('us:usc:') and s.count(':') == 3]
    con.execute('create or replace temp table _left(old varchar, sec varchar)')
    olds = collections.defaultdict(list)
    for sid, in con.execute("select distinct statute_id from charges where statute_id like 'us:usc:%'").fetchall():
        rs = respell(sid)
        if rs in st:
            olds[rs].append(sid)
    con.executemany('insert into _left values (?, ?)', [(o, rs.split(':')[3].lower()) for rs in left for o in olds[rs]])
    con.execute('create or replace temp table _good(statute_id varchar)')
    con.executemany('insert into _good values (?)', [(i,) for i in tree.nodes_usc])
    pairs = con.execute("""
        select l.old, coalesce(c.action_id, c.document_id) rec, string_agg(distinct o.statute_id, '|') hits
        from _left l join charges c on c.statute_id = l.old
        join charges o on coalesce(o.action_id, o.document_id) = coalesce(c.action_id, c.document_id)
                     and lower(split_part(o.statute_id, ':', 4)) = l.sec and o.statute_id <> l.old
        join _good g on g.statute_id = o.statute_id
        where coalesce(c.action_id, c.document_id) is not null and regexp_matches(l.sec, '^[1-9]')
        group by 1, 2""").fetchall()
    fix = [(o, rec, hits) for o, rec, hits in pairs if '|' not in hits]
    con.execute('create or replace temp table _fix_rec(old varchar, rec varchar, new varchar)')
    if fix:
        con.executemany('insert into _fix_rec values (?,?,?)', fix)
    n = con.execute("""update charges set statute_id = f.new, statute_method = 'title_from_same_record' from _fix_rec f
                       where charges.statute_id = f.old and coalesce(charges.action_id, charges.document_id) = f.rec""").fetchone()[0]
    stats['statute_title_from_same_record'] = dict(ids=len({r[0] for r in fix}), records=len(fix), rows=n, ambiguous_records=sum((1 for p in pairs if '|' in p[2])))
    log('title from the same record', stats['statute_title_from_same_record'])
    rows2 = con.execute("""select distinct coalesce(statute_printed, '') from charges where coalesce(action_id, document_id) is not null
                            and (statute_method like 'moved_to_range_entry:%' or (statute_id is null and statute_method = 'lettered_section_not_in_store')
                                 or statute_method = 'constructed_not_in_store')""").fetchall()
    con.execute('create or replace temp table _left2(raw varchar, title varchar, sec varchar, sub varchar, span varchar)')
    l2 = []
    for raw, in rows2:
        m = re.match('^\\s*(\\d+)\\s*U', raw)
        sec = cr.raw_usc_section(raw)
        if not (m and sec):
            continue
        ends = cr._span_ends(sec)
        if ends and re.search('[A-Za-z]$', ends[0]):
            ends = None
        if ends:
            l2.append((raw, str(int(m.group(1))), ends[0].lower(), cr.raw_usc_paragraph(raw), sec))
        elif re.match('^[1-9][0-9A-Za-z]*(-[0-9]+[a-z]?)?$', sec):
            l2.append((raw, str(int(m.group(1))), sec.lower(), cr.raw_usc_paragraph(raw), None))
    if l2:
        con.executemany('insert into _left2 values (?,?,?,?,?)', l2)
    con.execute("""create or replace temp table _fix_rec2 as
        select c.charge_id, min(o.statute_id) new_id, any_value(l.sub) sub, any_value(l.span) span, count(distinct o.statute_id) n
        from charges c join _left2 l on coalesce(c.statute_printed, '') = l.raw
        join charges o on coalesce(o.action_id, o.document_id) = coalesce(c.action_id, c.document_id)
                     and lower(split_part(o.statute_id, ':', 4)) = l.sec and split_part(o.statute_id, ':', 3) <> l.title
        join _good g on g.statute_id = o.statute_id
        where coalesce(c.action_id, c.document_id) is not null
          and (c.statute_method like 'moved_to_range_entry:%' or (c.statute_id is null and c.statute_method = 'lettered_section_not_in_store')
               or (c.statute_method = 'constructed_not_in_store' and l.span is not null))
        group by 1""")
    for cid, new_id, span in con.execute('select charge_id, new_id, span from _fix_rec2 where n = 1 and span is not null').fetchall():
        u, _ = cr.correct_usc(tree, new_id.split(':')[2], span)
        if u:
            con.execute('update _fix_rec2 set new_id = ? where charge_id = ?', [u, cid])
    con.execute("delete from charge_paragraphs where paragraph_id not like 'us:cfr:%' and charge_id in (select charge_id from _fix_rec2 where n = 1)")
    n2 = con.execute("""update charges set statute_id = f.new_id, statute_sub = coalesce(charges.statute_sub, f.sub), statute_method = 'title_from_same_record',
                        link_level = null, link_basis = null from _fix_rec2 f where charges.charge_id = f.charge_id and f.n = 1""").fetchone()[0]
    stats['statute_title_from_same_record_over_earlier_reading'] = dict(rows=n2, ambiguous_rows=con.execute('select count(*) from _fix_rec2 where n > 1').fetchone()[0])
    log('title from the same record, over an earlier reading', stats['statute_title_from_same_record_over_earlier_reading'])
    st = dangling_counts('after_title_from_same_record')
    olds = collections.defaultdict(list)
    for sid, in con.execute("select distinct statute_id from charges where statute_id like 'us:usc:%'").fetchall():
        rs = respell(sid)
        if rs in st:
            olds[rs].append(sid)
    fix = []
    for sid in st:
        if sid.startswith('us:usc:') and sid.count(':') == 3:
            _, _, t, sec = sid.split(':', 3)
            new, rule = cr.range_entry(tree, t, sec)
            if new:
                for o in olds.get(sid, [sid]):
                    for raw, in con.execute("select distinct coalesce(statute_printed, '') from charges where statute_id = ?", [o]).fetchall():
                        fix.append((o, raw, new, rule, cr.raw_usc_paragraph(raw)))
    con.execute('create or replace temp table _fix_rng(old varchar, raw varchar, new varchar, rule varchar, sub varchar)')
    if fix:
        con.executemany('insert into _fix_rng values (?,?,?,?,?)', fix)
    n = con.execute("""update charges set statute_id = f.new, statute_method = f.rule, statute_sub = coalesce(charges.statute_sub, f.sub)
                       from _fix_rng f where charges.statute_id = f.old and coalesce(charges.statute_printed, '') = f.raw""").fetchone()[0]
    stats['statute_range_entry'] = dict(ids=len(fix), rows=n)
    log('range entries', stats['statute_range_entry'])
    st = dangling_counts('after_range_entries')
    uh = cr.UscHistory(USLM)
    olds = collections.defaultdict(list)
    for sid, in con.execute("select distinct statute_id from charges where statute_id like 'us:usc:%'").fetchall():
        rs = respell(sid)
        if rs in st:
            olds[rs].append(sid)
    fix = []
    for cited, new in FORMER_SECTION_SUCCESSORS.items():
        if cited not in st or new not in tree.nodes_usc:
            continue
        r = uh.explain(tree, cited, [], {'fjc_criminal'})
        succ = [x for x in re.split('\\s*;\\s*', r.get('successor_ids') or '') if x]
        if r.get('outcome') == 'renumbered' and succ == [new]:
            fix += [(o, new) for o in olds.get(cited, [cited])]
        else:
            log('former-section successor not applied (the disposition table no longer names it alone):', cited, new, r.get('outcome'), succ)
    con.execute('create or replace temp table _fix_succ(old varchar, new varchar)')
    if fix:
        con.executemany('insert into _fix_succ values (?, ?)', fix)
    n = con.execute("""update charges set statute_id = f.new, statute_method = 'former_section_successor', link_level = null, link_basis = null
                       from _fix_succ f where charges.statute_id = f.old""").fetchone()[0]
    stats['statute_former_section_successor'] = dict(ids=len(fix), rows=n)
    log('former-section successors', stats['statute_former_section_successor'])
    cr_path = os.path.join(paths.CODE_MAPS, 'cite_readings.csv')
    con.execute("""create or replace table cite_readings (source_id varchar not null, action_id varchar not null, statute_printed varchar not null,
                   statute_id varchar not null, statute_sub varchar, quote varchar not null, source_file varchar not null,
                   primary key (source_id, action_id, statute_printed))""")
    if os.path.exists(cr_path):
        con.execute(f"insert into cite_readings select * from read_csv('{cr_path}', header = true, all_varchar = true)")
    con.execute("""create or replace temp table _read as select c.charge_id from charges c join cite_readings r on c.source_id = r.source_id
                   and c.action_id = r.action_id and c.statute_printed = r.statute_printed
                   where c.statute_id is distinct from r.statute_id or c.statute_sub is distinct from r.statute_sub""")
    con.execute("delete from charge_paragraphs where paragraph_id not like 'us:cfr:%' and charge_id in (select charge_id from _read)")
    n = con.execute("""update charges set statute_id = r.statute_id, statute_sub = r.statute_sub, statute_method = 'read_from_held_text',
                       link_level = case when charges.charge_id in (select charge_id from _read) then null else charges.link_level end,
                       link_basis = case when charges.charge_id in (select charge_id from _read) then null else charges.link_basis end
                       from cite_readings r where charges.source_id = r.source_id and charges.action_id = r.action_id
                       and charges.statute_printed = r.statute_printed""").fetchone()[0]
    stats['statute_read_from_held_text'] = dict(readings=con.execute('select count(*) from cite_readings').fetchone()[0], rows=n)
    log('readings from held text', stats['statute_read_from_held_text'])
    con.execute("""create or replace temp table _pl as
        select c.charge_id, c.statute_id || regexp_extract(c.statute_sub, '^\\(([a-z])\\)', 1) as new_id,
               nullif(regexp_replace(c.statute_sub, '^\\([a-z]\\)', ''), '') as new_sub
        from charges c
        where c.source_id <> 'eousa_lions' and c.statute_id like 'us:usc:%' and regexp_matches(c.statute_sub, '^\\([a-z]\\)')
          and c.statute_id in (select id from federal_rules.nodes where kind = 'statute')
          and not exists (select 1 from federal_rules.nodes p where p.parent = c.statute_id)""")
    con.execute("delete from _pl where new_id not in (select id from federal_rules.nodes where kind = 'statute')")
    con.execute("delete from charge_paragraphs where paragraph_id not like 'us:cfr:%' and charge_id in (select charge_id from _pl)")
    n = con.execute("""update charges set statute_id = p.new_id, statute_sub = p.new_sub, statute_method = 'parenthesized_letter_is_section',
                       link_level = null, link_basis = null from _pl p where charges.charge_id = p.charge_id""").fetchone()[0]
    stats['statute_parenthesized_letter_is_section'] = dict(rows=n, by_section=dict(con.execute('select new_id, count(*) from _pl group by 1 order by 2 desc').fetchall()))
    log('parenthesized letter read as a lettered section', stats['statute_parenthesized_letter_is_section'])
    st = dangling_counts('after_corrections')
    years_cfr = collections.defaultdict(set)
    src_cfr = collections.defaultdict(set)
    n_cfr = collections.Counter()
    for rid, y, src, n in con.execute(f'\n            select c.cfr_section_id, coalesce(year(c.charge_date), ci.docket_year), coalesce(cs.charge_source_printed, c.source_id), count(*)\n            from charges c left join cases ci using (case_id) left join sources cs using (source_id)\n            where c.cfr_section_id is not null and c.cfr_section_id {NOT_NODE} group by 1, 2, 3').fetchall():
        if y:
            years_cfr[rid].add(y)
        src_cfr[rid].add(src)
        n_cfr[rid] += n
    years_st = collections.defaultdict(set)
    src_st = collections.defaultdict(set)
    for sid, y, src in con.execute("""
            select c.statute_id, coalesce(year(c.charge_date), ci.docket_year), coalesce(cs.charge_source_printed, c.source_id)
            from charges c left join cases ci using (case_id) left join sources cs using (source_id)
            where c.statute_id is not null and c.statute_id <> '' group by all""").fetchall():
        rs = respell(sid)
        if rs in st:
            if y:
                years_st[rs].add(y)
            src_st[rs].add(src)
    wanted = {(r.split(':')[2], r.split(':', 3)[3]) for r in n_cfr if r.startswith('us:cfr:') and r.count(':') == 3}
    log('history: CFR ids', len(n_cfr), '| statute ids', len(st))
    ch = cr.CfrHistory(con, tree, AMEND, wanted)
    rows = []
    for rid in sorted(n_cfr):
        if rid.startswith('us:cfr:') and rid.count(':') == 3:
            r = ch.explain(rid, sorted(years_cfr[rid]))
        else:
            r = dict(cited_id=rid, id_kind='cfr_section', outcome='not_found', rule='not_a_cfr_section_id', reason='not shaped like a CFR section id')
        r['charge_rows'] = n_cfr[rid]
        rows.append(r)
    for sid in sorted(st):
        r = uh.explain(tree, sid, sorted(years_st[sid]), src_st[sid])
        r['charge_rows'] = st[sid]
        rows.append(r)
    osucc = cr.official_successors(os.path.join(ROOT, 'US/rules/cfr/rule_versions/out/successor_map.csv'))
    have_rows = {r['cited_id']: r for r in rows}
    stub_rows = dict(con.execute("""select cfr_section_id, count(*) from charges where cfr_section_id in (select unnest(?::varchar[]))
                                    group by 1""", [sorted(set(osucc) & tree.stub)]).fetchall())
    n_fill = n_new = 0
    for old_id, ms in osucc.items():
        succs = list(dict.fromkeys((m['successor_id'] for m in ms if m.get('mapping') == 'table row' and m.get('successor_id') in tree.cfr)))
        if not succs and (not any((m.get('mapping') == 'deleted' for m in ms))):
            continue
        m0 = ms[0]
        cite = f'{old_id.split(':')[2]} CFR {old_id.split(':')[3]}'
        to = '; '.join(dict.fromkeys((m['successor_printed'].replace('&amp;', '&') for m in ms if m.get('successor_id') in succs)))
        reason = f'{cite} (in parts) is {to} in the official table' if succs else f'{cite} is deleted in the official table'
        ev = dict(rule='official_successor_table', evidence=(m0.get('source_quote') or '')[:300], evidence_source=m0.get('source_url'))
        if old_id in have_rows and (not have_rows[old_id].get('successor_ids')):
            have_rows[old_id].update(outcome='moved' if succs else 'removed', successor_ids=';'.join(succs) or None, reason=reason, **ev)
            n_fill += 1
        elif old_id in stub_rows and old_id not in have_rows:
            rows.append(dict(cited_id=old_id, id_kind='cfr_section', outcome='moved' if succs else 'removed', successor_ids=';'.join(succs) or None, reason=reason + '; the rules database keeps the id only as a stub', charge_rows=stub_rows[old_id], **ev))
            n_new += 1
    stats['official_successor_table'] = dict(table_rows=len(osucc), filled=n_fill, stub_rows_added=n_new)
    log('official successor table', stats['official_successor_table'])
    stats['uslm_release'] = uh.release
    con.execute("""create or replace table cited_ids_not_in_rules(cited_id varchar, id_kind varchar, outcome varchar, rule varchar,
                   removed_date date, date_basis varchar, successor_ids varchar[], applies_through_cfr_section_id varchar, heading varchar,
                   reason varchar, evidence varchar, evidence_source varchar, n_charge_rows bigint)""")
    succ = lambda v: [x for x in re.split('\\s*;\\s*', v) if x] if v else None
    con.executemany('insert into cited_ids_not_in_rules values (?,?,?,?,?,?,?,?,?,?,?,?,?)', [[
        r.get('cited_id'),
        r.get('id_kind'),
        r.get('outcome'),
        r.get('rule'),
        r.get('removed_on') or None,
        r.get('date_basis'),
        succ(r.get('successor_ids')),
        r.get('applies_through'),
        r.get('heading'),
        r.get('reason'),
        r.get('evidence'),
        r.get('evidence_source'),
        r.get('charge_rows'),
    ] for r in rows])
    con.execute('drop table if exists cited_id_not_in_rules')
    have = {r[0] for r in con.execute('select cited_id from cited_ids_not_in_rules').fetchall()}
    miss_cfr = con.execute(f'select count(*) from charges where cfr_section_id is not null and cfr_section_id {NOT_NODE}\n                               and cfr_section_id not in (select cited_id from cited_ids_not_in_rules)').fetchone()[0]
    miss_st = [s for s in st if s not in have]
    stats['table'] = dict(con.execute("""select id_kind || ' ' || outcome, count(*) || ' ids, ' || sum(n_charge_rows) || ' rows'
                                         from cited_ids_not_in_rules group by 1 order by 1""").fetchall())
    stats['table_by_rule'] = [list(r) for r in con.execute("""select id_kind, outcome, rule, count(*), sum(n_charge_rows) from cited_ids_not_in_rules
                                                            group by all order by 1, 2, 5 desc""").fetchall()]
    stats['unexplained'] = dict(cfr_rows=miss_cfr, statute_ids=len(miss_st))
    for k, v in stats['table'].items():
        log('  ', k, v)
    con.commit()
    os.makedirs(paths.LOAD_STATS, exist_ok=True)
    json.dump(stats, atomic_open(f'{paths.LOAD_STATS}/cite_resolution.json', 'w'), indent=1)
    if miss_cfr or miss_st:
        log('FAILED: ids cited by charges that are neither nodes nor rows of cited_ids_not_in_rules', miss_cfr, miss_st[:10])
        sys.exit(1)
    log('done')
if __name__ == '__main__':
    require_working_root()
    main()
