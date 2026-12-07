"""Load federal place records and their links to the rules that apply."""


from us.build.resources import required_path
try:
    from us.build.atomic import atomic_open
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_open
import csv
import glob
import gzip
import hashlib
import importlib.util
import json
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import pyarrow.parquet as pq

from us.build.lib import ROOT, fingerprint, jdump, slug as lslug, write_table

JUR = 'us'
csv.field_size_limit(10 ** 9)
SKIP_M = {'ofac_sdn', 'bis_entity_list', 'bis_denied_persons', 'itar_debarment', 'bis_unverified', 'bis_meu'}
STN = {"AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
       "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa",
       "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
       "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey",
       "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
       "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
       "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming", "PR": "Puerto Rico",
       "VI": "U.S. Virgin Islands", "GU": "Guam", "AS": "American Samoa", "MP": "Northern Mariana Islands"}
SMALL = {"of", "the", "and", "for", "on", "in", "to", "a", "an", "by", "at"}
KEEP = {"U.S.", "NASA", "FBI", "DEA", "ATF", "IRS", "FDA", "EPA", "OSHA", "FAA", "FCC", "SEC", "NRC", "TVA", "HUD", "USDA",
        "FERC", "FDIC", "NCUA", "OCC", "CFPB", "FEMA", "NOAA", "BLM", "NPS", "VA", "DOE", "DOJ", "DOT", "II", "III", "IV",
        "GSA", "OPM", "CFTC", "FTC", "AID", "MSHA", "PHMSA", "FMCSA", "NHTSA", "FRA", "TSA", "CBP", "ICE", "USCIS"}
UNIT_COLS = ['unit_code', 'name', 'type', 'state', 'compendium_found', 'compendium_url', 'local_file', 'compendium_date', 'date_basis',
             'signing_date', 'page_last_updated', 'parsed', 'provisions', 'restrictive_provisions', 'part7_sections', 'notes']

COMP_FACTS = [('provision_type', 'provision_type'), ('restricts_conduct', 'restricts_conduct'), ('criminal_exposure', 'criminal_exposure'),
              ('criminal_statutes', 'penalty_statute'), ('max_penalty', 'penalty'), ('misdemeanor_felony', 'class'), ('mens_rea', 'mens_rea'),
              ('penalty_basis', 'penalty_basis'), ('operative_verb', 'operative_verb'), ('restates_nationwide_rule', 'restates_nationwide_rule'),
              ('restates_cfr', 'restates_cfr')]
COMP_ATTR_COLS = ['cfr_section', 'section', 'page', 'cite_source', 'n_sub_items', 'shared_document_with', 'item_count', 'parse_version',
                  'federal_law_notice', 'row_class']
LR_COLS = ['rule_id', 'mechanism_id', 'sub_mechanism', 'agency', 'issuing_office', 'instrument_id', 'instrument_title', 'instrument_type',
           'rule_category', 'place_name', 'state', 'place_geometry', 'geometry_source', 'effective_start', 'effective_end', 'status', 'text',
           'restricts_conduct', 'cfr_anchor', 'prohibition_cfr', 'penalty_statute', 'penalty', 'mens_rea', 'criminal', 'source_url',
           'source_format', 'raw_path', 'retrieved_date', 'parse_method', 'confidence', 'source_lane', 'notes', 'extra_json']
LR_FACTS = ['restricts_conduct', 'criminal', 'penalty_statute', 'penalty', 'mens_rea', 'effective_start', 'effective_end', 'status',
            'confidence', 'rule_category']
LR_ATTR_COLS = [c for c in LR_COLS if c not in LR_FACTS and c not in ('rule_id', 'text', 'source_url')]
CFR_RX = re.compile(r'(\d+)\s*C\.?\s*F\.?\s*R\.?\s*(?:§§?|parts?|sections?)?\s*([0-9]+(?:\.[0-9A-Za-z]+)?(?:-[0-9A-Za-z]+)*)', re.I)


FWS_PLACE_NAME_FIX = {'Headquarters Lake, adjacent to the Kenai Refuge Headquarters area, is closed to boating': 'Kenai National Wildlife Refuge'}


def fws_place_type(name):
    if 'National Fish Hatchery' in name:
        return 'National Fish Hatchery'
    if 'Fish Technology Center' in name:
        return 'Fish Technology Center'
    return 'National Wildlife Refuge'


def newest(pattern):
    c = glob.glob(pattern)
    return sorted(c, key=lambda p: int((re.search(r'_v(\d+)\.', p) or [0, 0])[1]))[-1] if c else None


