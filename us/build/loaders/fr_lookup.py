"""Read Federal Register records and load document attributes and citations."""


import argparse
import json
from pathlib import Path

import pandas as pd

from us.build.lib import ROOT, write_table

STAGE = 'fr_lookup'
SOURCE = 'federalregister.gov API documents.json (us.build.loaders.fr_lookup)'


def jl(v):
    v = [x for x in (list(v) if v is not None else []) if x not in (None, '')]
    return json.dumps(v, ensure_ascii=False) if v else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', required=True)
    ap.add_argument('--staging', required=True)
    a = ap.parse_args()
    src, out = Path(a.src), Path(a.staging) / 'fr_lookup'
    out.mkdir(parents=True, exist_ok=True)
    keys = pd.read_parquet(src / 'out/fr_lookup.parquet')
    docs = pd.read_parquet(src / 'out/fr_documents_lookup.parquet').set_index('doc_key')
    prop = pd.read_parquet(src / 'out/fr_proposed_rules.parquet')
    split = pd.read_parquet(src / 'out/fr_lookup_split.parquet')
    props = {}
    for k, g in prop.sort_values(['proposed_publication_date', 'proposed_document_number']).groupby('final_doc_key'):
        g = g.drop_duplicates('proposed_document_number')
        props[k] = (list(g['proposed_document_number']), list(g['proposed_publication_date']))
    built = json.load(open(src / 'out/summary.json')).get('built_at', '') if (src / 'out/summary.json').exists() else ''


    fetched = json.load(open(src / 'out/summary.json')).get('fetched_date', '') if (src / 'out/summary.json').exists() else ''
    date = (fetched or built)[:10]
    facts = []

    def fact(node, field, value, evidence='', source=None, day=None):
        if value is None or (isinstance(value, float) and pd.isna(value)) or value == '':
            return
        facts.append({'jurisdiction': 'us', 'node': node, 'field': field, 'value': str(value), 'evidence': evidence,
                      'source': source or SOURCE, 'source_kind': 'rule', 'date': day or date, 'stage': STAGE, 'chosen': True,
                      'status': '', 'role': 'value'})


    pre, pre_docs, pre_src, pre_day = {}, None, None, None
    if (src / 'out/pre1994_key_resolution.parquet').exists():
        ps = json.load(open(src / 'out/pre1994_summary.json'))
        pre_src = (f"fr index 1936-1993 {ps['scope']} {ps['fetched_date']} (GovInfo digitized Federal Register issues, OCR text "
                   f"layer; resolved by resolve_pre1994.py; fr_lookup loader)")
        pre_day = ps['fetched_date']
        pre_docs = pd.read_parquet(src / 'out/pre1994_documents.parquet').drop_duplicates('doc_key').set_index('doc_key')
        for r in pd.read_parquet(src / 'out/pre1994_key_resolution.parquet').itertuples(index=False):
            if r.resolved or r.in_indexed_issue:
                pre[r.page_key] = r

    def pre_facts(node, r):
        st = 'found' if r.resolved else ('ambiguous' if r.basis == 'ambiguous' else 'not_found')
        if st != 'found':


            fact(node, 'fr.lookup_status', st, '', pre_src, pre_day)
            fact(node, 'fr.lookup_reason', f'{r.basis} (GovInfo issue scans)', r.candidates, pre_src, pre_day)
            return
        d = pre_docs.loc[r.doc_key]
        pkg = d['package']
        ev = (f"{d['citation']}; https://www.govinfo.gov/content/pkg/{pkg}/pdf/{pkg}.pdf (PDF pages {int(d['start_pdf_page'])} to "
              f"{int(d['end_pdf_page'])})")
        parts = []
        for x in (list(d['cfr_parts_cited']) if d['cfr_parts_cited'] is not None else []):
            t, _, pt = str(x).partition(':')
            if t.isdigit() and pt:
                parts.append({'title': int(t), 'part': pt})
        for field, v in (('fr.lookup_status', 'found'), ('fr.document_number', d['document_number']),
                         ('fr.match_basis', f'govinfo issue scan: {r.basis}'), ('fr.confidence', r.confidence),
                         ('fr.title', d['title_printed'] if isinstance(d['title_printed'], str) else None),
                         ('fr.doc_type', d['type'] if isinstance(d['type'], str) else None),
                         ('fr.publication_date', d['publication_date']),
                         ('fr.start_page', int(d['start_page']) if d['start_page'] == d['start_page'] else None),
                         ('fr.end_page', int(d['end_page']) if d['end_page'] == d['end_page'] else None),
                         ('fr.citation', d['citation']), ('fr.html_url', f'https://www.govinfo.gov/app/details/{pkg}'),
                         ('fr.cfr_references', json.dumps(parts) if parts else None)):
            fact(node, field, v, ev if field != 'fr.lookup_status' else ev, pre_src, pre_day)


    made = set()
    for f in (Path(a.staging) / 'cfr_history' / 'nodes__fr_documents.parquet', Path(a.staging) / 'cfr_amendments' / 'nodes__fr_documents_lsa.parquet'):
        if f.exists():
            made |= set(pd.read_parquet(f, columns=['id'])['id'])
    uncited = keys[~keys['page_key'].isin(made)] if made else keys.iloc[0:0]
    dropped = sorted(uncited['page_key'])
    unodes = [{'jurisdiction': 'us', 'id': r.page_key, 'kind': 'fr_document', 'label': f'{int(r.volume)} FR {r.page}',
               'attrs': ({'volume': int(r.volume), 'page': str(r.page), 'date': str(r.printed_date)[:10] if isinstance(r.printed_date, str) and r.printed_date else None, 'notes': 0,
                                   'sections_linked': 0, 'lookup': 'no source note of the current eCFR cites it; kept with its lookup '
                                   'so its id and the history that points at it stay (us.build.loaders.fr_lookup)',
                                   'source': 'us.build.loaders.fr_lookup (the lookup row of a document the current eCFR no longer cites)'})}
              for r in uncited.itertuples(index=False)]
    for r in keys.itertuples(index=False):
        node = r.page_key
        if node in pre and r.lookup_status == 'before_api_coverage':
            pre_facts(node, pre[node])
            continue
        fact(node, 'fr.lookup_status', r.lookup_status)
        if r.lookup_status in ('not_found', 'ambiguous', 'split_by_section'):
            fact(node, 'fr.lookup_reason', r.reason, r.candidates or '')
        if r.lookup_status == 'split_by_section':
            g = split[split['page_key'] == node]
            fact(node, 'fr.split_documents', json.dumps([{'section': s, 'document_number': d} for s, d in
                                                         zip(g['src'], g['document_number'])]), r.candidates or '')
        if r.lookup_status != 'found':
            continue
        d = docs.loc[r.doc_key]
        pn, pd_ = props.get(r.doc_key, ([], []))
        ev = f'{d.citation}; {d.json_url}'
        fact(node, 'fr.document_number', r.document_number, ev)
        fact(node, 'fr.match_basis', r.match_basis, ev)
        fact(node, 'fr.confidence', r.confidence, ev)
        for field, v in (('fr.title', d.title), ('fr.doc_type', d.doc_type), ('fr.publication_date', d.publication_date),
                         ('fr.effective_date', d.effective_on), ('fr.start_page', d.start_page), ('fr.end_page', d.end_page),
                         ('fr.citation', d.citation), ('fr.html_url', d.html_url), ('fr.json_url', d.json_url),
                         ('fr.agency_id', jl(d.agency_ids)), ('fr.rin', jl(d.regulation_id_numbers)),
                         ('fr.docket_ids', jl(d.docket_ids)),
                         ('fr.cfr_references', d.cfr_references if d.cfr_references not in ('[]', None) else None),
                         ('fr.proposed_rule_id', jl(pn)), ('fr.proposed_rule_dates', jl(pd_))):
            fact(node, field, None if v is None or (isinstance(v, float) and pd.isna(v)) else (int(v) if field.endswith('_page') else v), ev)
    sources = []

    man = src / 'out/manifest.jsonl' if (src / 'out/manifest.jsonl').exists() else src / 'manifest.jsonl'
    if man.exists():
        resp = {}
        rows = [json.loads(x) for x in open(man)]
        for x in rows:
            if x.get('kind') == 'response':
                resp[x['file']] = x
        for x in rows:
            if x.get('kind') == 'window_done' and x.get('ok'):
                first = resp.get(x['files'][0], {})
                sources.append({'jurisdiction': 'us', 'id': f'fr_api:documents:{x["gte"]}:{x["lte"]}', 'kind': 'fr_api_documents',
                                'label': f'Federal Register API documents published {x["gte"]} to {x["lte"]}',
                                'url': first.get('url'), 'date': (x.get('time') or '')[:10],
                                'sha256': first.get('sha256'),
                                'attrs': {'count': x['count'], 'pages': x['pages'],
                                          'page_sha256': [resp.get(f, {}).get('sha256') for f in x['files']]}})
    n = write_table(facts, 'facts', out / 'facts__fr_lookup.parquet')
    write_table(unodes, 'nodes', out / 'nodes__fr_documents_uncited.parquet')
    m = write_table(sources, 'sources', out / 'sources__fr_api.parquet')
    print(json.dumps({'facts': n, 'sources': m, 'keys': len(keys), 'documents': len(docs), 'documents_no_longer_cited': dropped}))


if __name__ == '__main__':
    main()
