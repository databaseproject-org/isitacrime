"""Read park documents and issuing authority. Write the excerpts and questions for the model."""


import json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import signers_script as S

KEY = re.compile(r"approv|digitally|digitial|/s/|signed|signature|on file|superintendent\b|site manager|compendium", re.I)
NOISE = re.compile(r"superintendent of documents|by the superintendent|the superintendent (may|has|determin|will|shall)|"
                   r"permit from the superintendent|discretionary authority of", re.I)


def file_window(t, is_pdf):
    lines = [l.strip() for l in t.split('\n')]
    n = len(lines)
    keep = set(range(min(n, 25))) if is_pdf else set()
    for i, l in enumerate(lines):
        if KEY.search(l) and not NOISE.search(l) and len(l) < 260 and (is_pdf or i >= 70):
            keep |= set(range(max(0, i - 2), min(n, i + 3)))
    out, prev = [], None
    for i in sorted(keep):
        if lines[i]:
            if prev is not None and i != prev + 1:
                out.append('[...]')
            out.append(lines[i][:300]); prev = i
    return '\n'.join(out)[:3000]


def main(documents, ids_f, out_f, *indexes):
    with open(documents, encoding="utf-8") as source:
        docs = {record["doc_id"]: record for record in map(json.loads, source)}
    want = [x.strip() for x in open(ids_f) if x.strip()]
    files = {}
    for ix in indexes:
        base = os.path.dirname(ix)
        for l in open(ix):
            x = json.loads(l)
            x['path'] = os.path.join(base, x['file'].replace('/', '__') + '.txt')
            files.setdefault(x['unit'], {}).setdefault(x['sha256'] or x['path'], x)
    with open(out_f, 'w') as fh:
        for i in want:
            d = docs[i]
            blocks, read, hits = [], [], []
            for x in files.get(d['unit'], {}).values():
                if x['sha256'] == d['sha256'] or x['file'].lower().endswith(('map.pdf',)) or 'map' in x['file'].lower().split('/')[-1]:
                    continue
                t = open(x['path'], encoding='utf-8', errors='replace').read()
                w = file_window(t, x['file'].lower().endswith('.pdf'))
                read.append({'url': x['url'], 'sha256': x['sha256'], 'role': x.get('role'), 'fetched': x.get('fetched_date', '')})
                for h in S.park_script(t):
                    h['url'] = x['url']; hits.append(h)
                if w:
                    blocks.append(f"=== FILE {x['url']} (role: {x.get('role')}) ===\n{w}")
            win = ('PRIMARY COMPENDIUM (no signer printed on it): ' + d['url'] + '\n\n' + '\n\n'.join(blocks))[:16000]
            fh.write(json.dumps({'doc_id': i, 'unit': d['unit'], 'primary_url': d['url'], 'files_read': read,
                                 'script': hits, 'window': win}, ensure_ascii=False) + '\n')


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("documents", help="JSON Lines index of primary compendia")
    parser.add_argument("selected_ids", help="selected compendium IDs, one per line")
    parser.add_argument("output", help="destination for the packets")
    parser.add_argument("indexes", nargs="+", help="indexes of other park records")
    args = parser.parse_args()
    main(args.documents, args.selected_ids, args.output, *args.indexes)
