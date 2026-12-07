"""Link place rules to locations and activities using the supplied reference tables."""


from us.build.resources import reference_input
import csv
import json
import os
import re
from collections import Counter, defaultdict
from pathlib import Path

from us.build import alias_resolutions

NPS_LANE = 'nps_compendia_20261012'

DESIGNATION_MECHANISMS = ('ofac_sdn', 'bis_entity_list', 'bis_denied_persons', 'itar_debarment', 'bis_unverified', 'bis_meu')

ENTITY_CONFIDENCE = ('high', 'medium')


TEXT_KINDS = ('name', 'official name', 'unit within', 'former table name', 'other spelling', 'abbreviated name', 'older name')
DESIGNATION_WORD = re.compile(r'\b(National|Refuge|Forests?|Grasslands?|Monument|Park|Hatchery|Preserve|Seashore|Lakeshore|Parkway|Trail|'
                              r'District|Area|Center|Memorial|Battlefield|Site|Riverway|Region|Unit|Reserve|Sanctuary)\b')
STATE_KINDS = ('state name', 'postal abbreviation', 'older abbreviation', 'other name', 'other abbreviation')
NEXT_STOP = re.compile(r'^[ -]*(River|Rivers|Lake|Lakes|Sound|Street|Avenue|Bay|Canyon|Trail|Trails|Road|County|Counties|City|Beach|Island|'
                       r'Islands|Strait|Gulf|Valley|Peninsula|National|Basin|Harbor|Creek|Point|Pass|Passes|Gorge|Range|Desert|Mountains?|'
                       r'Territory|State|Department|Long-Term)\b')
PREV_STOP = re.compile(r'(Lake|Gulf of|Mount|Mt\.|Fort|Port|Lower|Upper)\s*$')


UNIT_KINDS = ('unit name',)


LOCK_KINDS = ('CFR lock name',)
REACH_AFTER = re.compile(r'^(?:\s*(?:and|&)\s*Dams?)?\s*(?:to|through|thru|and|-|–|—)\s', re.I)
REACH_BEFORE = re.compile(r'\b(?:from|between|to|through|and)\s+(?:the\s+)?$', re.I)
NATION = 'us:place:united-states'


BROAD_ZONES = ('coast guard district', 'coast guard sector', 'corps division', 'corps district')

SINGLE_BASES = ('places loader', 'NPS unit code', 'parent entry', 'listed place named', 'one state named', "one state named (the feed's state field)",
                'park named in the entry id', 'nationwide', 'Corps office named')
MULTI_BASES = ('several listed places named', 'several states named', "several states named (the feed's state field)",
               'place and Corps office named',
               'state and listed place named')
CORPS_KINDS = ('corps division', 'corps district')

NOT_FINER = ('state', 'nation', 'coast guard district', 'corps division', 'corps district')


def _read(path):
    return list(csv.DictReader(open(path, encoding='utf-8'))) if path.exists() else []


def _norm_text(s):
    return re.sub(r'\s+', ' ', (s or '')).strip().lower()


def _states(v):
    return [s for s in re.split(r'[;,]\s*', v or '') if s]


def apply_place_corrections(con, R):


    rows = _read(reference_input('RC_PLACE_LISTS_DIR', 'places') / 'place_corrections.csv') + _read(reference_input('RC_PLACE_LISTS_DIR', 'places') / 'fws_place_corrections.csv')
    state_place = dict(con.execute(f"select state, place_id from {R}.places where kind = 'state'").fetchall())
    n = Counter()
    for r in rows:
        pid, f = r['place_id'], r['field']
        cur = con.execute(f'select name, kind, place_type, state from {R}.places where place_id = ?', [pid]).fetchone()
        if cur is None:
            raise SystemExit(f'place_corrections.csv names {pid}, which the places table does not hold')
        if f == 'merge_into':
            if not con.execute(f'select count(*) from {R}.places where place_id = ?', [r['new_value']]).fetchone()[0]:
                raise SystemExit(f"place_corrections.csv merges {pid} into {r['new_value']}, which the places table does not hold")
            con.execute(f'update {R}.place_rules set place_id = ? where place_id = ?', [r['new_value'], pid])
            con.execute(f"""update {R}.places set member_places = list_distinct(list_transform(member_places,
                            x -> case when x = ? then ? else x end)) where kind = 'state'""", [pid.split(':', 2)[2], r['new_value'].split(':', 2)[2]])
            con.execute(f'delete from {R}.places where place_id = ?', [pid])
        elif f in ('name', 'kind', 'place_type'):
            old = {'name': cur[0], 'kind': cur[1], 'place_type': cur[2]}[f]
            if (old or '') != r['old_value']:
                raise SystemExit(f'place_corrections.csv expects {pid}.{f} = {r["old_value"]!r}, found {old!r}')
            con.execute(f'update {R}.places set "{f}" = ? where place_id = ?', [r['new_value'], pid])
        elif f == 'state':
            if (cur[3] or '') != r['old_value']:
                raise SystemExit(f'fws_place_corrections.csv expects {pid}.state = {r["old_value"]!r}, found {cur[3]!r}')
            old, new = set(_states(cur[3])), set(_states(r['new_value']))
            bad = sorted(new - set(state_place))
            if bad:
                raise SystemExit(f'a state correction of {pid} names states the places table does not hold: {bad}')
            con.execute(f'update {R}.places set state = ? where place_id = ?', [r['new_value'] or None, pid])
            member = pid.split(':', 2)[2]
            for s in old - new:
                if s in state_place:
                    con.execute(f'update {R}.places set member_places = list_filter(member_places, x -> x <> ?) where place_id = ?',
                                [member, state_place[s]])
            for s in new - old:
                con.execute(f"""update {R}.places set member_places = list_append(coalesce(member_places, []::varchar[]), ?)
                                where place_id = ? and not list_contains(coalesce(member_places, []::varchar[]), ?)""", [member, state_place[s], member])
        else:
            raise SystemExit(f'place_corrections.csv cannot change {f}')
        n[f] += 1
    return dict(n)


