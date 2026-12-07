"""Load dated values and citations in the rules database."""


from us.build.resources import configured_path, required_path
try:
    from us.build.atomic import atomic_call, atomic_write_text
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_call, atomic_write_text
import glob
import json
import re
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from us.build.lib import jdump, write_table

JUR = 'us'
DONE_MARKER = configured_path('RC_HISTORY_READY')
_ID = re.compile(r'^(\d+)-(usc|cfr)-(.+)$')


def store_id(hid):

    m = _ID.match(hid)
    if m:
        return f'{JUR}:{m.group(2)}:{m.group(1)}:{m.group(3)}'
    if hid.endswith('/compendium'):
        return f'{JUR}:place:{hid.split("/")[0]}'
    place, _, rest = hid.partition('/')
    return f'{JUR}:pentry:{place}:{rest}'


def history_id(sid):

    parts = sid.split(':', 3)
    if parts[1] in ('usc', 'cfr'):
        return f'{parts[2]}-{parts[1]}-{parts[3]}'
    if parts[1] == 'place':
        return f'{parts[2]}/compendium'
    return f'{parts[2]}/{parts[3]}'


def _load(f):
    try:
        d = json.load(open(f, encoding='utf-8'))
    except Exception:
        return None
    return d if isinstance(d, dict) and 'node' in d and 'events' in d else None


def select(pilot=None, timelines=None, index=None):
    pilot = Path(pilot) if pilot else required_path('RC_HISTORY_PILOT')
    timelines = Path(timelines) if timelines else required_path('RC_HISTORY_TIMELINES')
    index = Path(index) if index else required_path('RC_HISTORY_INDEX')
    nodes = {}
    for f in sorted(glob.glob(f'{pilot}/*.json')):
        d = _load(f)
        if d:
            nodes[d['node']['id']] = ('pilot', d)
    n_scale = n_over = 0
    pilot_ids = set(nodes)
    scale_ids = set()
    for f in sorted(glob.glob(f'{timelines}/**/*.json', recursive=True)):
        d = _load(f)
        if not d:
            continue
        n_scale += 1
        nid = d['node']['id']
        scale_ids.add(nid)
        cur = nodes.get(nid)
        if cur is None or len(d['events']) > len(cur[1]['events']):
            n_over += cur is not None
            nodes[nid] = ('scale', d)
    idx = {}
    for f in sorted(glob.glob(f'{index}/index_*.json')):
        try:
            rows = json.load(open(f))
            for r in rows:
                idx[r['id']] = r
        except Exception:
            pass
    return nodes, idx, pilot_ids, scale_ids, {'scale_nodes': n_scale, 'scale_overrides_pilot': n_over, 'pilot_nodes': len(list(glob.glob(f'{pilot}/*.json')))}


def event_row(hid, sid, layer, seq, e):
    srcs = e.get('sources') or [{}]
    s0 = next((s for s in srcs if s.get('kind') == 'primary'), srcs[0])
    attrs = {'seq': seq, 'layer': layer, 'history_id': hid, 'event_id': e.get('id'), 'confidence': e.get('confidence', ''),
             'date_kind': e.get('date_kind'), 'excerpt_role': e.get('excerpt_role'), 'notes': e.get('notes', ''),
             'links': e.get('links', []), 'sources': e.get('sources') or []}
    return {'jurisdiction': JUR, 'node': sid, 'date': e.get('date'), 'date_precision': e.get('date_precision'),
            'kind': e.get('type'), 'label': e.get('summary', ''), 'source': s0.get('label', ''), 'source_url': s0.get('url', ''),
            'evidence': e.get('excerpt', ''), 'attrs': {k: v for k, v in attrs.items() if v not in (None, '', [])}}


def build(out, *, pilot=None, timelines=None, index=None):
    out = Path(out)
    nodes, idx, pilot_ids, scale_ids, stats = select(pilot, timelines, index)
    done = DONE_MARKER is not None and DONE_MARKER.is_file()
    stats['scale_state'] = 'done' if done else ('partial' if scale_ids else 'absent')
    ev, nrows = [], []
    for hid in sorted(nodes):
        layer, d = nodes[hid]
        n = d['node']
        sid = store_id(hid)
        for i, e in enumerate(d['events']):
            ev.append(event_row(hid, sid, layer, i, e))
        ix = idx.get(hid)
        nrows.append({'jurisdiction': JUR, 'node': sid, 'history_id': hid, 'layer': layer, 'kind': n.get('kind'),
                      'cite': n.get('cite'), 'title': n.get('title'), 'status': n.get('status'), 'map_node': n.get('map_node'),
                      'note': n.get('note'), 'n_events': len(d['events']), 'in_scale_index': ix is not None,
                      'index_row': jdump(ix) if ix else None, 'has_pilot': hid in pilot_ids, 'has_scale': hid in scale_ids, 'schema_version': d.get('schema_version')})
    write_table(ev, 'events', out / 'events.parquet')
    cols = ['jurisdiction', 'node', 'history_id', 'layer', 'kind', 'cite', 'title', 'status', 'map_node', 'note', 'n_events',
            'in_scale_index', 'index_row', 'has_pilot', 'has_scale', 'schema_version']
    t = {}
    for c in cols:
        v = [r[c] for r in nrows]
        t[c] = pa.array(v, pa.bool_() if c in ('in_scale_index', 'has_pilot', 'has_scale') else pa.int64() if c in ('n_events', 'schema_version') else pa.string())
    atomic_call(pq.write_table, pa.table(t), out / 'history_nodes.parquet', compression='zstd')
    res = {'events': len(ev), 'nodes': len(nrows), **stats}
    atomic_write_text(out / 'history_build.json', json.dumps(res, indent=1))
    return res


if __name__ == '__main__':
    o = sys.argv[1] if len(sys.argv) > 1 else str(required_path('RC_STAGING') / 'history')
    print(build(o))
