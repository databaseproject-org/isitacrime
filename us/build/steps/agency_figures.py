"""Read rules and issuing-agency assignments. Write section and prohibition totals for each agency."""


try:
    from us.build.atomic import atomic_write_text
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_write_text
import json
import os

import duckdb

from us.build.lib import connect_store, ROOT
from us.build.steps.agency_common import LANE, REPORTS, SRC, STAGE, TODAY, agency_node, load_agency, write_csv, write_table

FIELDS = ['sections', 'sections_total', 'sections_exposure', 'conduct_rules', 'criminal_prohibitions', 'criminal_only', 'both', 'sections_civil_only', 'sections_both',
          'sections_criminal_only', 'sections_neither']


def main():
    fin = load_agency()
    con = connect_store(os.environ.get('RC_LIVE_STORE'))
    con.execute("SET enable_progress_bar=false")
    q = f"""
      with m as (select node, value agency_id from read_parquet('{LANE}/facts__agency_id.parquet') where field = 'agency_id'),
      cc as (select node, any_value(value) civil_class from facts where field = 'civil_class' and item = '' group by 1),
      p as (select section, count(*) n from prohibitions where rule = 'r1_r5' and list_contains(cast(json_extract(attrs, '$.counted_in') as varchar[]), 'current') group by 1)
      select m.agency_id,
        count(*) sections_total,
        count(*) filter (where t.reserved = 'no') sections,
        count(*) filter (where t.reserved = 'no' and t.criminal_exposure = 'yes') sections_exposure,
        count(*) filter (where t.reserved = 'no' and t.criminal_exposure = 'yes' and t.conduct_rule = 'yes') conduct_rules,
        coalesce(sum(p.n) filter (where t.reserved = 'no' and t.criminal_exposure = 'yes' and t.conduct_rule = 'yes'), 0) criminal_prohibitions,
        coalesce(sum(p.n) filter (where t.reserved = 'no' and t.criminal_exposure = 'yes' and t.conduct_rule = 'yes' and cc.civil_class = 'criminal only'), 0) criminal_only,
        coalesce(sum(p.n) filter (where t.reserved = 'no' and t.criminal_exposure = 'yes' and t.conduct_rule = 'yes' and cc.civil_class = 'both'), 0) "both",
        count(*) filter (where t.reserved = 'no' and cc.civil_class = 'civil only') sections_civil_only,
        count(*) filter (where t.reserved = 'no' and cc.civil_class = 'both') sections_both,
        count(*) filter (where t.reserved = 'no' and cc.civil_class = 'criminal only') sections_criminal_only,
        count(*) filter (where t.reserved = 'no' and cc.civil_class = 'neither') sections_neither
      from sections_main_table t join m on m.node = t.node left join cc on cc.node = t.node left join p on p.section = t.node
      group by 1"""
    cur = con.execute(q)
    cols = [d[0] for d in cur.description]
    rows = {r[0]: dict(zip(cols, r)) for r in cur.fetchall()}

    facts = []
    base = {'jurisdiction': 'us', 'source': SRC, 'source_kind': 'pipeline', 'evidence': 'Counts by issuing agency',
            'date': TODAY, 'stage': STAGE, 'chosen': True, 'role': 'value'}
    out = []
    for a in fin['agencies']:
        r = rows.get(a['agency_id'], {})
        vals = [int(r.get(f, 0) or 0) for f in FIELDS]
        out.append([a['agency_id'], a['canonical_name']] + vals)
        for f, v in zip(FIELDS, vals):
            facts.append(dict(base, node=agency_node(a['agency_id']), field='fig.' + f, value=str(v)))
    defs = ('Section totals include every assigned section. Exposure and conduct counts use non-reserved sections. '
            'Prohibition counts use the current counting rule. Civil and criminal groups follow the section classifications.')
    meta = {'jurisdiction': 'us', 'id': 'us:meta:agency_figures', 'kind': 'meta', 'label': 'Agency figures: definitions', 'text': None, 'source_url': None, 'fingerprint': None,
            'parent': None, 'attrs': json.dumps({'definitions': defs, 'fields': ['fig.' + f for f in FIELDS],
                                                 'note': 'own figures: sections whose issuing agency is this agency (children are not rolled in)'})}
    write_table(facts, 'facts', LANE / 'facts__agency_figures.parquet')
    write_table([meta], 'nodes', LANE / 'nodes__agency_figures_meta.parquet')
    REPORTS.mkdir(parents=True, exist_ok=True)
    write_csv(REPORTS / 'agency_figures.csv', ['agency_id', 'name'] + FIELDS, out)
    tot = {f: sum(r[2 + i] for r in out) for i, f in enumerate(FIELDS)}
    atomic_write_text(REPORTS / 'agency_figures_summary.json', json.dumps(tot, indent=1))
    print(tot)


if __name__ == '__main__':
    main()
