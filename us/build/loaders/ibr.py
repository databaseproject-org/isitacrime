"""Load standards incorporated by reference and the CFR sections that cite them."""


from us.build.resources import required_path
try:
    from us.build.atomic import atomic_open
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_open
import csv
import json
import sys
from pathlib import Path

from us.build.lib import ROOT, fingerprint, jdump, write_table

SOURCE = 'ibr_index_2026-10-17'
ROUTE = {'list': 'ibr_list', 'inline': 'inline_parser', 'inline_ambiguous': 'inline_parser',
         'inline_haiku': 'inline_read', 'inline_haiku_ambiguous': 'inline_read', 'inline_haiku_new': 'inline_read'}


def sid_cfr(cite):
    t, s = cite.split(' CFR ', 1)
    return f'us:cfr:{t}:{s}'


def main(out, src=None):
    src = Path(src) if src else required_path('RC_INCORPORATION_INPUTS')
    out = Path(out)
    nodes, edges, facts = [], [], []
    with open(src / 'standards_index.csv', newline='', encoding='utf8') as f:
        std = list(csv.DictReader(f))
    for s in std:
        attrs = {'publisher': s['publisher'], 'publisher_as_listed': s['publisher_as_listed'], 'year': s['year'], 'edition': s['edition'],
                 'incorporating_sections': s['incorporating_sections'].split(';') if s['incorporating_sections'] else [],
                 'obtain_from': s['obtain_from'], 'free_copy': s['free_copy'], 'free_copy_source': s['free_copy_source'],
                 'found_in': s['found_in'], 'part_level_only': s['part_level_only']}
        nodes.append({'jurisdiction': 'us', 'id': s['id'], 'kind': 'standard', 'label': s['designation'], 'text': s['title'], 'source_url': '',
                      'fingerprint': fingerprint(s['title']), 'parent': '', 'attrs': attrs})
        for field in ('publisher', 'year', 'edition', 'free_copy'):
            if s[field]:
                facts.append({'jurisdiction': 'us', 'node': s['id'], 'field': 'ibr_' + field, 'value': s[field], 'source': 'pipeline:' + SOURCE,
                              'source_kind': 'pipeline', 'evidence': s['free_copy_note'] if field == 'free_copy' else s['example_text'], 'date': '2026-10-17',
                              'stage': 'v8', 'chosen': True, 'status': '', 'role': 'value'})
        for cite in filter(None, s['incorporating_sections'].split(';')):
            edges.append({'jurisdiction': 'us', 'src': sid_cfr(cite), 'dst': s['id'], 'kind': 'incorporates', 'route': 'ibr_list_entry',
                          'evidence': s['example_text'], 'source': SOURCE, 'attrs': {}})
    with open(src / 'standard_section_pairs.csv', newline='', encoding='utf8') as f:
        for p in csv.DictReader(f):
            routes = [r for r in p['routes'].split(',') if r]
            route = ROUTE.get(routes[0], 'ibr_list') if routes else 'ibr_list'
            edges.append({'jurisdiction': 'us', 'src': sid_cfr(p['section']), 'dst': p['standard_id'], 'kind': 'incorporates', 'route': route,
                          'evidence': '', 'source': SOURCE, 'attrs': {'routes': routes}})
    out.mkdir(parents=True, exist_ok=True)
    write_table(nodes, 'nodes', out / 'nodes__standards.parquet')
    write_table(edges, 'edges', out / 'edges__incorporates.parquet')
    write_table(facts, 'facts', out / 'facts__standards.parquet')
    json.dump({'standards': len(nodes), 'edges': len(edges), 'facts': len(facts)}, atomic_open(out / 'build_info.json', 'w'))
    print(len(nodes), len(edges), len(facts))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else str(required_path('RC_STAGING') / 'incorporated_standards'))
