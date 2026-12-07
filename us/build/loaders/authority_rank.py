"""Rank citations to statutes that authorize regulations and write the authority links."""


import argparse
from us.build.resources import connect
import json
import sys
from pathlib import Path

import duckdb

from us.build.lib import ROOT

SOURCE = 'pipeline:authority_rank'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', required=True)
    ap.add_argument('--staging', required=True)
    ap.add_argument('--step-glob', default='cfr_tree/edges__authorizes*.parquet')
    ap.add_argument('--out', default=None)
    ap.add_argument('--grant-checks', default=None)
    ap.add_argument('--check-only', action='store_true')
    a = ap.parse_args()
    src, staging = Path(a.src), Path(a.staging)
    changes = src.with_name('section_note_replace_variant_changes.parquet')
    removed = src.with_name('section_note_replace_variant_removed_links.parquet')
    c = connect()
    c.execute(f"create view ranked as select * from read_parquet('{src}')")
    gfile = Path(a.grant_checks) if a.grant_checks else src.with_name('grant_checks.parquet')
    if gfile.exists():
        c.execute(f"create view gc as select * from read_parquet('{gfile}')")
        print(json.dumps({'grant_checks': str(gfile), 'pairs': c.execute('select count(*) from gc').fetchone()[0]}))
    else:
        c.execute("""create view gc as select ''::varchar cfr_part, ''::varchar grant_statute, ''::varchar answer,
                     ''::varchar basis, ''::varchar quote, ''::varchar model, ''::varchar date, ''::varchar pack where false""")
    c.execute(f"""create view step as select src, dst from read_parquet('{staging}/{a.step_glob}')
                  where kind = 'authorizes'""")
    c.execute(f"create view moved as select src, dst from read_parquet('{staging}/cfr_authority/edges__authority.parquet')")
    c.execute(f"create view dropped as select src, dst from read_parquet('{removed}')" if removed.exists()
              else "create view dropped as select ''::varchar src, ''::varchar dst where false")
    gaps = {
        'authority-step links in staging missing from the ranked file (and not removed by a section note)': c.execute(
            """select count(*) from step s where not exists (select 1 from ranked r where r.src = s.src and r.dst = s.dst
               and r.route = 'authority_line') and not exists (select 1 from dropped d where d.src = s.src and d.dst = s.dst)""").fetchone()[0],
        'transferred-cite links in staging missing from the ranked file': c.execute(
            """select count(*) from moved s where not exists (select 1 from ranked r where r.src = s.src and r.dst = s.dst
               and r.route = 'transferred_cite')""").fetchone()[0],
        'ranked authority-line links on sections staging does not hold': c.execute(
            """select count(*) from ranked r where r.route = 'authority_line' and r.dst not in (select distinct dst from step)
               and r.dst not in (select cfr_section from read_parquet('{0}'))""".format(changes)).fetchone()[0],
    }
    print(json.dumps(gaps, indent=1))
    if any(gaps.values()):
        sys.exit('The ranked links must match the supplied CFR authority records')
    if a.check_only:
        return
    out = Path(a.out) if a.out else staging / 'authority_rank'
    out.mkdir(parents=True, exist_ok=True)
    titles = [t for (t,) in c.execute("select distinct split_part(dst, ':', 3) from ranked order by 1").fetchall()]
    for t in titles:
        tmp = out / f'edges__authorizes__t{t}.parquet.part'
        c.execute(f"""copy (
            select 'us' as jurisdiction, r.src, r.dst, 'authorizes' as kind, r.route, r.cite_tokens as evidence,
                   '{SOURCE}' as source,
                   (case when g.answer is null then base
                         else json_merge_patch(base, to_json(struct_pack("grant_check" := struct_pack(
                              "answer" := g.answer, "basis" := g.basis, "quote" := g.quote, "model" := g.model,
                              "date" := g.date, "pack" := g.pack)))) end)::varchar as attrs
            from (select r.*, m.code_status, m."from",
                         to_json(struct_pack("how" := string_split(r.how, ','), "level" := string_split(r.line_level, ','),
                           "precision_rank" := r.precision_rank, "precision" := r.precision, "parallel_table" := r.parallel_table,
                           "subject_score" := r.subject_score, "subject_class" := r.subject_class, "anchor" := r.is_anchor,
                           "code_status" := m.code_status, "from" := m."from")) base
                  from ranked r left join (select src, dst, attrs->>'code_status' code_status, attrs->>'from' "from"
                                     from read_parquet('{staging}/cfr_authority/edges__authority.parquet')) m
                   on r.route = 'transferred_cite' and m.src = r.src and m.dst = r.dst
                  where split_part(r.dst, ':', 3) = '{t}') r
            left join gc g on g.grant_statute = r.src and g.cfr_part = r.cfr_part
            order by r.dst, r.src)
            to '{tmp}' (format parquet, compression zstd)""")
        tmp.replace(out / f'edges__authorizes__t{t}.parquet')
    n = c.execute(f"select count(*) from read_parquet('{out}/edges__authorizes__t*.parquet')").fetchone()[0]
    gcount = dict(c.execute(f"""select coalesce(json_extract_string(attrs, '$.grant_check.answer'), '(none)'), count(*)
                              from read_parquet('{out}/edges__authorizes__t*.parquet') group by 1""").fetchall())
    print(json.dumps({'edges': n, 'files': len(titles), 'links_by_grant_check': gcount}))


if __name__ == '__main__':
    main()