def read_csv(path):
    with open(path, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def slug80(s):
    s = (s or '').lower().replace('&', 'and')
    return re.sub(r'[^a-z0-9]+', '-', s).strip('-')[:80]


def title_case(s):
    out = []
    for i, w in enumerate(s.split()):
        core = w.strip(',;()')
        if core.upper() in KEEP or (core.isupper() and len(core) <= 4 and '.' in core):
            out.append(w.upper() if core.upper() in KEEP else w)
        elif i and core.lower() in SMALL:
            out.append(w.lower())
        else:
            out.append(w[:1].upper() + w[1:].lower())
    return ' '.join(out)


_ENTRY_TR = {ord(c): "'" for c in "‘’‚‛′´`"}
_ENTRY_TR.update({ord(c): '"' for c in "“”„‟″"})
_ENTRY_TR.update({ord(c): "-" for c in "‐‑‒–—―−"})
_ENTRY_TR.update({ord(c): None for c in "​‌‍﻿­"})


def entry_norm(text):

    t = unicodedata.normalize('NFKC', str(text or '')).translate(_ENTRY_TR).lower()
    t = re.sub(r'\s+', ' ', t).strip()
    return re.sub(r'(\.\.\.|…)$', '', t).strip()


def entry_key(unit, text):
    return unit + '|' + hashlib.sha1(entry_norm(text)[:200].encode('utf-8')).hexdigest()


def hist_norm(s):
    return re.sub(r'[^a-z0-9]+', ' ', s.lower()).strip()


def hist_cfr_slug(c):
    c = c.lower().replace('(', '').replace(')', '')
    return re.sub(r'[^a-z0-9.\-]+', '-', c).strip('-')


def cite_section(cite):

    m = CFR_RX.search(cite or '')
    if not m:
        return None
    return f'{JUR}:cfr:{m.group(1)}:{m.group(2).rstrip(".")}'


def cite_sections(text):
    out = []
    for m in CFR_RX.finditer(text or ''):
        i = f'{JUR}:cfr:{m.group(1)}:{m.group(2).rstrip(".")}'
        if i not in out:
            out.append(i)
    return out


def sval(v):
    return '' if v is None else str(v)


def build_places(units, lr, comp_rows):

    fsu = {u['unit_key']: u for u in read_csv(required_path('RC_FOREST_UNITS'))}
    places = {}
    for u in units:
        if u.get('parsed') == 'yes':
            places[f"nps-{u['unit_code']}"] = {
                'id': f"nps-{u['unit_code']}", 'name': u['name'] + (f" {u['type']}" if u.get('type') and u['type'] not in u['name'] else ''),
                'type': 'National Park Service unit', 'state': u['state'], 'source_url': u['compendium_url'], 'doc_date': u['compendium_date'],
                'date_basis': u['date_basis'], 'n_rules': 0}
    n_restr = 0
    for r in comp_rows:
        if r['restricts_conduct'] == 'yes':
            n_restr += 1
            p = places.get(f"nps-{r['unit_code']}")
            if p:
                p['n_rules'] += 1
    lr_site = []
    idx = n_restr
    for r in lr:
        lane, mid = r['source_lane'], r['mechanism_id']
        if (lane or '').startswith('nps_compendia') or mid in SKIP_M:
            lr_site.append(None)
            continue
        g = lambda k: '' if r.get(k) in (None, 'None') else str(r.get(k))
        st = g('state')
        pid = ''
        if lane == 'fs_orders':
            key = g('issuing_office')
            u = fsu.get(key, {})
            pid = f'fs-{slug80(key)}'
            if pid not in places:
                places[pid] = {'id': pid, 'name': u.get('unit') or title_case(key.split('/')[-1].replace('-', ' ')) + ' National Forest',
                               'type': 'National Forest', 'state': u.get('states', st), 'source_url': u.get('orders_page_url', ''), 'n_rules': 0}
        elif mid == 'fws_refuge_specific':
            pname = FWS_PLACE_NAME_FIX.get(g('place_name'), g('place_name'))
            pid = f"fws-{slug80(pname)}"
            if pid not in places:
                places[pid] = {'id': pid, 'name': pname, 'type': fws_place_type(pname), 'state': st, 'n_rules': 0}
        elif mid == 'nps_special_regulations_parts_7_13':
            hit = [q for q in places.values() if q['type'] == 'National Park Service unit' and q['name'].lower().startswith(g('place_name').lower()[:18])]
            pid = hit[0]['id'] if hit else ''
        if pid:
            places[pid]['n_rules'] += 1
        lr_site.append({'site_i': idx, 'pid': pid, 'state': st})
        idx += 1
    st_places = defaultdict(list)
    for q in places.values():
        for s in re.split(r'[;,/ ]+', q.get('state') or ''):
            if s in STN:
                st_places[s].append(q['id'])
    st_other = defaultdict(list)
    for x in lr_site:
        if x and not x['pid']:
            for s in re.split(r'[;,/ ]+', x['state'] or ''):
                if s in STN:
                    st_other[s].append(x['site_i'])
    for s, name in STN.items():
        if st_places.get(s) or st_other.get(s):
            places[f'state-{s.lower()}'] = {'id': f'state-{s.lower()}', 'name': name, 'type': 'State', 'state': s, 'n_rules': len(st_other.get(s, [])),
                                            'member_places': st_places.get(s, [])}
    for x in lr_site:
        if x and not x['pid']:
            x['state_places'] = [f'state-{s.lower()}' for s in re.split(r'[;,/ ]+', x['state'] or '') if s in STN and f'state-{s.lower()}' in places]
    return places, lr_site


def run_v7t_rules(v6_rows):

    spec = importlib.util.spec_from_file_location('impl_rules', required_path('RC_IMPLEMENTATION_MATCHER'))
    rules = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    spec.loader.exec_module(rules)
    PILOT = ('1.5', '2.10', '2.1(b)')

    def pilot_section(r):
        c = r['cfr_section']
        if r['section'] == '2.1' and c.startswith('36 CFR 2.1(b)'):
            return '2.1(b)'
        if r['section'] == '1.5':
            return '1.5'
        if r['section'] == '2.10':
            return '2.10'
        return None
    typed, disp = {}, {}
    for i, r in enumerate(v6_rows):
        s = pilot_section(r)
        key = s if s else r['section']
        restate = bool(r['restate_v6']) or r['restates_nationwide_rule'] == 'yes'
        dsp, ru, _ = rules.classify2(s if s else 'other', r['text_excerpt'], r['restricts_conduct'], restate)
        disp[i] = dsp
        if dsp != 'type':
            continue
        act = rules.MERGE.get(ru['key'], ru['key'])
        typed[i] = (f"cfr-36-{key.replace('(', '-').replace(')', '')}/{act}", act, ru['key'], key)
    return typed, disp, PILOT


def type_id_to_cfr(tid):
    return tid.split('/')[0]


def build(outdir):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    info = {'checks': {}, 'counts': {}}
    prov_file = newest(str(required_path('RC_COMPENDIA_DIR') / 'compendium_provisions_v*.csv'))
    units_file = newest(str(required_path('RC_COMPENDIA_DIR') / 'units_v*.csv'))
    info['inputs'] = {'provisions': Path(prov_file).name, 'units': Path(units_file).name}
    comp = read_csv(prov_file)
    v6 = read_csv(required_path('RC_COMPENDIA_RESTATEMENTS'))
    assert len(comp) == len(v6) and all(all(a[c] == b[c] for c in a) for a, b in zip(comp, v6)), 'Compendium provisions and restatements differ in their shared fields'
    units = read_csv(units_file)
    lr = pq.read_table(required_path('RC_LOCAL_RULES')).to_pylist()
    places, lr_site = build_places(units, lr, comp)
    info['counts']['site_places'] = len(places)

    nodes_places = []
    unit_by_code = {u['unit_code']: (i, u) for i, u in enumerate(units)}
    for u in units:
        pid = f"nps-{u['unit_code']}"
        i, _ = unit_by_code[u['unit_code']]
        q = places.get(pid)
        nodes_places.append({'jurisdiction': JUR, 'id': f'{JUR}:place:{pid}', 'kind': 'place', 'label': q['name'] if q else u['name'],
                             'source_url': u['compendium_url'], 'attrs': {
                                 'place_type': 'National Park Service unit', 'state': u['state'], 'site_listed': bool(q), 'unit_row': i,
                                 'unit': {c: u.get(c, '') for c in UNIT_COLS}, 'site_rules': q['n_rules'] if q else 0}})
    for q in places.values():
        if q['id'].startswith('nps-'):
            continue
        nodes_places.append({'jurisdiction': JUR, 'id': f"{JUR}:place:{q['id']}", 'kind': 'place', 'label': q['name'], 'source_url': q.get('source_url', ''),
                             'attrs': {'place_type': q['type'], 'state': q.get('state', ''), 'site_listed': True, 'site_rules': q['n_rules'],
                                       **({'member_places': q['member_places']} if q.get('member_places') else {})}})
    write_table(nodes_places, 'nodes', outdir / 'nodes__places.parquet')


    PE = f'{JUR}:pentry'
    comp_ids, comp_act_ids = [], []
    used_hist, seen_act = Counter(), Counter()
    seen_nr = Counter()
    for i, r in enumerate(comp):
        u = r['unit_code']
        key = (u, r['cfr_section'], hist_norm(r['text_excerpt'])[:240])
        h = hashlib.sha1('|'.join(key).encode()).hexdigest()[:6]
        words = hist_norm(r['text_excerpt']).split()[:6]
        nid = f"nps-{u}/{hist_cfr_slug(r['cfr_section'])}/{'-'.join(words) if words else 'entry'}-{h}"
        nid = re.sub(r'[^a-z0-9.\-/@]', '', nid)
        used_hist[nid] += 1
        rest = nid.split('/', 1)[1] + ('' if used_hist[nid] == 1 else f'-{used_hist[nid]}')
        comp_ids.append(f'{PE}:nps-{u}:{rest}')
        ah = hashlib.sha1(f"{u}|{r['cfr_section']}|{r['text_excerpt']}".encode()).hexdigest()[:12]
        if r['restricts_conduct'] == 'yes':
            base = f'nps:{u}:{ah}'
            seen_act[base] += 1
            comp_act_ids.append(base if seen_act[base] == 1 else f'{base}-{seen_act[base]}')
        else:
            comp_act_ids.append('')
    assert len(set(comp_ids)) == len(comp_ids)
    lr_ids, lr_place = [], []
    for k, r in enumerate(lr):
        s = lr_site[k]
        pid = s['pid'] if s and s['pid'] else ''
        if not pid and (r['source_lane'] or '').startswith('nps_compendia'):
            m = re.search(r'compendia/([^/]+)/', r['raw_path'] or '')
            if m and f'nps-{m.group(1)}' in places:
                pid = f'nps-{m.group(1)}'
        lr_place.append(pid)
        lr_ids.append(f"{PE}:{pid or 'lr'}:{r['rule_id']}")
    assert len(set(lr_ids)) == len(lr_ids)
    comp_idx = {i: n for n, i in enumerate(comp_ids)}
    rid_to_node = {r['rule_id']: lr_ids[k] for k, r in enumerate(lr)}
    act_rid_to_node = {a: comp_ids[i] for i, a in enumerate(comp_act_ids) if a}
    site_i_of = {}
    n_restr = 0
    for i, r in enumerate(comp):
        if r['restricts_conduct'] == 'yes':
            site_i_of[comp_ids[i]] = n_restr
            n_restr += 1
    for k, s in enumerate(lr_site):
        if s:
            site_i_of[lr_ids[k]] = s['site_i']


    typed, disp, PILOT = run_v7t_rules(v6)
    tj = json.load(gzip.open(required_path('RC_PLACE_LAYERS') / 'types.json.gz', 'rt', encoding='utf-8'))
    tu = json.load(gzip.open(required_path('RC_PLACE_LAYERS') / 'types_units.json.gz', 'rt', encoding='utf-8'))
    ts = json.load(open(required_path('RC_PLACE_LAYERS') / 'types_summary.json', encoding='utf-8'))
    mine_units = defaultdict(lambda: defaultdict(list))
    cnt = defaultdict(lambda: [0, set()])
    for i, (tid, act, rk, key) in typed.items():
        r = comp[i]
        mine_units[r['unit_code']][tid].append([r['text_excerpt'], r['cfr_section'], r['source_url'], None])
        cnt[tid][0] += 1
        cnt[tid][1].add(r['unit_code'])
    info['checks']['v7t_units_equal_layer'] = {u: dict(d) for u, d in mine_units.items()} == tu
    lay_cnt = {t['type_id']: (t['instances'], t['parks']) for v in tj['sections'].values() for t in v}
    info['checks']['v7t_counts_equal_layer'] = lay_cnt == {k: (v[0], len(v[1])) for k, v in cnt.items()}
    assert info['checks']['v7t_units_equal_layer'] and info['checks']['v7t_counts_equal_layer'], 'The keyword rules disagree with the supplied reference counts'
    info['counts']['v7t_instances'] = len(typed)


    taxonomy = read_csv(required_path('RC_ACTIVITY_INPUTS') / 'activity_taxonomy.csv')
    act_slugs = [t['slug'] for t in taxonomy]
    rtypes = {}
    type_node = {}
    act_node = {}
    used_slugs = {}

    def act_nid(a):
        if a not in act_node:
            nid = f'{JUR}:rtype:{lslug(a)}'
            assert nid not in used_slugs or used_slugs[nid] == ('act', a), nid
            used_slugs[nid] = ('act', a)
            act_node[a] = nid
            rtypes[nid] = {'jurisdiction': JUR, 'id': nid, 'kind': 'restriction_type', 'label': a, 'attrs': {'level': 'act', 'act_id': a, 'defs': {}}}
        return act_node[a]

    def type_nid(tid):
        if tid not in type_node:
            nid = f'{JUR}:rtype:' + ('no-cfr-' if tid.startswith('/') else '') + lslug(tid)
            assert nid not in used_slugs, (nid, tid, used_slugs.get(nid))
            used_slugs[nid] = ('type', tid)
            type_node[tid] = nid
            act = tid.split('/', 1)[1]
            rtypes[nid] = {'jurisdiction': JUR, 'id': nid, 'kind': 'restriction_type', 'label': tid, 'parent': act_nid(act),
                           'attrs': {'level': 'section_type', 'type_id': tid, 'act_id': act, 'cfr_id': tid.split('/')[0], 'defs': {}}}
        return type_node[tid]

    act_edges = []

    for key, lst in tj['sections'].items():
        for t in lst:
            n = rtypes[type_nid(t['type_id'])]
            n['attrs']['section_key'] = key
            d = {'name': t['name'], 'inclusion': t['inclusion'], 'basis': t['basis'], 'nationwide_repeat': t['nationwide_repeat'],
                 'reported_instances': t['instances'], 'reported_parks': t['parks']}
            if 'repeats' in t:
                d['repeats'] = t['repeats']
            n['attrs']['defs']['v7t'] = d
    for a, v in tj['acts'].items():
        n = rtypes[act_nid(a)]
        n['attrs']['defs']['v7t'] = {'name': v['name'], 'inclusion': v['inclusion'], 'dropped_slugs': v['dropped_slugs']}
        for o, sl in enumerate(v['activity_slugs']):
            act_edges.append((act_node[a], sl, 'v7t', o))

    tree_dirs = [('impl_tree', required_path('RC_IMPLEMENTATION_RULES')), ('places_tree', required_path('RC_PLACE_RULE_TYPES')),
                 ('placetype_v2', required_path('RC_COMPENDIUM_RULE_TYPES'))]
    tree_cfr = {}
    for stage, d in tree_dirs:
        for r in read_csv(d / 'acts.csv'):
            n = rtypes[act_nid(r['act_id'])]
            n['attrs']['defs'][stage] = {k: v for k, v in r.items() if k not in ('act_id', 'activity_slugs')}
            for o, sl in enumerate([x for x in (r.get('activity_slugs') or '').split('|') if x]):
                if sl in act_slugs:
                    act_edges.append((act_node[r['act_id']], sl, stage, o))
        for r in read_csv(d / 'types.csv'):
            n = rtypes[type_nid(r['type_id'])]
            n['attrs']['defs'][stage] = {k: v for k, v in r.items() if k not in ('type_id', 'cfr_id', 'act_id')}
        for r in read_csv(d / 'cfr_nodes.csv'):
            tree_cfr[r['cfr_id']] = r['cite']
    cfr_for_type = {}
    for tid, nid in type_node.items():
        cf = tid.split('/')[0]
        cite = tree_cfr.get(cf)
        if not cf:
            continue
        if cite is None:
            cite = '36 CFR ' + rtypes[nid]['attrs'].get('section_key', cf.split('-', 2)[2])
        cfr_for_type[tid] = cite_section(cite)

    edges_impl_types = []
    for tid, nid in type_node.items():
        cs = cfr_for_type.get(tid)
        if cs:
            edges_impl_types.append({'jurisdiction': JUR, 'src': nid, 'dst': cs, 'kind': 'implements', 'route': 'type_section',
                                     'source': 'tree', 'attrs': {'type_id': tid, 'cfr_id': tid.split('/')[0]}})

    nodes_act = [{'jurisdiction': JUR, 'id': f'{JUR}:activity:{t["slug"]}', 'kind': 'activity', 'label': t['name'], 'text': t['definition'],
                  'attrs': {'group': t['group'], 'question': t['question'], 'synonyms': t['synonyms'], 'merged_from': t['merged_from']}} for t in taxonomy]
    write_table(nodes_act, 'nodes', outdir / 'nodes__activities.parquet')
    edges_act = [{'jurisdiction': JUR, 'src': src, 'dst': f'{JUR}:activity:{sl}', 'kind': 'matches_activity', 'route': 'act_map',
                  'source': 'impl_tree' if st == 'v7t' else st, 'attrs': {'stage': st, 'ord': o}} for src, sl, st, o in act_edges]


    ef = json.load(gzip.open(required_path('RC_PLACE_LAYERS') / 'entries_full.json.gz', 'rt', encoding='utf-8'))
    efm = json.load(gzip.open(required_path('RC_PLACE_LAYERS') / 'entries_full_meta.json.gz', 'rt', encoding='utf-8'))
    key_entries = defaultdict(list)
    cand_cap = {}
    for i, r in enumerate(comp):
        t = r['text_excerpt'][:600]
        key_entries[entry_key(r['unit_code'], t)].append((comp_ids[i], t))
    for k, r in enumerate(lr):
        s = lr_site[k]
        if s and (r['source_lane'] == 'fs_orders' or s['pid']):
            if r['source_lane'] == 'fs_orders':
                t = (r['text'] or '')[:600]
                key_entries[entry_key(s['pid'], t)].append((lr_ids[k], t))
    ef_assign = {}
    ef_full_for = {}
    orphans = []
    for key, v in ef.items():
        items = [[entry_norm(v)[:300], v]] if isinstance(v, str) else v
        metas = efm.get(key, [])
        cands = key_entries.get(key, [])
        used = set()
        for idx, (pre, full) in enumerate(items):
            got = None
            for nid, t in cands:
                n = entry_norm(t)
                if len(full) > len(t) and (pre.startswith(n[:300]) or n.startswith(pre[:len(n)])):
                    if len(full) > len(ef_full_for.get(nid, '')):
                        ef_full_for[nid] = full
                    if got is None and nid not in used:
                        got = nid
            if got is None:
                orphans.append((key, idx))
                continue
            used.add(got)
            ef_assign[got] = {'key': key, 'idx': idx, 'n': len(items), 'meta': metas[idx] if idx < len(metas) else {}, 'full': full}
    info['checks']['entries_full_keys'] = len(ef)
    info['checks']['entries_full_items'] = sum(1 if isinstance(v, str) else len(v) for v in ef.values())
    info['checks']['entries_full_assigned'] = len(ef_assign)
    info['checks']['entries_full_orphans'] = len(orphans)
    info['checks']['entries_full_with_longer_text'] = len(ef_full_for)


    assigns = [json.loads(l) for l in open(required_path('RC_COMPENDIUM_ASSIGNMENTS'), encoding='utf-8')]
    v2inst = read_csv(required_path('RC_COMPENDIUM_RULE_TYPES') / 'instances.csv')
    v2exc = {r['entry_id']: r for r in read_csv(required_path('RC_COMPENDIUM_RULE_TYPES') / 'excluded.csv')}
    v2unc = {r['entry_id']: r for r in read_csv(required_path('RC_COMPENDIUM_RULE_TYPES') / 'uncertain.csv')}
    ptinst = read_csv(required_path('RC_PLACE_RULE_TYPES') / 'instances.csv')
    impl_inst = {r['source_record']: r for r in read_csv(required_path('RC_IMPLEMENTATION_RULES') / 'instances.csv')}


    sub_nodes = {}
    row_node = {}
    for k, r in enumerate(lr):
        row_node[r['rule_id']] = lr_ids[k]
    for i, nid in enumerate(comp_ids):
        row_node[f'v6_{i:05d}'] = nid
    src_count = Counter(a['src'] for a in assigns)
    unit_place = lambda a: ('nps-' + a['unit']) if a['agency'] == 'NPS' else ('fs-' + a['unit'] if a['agency'] == 'FS' and 'fs-' + a['unit'] in places else '')
    a_node = {}
    text_to_assign = {}
    for a in assigns:
        s = a['src']
        text_to_assign[(s, a['text'])] = a['id']
        if s in row_node and src_count[s] == 1:
            a_node[a['id']] = row_node[s]
            continue
        base = s.split('#')[0]
        pl = row_node[base].split(':')[2] if base in row_node else (unit_place(a) or 'lr')
        if pl not in places and pl != 'lr':
            pl = 'lr'
        key = s if src_count[s] == 1 else f"{s}@{a['id']}"
        nid = f'{PE}:{pl}:{key}'
        assert nid not in sub_nodes
        sub_nodes[nid] = {'jurisdiction': JUR, 'id': nid, 'kind': 'place_entry', 'label': a['text'][:90], 'text': a['text'], 'fingerprint': fingerprint(a['text']),
                          'parent': f'{JUR}:place:{pl}' if pl != 'lr' else '',
                          'attrs': {'source': 'placetype_v2_subentry', 'src': s, 'entry_id': a['id'], 'agency': a['agency'], 'cfr_cite': a['cite'],
                                    'tree_unit': a['unit'], 'tree_place': a['place'], **({'sub_of': row_node[base]} if base in row_node else {})}}
        a_node[a['id']] = nid
    info['counts']['subentry_nodes'] = len(sub_nodes)


    comp_nodes, comp_facts = [], []
    ctx = {}
    for i, r in enumerate(comp):
        nid = comp_ids[i]
        u = r['unit_code']
        full = ef_full_for.get(nid)
        cap = r['text_excerpt']
        text = full if full and len(full) > len(cap[:600]) else cap
        pid = f'nps-{u}'
        attrs = {'source': 'compendium', 'row': i, 'unit_code': u, 'cols': {c: r[c] for c in COMP_ATTR_COLS if r[c] != ''},
                 'activity_rule_id': comp_act_ids[i], 'restate_v6': v6[i]['restate_v6'],
                 'history_key': nid.split(':', 3)[3], 'site_i': site_i_of.get(nid, '')}
        if text != cap:
            attrs['text_excerpt'] = cap
        if nid in ef_assign:
            attrs['ef'] = {k: v for k, v in ef_assign[nid].items() if k != 'full' or v != text}
        comp_nodes.append({'jurisdiction': JUR, 'id': nid, 'kind': 'place_entry', 'label': cap[:90], 'text': text, 'source_url': r['source_url'],
                           'fingerprint': fingerprint(text), 'parent': f'{JUR}:place:{pid}',
                           'attrs': attrs})
        dt = unit_by_code.get(u, (0, {}))[1].get('compendium_date', '')
        for col, field in COMP_FACTS:
            if r[col] != '':
                comp_facts.append({'jurisdiction': JUR, 'node': nid, 'field': field, 'value': r[col], 'source': 'pipeline:compendia_v4',
                                   'source_kind': 'pipeline', 'date': dt, 'stage': 'v7t', 'chosen': True, 'status': 'probable'})
    lr_nodes, lr_facts = [], []
    for k, r in enumerate(lr):
        nid = lr_ids[k]
        s = lr_site[k]
        pid = lr_place[k]
        text = r['text'] or ''
        full = ef_full_for.get(nid)
        if full and len(full) > len(text[:600]) and len(full) > len(text):
            text = full
        attrs = {'source': 'local_rules', 'row': k, 'rule_id': r['rule_id'], 'site_i': s['site_i'] if s else '',
                 'cols': {c: r[c] for c in LR_ATTR_COLS if r[c] is not None}}
        if s and not pid and s.get('state_places'):
            attrs['state_places'] = s['state_places']
        if text != (r['text'] or ''):
            attrs['text_raw'] = r['text']
        if r['text'] is None:
            attrs['text_null'] = True
        if nid in ef_assign:
            attrs['ef'] = {k: v for k, v in ef_assign[nid].items() if k != 'full' or v != text}
        parent = f'{JUR}:place:{pid}' if pid else (f"{JUR}:place:{s['state_places'][0]}" if s and s.get('state_places') and len(s['state_places']) == 1 else '')
        lr_nodes.append({'jurisdiction': JUR, 'id': nid, 'kind': 'place_entry', 'label': (r['instrument_title'] or r['place_name'] or ''),
                         'text': text, 'source_url': r['source_url'], 'fingerprint': fingerprint(text), 'parent': parent, 'attrs': attrs})
        for f in LR_FACTS:
            if r[f] is not None:
                lr_facts.append({'jurisdiction': JUR, 'node': nid, 'field': f, 'value': r[f], 'source': f"pipeline:local_rules:{r['source_lane']}",
                                 'source_kind': 'pipeline', 'date': r['retrieved_date'] or '', 'stage': 'v7t', 'chosen': True, 'status': 'probable'})


    rd = defaultdict(dict)
    inst_edges = []

    for i, (tid, act, rk, key) in typed.items():
        nid = comp_ids[i]
        ii = impl_inst.get(f'v6:v6_{i:05d}')
        inst_edges.append({'jurisdiction': JUR, 'src': nid, 'dst': type_nid(tid), 'kind': 'instance_of', 'route': 'keyword_rule', 'source': 'impl_tree',
                           'attrs': {'stage': 'v7t', 'type_id': tid, 'act_id': act, 'rule_key': rk, 'row': i,
                                     **({'instance_id': ii['instance_id'], 'review': ii['review']} if ii else {})}})
        rd[nid].setdefault('v7t', {'types': [], 'acts': []})
        rd[nid]['v7t']['types'].append(tid)
        rd[nid]['v7t']['acts'].append(act)

    for r in ptinst:
        aid = text_to_assign.get((r['source_record'], r['text']))
        nid = a_node.get(aid)
        if not nid:
            info['counts']['places_tree_unmatched'] = info['counts'].get('places_tree_unmatched', 0) + 1
            continue
        tid = r['type_id']
        act = tid.split('/')[1]
        inst_edges.append({'jurisdiction': JUR, 'src': nid, 'dst': type_nid(tid), 'kind': 'instance_of', 'route': 'keyword_rule', 'source': 'places_tree',
                           'attrs': {'stage': 'places_tree', 'type_id': tid, 'act_id': act, 'instance_id': r['instance_id'], 'method': r['method'],
                                     'review': r['review']}})
        rd[nid].setdefault('places_tree', {'types': [], 'acts': []})
        rd[nid]['places_tree']['types'].append(tid)
        rd[nid]['places_tree']['acts'].append(act)

    amap = {a['id']: a for a in assigns}
    for r in v2inst:
        a = amap[r['entry_id']]
        nid = a_node[a['id']]
        tid = r['type_id']
        inst_edges.append({'jurisdiction': JUR, 'src': nid, 'dst': type_nid(tid), 'kind': 'instance_of', 'route': 'ai_read', 'source': 'placetype_v2',
                           'evidence': r['quote'], 'attrs': {'stage': 'placetype_v2', 'type_id': tid, 'act_id': r['act_id'], 'instance_id': r['instance_id'],
                                                           'entry_id': r['entry_id'], 'confidence': r['confidence'], 'read_source': r['read_source'],
                                                           'review': r['review'], 'reader': a['source']}})
        rd[nid].setdefault('placetype_v2', {'types': [], 'acts': [], 'how': a['source'], 'quotes': []})
        rd[nid]['placetype_v2']['types'].append(tid)
        rd[nid]['placetype_v2']['acts'].append(r['act_id'])
        rd[nid]['placetype_v2']['quotes'].append(r['quote'])
    v2_state = {}
    for a in assigns:
        nid = a_node[a['id']]
        if a['id'] in v2exc:
            v2_state[nid] = ('excluded', v2exc[a['id']]['reason'], a['source'])
        elif a['id'] in v2unc:
            v2_state[nid] = ('uncertain', v2unc[a['id']]['candidates'], a['source'])
        elif nid in rd and 'placetype_v2' in rd[nid]:
            v2_state[nid] = ('typed', '', a['source'])
        else:
            v2_state[nid] = ('none', '', a['source'])

    merged = {}
    for r in read_csv(required_path('RC_COMPENDIUM_RULE_TYPES') / 'acts.csv'):
        for old in (r.get('merged_from') or '').split('|'):
            if old:
                merged[old] = r['act_id']

    def mapped(acts):
        return sorted({merged.get(a, a) for a in acts})
    tfacts = []
    stat = Counter()
    for nid in sorted(set(rd) | set(v2_state)):
        kw = rd.get(nid, {})
        kw_stage = 'v7t' if 'v7t' in kw else ('places_tree' if 'places_tree' in kw else None)
        v2 = kw.get('placetype_v2')
        st2 = v2_state.get(nid)
        kwv = kw.get(kw_stage) if kw_stage else None
        rows = []
        if kwv:
            rows.append(('keyword', kw_stage, '|'.join(kwv['types']), f'rule:{"impl_tree" if kw_stage == "v7t" else "places_tree"}', 'rule', ''))
        v2val = ''
        if st2 and st2[0] == 'typed':
            v2val = '|'.join(v2['types'])
            rows.append(('v2', 'placetype_v2', v2val, 'model:placetype_v2', 'model', '; '.join(v2['quotes'])[:600]))
        elif st2 and st2[0] == 'excluded':
            v2val = 'none'
            rows.append(('v2', 'placetype_v2', 'none', 'model:placetype_v2', 'model', 'excluded: ' + st2[1]))
        elif st2 and st2[0] == 'uncertain':
            v2val = 'uncertain: ' + st2[1]
            rows.append(('v2', 'placetype_v2', v2val, 'model:placetype_v2', 'model', 'candidates: ' + st2[1]))
        if not rows:
            continue

        has_kw, has_v2 = bool(kwv), bool(st2 and st2[0] in ('typed', 'excluded', 'uncertain'))
        agree = None
        if has_kw and has_v2:
            if st2[0] == 'typed':
                agree = mapped(kwv['acts']) == mapped(v2['acts'])
                stat['both_typed'] += 1
                stat[f'both_typed_{kw_stage}'] += 1
                stat[f'both_typed_agree_mapped_{kw_stage}'] += agree
                stat['both_typed_agree_mapped'] += agree
                stat['both_typed_agree_raw'] += (sorted(set(kwv['types'])) == sorted(set(v2['types'])))
                stat['both_typed_agree_type_set_mapped'] += (sorted({t.split('/')[0] + '/' + merged.get(t.split('/')[1], t.split('/')[1]) for t in kwv['types']})
                                                             == sorted({t.split('/')[0] + '/' + merged.get(t.split('/')[1], t.split('/')[1]) for t in v2['types']}))
            else:
                agree = False
                stat['kw_vs_v2_' + st2[0]] += 1
        if has_kw and has_v2:
            status = 'settled' if agree else 'uncertain'
            if agree is False and st2[2].startswith('adjudicated') and st2[0] == 'typed':
                status = 'settled'
                stat['conflict_but_adjudicated'] += 1
            chosen = 'v2' if st2[0] != 'uncertain' else 'keyword'
        elif has_v2:
            status = 'uncertain' if st2[0] == 'uncertain' else 'probable'
            chosen = 'v2'
        else:
            status = 'probable'
            chosen = 'keyword'
        if has_v2 and st2[0] == 'uncertain':
            status = 'uncertain'
        stat['chosen_' + chosen] += 1
        stat[f'status_{status}'] += 1
        if has_kw and has_v2:
            stat['entries_with_both_sources'] += 1
        for kind, stage, val, src, sk, ev in rows:
            tfacts.append({'jurisdiction': JUR, 'node': nid, 'field': 'restriction_type', 'value': val, 'source': src, 'source_kind': sk, 'evidence': ev,
                           'date': '2026-10-17' if stage == 'placetype_v2' else ('2026-10-16' if stage == 'places_tree' else '2026-10-15'),
                           'stage': stage, 'chosen': (kind == 'v2') == (chosen == 'v2'), 'status': status})

    v2_excl = {nid for nid, st2 in v2_state.items() if st2[0] == 'excluded'}
    for i, dsp in disp.items():
        if dsp != 'type':
            tfacts.append({'jurisdiction': JUR, 'node': comp_ids[i], 'field': 'type_excluded', 'value': dsp, 'source': 'rule:impl_tree', 'source_kind': 'rule',
                           'date': '2026-10-15', 'stage': 'v7t', 'chosen': comp_ids[i] not in v2_excl, 'status': 'probable'})
    for nid, st2 in v2_state.items():
        if st2[0] == 'excluded':
            tfacts.append({'jurisdiction': JUR, 'node': nid, 'field': 'type_excluded', 'value': st2[1], 'source': 'model:placetype_v2', 'source_kind': 'model',
                           'date': '2026-10-17', 'stage': 'placetype_v2', 'chosen': True, 'status': 'probable'})

    by_chosen_src = Counter()
    for f in tfacts:
        if f['field'] == 'restriction_type' and f['chosen']:
            by_chosen_src[f['source']] += 1
    info['type_sources'] = {'chosen_by_source': dict(by_chosen_src), 'stats': dict(stat)}
    if stat.get('both_typed'):
        info['type_sources']['agreement_rate_mapped'] = stat['both_typed_agree_mapped'] / stat['both_typed']
        info['type_sources']['agreement_rate_raw_type_ids'] = stat['both_typed_agree_raw'] / stat['both_typed']


    impl_edges = []
    for i, r in enumerate(comp):
        sid = cite_section(r['cfr_section'])
        if sid:
            impl_edges.append({'jurisdiction': JUR, 'src': comp_ids[i], 'dst': sid, 'kind': 'implements', 'route': 'cfr_cite', 'evidence': r['cfr_section'],
                               'source': 'compendia_v4', 'attrs': {'cite': r['cfr_section']}})
    for k, r in enumerate(lr):
        seen = []
        for col in ('prohibition_cfr', 'cfr_anchor'):
            for sid in cite_sections(r[col]):
                if sid not in seen:
                    seen.append(sid)
                    impl_edges.append({'jurisdiction': JUR, 'src': lr_ids[k], 'dst': sid, 'kind': 'implements', 'route': 'cfr_cite', 'evidence': r[col],
                                       'source': 'local_rules', 'attrs': {'column': col}})

    ent_act = []
    miss = 0
    for r in read_csv(required_path('RC_ACTIVITY_INPUTS') / 'activity_local.csv'):
        rid = r['rule_id']
        nid = act_rid_to_node.get(rid) or rid_to_node.get(rid)
        if not nid:
            miss += 1
            continue
        ent_act.append({'jurisdiction': JUR, 'src': nid, 'dst': f"{JUR}:activity:{r['slug']}", 'kind': 'matches_activity', 'route': 'keyword_rule',
                        'evidence': r['match_basis'], 'source': 'activity_mapping_r2',
                        'attrs': {'rank': r['rank'], 'score': r['score'], 'site_i': r['site_i'], 'in_sample': r['in_sample'], 'review': r['review'],
                                  'review_round': r['review_round']}})
    info['counts']['activity_local_unmatched'] = miss


    inc = json.load(open(required_path('RC_PLACE_LAYERS') / 'incorp.json', encoding='utf-8'))
    inc_edges = []
    for sp, (src, recs) in enumerate(inc['by_source'].items()):
        sid = cite_section(src)
        for rp, rec in enumerate(recs):
            for tp, tc in enumerate(rec['target_cites']):
                inc_edges.append({'jurisdiction': JUR, 'src': sid, 'dst': cite_section(tc), 'kind': 'incorporates', 'route': 'parser', 'evidence': rec['quote'],
                                  'source': 'build6_incorp_scan', 'attrs': {'kind': rec['kind'], 'target': rec['target'], 'n_target_cites': rec['n_target_cites'],
                                                                            'src_cite': src, 'target_cite': tc, 'src_pos': sp, 'rec_pos': rp, 'tpos': tp}})
    info['counts']['incorp_by_target_keys'] = len(inc['by_target'])


    for n in rtypes.values():
        n['attrs']['defs'] = n['attrs']['defs']
        if n['attrs']['level'] == 'act':
            n['text'] = (n['attrs']['defs'].get('placetype_v2') or n['attrs']['defs'].get('v7t') or n['attrs']['defs'].get('places_tree') or {}).get('inclusion', '')
        else:
            d = n['attrs']['defs']
            n['text'] = (d.get('placetype_v2') or d.get('v7t') or d.get('places_tree') or d.get('impl_tree') or {}).get('inclusion', '')
            n['label'] = (d.get('placetype_v2') or d.get('v7t') or d.get('places_tree') or d.get('impl_tree') or {}).get('name', n['label'])
        n['fingerprint'] = fingerprint(n['text'])
    write_table(list(rtypes.values()), 'nodes', outdir / 'nodes__restriction_types.parquet')
    write_table(comp_nodes, 'nodes', outdir / 'nodes__place_entries_compendium.parquet')
    write_table(lr_nodes, 'nodes', outdir / 'nodes__place_entries_local_rules.parquet')
    write_table(list(sub_nodes.values()), 'nodes', outdir / 'nodes__place_entries_subentries.parquet')
    write_table(inst_edges, 'edges', outdir / 'edges__instance_of.parquet')
    write_table(impl_edges + edges_impl_types, 'edges', outdir / 'edges__implements.parquet')
    write_table(inc_edges, 'edges', outdir / 'edges__incorporates.parquet')
    write_table(edges_act + ent_act, 'edges', outdir / 'edges__matches_activity.parquet')
    write_table(comp_facts, 'facts', outdir / 'facts__place_entries_compendium.parquet')
    write_table(lr_facts, 'facts', outdir / 'facts__place_entries_local_rules.parquet')
    write_table(tfacts, 'facts', outdir / 'facts__restriction_type.parquet')
    info['counts'].update({
        'nodes_places': len(nodes_places), 'nodes_activities': len(nodes_act), 'nodes_restriction_types': len(rtypes),
        'nodes_restriction_types_act_level': sum(1 for n in rtypes.values() if n['attrs']['level'] == 'act'),
        'nodes_place_entries_compendium': len(comp_nodes), 'nodes_place_entries_local_rules': len(lr_nodes), 'nodes_place_entries_subentries': len(sub_nodes),
        'edges_instance_of': len(inst_edges), 'edges_implements': len(impl_edges) + len(edges_impl_types), 'edges_incorporates': len(inc_edges),
        'edges_matches_activity': len(edges_act) + len(ent_act), 'facts_compendium': len(comp_facts), 'facts_local_rules': len(lr_facts),
        'facts_restriction_type_and_excluded': len(tfacts)})
    info['counts']['instance_of_by_stage'] = dict(Counter(e['attrs']['stage'] for e in inst_edges))
    json.dump(info, atomic_open(outdir / 'build_info.json', 'w'), indent=1, default=str)
    return info


if __name__ == '__main__':
    out = sys.argv[1] if len(sys.argv) > 1 else str(required_path('RC_STAGING') / 'places')
    print(json.dumps(build(out), indent=1, default=str))
