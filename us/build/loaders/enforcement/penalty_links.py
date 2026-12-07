"""Resolve statutory and regulatory penalty paths."""
from pathlib import Path
from us.build.resources import configured_path, required_path
import os
import re
SCOPE_RANK = {'own_section': 0, 'named_section': 1, 'act_member': 2, 'unit_member': 3, 'title_member': 4}
REACH_STATUS_RANK = {'settled': 0, 'unsettled': 1, 'excluded': 2}
_LABEL = re.compile('\\(([0-9A-Za-z]{1,6})\\)')
_LEAD = re.compile('^\\s*((?:\\([0-9A-Za-z]{1,6}\\))+)')
_FJC = re.compile('^([a-z]{1,2})(\\d{1,3})?([a-z])?$')
_RANGE = re.compile('\\s*(?:-|–|to\\s|through\\s)')
_GROUPS = re.compile('(?:\\([0-9A-Za-z]{1,6}\\))+')
_ROMAN_ALONE = re.compile('(ii|iii|iv|vi|vii|viii|ix)')
_ROMAN = re.compile('(i|ii|iii|iv|v|vi|vii|viii|ix|x)')
_SUBSECTION = re.compile('[a-z]{1,2}')

def labels(text, keep_case=False):
    m = _LEAD.match(text or '')
    if not m:
        return []
    out = [x if keep_case else x.lower() for x in _LABEL.findall(m.group(1))]
    rest = (text or '')[m.end():]
    if _RANGE.match(rest):
        out = out[:-1]
    return out

def _is_subsection_path(raw):
    return bool(raw) and bool(_SUBSECTION.fullmatch(raw[0])) and (not (len(raw) == 1 and _ROMAN_ALONE.fullmatch(raw[0])))

def own_paths_in_words(text, own_number=''):
    out = []
    text = text or ''
    for m in _GROUPS.finditer(text):
        before = text[:m.start()]
        num = re.search('([0-9][0-9A-Za-z-]*)$', before)
        if num:
            if not (own_number and num.group(1) == own_number):
                break
        elif before and re.search('[A-Za-z.\\])]$', before):
            continue
        raw = _LABEL.findall(m.group(0))
        if not _is_subsection_path(raw):
            continue
        if before and re.search('\\)\\s*(?:-|–|to|through)\\s*$', before):
            continue
        if before and _ROMAN.fullmatch(raw[0]) and re.search('\\)\\s*,?\\s*(?:(?:and|or)\\s+)?$', before):
            continue
        if _RANGE.match(text[m.end():]):
            raw = raw[:-1]
        if raw:
            out.append((tuple((x.lower() for x in raw)), m.start() > 0))
    return out

def charge_path(sub):
    s = (sub or '').strip()
    if not s:
        return []
    if s.startswith('('):
        return labels(s)
    m = _FJC.match(s.lower())
    if m:
        return [x for x in m.groups() if x]
    return []

def tier_paths(cite, statute_cite, paragraphs):
    paths = set()
    m = re.match('\\s*\\d+\\s+U\\.S\\.C\\.\\s+(\\S+)\\s*$', statute_cite or '')
    own_number = m.group(1) if m else ''
    if cite and statute_cite and cite.startswith(statute_cite):
        p = labels(cite[len(statute_cite):])
        if p:
            paths.add(tuple(p))
    later = set()
    for item in paragraphs or []:
        for part in str(item).split(';'):
            for path, is_later in own_paths_in_words(part.strip(), own_number):
                (later if is_later else paths).add(path)
    allp = paths | later
    paths.update((p for p in later if not any((len(q) > len(p) and q[:len(p)] == p for q in allp))))
    return paths

def path_compatible(a, b):
    a, b = (list(a), list(b))
    n = min(len(a), len(b))
    return a[:n] == b[:n]

def penalty_kind_of(con, rules):
    return 'criminal' if con.execute("select count(*) from duckdb_columns() where database_name = ? and table_name = 'regulation_reaches' and column_name = 'penalty_kind'", [rules]).fetchone()[0] else None

def has_relation(con, schema, name):
    q = """select count(*) from duckdb_tables() where database_name = ? and table_name = ?
           union all select count(*) from duckdb_views() where database_name = ? and view_name = ?"""
    return sum((r[0] for r in con.execute(q, [schema, name, schema, name]).fetchall())) > 0

def scope_source(con, rules='rules'):
    return 'linking layer' if has_relation(con, rules, 'penalty_scope_sections') and has_relation(con, rules, 'penalty_scopes') else 'code tree'

