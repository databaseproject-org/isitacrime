"""Group agency records by respondent using names supplied in the source records."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import require_working_root
import os
import re
import sys
import json
import time
import difflib
import collections
import unicodedata
from us.build.loaders.enforcement import derived as D
from us.build.loaders.enforcement import paths as paths
US = set('AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC PR GU VI AS MP'.split())
STN = {
    'alabama': 'AL',
    'alaska': 'AK',
    'arizona': 'AZ',
    'arkansas': 'AR',
    'california': 'CA',
    'colorado': 'CO',
    'connecticut': 'CT',
    'delaware': 'DE',
    'florida': 'FL',
    'georgia': 'GA',
    'hawaii': 'HI',
    'idaho': 'ID',
    'illinois': 'IL',
    'indiana': 'IN',
    'iowa': 'IA',
    'kansas': 'KS',
    'kentucky': 'KY',
    'louisiana': 'LA',
    'maine': 'ME',
    'maryland': 'MD',
    'massachusetts': 'MA',
    'michigan': 'MI',
    'minnesota': 'MN',
    'mississippi': 'MS',
    'missouri': 'MO',
    'montana': 'MT',
    'nebraska': 'NE',
    'nevada': 'NV',
    'new hampshire': 'NH',
    'new jersey': 'NJ',
    'new mexico': 'NM',
    'new york': 'NY',
    'north carolina': 'NC',
    'north dakota': 'ND',
    'ohio': 'OH',
    'oklahoma': 'OK',
    'oregon': 'OR',
    'pennsylvania': 'PA',
    'rhode island': 'RI',
    'south carolina': 'SC',
    'south dakota': 'SD',
    'tennessee': 'TN',
    'texas': 'TX',
    'utah': 'UT',
    'vermont': 'VT',
    'virginia': 'VA',
    'washington': 'WA',
    'west virginia': 'WV',
    'wisconsin': 'WI',
    'wyoming': 'WY',
    'district of columbia': 'DC',
    'puerto rico': 'PR',
}
SUF = {'inc', 'incorporated', 'llc', 'ltd', 'limited', 'corp', 'corporation', 'co', 'company', 'lp', 'llp', 'lllp', 'plc', 'pllc', 'pc', 'na', 'sa', 'nv', 'bv', 'gmbh', 'ag', 'llc.', 'the'}
FOREIGN = {'ltd', 'limited', 'gmbh', 'ag', 'sa', 'nv', 'bv', 'plc'}
STOP = {'unknown', 'none', 'na', 'n a', 'tbd', 'various', 'not available', 'anonymous', 'not provided', 'redacted', 'unnamed'}
FRBRE = re.compile("^(.*?),\\s*([A-Z][A-Za-z .\\']+?),\\s*(%s)$" % '|'.join(sorted(STN, key=len, reverse=True)), re.I)
THR = float(os.environ.get('FUZZ_THR', '0.95'))
_nc = {}

def norm(s):
    r = _nc.get(s)
    if r is not None:
        return r
    x = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
    x = re.split('\\b(?:d/b/a|dba|doing business as|a/k/a|aka|f/k/a|fka|formerly)\\b', x)[0]
    x = re.sub(',?\\s*et\\.? al\\.?.*$', '', x)
    x = x.replace('&', ' and ')
    x = re.sub('[^a-z0-9 ]+', ' ', x)
    t = x.split()
    while t and t[0] == 'the':
        t = t[1:]
    foreign = False
    while t and t[-1] in SUF:
        if t[-1] in FOREIGN:
            foreign = True
        t = t[:-1]
    r = ' '.join(t) + (' ~ltd' if foreign and t else '')
    if len(r) < 3 or r in STOP:
        r = ''
    _nc[s] = r
    return r

def main():
    con = D.connect()
    have = D.tables(con)
    msha = {a: (m, v) for a, m, v in con.execute('select action_id, mine_id, violator_id from msha_detail').fetchall()}
    fm = {a: d for a, d, inv in con.execute('select action_id, dot_number, invalid_dot_flag from fmcsa_case').fetchall() if d and (not inv)}
    ph = {a: o for a, o in con.execute('select action_id, operator_id from phmsa_case').fetchall() if o}
    fra = {a: o for a, o in con.execute('select action_id, respondent_code from fra_case').fetchall() if o}
    fsis = {a: o for a, o, last in con.execute('select action_id, est_no, last_report from fsis_admin_action').fetchall() if o and (last or '') >= 'FY2008'}
    usc = {a: (mid, vin if vt == 'IMO Number' and vin else None) for a, mid, vt, vin in con.execute('select action_id, vessel_misle_id, vin_type, vin from uscg_deficiency').fetchall()}
    fdic = {}
    if 'fdic_order' in have:
        fdic = {a: cn.strip() for a, cn in con.execute("select action_id, cert_numbers from fdic_order where cert_numbers is not null and cert_numbers <> ''").fetchall() if ';' not in cn}
    D.log('details', len(msha), len(fm), len(ph), len(fra), len(fsis), len(usc), len(fdic))

    def ids_of(agency, action_id):
        u, x = ([], [])
        if agency == 'MSHA':
            m = msha.get(action_id)
            if m:
                if m[1]:
                    u.append(('msha_violator_id', str(m[1])))
                if m[0]:
                    x.append(('msha_mine_id', str(m[0])))
        elif agency == 'FMCSA':
            d = fm.get(action_id)
            if d:
                u.append(('fmcsa_dot_number', str(d)))
        elif agency == 'PHMSA':
            o = ph.get(action_id)
            if o:
                u.append(('phmsa_operator_id', str(o)))
        elif agency == 'FRA':
            o = fra.get(action_id)
            if o:
                u.append(('fra_respondent_code', str(o)))
        elif agency == 'FSIS':
            o = fsis.get(action_id)
            if o:
                u.append(('fsis_establishment_no', str(o)))
        elif agency == 'FDIC':
            o = fdic.get(action_id)
            if o:
                u.append(('fdic_cert', o))
        elif agency == 'EPA':
            p = action_id.split(':')
            if len(p) >= 3:
                sysn = {'sdwa_viol': 'epa_sdwa_pwsid', 'rcra_viol': 'epa_rcra_handler_id', 'air_viol': 'epa_icis_air_id'}.get(p[1])
                if sysn:
                    u.append((sysn, p[2]))
        return (u, x)

    def row_nodes(agency, org, state, action_id):
        u, x = ids_of(agency, action_id)
        if agency == 'USCG':
            m = usc.get(action_id)
            if not m or not m[0]:
                return (None, [], [], org, '')
            ids = [('uscg_misle_vessel_id', str(m[0]))]
            if m[1]:
                ids.append(('imo_number', str(m[1])))
            return (None, ids, [], org, '')
        st = state or ''
        nm = org or ''
        if agency in ('frb', 'occ'):
            mm = FRBRE.match(nm)
            if mm and ' and ' not in nm.lower():
                nm, st = (mm.group(1), STN[mm.group(3).lower()])
        n = norm(nm)
        return ('n:%s|%s' % (n, st) if n else None, u, x, org, st)
    par = {}

    def find(x):
        r = x
        while par.get(r, r) != r:
            r = par[r]
        while par.get(x, x) != r:
            par[x], x = (r, par[x])
        return r

    def union(a, b):
        par.setdefault(a, a)
        par.setdefault(b, b)
        ra, rb = (find(a), find(b))
        if ra != rb:
            par[rb] = ra
        return ra != rb
    rows = con.execute("select action_id, source_label, respondent_org, state from agency_action where respondent_is_individual = 'no' or source_label = 'USCG' order by rowid").fetchall()
    D.log('rows read', len(rows))
    namestat = collections.defaultdict(lambda: [0, 0])
    AG = {}

    def agbit(a):
        if a not in AG:
            AG[a] = 1 << len(AG)
        return AG[a]
    for aid, ag, org, st in rows:
        nn, u, x, disp, st2 = row_nodes(ag, org, st, aid)
        nodes = ['i:%s:%s' % i for i in u]
        if nn:
            s = namestat[nn]
            s[0] += 1
            s[1] |= agbit(ag)
            for n in nodes:
                union(nn, n)
            par.setdefault(nn, nn)
        elif nodes:
            for n in nodes[1:]:
                union(nodes[0], n)
            par.setdefault(nodes[0], nodes[0])
    D.log('pass A nodes', len(par), 'name keys', len(namestat))
    bynorm = collections.defaultdict(set)
    for nn in namestat:
        n, st = nn[2:].rsplit('|', 1)
        if st:
            bynorm[n].add(find(nn))
    sl_joined = 0
    for nn in list(namestat):
        n, st = nn[2:].rsplit('|', 1)
        if not st and (len(n.split()) >= 3 or len(n) >= 14) and (len(bynorm.get(n, ())) == 1):
            if union(next(iter(bynorm[n])), nn):
                sl_joined += 1
    comp = collections.defaultdict(lambda: [collections.Counter(), 0])
    for nn, (k, m) in namestat.items():
        cc = comp[find(nn)]
        cc[0][nn] += k
        cc[1] |= m
    blocks = collections.defaultdict(list)
    for r, (cn, mask) in comp.items():
        top = cn.most_common(1)[0][0]
        n, st = top[2:].rsplit('|', 1)
        if not st or len(n) < 8:
            continue
        toks = n.split()
        blocks[st, toks[0], toks[1][:2] if len(toks) > 1 else ''].append((r, n, mask, top))
    sig = lambda n: ''.join(re.findall('\\d+', n))
    fz, skipped = ([], 0)
    for key, lst in blocks.items():
        if len(lst) < 2:
            continue
        if len(lst) > 1500:
            skipped += 1
            continue
        lst.sort(key=lambda t: len(t[1]))
        for i in range(len(lst)):
            ri, ni, mi, ti = lst[i]
            for j in range(i + 1, len(lst)):
                rj, nj, mj, tj = lst[j]
                if len(nj) > len(ni) * 1.15 + 2:
                    break
                if mi & mj or sig(ni) != sig(nj) or ('~ltd' in ni) != ('~ltd' in nj):
                    continue
                ti_, tj_ = (ni.split(), nj.split())
                dif = list((collections.Counter(ti_) - collections.Counter(tj_)).elements()) + list((collections.Counter(tj_) - collections.Counter(ti_)).elements())
                if any((len(w) < 4 for w in dif)):
                    continue
                core_i = [w for w in ti_ if w != '~ltd']
                if len(core_i) <= 2 and len(dif) == 2 and (dif[0] + 's' == dif[1] or dif[1] + 's' == dif[0]):
                    continue
                sm = difflib.SequenceMatcher(None, ni, nj, autojunk=False)
                if sm.real_quick_ratio() < THR or sm.quick_ratio() < THR:
                    continue
                if sm.ratio() >= THR:
                    fz.append((ri, rj))
    fz_applied = sum((1 for ri, rj in fz if union(ri, rj)))
    D.log('stateless joined', sl_joined, 'fuzzy pairs', len(fz), 'applied', fz_applied, 'blocks skipped', skipped)
    roots = {}
    names = collections.defaultdict(collections.Counter)
    states = collections.defaultdict(collections.Counter)
    idents = collections.defaultdict(set)
    subtype = {}
    ag_of = collections.defaultdict(set)
    assign = []
    for aid, ag, org, st in rows:
        nn, u, x, disp, st2 = row_nodes(ag, org, st, aid)
        node = nn if nn else 'i:%s:%s' % u[0] if u else None
        if node is None:
            continue
        root = find(node)
        e = roots.get(root)
        if e is None:
            e = roots[root] = len(roots) + 1
        assign.append((aid, e))
        names[e][disp] += 1
        if st2:
            states[e][st2] += 1
        for i in u + x:
            idents[e].add((i[0], i[1], ag))
        if ag == 'USCG':
            subtype[e] = 'vessel'
        ag_of[e].add(ag)
    del rows, par
    cn_act = collections.Counter((e for _, e in assign))
    ent = []
    for e in roots.values():
        st = states[e].most_common(1)[0][0] if states[e] else None
        ent.append((e, names[e].most_common(1)[0][0], 'organization', subtype.get(e, 'firm_or_facility'), 'US' if st in US else None, st, cn_act[e], len(ag_of[e]), ','.join(sorted(ag_of[e]))))
    con.execute('create or replace table entity(entity_id bigint primary key, canonical_name varchar, kind varchar, entity_type varchar, country varchar, state varchar, n_actions bigint, n_agencies bigint, agencies varchar)')
    D.temp_table(con, 'ent_in', [
        ('entity_id', 'int'),
        ('canonical_name', 'text'),
        ('kind', 'text'),
        ('entity_type', 'text'),
        ('country', 'text'),
        ('state', 'text'),
        ('n_actions', 'int'),
        ('n_agencies', 'int'),
        ('agencies', 'text'),
    ], ent)
    con.execute('insert into entity select * from ent_in order by entity_id')
    con.execute('create or replace table entity_identifier(entity_id bigint, id_system varchar, id_value varchar, source varchar, confidence varchar)')
    D.temp_table(con, 'ei_in', [('entity_id', 'int'), ('id_system', 'text'), ('id_value', 'text'), ('source', 'text'), ('confidence', 'text')], [(e, sy, v, ag, 'printed_by_source') for e, s in idents.items() for sy, v, ag in s])
    con.execute('insert into entity_identifier select * from ei_in order by entity_id, id_system, id_value')
    D.temp_table(con, 'asg', [('action_id', 'text'), ('entity_id', 'int')], assign)
    con.execute('update agency_action set entity_id = null where entity_id is not null')
    con.execute('update agency_action a set entity_id = asg.entity_id from asg where a.action_id = asg.action_id')
    con.execute('checkpoint')
    st = {
        'fuzzy_threshold': THR,
        'fuzzy_candidate_pairs': len(fz),
        'fuzzy_merges_applied': fz_applied,
        'blocks_skipped_too_big': skipped,
        'stateless_joined': sl_joined,
        'entities': len(roots),
        'actions_with_entity': len(assign),
        'identifiers': con.execute('select count(*) from entity_identifier').fetchone()[0],
    }
    os.makedirs(paths.LOAD_STATS, exist_ok=True)
    json.dump(st, open(f'{paths.LOAD_STATS}/entities.json', 'w'), indent=1)
    D.log(st)
if __name__ == '__main__':
    require_working_root()
    main()
