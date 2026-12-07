"""Read the agency register and CFR hierarchy. Write the agency nodes and section assignments."""


try:
    from us.build.atomic import atomic_write_text
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_write_text
import collections
import json

from us.build.steps.agency_common import (LANE, REPORTS, SRC, STAGE, TODAY, agency_node, chapter_node, con_, jdump, load_agency, node_source, section_agency_rows, write_csv,
                              write_table)


def main():
    fin = load_agency()
    con = con_()
    ag = {a['agency_id']: a for a in fin['agencies']}
    aliases = fin['aliases']
    nodes = []
    for a in fin['agencies']:
        attrs = {k: a[k] for k in ('agency_id', 'short_name', 'kind', 'org_type', 'level', 'department_id', 'independent', 'group', 'fr_slug', 'ecfr_slug', 'valid_from',
                                   'valid_to', 'valid_source', 'identity_source', 'chain', 'parent_source', 'description_source') if a.get(k) not in (None, '')}
        attrs['aliases'] = [{'alias': k, 'source': v} for k, v in sorted(aliases.get(a['agency_id'], {}).items())]
        nodes.append({'jurisdiction': 'us', 'id': agency_node(a['agency_id']), 'kind': 'agency', 'label': a['canonical_name'], 'text': a['description'] or None,
                      'source_url': (a['description_source'] or '').split(' (')[0] or None, 'fingerprint': None,
                      'parent': agency_node(a['parent_agency_id']) if a['parent_agency_id'] else None, 'attrs': jdump(attrs)})

    chap_nodes, edges = {}, []
    secs = con.execute("""select split_part(id, ':', 3) t, coalesce(json_extract_string(attrs, '$.chapter'), '') ch, count(*) n,
                          any_value(json_extract_string(attrs, '$.chapter_head')) h, any_value(json_extract_string(attrs, '$.agency')) a
                          from %s where kind = 'cfr_section' and jurisdiction = 'us' and json_extract_string(attrs, '$._title') is not null
                          group by 1, 2""" % node_source(con)).fetchall()
    sec_info = {(t, ch): (n, h, a) for t, ch, n, h, a in secs}
    for r in fin['chap_rows']:
        t, ch = r['title'], r['chapter']
        cid = chapter_node(t, ch)
        info = sec_info.get((t, ch), (0, None, None))
        if cid not in chap_nodes:
            chap_nodes[cid] = {'jurisdiction': 'us', 'id': cid, 'kind': 'cfr_chapter', 'label': '%s CFR %s' % (t, 'ch. ' + ch if ch else 'subtitle A'), 'text': None,
                               'source_url': None, 'fingerprint': None, 'parent': None,
                               'attrs': jdump({'title': t, 'chapter': ch, 'heading': info[1] or None, 'agency_heading': info[2] or None, 'sections': info[0]})}
        edges.append({'jurisdiction': 'us', 'src': cid, 'dst': agency_node(r['agency_id']), 'kind': 'issued_by', 'route': r['basis'], 'evidence': r['source'], 'source': SRC,
                      'attrs': jdump({'role': r['role'], 'part': r['part'] or None})})

    for l in fin['links']:
        if not l['chosen']:
            continue
        edges.append({'jurisdiction': 'us', 'src': agency_node(l['agency']), 'dst': agency_node(l['chosen']), 'kind': 'parent', 'route': l['source'],
                      'evidence': l.get('note') or '', 'source': SRC,
                      'attrs': jdump({'link_kind': l['kind'], 'federal_register': l['fr'], 'ecfr': l['ecfr'], 'cfr_heading': l['heading']})})

    srows = section_agency_rows(con, fin)
    facts, unm = [], []
    shared = 0
    cnt = collections.Counter()
    base = {'jurisdiction': 'us', 'source': SRC, 'source_kind': 'pipeline', 'evidence': '', 'date': TODAY, 'stage': STAGE, 'chosen': True, 'role': 'value'}
    for node, a, basis, co in srows:
        if a is None:
            unm.append([node])
            continue
        cnt[basis] += 1
        facts.append(dict(base, node=node, field='agency_id', value=a))
        facts.append(dict(base, node=node, field='agency_id_basis', value=basis + ('; co-issuers: ' + ', '.join(co) if co else '')))
        if basis.startswith(('shared', 'part', 'hand')) and (co or basis.startswith('part')):
            shared += 1
            edges.append({'jurisdiction': 'us', 'src': node, 'dst': agency_node(a), 'kind': 'issued_by', 'route': basis, 'evidence': 'chapter shared by several issuers; the section is assigned to one',
                          'source': SRC, 'attrs': jdump({'co_issuers': co})})
    write_table(nodes + list(chap_nodes.values()), 'nodes', LANE / 'nodes__agency.parquet')
    write_table(edges, 'edges', LANE / 'edges__issued_by_parent.parquet')
    write_table(facts, 'facts', LANE / 'facts__agency_id.parquet')
    REPORTS.mkdir(parents=True, exist_ok=True)
    write_csv(REPORTS / 'unmapped_sections.csv', ['node'], unm)
    write_csv(REPORTS / 'agency_directory_links.csv', ['site_id', 'site_name', 'chapters', 'action', 'agency_id', 'other_agencies', 'reason'],
              [[d['site_id'], d['site_name'], '; '.join(d['chapters']), d['action'], d['agency_id'], '; '.join(d['other_agencies']), d['reason']] for d in fin['disp']])
    write_csv(REPORTS / 'agency_parent_links.csv', ['agency', 'federal_register', 'ecfr', 'cfr_heading', 'chosen', 'source', 'kind', 'note'],
              [[l['agency'], l['fr'], l['ecfr'], l['heading'], l['chosen'], l['source'], l['kind'], l.get('note')] for l in fin['links']])
    out = {'agencies': len(fin['agencies']), 'chapter_nodes': len(chap_nodes), 'edges': len(edges), 'section_nodes_mapped': sum(cnt.values()), 'section_nodes_unmapped': len(unm),
           'by_basis': dict(cnt), 'section_level_issued_by_edges': shared}
    atomic_write_text(REPORTS / 's1_summary.json', json.dumps(out, indent=1))
    print(out)


if __name__ == '__main__':
    main()
