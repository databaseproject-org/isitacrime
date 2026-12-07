"""Match civil penalties in the rules database to the relevant regulations."""


import hashlib
import re

CIVIL_OWNER_LEVELS = ('civil penalty', 'civil pointer')
KIND = {'statute': 'statute', 'unit': 'unit', 'regulation': 'regulation', 'instrument': 'instrument', 'other': 'body of law'}
PROVENANCE = ('civil read targets folded into penalty_targets by us/build/civil_routing.py fold() from civil_penalty_targets '
              '(us/build/loaders/usc_civil_penalties.py, read {read})')


def lid(p):
    return 'derivation-' + hashlib.sha256(p.encode()).hexdigest()[:12]


def cite_of(sid, sub):
    p = (sid or '').split(':')
    return f'{p[2]} U.S.C. {p[3]}{sub or ""}' if len(p) == 4 and p[1] == 'usc' else None


STOP = {'a', 'an', 'the', 'any', 'of', 'or', 'and', 'to', 'by', 'under', 'this', 'such', 'other', 'known', 'violation', 'relating', 'issued',
        'prescribed', 'promulgated'}


def content(s):

    return {w[:-1] if len(w) > 4 and w.endswith('s') and not w.endswith('ss') else w
            for w in re.findall(r'[a-z0-9]+', (s or '').lower()) if w not in STOP and len(w) > 2}


def grant_without_cite(con, sid, quote, unit_named):


    cw = content(quote)
    best = None
    for tid, sw, q, iu in con.execute("""select target_id, subject_words, quote, issued_under_statute_ids from penalty_targets
                                         where statute_id = ? and (target_kind = 'regulation' or instrument_class = 'regulation or general rule')
                                         and owner_level not in ('civil penalty', 'civil pointer')""", [sid]).fetchall():
        k = content(sw or q)
        if len(k) >= 2 and (k <= cw or (len(k) >= 4 and len(k - cw) <= 1)):
            sec = [r[0] for r in con.execute("""select distinct m.statute_id from penalty_scopes s, unnest(s.target_ids) u(t)
                                                join penalty_scope_sections m on m.scope_id = s.scope_id where u.t = ? and m.in_scope order by 1""", [tid]).fetchall()]
            g = sec or list(iu or [])
            if g and (best is None or len(k) > best[0]):
                best = (len(k), g, tid)
    if best:
        return best[1], f'issued under: the decided grant of {best[2]}, the same words in the same section ({len(best[1])} sections; us/build/civil_routing.py)'
    if re.search(r'\bthereunder\b', quote or '', re.I) and unit_named:
        uid = unit_id(con, unit_named)
        mem = members(con, uid) if uid else []
        if mem:
            return mem, f'issued under: {unit_named} ("thereunder": the unit the civil read names, {len(mem)} sections; us/build/civil_routing.py)'
    return None, None


def unit_id(con, unit_named):


    s = re.sub(r'\s*\([^)]*\)\s*$', '', unit_named or '').strip()
    m = (re.fullmatch(r'(?P<t>\d+)\s+U\.S\.C\.\s+chapter\s+(?P<c>[0-9A-Za-z\-]+)(?:,\s+subchapter\s+(?P<s>[0-9A-Za-z\-]+))?', s)
         or re.fullmatch(r'chapter\s+(?P<c>[0-9A-Za-z\-]+)\s+of\s+title\s+(?P<t>\d+)', s)
         or re.fullmatch(r'(?P<t>\d+)\s+U\.S\.C\.\s+subchapter\s+(?P<s>[0-9A-Za-z\-]+)\s+of\s+chapter\s+(?P<c>[0-9A-Za-z\-]+)', s))
    if not m:
        return None
    uid = f"us:usc:{m.group('t')}:ch:{m.group('c')}" + (f":subch:{m.group('s')}" if m.groupdict().get('s') else '')
    return uid if con.execute('select count(*) from nodes where id = ?', [uid]).fetchone()[0] else None


def members(con, uid):

    return [r[0] for r in con.execute("""with recursive d(id) as (select ? union all select n.id from nodes n join d on n.parent = d.id
                                          where n.kind like 'usc_%' or n.kind = 'statute') select d.id from d join nodes n using (id) where n.kind = 'statute'
                                          order by 1""", [uid]).fetchall()]


EXCEPT = re.compile(r'\(except\s+(?:sections?\s+)?([^)]*(?:\([^)]*\)[^)]*)*)\)', re.I)


def unit_exceptions(con, owner_id, unit_named, uid, mem):


    num = re.search(r'chapter\s+([0-9A-Za-z\-]+)', unit_named or '')
    out, part = set(), set()
    for (txt,) in con.execute("""select coalesce(subject_words, target_text, quote) from penalty_targets where owner_id = ? and target_kind = 'unit'""",
                              [owner_id]).fetchall():
        if not txt or not num or not re.search(rf'\bchapter\s+{re.escape(num.group(1))}\b', txt):
            continue
        sub = re.search(r'subchapter\s+([IVXL]+)', txt)
        if uid.count(':subch:') and sub and not uid.endswith(':subch:' + sub.group(1)):
            continue
        for ex in EXCEPT.findall(txt):
            title = uid.split(':')[2]
            for tok in re.split(r',\s*(?:and\s+)?|\s+and\s+', ex.replace('–', '-')):
                tok = tok.strip()
                m = re.fullmatch(r'(\d+[A-Za-z]?)\s*-\s*(\d+[A-Za-z]?)', tok)
                if m:
                    lo, hi = m.groups()
                    out |= {s for s in mem if lo <= s.split(':')[3] <= hi and len(s.split(':')[3]) == len(lo)}
                    continue
                m = re.fullmatch(r'(\d+[A-Za-z]?)(\(.*)?', tok)
                if m:
                    (part if m.group(2) else out).add(f'us:usc:{title}:{m.group(1)}')
    return out, part


