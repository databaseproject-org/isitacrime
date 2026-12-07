"""Load roadside inspection violation counts from saved Department of Transportation aggregate query results."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
from us.build.atomic import atomic_open
import os as _os
_RC_ROOT = str(working_root())
import json
import os
import re
import time
import collections
from us.build.loaders.enforcement import common as lib
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/'
CACHE = ROOT + 'raw/fmcsa/'

def q(name, soql):
    with open(CACHE + name + '.json', encoding='utf-8') as handle:
        return json.load(handle)

def main():
    con = lib.found()
    con.executescript(Path(__file__).with_name('schema_msha_epa_fmcsa.sql').read_text(encoding='utf-8'))
    ref = lib.Ref()
    total_before = int(q('total_count', 'select count(*)')[0]['count'])
    years = q('years', 'select substring(change_date,1,4) as y, count(*) group by y order by y')
    rows_loaded, groups = (collections.Counter(), [])
    for y in [r['y'] for r in years]:
        got, off = ([], 0)
        while True:
            part = q(f'groups_{y}_{off}', f"select part_no, part_no_section, out_of_service_indicator, count(*) as n where substring(change_date,1,4)='{y}' group by part_no, part_no_section, out_of_service_indicator order by part_no, part_no_section, out_of_service_indicator limit 50000 offset {off}")
            got += part
            if len(part) < 50000:
                break
            off += 50000
        for g in got:
            groups.append((int(y), g.get('part_no') or '', g.get('part_no_section') or '', g.get('out_of_service_indicator') or '', int(g['n'])))
        print('year', y, 'groups', len(got), flush=True)
    total_after = int(q('total_count_after', 'select count(*)')[0]['count'])
    SEC = re.compile('^(\\d+)([A-Z]*)(\\d*)')
    agg = {}
    for y, part, ps, oos, n in groups:
        m = SEC.match(ps)
        sec = f'{part}.{m.group(1)}' if m and part else None
        rid, meth = ref.cfr('49', sec) if sec else (None, 'unparsed')
        para = None
        if m and m.group(2):
            para = f'({m.group(2).lower()})' + (f'({m.group(3)})' if m.group(3) else '')
        raw = f'{part}.{ps}'
        k = (raw, y)
        a = agg.setdefault(k, [f'49 CFR Part {part}', rid, meth, 0, 0])
        a[3] += n
        if oos == 'Y':
            a[4] += n
    con.execute("delete from charge_count where source='fmcsa:876r-jsdb'")
    con.executemany('insert into charge_count values (?,?,?,?,?,?,?,?)', [('fmcsa:876r-jsdb', raw, v[0], v[1], v[2], y, v[3], v[4]) for (raw, y), v in agg.items()])
    con.commit()
    tot = sum((v[3] for v in agg.values()))
    print('violations counted', tot, 'count(*) before', total_before, 'after', total_after, 'codes x years', len(agg))
    json.dump({'sum_of_groups': tot, 'count_before': total_before, 'count_after': total_after, 'rows_codes_by_year': len(agg), 'years': {r['y']: int(r['count']) for r in years}}, atomic_open(ROOT + 'work/load_stats/fmcsa_load.json', 'w'), indent=1)
if __name__ == '__main__':
    require_working_root()
    main()