def build_statute_punished_by(con, rules='rules', provenance_build='', kind='criminal'):
    src = scope_source(con, rules)
    tb = 'spb' if kind == 'criminal' else 'cspb'
    own = "t.owner_level {} in ('civil penalty', 'civil pointer')".format('not' if kind == 'criminal' else '')
    prov_read = 'Penalty map from federal rules build %s' % provenance_build
    con.execute(f"create or replace temp table {tb} as\n      select t.target_statute_id conduct_section, t.subsection conduct_subsection, t.statute_id penalty_section, t.owner_level, t.owner_id,\n             t.target_id, case when t.route = 'act' then 'act_member' else 'named_section' end match_basis,\n             cast(null as varchar) scope_id, cast(null as varchar) scope_rule, t.quote,\n             '{prov_read}; enforcement step charge_penalty_links.py' provenance\n      from {rules}.penalty_targets t\n      where t.role = 'conduct' and t.target_kind = 'statute' and t.target_statute_id <> t.statute_id and {own}")
    if src == 'linking layer':
        con.execute(f"insert into {tb}\n          select m.statute_id, null, s.statute_id, t.owner_level, t.owner_id, t.target_id,\n                 case when not m.in_scope then 'named_section'    \n                      when s.target_kind = 'whole title' then 'title_member' when s.target_kind = 'statute' then 'act_member' else 'unit_member' end,\n                 s.scope_id, s.rule, t.quote,\n                 '{prov_read}; scope by the linking layer (penalty_scopes rule ' || s.rule || '); enforcement step charge_penalty_links.py'\n          from {rules}.penalty_scopes s, unnest(s.target_ids) u(tid)\n          join {rules}.penalty_targets t on t.target_id = u.tid\n          join {rules}.penalty_scope_sections m on m.scope_id = s.scope_id\n          where t.role = 'conduct' and t.target_kind in ('unit', 'whole title', 'statute') and m.statute_id <> s.statute_id and {own}")
        con.execute(f"delete from {tb} where match_basis = 'act_member' and scope_id is null\n                       and target_id in (select target_id from {tb} where scope_id is not null)")
    else:
        con.execute(f"create or replace temp table unit_member as\n          with recursive up(statute, anc) as (\n            select id, parent from {rules}.nodes where kind = 'statute'\n            union all\n            select up.statute, n.parent from up join {rules}.nodes n on n.id = up.anc where n.parent is not null and n.parent <> '')\n          select distinct statute, anc unit from up\n          where anc in (select target_usc_node_id from {rules}.penalty_targets where target_kind = 'unit' and role = 'conduct')")
        con.execute(f"insert into {tb}\n          select u.statute, null, t.statute_id, t.owner_level, t.owner_id, t.target_id, 'unit_member', null,\n                 'code unit as printed (no scope decision in the rules database yet)', t.quote,\n                 '{prov_read}; scope: the Code unit the target names, its sections in the Code tree (scope decisions of the linking layer not yet in the rules database); enforcement step charge_penalty_links.py'\n          from {rules}.penalty_targets t join unit_member u on u.unit = t.target_usc_node_id\n          where t.role = 'conduct' and t.target_kind = 'unit' and u.statute <> t.statute_id and {own}")
    return src
NAMED_GRANT = """(t.issued_under_rule like 'issued under: named section%' or t.issued_under_rule like 'words name the tier''s own section%'
      or t.issued_under_rule like '\"this section\" in the words%'
      or regexp_full_match(t.issued_under_rule, 'issued under: [0-9]+ named sections [(]re-resolved [0-9-]+[)]')
      or regexp_full_match(t.issued_under_rule, 'words name sections or units [(]reach_basis[.]py[)]: [0-9]+ named sections'))"""
CAP_UNDECIDED_EXPANSIONS = True

def regulation_reach_sql(rules='rules', kind=None):
    cap = f"(v.grant_from = 'issued_under' and not {NAMED_GRANT})" if CAP_UNDECIDED_EXPANSIONS else 'false'
    return f"""\n      select v.cfr_section_id, v.statute_id penalty_statute_id, v.owner_id, v.target_id, v.grant_statute_id,\n             case when {cap} then 'issued_under, an expansion no scope decision covers'\n                  else v.grant_from end grant_basis,\n             v.scope_id, v.precision_rank, v."precision" link_precision, v.unit_check,   -- the grant check (is_pair_check_yes, a boolean) is not carried; no step read it\n             v.in_agency_chapters is_in_agency_chapters,\n             case when v.reach_status = 'settled' and {cap} then 'unsettled' else v.reach_status end reach_status\n      from {rules}.regulation_reaches v join {rules}.penalty_targets t on t.target_id = v.target_id\n      -- the view also holds authorization and predicate targets (a permit issued under a grant, proceeds of a violation):\n      -- they say nothing about what punishes violating the regulation, so they never make a charge link\n      where v."role" = 'conduct'""" + (f" and v.penalty_kind = '{kind}'" if kind else '')

def build_regulation_reach(con, rules='rules', provenance_build=''):
    if not has_relation(con, rules, 'regulation_reaches'):
        raise SystemExit('the rules database has no table regulation_reaches: relink needs the reorganized rules database')
    con.execute(f'create or replace temp table rr as {regulation_reach_sql(rules, penalty_kind_of(con, rules))}')
    return 'linking layer table regulation_reaches'

def load_tier_paths(con, rules='rules'):
    tiers, by_sec, by_off = ({}, {}, {})
    for tid, sn, off, cite, paras, scite in con.execute(f'select t.tier_id, t.statute_id, t.offense_id, t.cite, t.paragraphs, s.cite\n            from {rules}.penalty_tiers t join {rules}.penalty_sections s using (statute_id)').fetchall():
        tiers[tid] = (sn, off, frozenset(tier_paths(cite, scite, paras)))
        by_sec.setdefault(sn, []).append(tid)
        by_off.setdefault(off, []).append(tid)
    return (tiers, by_sec, by_off)

def regulation_reaching_tiers(con, rules='rules'):
    return {r[0] for r in con.execute(f"select distinct tier_id from {rules}.penalty_tier_targets\n            where role = 'conduct' and (target_kind = 'regulation' or (target_kind = 'instrument' and instrument_class = 'regulation or general rule'))").fetchall()}

def env_db():
    from us.build.loaders.enforcement import database as duck
    a = b = duck.ENFORCEMENT_DB
    if a and b and (os.path.realpath(a) != os.path.realpath(b)):
        raise SystemExit('FOUND_DB and RC_ENFORCEMENT_DB name different files; set both to the same copy')
    return a or b