UNIT_OVERRIDES = {'us:usc:47:362': 'us:usc:47:ch:5:subch:III:part:II'}

UNIT_GRANTS = True


def grant_of_unit(con, owner_id, unit_named, quote, scoped):


    if scoped or re.search(r'\bthereunder\b', quote or '', re.I) or not unit_named:
        return None, None
    uid = unit_id(con, unit_named)
    over = UNIT_OVERRIDES.get((owner_id or '').split('!')[0])
    if over and con.execute('select count(*) from nodes where id = ?', [over]).fetchone()[0]:
        uid, unit_named = over, f'{unit_named} narrowed to "this part" ({over.split(":", 3)[3]})'
    mem = members(con, uid) if uid else []
    if not mem:
        return None, None
    out, part = unit_exceptions(con, owner_id, unit_named, uid, mem)
    g = [s for s in mem if s not in out]
    note = f'; less {len(out)} excepted' if out else ''
    note += f'; {len(part)} excepted in part kept' if part else ''
    return g, f'issued under: {unit_named} (the unit the civil read names, {len(g)} sections{note}; us/build/civil_routing.py)'


def fold(con, build_number=None):


    have = {r[0] for r in con.execute("select table_name from duckdb_tables() where database_name = current_database()").fetchall()}
    if 'civil_penalty_targets' not in have or 'penalty_targets' not in have:
        return {}
    rid = (con.execute("select read_id from table_sources where table_name = 'civil_penalty_targets'").fetchone() or [None])[0]
    if rid is None:
        from us.build.typed_tables import civil_read_id
        rid = civil_read_id()
    prov = PROVENANCE.format(read=rid)
    cols = [r[0] for r in con.execute("describe penalty_targets").fetchall()]

    basis = dict(con.execute("select unnest(target_ids), scope_basis from penalty_scopes").fetchall()) if 'penalty_scopes' in have else {}
    scoped = set(basis)
    rows = []
    for (tid, oid, sid, pos, kind, ikind, tsid, sub, tpara, uwords, unamed, quote) in con.execute(
            """select target_id, owner_id, statute_id, position, target_kind, instrument_kind, target_statute_id, subsection,
                      target_paragraph_id, unit_words, unit_named, quote from civil_penalty_targets order by target_id""").fetchall():
        tk = KIND.get(kind, 'body of law')
        cite = cite_of(tsid, sub)
        r = dict.fromkeys(cols)
        r.update(target_id=tid, owner_level='civil pointer' if '!civil_pointer:' in oid else 'civil penalty', owner_id=oid, statute_id=sid,
                 position=pos, target_kind=tk, route={'statute': 'section', 'unit': 'unit'}.get(tk), subsection=sub,
                 target_paragraph_id=tpara, subject_words=uwords if tk == 'unit' else None,
                 target_text=cite or (uwords if tk == 'unit' else None) or quote, role='conduct',
                 resolved_by='civil read cite, resolved by us/build/loaders/usc_civil_penalties.py' if tsid else "civil read's words",
                 issued_under_statute_ids=[tsid] if tk == 'regulation' and tsid else None,
                 issued_under_rule=f'issued under: named section, 1 sections (civil read: {cite}; us/build/civil_routing.py)' if tk == 'regulation' and tsid else None, quote=quote,
                 instrument_class='regulation or general rule' if tk == 'regulation' else ('individual instrument' if tk == 'instrument' else None),
                 other_kind=ikind if tk == 'instrument' else (kind if tk == 'body of law' else None),
                 target_statute_id=tsid, provenance_kind='model read + script', read_id=rid, load_id=lid(prov),
                 scope_basis=basis.get(tid))
        if tk == 'regulation' and not tsid:
            g, rule = grant_without_cite(con, sid, quote, unamed)
            if not g and UNIT_GRANTS:
                g, rule = grant_of_unit(con, oid, unamed, quote, tid in scoped)
            if g:
                r.update(issued_under_statute_ids=g, issued_under_rule=rule)
        rows.append(r)
    clash = con.execute("select count(*) from penalty_targets where target_id in (select target_id from civil_penalty_targets)").fetchone()[0]
    assert not clash, f'{clash} civil target ids already in penalty_targets'
    if rows:
        con.executemany(f"insert into penalty_targets ({', '.join(cols)}) values ({', '.join('?' * len(cols))})", [[r[c] for c in cols] for r in rows])
        if 'loads' in have:
            lcols = [r[0] for r in con.execute("describe loads").fetchall()]
            row = {'load_id': lid(prov), 'script': 'us/build/civil_routing.py', 'inputs': None, 'build_number': build_number, 'source_texts': None, 'note': prov}
            con.execute(f"insert into loads ({', '.join(lcols)}) values ({', '.join('?' * len(lcols))}) on conflict do nothing", [row.get(c) for c in lcols])
    for reg in ('table_sources', 'column_sources'):
        if reg in have:
            con.execute(f"delete from {reg} where table_name = 'civil_penalty_targets'")
    con.execute('drop table civil_penalty_targets')
    return {'civil targets folded': len(rows), 'read_id': rid,
            'by kind': dict(con.execute("""select target_kind, count(*) from penalty_targets where owner_level in ('civil penalty', 'civil pointer')
                                           group by 1 order by 1""").fetchall())}