def drop_missing_members(con, R):


    ids = {r[0].split(':', 2)[2] for r in con.execute(f'select place_id from {R}.places').fetchall()}
    gone = []
    for pid, m in con.execute(f"select place_id, member_places from {R}.places where kind = 'state'").fetchall():
        keep = [x for x in m if x in ids]
        if len(keep) != len(m):
            gone += [f'{pid}: {x}' for x in m if x not in ids]
            con.execute(f'update {R}.places set member_places = ? where place_id = ?', [keep, pid])
    return gone


def add_place_units(con, R):

    rows = _read(reference_input('RC_PLACE_LISTS_DIR', 'places') / 'place_units.csv')
    if not rows:
        return {}
    have = {r[0] for r in con.execute(f'select place_id from {R}.places').fetchall()}
    dup = sorted({r['place_id'] for r in rows} & have)
    if dup or len({r['place_id'] for r in rows}) != len(rows):
        raise SystemExit(f'place_units.csv adds places the places table already holds or lists one twice: {dup[:10]}')
    agencies = {r[0] for r in con.execute(f'select agency_id from {R}.agencies').fetchall()}
    bad = sorted({r['managing_agency_id'] for r in rows if r['managing_agency_id'] and r['managing_agency_id'] not in agencies})
    if bad:
        raise SystemExit(f'place_units.csv names agencies the agency table does not hold: {bad}')
    states = {r[0] for r in con.execute(f"select state from {R}.places where kind = 'state'").fetchall()}
    bad = sorted({s for r in rows for s in (r['state'] or '').split(';') if s and s not in states})
    if bad:
        raise SystemExit(f'place_units.csv names unknown states: {bad}')
    con.executemany(f"""insert into {R}.places (place_id, name, kind, place_type, state, managing_agency_id, source, source_url, site_listed, site_rules,
                        member_places, nps_unit, stub, details) values (?, ?, ?, ?, ?, ?, ?, ?, false, 0, []::varchar[], null, false, ?)""",
                    [[r['place_id'], r['name'], r['kind'], r['place_type'], r['state'] or None, r['managing_agency_id'] or None, r['source'],
                      r['source_url'] or None, json.dumps({**json.loads(r['details'] or '{}'), 'added_as_unit': True}, ensure_ascii=False)] for r in rows])
    return dict(Counter(r['kind'] for r in rows))


def load_place_aliases(con, R):
    con.execute(f"""create table {R}.place_aliases (place_id varchar, alias varchar, alias_kind varchar, source varchar,
                    primary key (place_id, alias, alias_kind))""")
    rows = _read(reference_input('RC_PLACE_LISTS_DIR', 'places') / 'place_aliases.csv')
    seen = {(r['place_id'], r['alias'], r['alias_kind']) for r in rows}

    for extra in ('place_unit_aliases.csv', 'fws_place_aliases.csv'):
        more = [r for r in _read(reference_input('RC_PLACE_LISTS_DIR', 'places') / extra) if (r['place_id'], r['alias'], r['alias_kind']) not in seen]
        seen |= {(r['place_id'], r['alias'], r['alias_kind']) for r in more}
        rows += more
    resolved = list(alias_resolutions.place_aliases(
        (r['place_id'], r['alias'], r['alias_kind'], r['source']) for r in rows
    ))
    con.executemany(f'insert into {R}.place_aliases values (?, ?, ?, ?)', resolved)
    bad = con.execute(f'select count(*) from {R}.place_aliases where place_id not in (select place_id from {R}.places)').fetchone()[0]
    if bad:
        raise SystemExit(f'place_aliases.csv names {bad} aliases of places the places table does not hold')
    return len(resolved)


