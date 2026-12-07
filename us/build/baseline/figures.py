"""Read federal rules and sanctions and calculate section and penalty totals."""


try:
    from us.build.atomic import atomic_open
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_open
import argparse
from us.build.resources import connect
import json

import duckdb

QUERIES = {
    'nodes: total': "select count(*) from nodes",
    'nodes: statute (U.S. Code)': "select count(*) from nodes where kind='statute' and id like 'us:usc:%'",
    'nodes: statute with text': "select count(*) from nodes where kind='statute' and id like 'us:usc:%' and coalesce(text,'')<>''",
    'nodes: statute stubs': "select count(*) from nodes where kind='statute' and id like 'us:usc:%' and attrs like '%\"stub\":true%'",
    'nodes: statute ids with a paragraph': "select count(*) from nodes where kind='statute' and id like 'us:usc:%(%'",
    'nodes: statute ids that differ only by letter case': "select count(*) from (select lower(id) k from nodes where kind='statute' and id like 'us:usc:%' group by 1 having count(*)>1)",
    'nodes: statute ids with a bracketed note or title-less cite (not parsed)': "select count(*) from nodes where kind='statute' and id like 'us:usc:%' and (id like '%[%' or id like '%?%' or id like '% note' or id like '%ch. %' or id like '%*%')",
    'nodes: statute, mean text length (characters, nodes with text)': "select round(avg(length(text))) from nodes where kind='statute' and id like 'us:usc:%' and coalesce(text,'')<>''",
    'nodes: cfr_section': "select count(*) from nodes where kind='cfr_section'",
    'nodes: cfr_section stubs': "select count(*) from nodes where kind='cfr_section' and attrs like '%\"stub\":true%'",
    'nodes: cfr_section with text': "select count(*) from nodes where kind='cfr_section' and coalesce(text,'')<>''",
    'nodes: 41 CFR 102-74 subpart C sections with text': "select count(*) from nodes where kind='cfr_section' and id like 'us:cfr:41:102-74.%' and coalesce(text,'')<>''",
    'edges: total': "select count(*) from edges",
    'edges: makes_criminal': "select count(*) from edges where kind='makes_criminal'",
    'edges: punished_by': "select count(*) from edges where kind='punished_by'",
    'edges: construes (case law to statute or rule)': "select count(*) from edges where kind='construes'",
    'edges: construes to a statute id': "select count(*) from edges where kind='construes' and dst like 'us:usc:%'",
    'facts: total rows': "select count(*) from facts",
    'facts: statute rows (node us:usc)': "select count(*) from facts where node like 'us:usc:%'",
    'facts: distinct statute nodes with facts': "select count(distinct node) from facts where node like 'us:usc:%'",
    'sources: rows': "select count(*) from sources",
    'artifacts: rows': "select count(*) from artifacts",
    'fingerprints: rows': "select count(*) from fingerprints",
    'statute_crimes view: rows': "select count(*) from statute_crimes",
    'statute_crimes: creates_crime = yes': "select count(*) from statute_crimes where creates_crime='yes'",
    'statute_crimes: penalizes_regulations = yes': "select count(*) from statute_crimes where penalizes_regulations='yes'",
    'statute_crimes: penalizes_regulations = no': "select count(*) from statute_crimes where penalizes_regulations='no'",
    'statute_crimes: Baker count (sum)': "select sum(try_cast(baker_count as bigint)) from statute_crimes where creates_crime='yes'",
    'statute_crimes: finer count (sum)': "select sum(try_cast(finer_count as bigint)) from statute_crimes where creates_crime='yes'",
    'statute_crimes: regs_in_map (sum)': "select sum(try_cast(regs_in_map as bigint)) from statute_crimes",
    'statutes with a penalty_provision record': "select count(*) from nodes where kind='statute' and id like 'us:usc:%' and attrs like '%\"penalty_provision%'",
    'statutes with an authority_cite record': "select count(*) from nodes where kind='statute' and id like 'us:usc:%' and attrs like '%\"authority_cite%'",
    'section_verdicts rows': "select count(*) from section_verdicts",
    'section_verdicts: criminal conduct rules (A/B)': "select count(*) from section_verdicts where criminal_conduct_rule_ab",
}


def run(path):
    from us.build.lib import database_path
    con = connect(str(database_path(path)), read_only=True)
    out = {}
    for k, q in QUERIES.items():
        try:
            v = con.execute(q).fetchone()[0]
            out[k] = None if v is None else (int(v) if float(v).is_integer() else float(v))
        except Exception as e:
            out[k] = f'n/a ({type(e).__name__})'
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--old', required=True)
    ap.add_argument('--new', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    old, new = run(a.old), run(a.new)
    rows = [{'figure': k, 'before': old[k], 'after': new[k], 'moved': old[k] != new[k]} for k in QUERIES]
    json.dump(rows, atomic_open(a.out, 'w'), indent=1)
    w = max(len(r['figure']) for r in rows)
    for r in rows:
        print(f"{r['figure']:<{w}}  {str(r['before']):>12}  {str(r['after']):>12}  {'MOVED' if r['moved'] else ''}")


if __name__ == '__main__':
    main()
