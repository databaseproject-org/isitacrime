"""Load eCFR version dates and Lists of CFR Sections Affected from supplied records."""


import argparse
import json
from pathlib import Path

import pandas as pd

from us.build.lib import ROOT, write_table

STAGE = 'cfr_amendments'
COMP_LINKS = 'out/lsa_1986_1996_links.parquet'
COMP_MANIFEST = 'out/lsa_1986_1996_manifest.jsonl'
CONF = {'any': -1, 'low': 0, 'medium': 1, 'high': 2}
RANK = {'low': 0, 'medium': 1, 'high': 2}


def nn(v):
    return None if v is None or (isinstance(v, float) and pd.isna(v)) else v


def fr_urls(one):


    if one.get('scan'):
        return (f"https://www.govinfo.gov/app/details/FR-{one['date']}" if one.get('date') else None), None
    dn = one.get('document_number')
    if not dn:
        return None, None
    return (f'https://www.federalregister.gov/d/{dn}',
            f'https://www.federalregister.gov/api/v1/documents/{dn}' + (f"?publication_date={one['date']}" if one.get('date') else ''))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', required=True)
    ap.add_argument('--staging', required=True)
    ap.add_argument('--min-doc-confidence', default='any', choices=list(CONF),
                    help='drop LSA edges whose page-to-document match is below this (rows with no document match count as low)')
    ap.add_argument('--skip-in-history', action='store_true', help='leave out LSA edges the source notes already give')
    a = ap.parse_args()
    src, out = Path(a.src), Path(a.staging) / STAGE
    out.mkdir(parents=True, exist_ok=True)
    def keep(L):
        L = L[(~L.is_proposed) & L.matched & L.fr_volume.notna() & L.target_fr_document_id.notna()]
        if a.min_doc_confidence != 'any':
            L = L[L.doc_confidence.map(lambda c: RANK.get(c, 0)) >= CONF[a.min_doc_confidence]]
        if a.skip_in_history:
            L = L[~L.in_history]
        return L
    L = keep(pd.read_parquet(src / 'out/lsa_links.parquet'))


    CP, COMP_SRC, cman, retargeted_comp = None, None, [], 0
    if (src / COMP_LINKS).exists():
        CP = pd.read_parquet(src / COMP_LINKS)
        CP = keep(CP[(CP.year <= 1996) & ~CP.in_annual_window.fillna(False).astype(bool)])
        cman = [json.loads(x) for x in open(src / COMP_MANIFEST)]
        cfetched = max(r['time'] for r in cman if str(r.get('file', '')).startswith('raw/lsa_comp/') and r.get('status') == 200)[:10]
        COMP_SRC = (f'govinfo LSA compilation 1986-2000 {cfetched} (GovInfo LSA-COMP-1986-2000 volumes 1 to 4, calendar years 1986 '
                    f'to 1996; cfr_amendments loader)')


    def own_doc_node(page_node, doc_nodes):
        if isinstance(page_node, str) and doc_nodes is not None and len(doc_nodes) and page_node not in list(doc_nodes):
            return doc_nodes[0]
        return None
    def own_doc(L):
        retarget = [own_doc_node(p, d) for p, d in zip(L.existing_page_node, L.existing_doc_nodes)]
        L = L.assign(target_fr_document_id=[r or t for r, t in zip(retarget, L.target_fr_document_id)],
                     page_node_of_another_document=[p if r else None for r, p in zip(retarget, L.existing_page_node)])
        return L.sort_values(['node_id', 'target_fr_document_id', 'issue', 'line_no']), sum(1 for r in retarget if r)
    L, retargeted = own_doc(L)
    if CP is not None:
        CP, retargeted_comp = own_doc(CP)


    LEVEL = {'cfr_section': 'section', 'cfr_part': 'part', 'cfr_subpart': 'subpart', 'cfr_chapter': 'chapter', 'cfr_title': 'title'}
    edges, newdocs, byedge = [], {}, {}
    comp_on_annual = set()

    def link(rows, comp, newdocs, byedge, annual_edges=None):
      for f in rows.drop_duplicates(['node_id', 'target_fr_document_id', 'issue', 'line_no', 'cite_raw']).to_dict('records'):
        n, d = f['node_id'], f['target_fr_document_id']
        if annual_edges is not None and (n, d) in annual_edges:
            comp_on_annual.add((n, d))
            continue
        ent = {'issue': f['issue'], 'granule': f['granule'], 'line_no': int(f['line_no']), 'action': f['action'],
               'cite': f['cite_raw'], 'raw_line': f['raw_line']}
        if comp:
            ent['year'] = int(f['year'])
        basis = f['doc_match_basis']
        if comp and str(f.get('index_source') or '').startswith('govinfo'):
            basis = 'govinfo issue scan: ' + basis
        e = byedge.get((n, d))
        if e is None:
            attrs = {'source': 'lsa', 'entries': [ent], 'fr_volume': int(f['fr_volume']), 'fr_page': int(f['fr_page']),
                     'volume_basis': f['volume_basis'], 'doc_key': nn(f['doc_key']), 'document_number': nn(f['document_number']),
                     'doc_match_basis': basis, 'doc_confidence': nn(f['doc_confidence']),
                     'from_range': bool(f['from_range']), 'in_history': bool(f['in_history']),
                     'history_route': nn(f['history_route']), 'node_note': nn(f['node_note']),
                     'page_node_of_another_document': nn(f['page_node_of_another_document'])}
            e = {'jurisdiction': 'us', 'src': n, 'dst': d, 'kind': 'amended_by', 'route': f'{LEVEL[f["node_kind"]]}_lsa',
                 'evidence': f['raw_line'][:1500],
                 'source': COMP_SRC if comp else f'govinfo LSA {f["issue"]} (us.build.loaders.cfr_amendments)',
                 'attrs': attrs}
            byedge[(n, d)] = e; edges.append(e)
        else:
            e['attrs']['entries'].append(ent)
            e['attrs']['from_range'] = e['attrs']['from_range'] or bool(f['from_range'])
        if bool(f['target_is_new_node']):
            D = newdocs.setdefault(d, {'vol': int(d.split(':')[2]), 'page': int(d.split(':')[3]), 'docs': {}, 'basis': set(),
                                       'issues': set(), 'nodes': set()})
            D['issues'].add(f['issue']); D['nodes'].add(n); D['basis'].add(f['doc_match_basis'])
            if comp:
                D.setdefault('years', set()).add(int(f['year']))
            if nn(f['doc_key']):
                x = D['docs'].setdefault(f['doc_key'], {'document_number': nn(f['document_number']), 'date': nn(f['publication_date']),
                                                        'doc_type': nn(f['doc_type']), 'effective_on': nn(f['effective_on']),
                                                        'citation': nn(f['citation']), 'basis': basis,
                                                        'conf': nn(f['doc_confidence']), 'nodes': set(),
                                                        'scan': bool(comp and basis.startswith('govinfo issue scan'))})
                x['nodes'].add(n)
    link(L, False, newdocs, byedge)
    comp_newdocs, comp_existing = {}, 0
    if CP is not None:
        annual_edges = set(byedge)
        link(CP, True, comp_newdocs, {}, annual_edges)

        comp_existing = len([d for d in comp_newdocs if d in newdocs])
        comp_newdocs = {d: D for d, D in comp_newdocs.items() if d not in newdocs}
    for e in edges:
        e['attrs'] = {k: v for k, v in e['attrs'].items() if v not in (None, '', [])}

    nodes, facts = [], []

    def fact(node, field, value, evidence='', source=''):
        if value is None or value == '':
            return
        facts.append({'jurisdiction': 'us', 'node': node, 'field': field, 'value': str(value), 'evidence': evidence,
                      'source': source, 'source_kind': 'rule', 'date': '', 'stage': STAGE, 'chosen': True, 'status': '',
                      'role': 'value'})

    split_pages = 0

    def make_nodes(newdocs, comp):
      nonlocal split_pages
      for d, D in sorted(newdocs.items()):
        srcl = COMP_SRC if comp else f'govinfo LSA {min(D["issues"])} (us.build.loaders.cfr_amendments)'
        one = next(iter(D['docs'].values())) if len(D['docs']) == 1 else None
        nodes.append({'jurisdiction': 'us', 'id': d, 'kind': 'fr_document', 'label': f'{D["vol"]} FR {D["page"]}', 'text': '',
                      'source_url': '', 'fingerprint': '', 'parent': '',
                      'attrs': {k: v for k, v in {'volume': D['vol'], 'page': str(D['page']), 'date': one and one['date'],
                                                  'document_number': one and one['document_number'],
                                                  'doc_key': one and next(iter(D['docs'])),
                                                  'lsa_issues': sorted(D['issues']),
                                                  'lsa_years': sorted(D['years']) if comp else None,
                                                  'sections_linked': len(D['nodes']),
                                                  'lookup': 'lsa page index', 'source': srcl}.items() if v not in (None, '')}})
        if one:
            fact(d, 'fr.lookup_status', 'found', '', srcl)
            html_url, json_url = fr_urls(one)
            for fld, v in (('fr.document_number', one['document_number']), ('fr.doc_type', one['doc_type']),
                           ('fr.publication_date', one['date']), ('fr.effective_date', one['effective_on']),
                           ('fr.citation', one['citation']), ('fr.match_basis', 'lsa page index: ' + one['basis']),
                           ('fr.confidence', one['conf']), ('fr.html_url', html_url), ('fr.json_url', json_url)):
                fact(d, fld, v, one['citation'] or '', srcl)
        elif D['docs']:
            split_pages += 1
            fact(d, 'fr.lookup_status', 'split_by_section', '', srcl)
            fact(d, 'fr.lookup_reason', f'the page holds parts of {len(D["docs"])} documents, each cited by a different CFR part '
                                        '(List of CFR Sections Affected, Federal Register page index)', '', srcl)
            fact(d, 'fr.split_documents', json.dumps([{'section': n, 'document_number': x['document_number']}
                                                      for x in D['docs'].values() for n in sorted(x['nodes'])]), '', srcl)
        else:
            fact(d, 'fr.lookup_status', 'ambiguous' if 'ambiguous' in D['basis'] else 'not_found', '', srcl)
    make_nodes(newdocs, False)
    n_annual_nodes = len(nodes)
    make_nodes(comp_newdocs, True)


    V = pd.read_parquet(src / 'out/ecfr_versions.parquet')
    V = V[V.node_id.notna() & ~V.duplicate_row]
    M = pd.read_parquet(src / 'out/versioner_match.parquet') if (src / 'out/versioner_match.parquet').exists() else None
    mm = {} if M is None else {(r.node_id, r.amendment_date): r.match for r in M.itertuples()}
    fetched = ''

    man = src / 'out/manifest.jsonl' if (src / 'out/manifest.jsonl').exists() else src / 'manifest.jsonl'
    rows = [json.loads(x) for x in open(man)] if man.exists() else []
    vt = [r['time'] for r in rows if 'ecfr.gov' in (r.get('url') or '') and r.get('status') == 200]
    fetched = max(vt)[:10] if vt else ''
    vsrc = f'ecfr versioner {fetched} (us.build.loaders.cfr_amendments)'
    G = V.groupby(['node_id', 'amendment_date']).agg(identifier=('identifier', 'first'), name=('name', 'first'),
                                                    issue_dates=('issue_date', lambda s: sorted(set(s))),
                                                    substantive=('substantive', 'any'), removed=('removed', 'any'),
                                                    change=('change', 'any')).reset_index()
    for g in G.to_dict('records'):
        n, dte = g['node_id'], g['amendment_date']
        base = not g['change']
        ev = json.dumps({'identifier': g['identifier'], 'name': g['name'], 'issue_dates': g['issue_dates'],
                         'substantive': bool(g['substantive']), 'removed': bool(g['removed']), 'fr_match': mm.get((n, dte))},
                        ensure_ascii=False)
        fact(n, 'ecfr.baseline_amendment_date' if base else 'ecfr.amendment_date', dte, ev, vsrc)
        if g['removed'] and not base:
            fact(n, 'ecfr.removed_date', dte, ev, vsrc)


    C = pd.read_parquet(src / 'out/lsa_coverage.parquet')
    used = C[C.used]
    byfile = {r.get('file'): r for r in rows if r.get('file')}
    srows = []
    for r in used.itertuples():
        m = byfile.get(f'raw/lsa/{r.issue}/{r.granule}.htm', {})
        srows.append({'jurisdiction': 'us', 'id': f'govinfo:lsa:{r.issue}:title{r.title}', 'kind': 'govinfo_lsa_granule',
                      'label': f'List of CFR Sections Affected, {r.issue}, title {r.title}', 'url': m.get('url'),
                      'date': (m.get('time') or '')[:10], 'sha256': m.get('sha256'),
                      'attrs': {'issue': r.issue, 'title': int(r.title), 'coverage': [str(r.cov_start), str(r.cov_end)]}})
    if CP is not None:


        used_g = set(CP.granule)
        last = {(17, 27): '1996-03-31', (28, 41): '1996-06-30', (42, 50): '1996-09-30'}
        for r in cman:
            fl = str(r.get('file', ''))
            g = fl.rsplit('/', 1)[-1]
            if not (fl.startswith('raw/lsa_comp/') and fl.endswith('.htm') and r.get('status') == 200 and g in used_g):
                continue
            pkg, t = g[:-4].rsplit('-title', 1)
            end = next((v for (lo, hi), v in last.items() if lo <= int(t) <= hi), '1996-12-31')
            srows.append({'jurisdiction': 'us', 'id': f'govinfo:lsa:{pkg}:title{t}', 'kind': 'govinfo_lsa_granule',
                          'label': f'List of CFR Sections Affected 1986-2000 ({pkg}), title {t}', 'url': r.get('url'),
                          'date': (r.get('time') or '')[:10], 'sha256': r.get('sha256'),
                          'attrs': {'issue': pkg, 'title': int(t), 'coverage': ['1986-01-01', end]}})
    vrows = [{'jurisdiction': 'us', 'id': 'ecfr:versioner:' + r['url'].split('/versions/')[1], 'kind': 'ecfr_versioner_page',
              'label': 'eCFR versioner ' + r['url'].split('/versions/')[1], 'url': r['url'], 'date': r['time'][:10],
              'sha256': r['sha256'], 'attrs': {'bytes': r['bytes']}}
             for r in rows if '/versions/title-' in (r.get('url') or '') and r.get('status') == 200]


    hist = Path(a.staging) / 'cfr_history' / 'nodes__fr_documents.parquet'
    made = set(pd.read_parquet(hist, columns=['id'])['id']) if hist.exists() else set()
    n_before = len(nodes)
    nodes = [x for x in nodes if x['id'] not in made]
    facts = [x for x in facts if not (x.get('node') in made and str(x.get('field', '')).startswith('fr.'))]
    print(json.dumps({'LSA document nodes the source notes now make': n_before - len(nodes)}))
    counts = {'new_pages_split_by_section': split_pages, 'rows_moved_off_another_documents_page_node': retargeted,
              'compilation_1986_1996': None if CP is None else {
                  'rows': int(len(CP)), 'rows_moved_off_another_documents_page_node': retargeted_comp,
                  'edges': len([e for e in edges if e['source'] == COMP_SRC]), 'edges_left_to_the_annual_lsa': len(comp_on_annual),
                  'fr_document_nodes_new': len(nodes) - n_annual_nodes, 'pages_the_annual_part_makes': comp_existing,
                  'sources': len([r for r in srows if str(r['id']).startswith('govinfo:lsa:LSA-COMP')])},
              'edges': write_table(edges, 'edges', out / 'edges__lsa.parquet'),
              'fr_document_nodes_new': write_table(nodes, 'nodes', out / 'nodes__fr_documents_lsa.parquet'),
              'facts': write_table(facts, 'facts', out / 'facts__cfr_amendments.parquet'),
              'sources_lsa': write_table(srows, 'sources', out / 'sources__lsa.parquet'),
              'sources_versioner': write_table(vrows, 'sources', out / 'sources__ecfr_versioner.parquet')}
    print(json.dumps(counts))


if __name__ == '__main__':
    main()