class Matcher:


    def __init__(self, con, R):
        al = con.execute(f'select place_id, alias, alias_kind from {R}.place_aliases').fetchall()
        kind = dict(con.execute(f'select place_id, kind from {R}.places').fetchall())
        by_alias = defaultdict(set)
        lock_alias = set()
        for pid, a, k in al:
            if kind.get(pid) != 'state' and ((k in TEXT_KINDS and len(a) >= 8 and ' ' in a and DESIGNATION_WORD.search(a))
                                             or (k in UNIT_KINDS and len(a) >= 6) or k in LOCK_KINDS):
                by_alias[a.lower()].add(pid)
                if k in LOCK_KINDS:
                    lock_alias.add(a.lower())
        self.place_of = {a: next(iter(p)) for a, p in by_alias.items() if len(p) == 1}
        self.lock_alias = lock_alias & set(self.place_of)
        self.place_rx = re.compile(r'(?<![A-Za-z])(' + '|'.join(re.escape(a) for a in sorted(self.place_of, key=len, reverse=True)) + r')(?![A-Za-z])', re.I)
        st = defaultdict(set)
        for pid, a, k in al:
            if kind.get(pid) == 'state' and k in STATE_KINDS:
                st[(a, k)].add(pid)
        self.names = {a: next(iter(p)) for (a, k), p in st.items() if k in ('state name', 'other name', 'other abbreviation')}
        self.postal = {a: next(iter(p)) for (a, k), p in st.items() if k == 'postal abbreviation'}
        self.old = {a: next(iter(p)) for (a, k), p in st.items() if k == 'older abbreviation'}
        self.name_rx = re.compile(r'(?<![A-Za-z])(' + '|'.join(re.escape(a) for a in sorted(self.names, key=len, reverse=True)) + r')(?![A-Za-z])')
        oldp = '|'.join(re.escape(a[:-1] if a.endswith('.') else a).replace(r'\ ', ' ?') for a in sorted(self.old, key=len, reverse=True))
        self.old_rx = re.compile(r'(?:^|, |,|\band |\(|-)(' + oldp + r')(\.|(?=$|[,;:)]))')
        self.postal_rx = re.compile(r'(?:, ?| and | ?/ ?|-|\()(' + '|'.join(self.postal) + r')(?=$|[ ,;:.)/\-]|\s+and\b)|(?<= )(' + '|'.join(self.postal) + r')$')
        self.old_key = {(a[:-1] if a.endswith('.') else a).replace(' ', ''): p for a, p in self.old.items()}

    def place_hits(self, text):

        out = {}
        t = text or ''
        for m in self.place_rx.finditer(t):
            a = m.group(1).lower()
            if a in self.lock_alias and (REACH_AFTER.match(t[m.end():]) or REACH_BEFORE.search(t[:m.start()])):
                continue
            out.setdefault(self.place_of[a], m.group(1))
        return out

    def places(self, text):
        return set(self.place_hits(text))

    def state_hits(self, text):

        t = text or ''
        if not t or t.isupper():
            return {}
        out = {}
        for m in self.name_rx.finditer(t):
            if NEXT_STOP.match(t[m.end():]) or PREV_STOP.search(t[:m.start()]):
                continue
            out.setdefault(self.names[m.group(1)], m.group(1))
        for m in self.old_rx.finditer(t):
            out.setdefault(self.old_key[m.group(1).replace(' ', '')], m.group(1))
        for m in self.postal_rx.finditer(t):
            out.setdefault(self.postal[m.group(1) or m.group(2)], m.group(1) or m.group(2))
        return out

    def states(self, text):
        return set(self.state_hits(text))


