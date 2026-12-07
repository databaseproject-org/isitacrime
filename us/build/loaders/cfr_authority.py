"""Read eCFR authority lines and write links from regulations to statutes."""


import argparse
import json

from pathlib import Path

from us.build.lib import ROOT, write_table

STAGE = 'authority_check'
DATE = '2026-11-06'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', required=True)
    ap.add_argument('--staging', required=True)
    a = ap.parse_args()
    src, out = Path(a.src), Path(a.staging) / 'cfr_authority'
    out.mkdir(parents=True, exist_ok=True)
    links = json.load(open(src / 'transferred_links.json', encoding='utf-8'))
    stale = json.load(open(src / 'stale_cites.json', encoding='utf-8'))
    edges = [{'jurisdiction': 'us', 'src': r['src'], 'dst': r['dst'], 'kind': 'authorizes', 'route': 'transferred_cite',
              'evidence': r['evidence'], 'source': 'pipeline:cfr_authority',
              'attrs': {'how': ['transferred'], 'from': r['from'], 'code_status': r['code_status']}} for r in links]
    facts = [{'jurisdiction': 'us', 'node': node, 'field': 'authority.stale_cites', 'value': json.dumps(v, ensure_ascii=False),
              'evidence': '', 'source': 'pipeline:cfr_authority', 'source_kind': 'rule', 'date': DATE, 'stage': STAGE,
              'chosen': True, 'status': '', 'role': 'value'} for node, v in sorted(stale.items())]
    n = write_table(edges, 'edges', out / 'edges__authority.parquet')
    m = write_table(facts, 'facts', out / 'facts__authority.parquet')
    print(json.dumps({'edges': n, 'facts': m}))


if __name__ == '__main__':
    main()
