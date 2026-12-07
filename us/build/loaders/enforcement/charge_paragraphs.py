"""Resolve paragraph citations in charges against the text of federal rules."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import require_working_root
from us.build.atomic import atomic_open
import collections
import json
import os
import re
import sys
from pathlib import Path
from us.build.loaders.enforcement import derived as D
from us.build.loaders.enforcement import paths as paths

def cfr_designations(p):
    return re.findall('\\(([^)]*)\\)', p or '')

def usc_tokens(sub):
    s = (sub or '').strip()
    if not s:
        return None
    if s.startswith('('):
        toks = re.findall('\\(([^)]*)\\)', s)
        return toks if toks and ''.join((f'({t})' for t in toks)) == s.replace(' ', '') else None
    if re.fullmatch('[a-z]{1,2}(?:\\d+)?(?:[A-Z]{1,2})?(?:[a-z]{1,3})?(?:\\d+)?', s):
        return re.findall('[a-z]+|\\d+|[A-Z]+', s)
    return None

def main():
    con = D.connect(rules=True)
    R = 'federal_rules'
    rows = con.execute(f"select json_extract_string(attrs, '$.section') as sec, id, json_extract_string(attrs, '$.chain') as chain,\n                                  json_extract_string(attrs, '$.structure') as st, json_extract(attrs, '$.embedded') as emb,\n                                  json_extract_string(attrs, '$.address_shared') as shared\n                           from {R}.nodes where kind = 'paragraph' and json_extract_string(attrs, '$.role') = 'structural'\n                             and json_extract_string(attrs, '$.section') is not null\n                           order by sec, try_cast(json_extract_string(attrs, '$.order') as bigint), id").fetchall()
    addr = dict(con.execute(f"select id, address from {R}.nodes where address is not null and id like 'us:cfr:%'").fetchall())
    flat, shared = (set(), set())
    cmap = collections.defaultdict(dict)
    for sec, pid, chain, st, emb, sh in rows:
        if st == 'flat':
            flat.add(sec)
            continue
        if not chain or '“' in chain:
            continue
        if sh:
            shared.add(pid)
        cmap[sec].setdefault(chain, (pid, False))
        acc = chain
        for e in json.loads(emb) if emb else []:
            acc += e
            cmap[sec].setdefault(acc, (pid, True))
    secs = dict(con.execute(f"select id, label from {R}.nodes where kind = 'cfr_section'").fetchall())
    uaddr = dict(con.execute(f"select id, address from {R}.nodes where address is not null and id like 'us:usc:%#%'").fetchall())
    ushared = {r[0] for r in con.execute(f"select id from {R}.nodes where kind = 'usc_paragraph' and json_extract_string(attrs, '$.address_shared') is not null").fetchall()}
    uset = collections.defaultdict(dict)
    for uid in uaddr:
        sec, path = uid.split('#', 1)
        uset[sec][path] = uid
    stat_nodes = {r[0] for r in con.execute(f"select id from {R}.nodes where kind = 'statute'").fetchall()}
    D.log('rules maps: cfr sections', len(cmap), 'flat', len(flat), 'usc sections', len(uset), 'statutes', len(stat_nodes))
    stats = collections.Counter()
    n_stale = con.execute("""delete from charge_paragraphs where rowid in (select p.rowid from charge_paragraphs p join charges c using (charge_id)
        where (p.paragraph_id like 'us:cfr:%' and (c.cfr_paragraph is null or c.cfr_section_id is null
                   or (p.paragraph_id <> c.cfr_section_id and p.paragraph_id not like c.cfr_section_id || '#%')))
           or (p.paragraph_id not like 'us:cfr:%' and (c.statute_sub is null or c.statute_id is null
                   or (p.paragraph_id <> c.statute_id and p.paragraph_id not like c.statute_id || '#%'))))""").fetchone()[0]
    chain_of = {pid: chain for sec_, pid, chain, st_, emb_, sh_ in rows if chain}
    runin = [r[0] for r in con.execute(f"select id from {R}.nodes where kind = 'paragraph'\n                                           and json_extract_string(attrs, '$.run_in_heading') is not null").fetchall()]
    D.temp_table(con, 'runin', [('id', 'text')], [(x,) for x in runin])
    moved = []
    for rid, cid, pid, sec, par in con.execute("""select p.rowid, p.charge_id, p.paragraph_id, c.cfr_section_id, c.cfr_paragraph
                                                  from charge_paragraphs p join charges c using (charge_id) join runin r on r.id = p.paragraph_id
                                                  where c.cfr_paragraph is not null""").fetchall():
        toks = cfr_designations(par)
        m = cmap.get(sec, {})
        old_chain = chain_of.get(pid)
        if not old_chain:
            continue
        for drop in range(len(toks)):
            key = ''.join((f'({t})' for t in toks[:len(toks) - drop]))
            hit = m.get(key)
            if hit and hit[0] != pid and key.startswith(old_chain) and (len(key) > len(old_chain)):
                method = ('exact_embedded' if hit[1] else 'exact') if drop == 0 else f'ancestor:{drop}'
                if hit[0] in shared:
                    method += '_shared'
                moved.append((rid, hit[0], addr.get(hit[0]) or '', method))
                break
    D.temp_table(con, 'rin_moved', [('rid', 'int'), ('node', 'text'), ('address', 'text'), ('method', 'text')], moved)
    n_moved = con.execute("""update charge_paragraphs set paragraph_id = m.node, paragraph_address = nullif(m.address, ''), method = m.method
                             from rin_moved m where charge_paragraphs.rowid = m.rid""").fetchone()[0]
    stats['cfr_rows_repointed_from_run_in_heading'] = n_moved
    stats['rows_removed_cite_changed'] = n_stale
    cfr_pairs = con.execute("""select cfr_section_id, cfr_paragraph, count(*) from charges c0 where cfr_paragraph is not null and cfr_paragraph <> ''
                               and not exists (select 1 from charge_paragraphs p where p.charge_id = c0.charge_id and p.paragraph_id like 'us:cfr:%') group by 1, 2""").fetchall()
    usc_pairs = con.execute("""select statute_id, statute_sub, count(*) from charges c0 where statute_sub is not null and statute_sub <> '' and statute_id is not null
                               and not exists (select 1 from charge_paragraphs p where p.charge_id = c0.charge_id and p.paragraph_id not like 'us:cfr:%') group by 1, 2""").fetchall()
    cmaprows, umaprows = ([], [])
    for sec, par, n in cfr_pairs:
        stats['cfr_charges_with_paragraph'] += n
        if not sec or (sec not in secs and sec not in cmap):
            stats['cfr_unlinked_no_section_node'] += n
            continue
        toks = cfr_designations(par)
        m = cmap.get(sec, {})
        if sec in flat and (not m):
            cmaprows.append((sec, par, sec, addr.get(sec) or secs.get(sec) or sec, 'section_flat'))
            stats['cfr_section_flat'] += n
            continue
        for drop in range(len(toks) + 1):
            key = ''.join((f'({t})' for t in toks[:len(toks) - drop]))
            if drop == len(toks):
                if sec in flat:
                    cmaprows.append((sec, par, sec, addr.get(sec) or secs.get(sec) or sec, 'section_flat'))
                    stats['cfr_section_flat'] += n
                    break
                cmaprows.append((sec, par, sec, secs.get(sec) or sec, 'ancestor_section'))
                stats['cfr_ancestor_section'] += n
                break
            hit = m.get(key)
            if hit:
                pid, emb = hit
                method = ('exact_embedded' if emb else 'exact') if drop == 0 else f'ancestor:{drop}'
                if pid in shared:
                    method += '_shared'
                cmaprows.append((sec, par, pid, addr.get(pid) or '', method))
                stats['cfr_' + method.split(':')[0]] += n
                break
    for sid, sub, n in usc_pairs:
        stats['usc_charges_with_sub'] += n
        toks = usc_tokens(sub)
        if toks is None or sid not in stat_nodes:
            stats['usc_unlinked'] += n
            continue
        m = uset.get(sid, {})
        low = {k.lower(): v for k, v in m.items()}
        done = False
        for drop in range(len(toks)):
            path = '.'.join(toks[:len(toks) - drop])
            hit, how = (m.get(path), 'exact') if m.get(path) else (low.get(path.lower()), 'exact_ignoring_case') if low.get(path.lower()) else (None, '')
            if hit:
                method = how if drop == 0 else f'ancestor:{drop}'
                if hit in ushared:
                    method += '_shared'
                umaprows.append((sid, sub, hit, uaddr[hit], method))
                stats['usc_' + method.split(':')[0]] += n
                done = True
                break
        if not done:
            umaprows.append((sid, sub, sid, '', 'ancestor_section'))
            stats['usc_ancestor_section'] += n
    D.temp_table(con, 'cm', [('cfr_section_id', 'text'), ('cfr_paragraph', 'text'), ('node', 'text'), ('address', 'text'), ('method', 'text')], cmaprows)
    D.temp_table(con, 'um', [('statute_id', 'text'), ('statute_sub', 'text'), ('node', 'text'), ('address', 'text'), ('method', 'text')], umaprows)
    n0 = con.execute('select count(*) from charge_paragraphs').fetchone()[0]
    con.execute("""insert into charge_paragraphs select c.charge_id, m.node, nullif(m.address, ''), m.method from charges c
                   join cm m on m.cfr_section_id = c.cfr_section_id and m.cfr_paragraph = c.cfr_paragraph
                   where not exists (select 1 from charge_paragraphs p where p.charge_id = c.charge_id and p.paragraph_id like 'us:cfr:%')
                     and rtrim(lower(coalesce(c.cfr_printed, ''))) not like '%(old)'""")
    n_old = con.execute("""delete from charge_paragraphs where paragraph_id like 'us:cfr:%' and charge_id in (select charge_id from charges
                           where rtrim(lower(coalesce(cfr_printed, ''))) like '%(old)')""").fetchone()[0]
    stats['cfr_former_text_rows_removed'] = n_old
    con.execute("""insert into charge_paragraphs select c.charge_id, m.node, nullif(m.address, ''), m.method from charges c
                   join um m on m.statute_id = c.statute_id and m.statute_sub = c.statute_sub
                   where not exists (select 1 from charge_paragraphs p where p.charge_id = c.charge_id and p.paragraph_id not like 'us:cfr:%')""")
    con.execute('checkpoint')
    n1 = con.execute('select count(*) from charge_paragraphs').fetchone()[0]
    print(json.dumps({'charge_paragraph_rows_added': n1 - n0, 'total': n1, 'stats': dict(stats)}, indent=1))
    by = con.execute("""select c.source_id, cp.method, count(*) from charge_paragraphs cp join charges c using (charge_id)
                        where c.subject_kind = 'agency_action' group by 1, 2 order by 1, 3 desc""").fetchall()
    os.makedirs(paths.LOAD_STATS, exist_ok=True)
    json.dump(by, atomic_open(f'{paths.LOAD_STATS}/charge_paragraph_by_agency_source.json', 'w'))
if __name__ == '__main__':
    require_working_root()
    sys.exit(main())