def move_designations(con, R):


    d = reference_input('RC_DESIGNATIONS_DIR', 'designations')
    if not (d / 'designations.parquet').exists():
        return {}
    con.execute(f"create table {R}.designations as select * from read_parquet('{d / 'designations.parquet'}') order by designation_id")
    con.execute(f"""create table {R}.designation_entity as select * from read_parquet('{d / 'designation_entity.parquet'}')
                    where confidence in ({', '.join(repr(c) for c in ENTITY_CONFIDENCE)}) order by designation_id""")
    con.execute(f"create temp table moving as select entry_id, designation_id from read_parquet('{d / 'removed_place_rule_ids.parquet'}')")
    n_ids = con.execute('select count(*) from moving').fetchone()[0]
    found = con.execute(f'select count(*) from {R}.place_rules where entry_id in (select entry_id from moving)').fetchone()[0]
    lists = con.execute(f"""select count(*) from {R}.place_rules where json_extract_string(details, '$.cols.mechanism_id') in
                            ({', '.join(repr(m) for m in DESIGNATION_MECHANISMS)})""").fetchone()[0]
    if not (n_ids == found == lists):
        raise SystemExit(f'designations: {n_ids} ids to move, {found} of them in place_rules, {lists} designation list rows in place_rules')
    bad = con.execute(f'select count(*) from moving where designation_id not in (select designation_id from {R}.designations)').fetchone()[0]
    if bad:
        raise SystemExit(f'designations: {bad} moved rows name a designation the table does not hold')
    out = {'designations': con.execute(f'select count(*) from {R}.designations').fetchone()[0],
           'designation_entity': con.execute(f'select count(*) from {R}.designation_entity').fetchone()[0],
           'place_rules_moved': found}
    for t, col in (('place_rule_types', 'entry_id'), ('activity_matches', 'from_id')):
        out[f'{t}_removed'] = con.execute(f'select count(*) from {R}.{t} where {col} in (select entry_id from moving)').fetchone()[0]
        con.execute(f'delete from {R}.{t} where {col} in (select entry_id from moving)')
    con.execute(f'delete from {R}.place_rules where entry_id in (select entry_id from moving)')
    con.execute("insert into moved_place_entries select entry_id, 'designations' from moving")
    con.execute('drop table moving')
    return out


def match_place_rules(con, R):

    con.execute(f'alter table {R}.place_rules add column place_basis varchar')
    con.execute(f'alter table {R}.place_rules add column pulls varchar[]')
    con.execute(f'alter table {R}.place_rules add column merged_entry_ids varchar[]')
    con.execute(f'alter table {R}.place_rules add column current_entry_id varchar')
    con.execute(f"update {R}.place_rules set place_basis = 'places loader' where place_id is not null")
    con.execute(f"update {R}.place_rules set pulls = [coalesce(source_lane, source, 'first compendium extraction run')]")
    m = Matcher(con, R)
    places = set(r[0] for r in con.execute(f'select place_id from {R}.places').fetchall())
    code = {a: p for p, a in con.execute(f"select place_id, alias from {R}.place_aliases where alias_kind = 'NPS unit code'").fetchall()}
    names_of = defaultdict(set)
    for p, a in con.execute(f"select place_id, alias from {R}.place_aliases").fetchall():
        names_of[p].add(_norm_text(a))
    rows = con.execute(f"""select entry_id, source, source_lane, place_id, place_name, state, stub, text,
                                  json_extract_string(details, '$.cols.instrument_title') title,
                                  json_extract_string(details, '$.cols.mechanism_id') mech,
                                  json_extract_string(json_extract_string(details, '$.cols.extra_json'), '$.unit_code') unit_code,
                                  json_extract_string(details, '$.sub_of') sub_of, json_extract_string(details, '$.tree_place') tree_place
                           from {R}.place_rules""").fetchall()
    cols = ['entry_id', 'source', 'lane', 'place_id', 'place_name', 'state', 'stub', 'text', 'title', 'mech', 'unit_code', 'sub_of', 'tree_place']
    rows = [dict(zip(cols, r)) for r in rows]
    by_id = {r['entry_id']: r for r in rows}
    upd = {}

    def setp(r, pid, basis):
        r['place_id'] = pid
        upd.setdefault(r['entry_id'], {}).update(place_id=pid, place_basis=basis)

    def group(r):
        if r['stub']:
            return 'stubs'
        if r['lane'] == NPS_LANE:
            return NPS_LANE
        if r['source'] == 'place_types_subentry':
            return 'place_types_subentry'
        return r['lane'] or r['source']

    before = Counter((group(r), r['place_id'] is not None) for r in rows)


    nps_check = Counter()
    for r in rows:
        if r['lane'] == NPS_LANE and r['place_id'] is None:
            pid = code.get((r['unit_code'] or '').lower())
            if pid:
                setp(r, pid, 'NPS unit code')

                nps_check['name is an alias of the park' if _norm_text(r['place_name']) in names_of[pid] else 'name not an alias of the park'] += 1


    older = defaultdict(list)
    for r in rows:
        if r['source'] == 'compendium' and not r['stub'] and r['place_id']:
            older[(r['place_id'], _norm_text(r['text']))].append(r['entry_id'])
    dropped = {}
    taken = Counter()
    for r in sorted((r for r in rows if r['lane'] == NPS_LANE and r['place_id']), key=lambda x: x['entry_id']):
        k = (r['place_id'], _norm_text(r['text']))
        if k in older and taken[k] < len(older[k]):
            keep = older[k][taken[k]]
            taken[k] += 1
            dropped[r['entry_id']] = keep
    merged = defaultdict(list)
    for d, keep in dropped.items():
        merged[keep].append(d)
    for keep, ds in merged.items():
        upd.setdefault(keep, {}).update(merged_entry_ids=sorted(ds), pulls=['compendium', NPS_LANE])


    fixed_name = {}
    for r in rows:
        t, p = r['title'] or '', r['place_name'] or ''
        if r['source'] == 'local_rules' and p and t and p != t and t.endswith(p):
            cut = len(t) - len(p)
            if p[0].islower() or not p[0].isalnum() or t[cut - 1].isalpha():
                fixed_name[r['entry_id']] = t
    for r in rows:
        if r['source'] == 'place_types_subentry':
            par = by_id.get(r['sub_of'] or '')
            if par is not None and (not r['place_name'] or r['place_name'] == par['place_name']):
                new = fixed_name.get(par['entry_id'], par['place_name'])
                if new and new != r['place_name']:
                    fixed_name[r['entry_id']] = new
    for eid, n in fixed_name.items():
        upd.setdefault(eid, {})['place_name'] = n
        by_id[eid]['place_name'] = n


    links = {}
    zone_kind = dict(con.execute(f'select place_id, kind from {R}.places').fetchall())
    alias_src = 'place_aliases crosswalk, searched in the rule name and title'

    def match(r, extra_text=''):
        fields = [r['place_name'] or '', r['title'] or '']
        hit = {}
        for f in fields:
            for p, w in m.place_hits(f).items():
                hit.setdefault(p, w)
        if not hit and extra_text:
            hit = m.place_hits(extra_text)
        hit = {p: w for p, w in hit.items() if p in places}
        st = {}
        for f in fields:
            for p, w in m.state_hits(f).items():
                st.setdefault(p, w)
        st = {p: w for p, w in st.items() if p in places}


        if hit and not (st and all(zone_kind.get(p) in BROAD_ZONES for p in hit)):
            basis = 'listed place named' if len(hit) == 1 else 'several listed places named'
            return [(p, 'listed place named', w, alias_src) for p, w in sorted(hit.items())], basis
        if st:
            basis = 'one state named' if len(st) == 1 else 'several states named'
            return [(p, 'state named', w, alias_src) for p, w in sorted(st.items())], basis
        return [], 'no listed place named'

    def place_all(r, found, basis):

        if found:
            links[r['entry_id']] = found
        else:
            links.pop(r['entry_id'], None)
        u = upd.setdefault(r['entry_id'], {})
        if len(found) == 1:
            setp(r, found[0][0], basis)
        else:
            r['place_id'] = None
            u.pop('place_id', None)
            u['place_basis'] = basis

    for r in rows:
        if r['place_id'] is not None or r['stub'] or r['source'] == 'place_types_subentry' or r['entry_id'] in dropped:
            continue
        if r['lane'] == 'feeds' and r['mech'] and r['mech'].startswith('faa'):
            if (r['place_name'] or '').upper() == 'UNITED STATES' or 'US-Wide' in (r['state'] or ''):
                said = r['place_name'] if (r['place_name'] or '').upper() == 'UNITED STATES' else (r['state'] or '').strip()
                place_all(r, [(NATION, 'nationwide', said, "the flight restriction's place name or state field")] if NATION in places else [],
                          'nationwide')
                continue
            found, basis = match(r)
            if not found and r['state']:


                toks = [t.strip() for t in re.split(r'[/,;]', r['state']) if t.strip()]
                hits = ({m.postal[t]: t for t in toks if t in m.postal} or m.state_hits(r['state'].replace('/', ', '))
                        or {m.names[a]: a for a in m.names if a == r['state'].strip()})
                hits = {p: w for p, w in hits.items() if p in places}
                if hits:
                    found = [(p, 'state named', w, "the flight restriction's state field") for p, w in sorted(hits.items())]
                    basis = "one state named (the feed's state field)" if len(hits) == 1 else "several states named (the feed's state field)"
        else:


            found, basis = match(r)
        place_all(r, found, basis)


    reviewed = defaultdict(list)
    for x in _read(reference_input('RC_PLACE_LISTS_DIR', 'places') / 'place_rule_links.csv'):
        reviewed[x['entry_id']].append(x)
    for e, xs in reviewed.items():
        r = by_id.get(e)
        if r is None or e in dropped:
            raise SystemExit(f'place_rule_links.csv names {e}, which place_rules does not hold')
        b = upd.get(e, {}).get('place_basis') or ('places loader' if r['place_id'] else None)
        if r['stub'] or r['source'] == 'place_types_subentry' or b in ('places loader', 'NPS unit code', 'park named in the entry id'):
            raise SystemExit(f'place_rule_links.csv names {e}, whose place the loader or its own record already sets ({b})')
        bad = [x['place_id'] for x in xs if x['place_id'] not in places]
        if bad or any(not (x['link_basis'] and x['source']) for x in xs) or len({x['place_id'] for x in xs}) != len(xs):
            raise SystemExit(f'place_rule_links.csv: {e} names unknown places {bad}, repeats a place or lacks a basis or source')
        place_all(r, [(x['place_id'], x['link_basis'], x['evidence'] or None, f"reviewed links (place_rule_links.csv): {x['source']}") for x in xs],
                  'read from the source document' if len(xs) == 1 else 'several places read from the source document')


    corps = {p for p, k in zone_kind.items() if k in CORPS_KINDS}
    c_al = defaultdict(set)
    for p, a, k in con.execute(f'select place_id, alias, alias_kind from {R}.place_aliases').fetchall():
        if p in corps and k in ('name', 'unit name', 'other name'):
            c_al[a.lower()].add(p)
    c_al = {a: next(iter(p)) for a, p in c_al.items() if len(p) == 1}
    corps_added = Counter()
    if c_al:
        c_rx = re.compile(r'(?<![A-Za-z])(' + '|'.join(re.escape(a) for a in sorted(c_al, key=len, reverse=True)) + r')(?![A-Za-z])', re.I)
        c_src = 'place_aliases crosswalk (Corps divisions and districts), searched in the rule name and title'
        for r in rows:
            if r['stub'] or r['source'] == 'place_types_subentry' or r['entry_id'] in dropped:
                continue
            named = {}
            for f in (r['place_name'] or '', r['title'] or ''):
                for mm in c_rx.finditer(f):
                    named.setdefault(c_al[mm.group(1).lower()], mm.group(1))
            if not named:
                continue
            cur = list(links.get(r['entry_id']) or [])
            if not cur and r['place_id']:
                b = upd.get(r['entry_id'], {}).get('place_basis') or 'places loader'
                cur = [(r['place_id'], b, None, LOADER_SOURCE.get(b, alias_src))]
            have = {x[0] for x in cur}
            new = [(p, 'Corps office named', w, c_src) for p, w in sorted(named.items()) if p not in have]
            if not new:
                continue
            corps_added['rules'] += 1
            corps_added['links'] += len(new)
            corps_added['rules that kept another place'] += bool(cur)
            if not cur:
                basis = 'Corps office named' if len(new) == 1 else 'place and Corps office named'
            elif len(cur) == 1:
                basis = 'place and Corps office named'
            else:
                basis = upd.get(r['entry_id'], {}).get('place_basis') or 'place and Corps office named'
            place_all(r, cur + new, basis)
            if len(cur + new) > 1:
                upd[r['entry_id']]['place_id'] = ''


    st_code = {p: c for p, c in con.execute(f"select place_id, state from {R}.places where kind = 'state'").fetchall()}
    place_states = {p: set(_states(s)) for p, s in con.execute(f'select place_id, state from {R}.places').fetchall()}
    refine_src = 'place_aliases crosswalk, searched in the rule name and title (a rule the places loader or a named state tied to that state only)'
    refined = Counter()
    for r in rows:
        e = r['entry_id']
        if r['stub'] or e in dropped or e in reviewed:
            continue
        cur = list(links.get(e) or [])
        if not cur and r['place_id']:
            b = upd.get(e, {}).get('place_basis') or 'places loader'
            cur = [(r['place_id'], b, None, LOADER_SOURCE.get(b, alias_src))]
        if len(cur) != 1 or zone_kind.get(cur[0][0]) != 'state':
            continue
        code_ = st_code.get(cur[0][0])
        hit = {}
        for f in (r['place_name'] or '', r['title'] or ''):
            for p, w in m.place_hits(f).items():
                hit.setdefault(p, w)
        new = [(p, 'listed place named', w, refine_src) for p, w in sorted(hit.items())
               if p in places and zone_kind.get(p) not in NOT_FINER and code_ in place_states.get(p, ())


               and not (r['lane'] == 'feeds' and zone_kind.get(p) == 'coast guard sector')]
        refined['rules looked at'] += 1
        if not new:
            continue
        refined['rules given a listed place beside the state'] += 1
        refined['links added'] += len(new)
        place_all(r, cur + new, 'state and listed place named')
        upd[e]['place_id'] = ''


    for r in rows:
        if r['source'] != 'place_types_subentry' or r['place_id'] is not None:
            continue
        par = by_id.get(r['sub_of'] or '')
        if par is not None and links.get(par['entry_id']):
            pl = links[par['entry_id']]
            place_all(r, [(p, 'parent entry', None, f"the entry it was split from ({par['entry_id']})") for p, *_ in pl],
                      'parent entry' if len(pl) == 1 else 'parent entry (several places)')
            continue
        if par is not None and par['place_id']:
            place_all(r, [(par['place_id'], 'parent entry', None, f"the entry it was split from ({par['entry_id']})")], 'parent entry')
            continue
        found, basis = match({**r, 'title': par['title'] if par else ''})
        if found:
            place_all(r, found, basis)
        else:
            upd.setdefault(r['entry_id'], {})['place_basis'] = upd.get(par['entry_id'], {}).get('place_basis', basis) if par else basis


    ev = {}
    try:
        ev = dict(con.execute("""select node, first(evidence order by date) from events where node like 'us:pentry:nps-%' and kind = 'observed'
                                 and coalesce(evidence, '') <> '' group by 1""").fetchall())
        src = dict(con.execute("select node, first(source_url) from events where node like 'us:pentry:nps-%' group by 1").fetchall())
    except Exception:
        src = {}
    cur_text = defaultdict(list)
    cur_slug = defaultdict(list)
    for r in rows:
        if r['source'] == 'compendium' and not r['stub']:
            cur_text[(r['place_id'], _norm_text(r['text']))].append(r['entry_id'])
            cur_slug[(r['place_id'], re.sub(r'-[0-9a-f]{6}$', '', r['entry_id'].split(':', 3)[3]))].append(r['entry_id'])
    for r in rows:
        if not r['stub']:
            continue
        pid = 'us:place:' + r['entry_id'].split(':')[2]
        u = upd.setdefault(r['entry_id'], {})
        if pid in places:
            u.update(place_id=pid, place_basis='park named in the entry id')
            r['place_id'] = pid
        t = ev.get(r['entry_id'])
        if t:
            u.update(text=t, title=t[:90], source_url=src.get(r['entry_id']), source='compendium')
            r['text'] = t
        c = cur_text.get((pid, _norm_text(t))) if t else None
        c = c or cur_slug.get((pid, re.sub(r'-[0-9a-f]{6}$', '', r['entry_id'].split(':', 3)[3])))
        if c and len(c) == 1:
            u['current_entry_id'] = c[0]
        u['pulls'] = ['first compendium extraction run']


    con.execute("""create temp table pr_upd (entry_id varchar, place_id varchar, place_basis varchar, place_name varchar, pulls varchar[],
                   merged_entry_ids varchar[], current_entry_id varchar, text varchar, title varchar, source_url varchar, source varchar)""")
    con.executemany('insert into pr_upd values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                    [[e, u.get('place_id'), u.get('place_basis'), u.get('place_name'), u.get('pulls'), u.get('merged_entry_ids'),
                      u.get('current_entry_id'), u.get('text'), u.get('title'), u.get('source_url'), u.get('source')] for e, u in upd.items()])

    con.execute(f"""update {R}.place_rules p set place_id = case when u.place_id = '' then null else coalesce(u.place_id, p.place_id) end, place_basis = coalesce(u.place_basis, p.place_basis),
                    place_name = coalesce(u.place_name, p.place_name), pulls = coalesce(u.pulls, p.pulls),
                    merged_entry_ids = coalesce(u.merged_entry_ids, p.merged_entry_ids), current_entry_id = coalesce(u.current_entry_id, p.current_entry_id),
                    text = coalesce(u.text, p.text), title = coalesce(u.title, p.title), source_url = coalesce(u.source_url, p.source_url),
                    "source" = coalesce(u.source, p."source")
                    from pr_upd u where u.entry_id = p.entry_id""")
    con.execute('drop table pr_upd')

    con.execute('create temp table pr_drop (entry_id varchar, kept varchar)')
    con.executemany('insert into pr_drop values (?, ?)', list(dropped.items()))
    for t, col in (('place_rule_types', 'entry_id'), ('activity_matches', 'from_id')):
        n = con.execute(f'select count(*) from {R}.{t} where {col} in (select entry_id from pr_drop)').fetchone()[0]
        if n:
            raise SystemExit(f'{n} rows of {t} point at newer-pull duplicates; re-point them before folding')
    con.execute(f'delete from {R}.place_rules where entry_id in (select entry_id from pr_drop)')
    con.execute("insert into moved_place_entries select entry_id, kept from pr_drop")
    con.execute('drop table pr_drop')
    link_info = write_place_rule_places(con, R, links)
    after = Counter((g, p is not None) for g, p in con.execute(f"""select case when stub then 'stubs' when source_lane = '{NPS_LANE}' then '{NPS_LANE}'
            when "source" = 'place_types_subentry' then 'place_types_subentry' else coalesce(source_lane, "source") end, place_id from {R}.place_rules""").fetchall())
    groups = sorted({g for g, _ in before} | {g for g, _ in after})
    return {'by_group': {g: {'rows_before': before[(g, True)] + before[(g, False)], 'placed_before': before[(g, True)],
                             'rows_after': after[(g, True)] + after[(g, False)], 'placed_after': after[(g, True)]} for g in groups},
            'nps_duplicates_folded': len(dropped), 'nps_name_cross_check': dict(nps_check), 'names_fixed': len(fixed_name),
            'place_basis': dict(con.execute(f'select coalesce(place_basis, \'(none)\'), count(*) from {R}.place_rules group by 1 order by 2 desc').fetchall()),
            'place_rule_places': link_info, 'reviewed_links': {'entries': len(reviewed), 'rows': sum(len(v) for v in reviewed.values())},
            'corps_offices_named': dict(corps_added), 'state_only_rules_refined': dict(refined)}


LOADER_SOURCE = {'places loader': 'the places part (us/build/loaders/places.py)',
                 'NPS unit code': 'the unit code of the newer NPS compendium pull, through place_aliases',
                 'park named in the entry id': 'the entry id of the first compendium extraction run'}


def write_place_rule_places(con, R, links):


    con.execute(f"""create table {R}.place_rule_places (entry_id varchar, place_id varchar, link_basis varchar, matched_text varchar,
                    link_source varchar, primary key (entry_id, place_id))""")
    have = {r[0] for r in con.execute(f'select entry_id from {R}.place_rules').fetchall()}
    con.executemany(f'insert into {R}.place_rule_places values (?, ?, ?, ?, ?)',
                    [[e, p, b, w, s] for e, pl in links.items() if e in have for p, b, w, s in pl])
    cases = ' '.join(f"when '{k}' then '{v}'" for k, v in LOADER_SOURCE.items())
    con.execute(f"""insert into {R}.place_rule_places
                    select entry_id, place_id, place_basis, null, case place_basis {cases} end
                    from {R}.place_rules where place_id is not null and entry_id not in (select entry_id from {R}.place_rule_places)""")
    bad = con.execute(f"""select
            (select count(*) from {R}.place_rule_places where place_id not in (select place_id from {R}.places)),
            (select count(*) from {R}.place_rule_places where entry_id not in (select entry_id from {R}.place_rules)),
            (select count(*) from {R}.place_rule_places where link_basis is null or link_source is null),
            (select count(*) from {R}.place_rules p where place_id is not null and
                (select count(*) from {R}.place_rule_places l where l.entry_id = p.entry_id and l.place_id = p.place_id) <> 1),
            (select count(*) from (select entry_id, count(*) n from {R}.place_rule_places group by 1) l join {R}.place_rules p using (entry_id)
                where (n > 1) <> (p.place_id is null))""").fetchone()
    if any(bad):
        raise SystemExit(f'place_rule_places: {bad[0]} unknown places, {bad[1]} unknown rules, {bad[2]} links without a basis or source, '
                         f'{bad[3]} rules whose place_id has no link, {bad[4]} rules whose place_id disagrees with their link count')
    return dict(con.execute(f"""select 'rows', count(*) from {R}.place_rule_places union all
                               select 'rules', count(distinct entry_id) from {R}.place_rule_places union all
                               select 'rules with several places', count(*) from (select entry_id from {R}.place_rule_places group by 1 having count(*) > 1)""").fetchall())


def tidy(con, R):


    con.execute('create or replace temp table moved_place_entries (entry_id varchar, moved_to varchar)')
    out = {'place_corrections': apply_place_corrections(con, R), 'state_members_dropped': drop_missing_members(con, R),
           'place_units': add_place_units(con, R), 'place_aliases': load_place_aliases(con, R)}
    out['designations'] = move_designations(con, R)
    out['place_rules'] = match_place_rules(con, R)
    return out
