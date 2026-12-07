"""Combine classifications and their supporting records into a rules database."""


try:
    from us.build.atomic import atomic_open, atomic_copy, atomic_path
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_open, atomic_copy, atomic_path
import argparse
from us.build.resources import connect
import json
import os
import shutil
from pathlib import Path

import duckdb

from us.build.lib import ROOT, TABLE_COLUMNS, write_table

STAGING = Path(os.environ.get('RC_STAGING') or ROOT / 'scratch' / 'staging')
LEDGER_KIND = """case when {s} like 'claude:%' then 'claude_ruling' when {s} like 'person:%' then 'person'
     when {s} like 'rule:%' or {s} like 'post_review_rule:%' or {s} like 'v5_fix:%' or {s} like 'caselaw_fix:%' then 'rule'
     when {s} like 'model:%' or {s} like 'sonnet%' or {s} like 'gemini%' or {s} like 'triage:%' then 'model'
     else 'rule' end"""
RANK = "case stage when 'v7t' then 1 when 'v8' then 2 else 0 end"


def con_():
    con = connect()
    t = os.environ.get('TMPDIR') or str(ROOT / 'scratch')
    Path(t).mkdir(parents=True, exist_ok=True)
    con.execute(f"SET temp_directory='{t}'")
    con.execute("SET enable_progress_bar=false")
    return con


def squash_file(con, src, dest, archive_dest, stage, with_ledger):

    con.execute(f"create or replace table f as select * from '{src}'")
    have = [r[0] for r in con.execute("describe f").fetchall()]
    stages = dict(con.execute("select stage, count(*) from f group by 1").fetchall())
    if set(stages) - {'v7t', 'v8'}:
        raise SystemExit(f'{src}: unrecognized classification labels {stages}')
    if 'v8' not in stages:
        raise SystemExit(f'{src}: supply the original classification records before consolidation')
    con.execute(f"""create or replace table latest as select * from f
                    qualify row_number() over (partition by node, field order by {RANK} desc) = 1""")
    bad = con.execute("select count(*) from latest where not chosen").fetchone()[0]
    extra = con.execute("select count(*) from f where chosen").fetchone()[0] - con.execute("select count(*) from latest").fetchone()[0]
    if bad or extra:
        raise SystemExit(f'{src}: chosen rows are not the newest rows ({bad} newest unchosen, {extra} extra chosen)')
    fp_join = "left join fp on fp.id = l.node"
    if with_ledger:
        led = f"""left join attr a on a.node = l.node and a.field = l.field"""
        src_c = {c: f"case when a.node is not null then a.{c} else l.{c} end" for c in ('source', 'source_kind', 'evidence', 'date')}
        fp_c = "coalesce(nullif(a.fingerprint, ''), fp.fingerprint)"
        prov = ("case when a.node is not null then json_object('pass', a.stage, 'seq', a.seq)::varchar "
                "else json_object('pass', 'pipeline', 'stage', l.stage)::varchar end")
    else:
        led = ''
        src_c = {c: f"l.{c}" for c in ('source', 'source_kind', 'evidence', 'date')}
        fp_c = "fp.fingerprint"
        prov = "json_object('pass', 'pipeline', 'stage', l.stage)::varchar"
    sel = []
    for c in TABLE_COLUMNS['facts']:
        if c in src_c:
            sel.append(f"{src_c[c]} as {c}")
        elif c == 'stage':
            sel.append(f"'{stage}' as stage")
        elif c == 'chosen':
            sel.append("true as chosen")
        elif c == 'fingerprint':
            sel.append(f"nullif({fp_c}, '') as fingerprint")
        elif c == 'provenance':
            sel.append(f"{prov} as provenance")
        else:
            sel.append(f"l.{c}" if c in have else f"null::varchar as {c}")
    old = [f"false as chosen" if c == 'chosen' else (c if c in have else f"null::varchar as {c}") for c in TABLE_COLUMNS['facts']]
    con.execute(f"""create or replace table out as
                    select {', '.join(old)} from f where stage = 'v7t'
                    union all by name
                    select {', '.join(sel)} from latest l {led} {fp_join}""")
    with atomic_path(dest) as _t:
        con.execute(f"copy (select {', '.join(TABLE_COLUMNS['facts'])} from out order by node, field, stage) to '{_t}' "
                    "(format parquet, compression zstd)")
    with atomic_path(archive_dest) as _t:
        con.execute(f"copy (select {', '.join(old).replace('false as chosen', 'chosen')} from f where stage = 'v8' order by node, field) "
                    f"to '{_t}' (format parquet, compression zstd)")
    res = {'rows_in': sum(stages.values()), 'v7t_rows_kept': stages.get('v7t', 0), 'v8_rows_archived': stages.get('v8', 0),
           'baseline_rows': con.execute("select count(*) from latest").fetchone()[0]}
    if with_ledger:
        res['baseline_rows_set_by_ledger'] = con.execute(
            "select count(*) from latest l join attr a on a.node = l.node and a.field = l.field").fetchone()[0]
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--staging', default=str(STAGING))
    ap.add_argument('--out', default=None, help='write here instead of in place (sections_and_statutes/ and corrections/ subfolders)')
    ap.add_argument('--stage', default='v8.1')
    a = ap.parse_args()
    st = Path(a.staging)
    out = Path(a.out) if a.out else st
    (out / 'sections_and_statutes').mkdir(parents=True, exist_ok=True)
    (out / 'corrections').mkdir(parents=True, exist_ok=True)
    ledger = st / 'corrections' / 'corrections.parquet'
    if (st / 'corrections' / 'corrections_archive.parquet').exists():
        raise SystemExit('Choose a destination without an existing corrections archive')
    con = con_()
    con.execute(f"create table fp as select id, fingerprint from '{st / 'sections_and_statutes' / 'nodes__sections.parquet'}'")
    con.execute(f"""create table led as select c.* exclude (fingerprint), coalesce(nullif(c.fingerprint, ''), fp.fingerprint) as fingerprint
                    from '{ledger}' c left join fp on fp.id = c.node""")

    con.execute(f"""create table attr as select node, field, seq, stage, source, {LEDGER_KIND.format(s='source')} as source_kind,
                    evidence, date, fingerprint from led where kind = 'value' and coalesce(node, '') <> ''
                    qualify row_number() over (partition by node, field order by seq desc) = 1""")
    info = {'ledger_rows': con.execute("select count(*) from led").fetchone()[0],
            'ledger_value_rows': con.execute("select count(*) from led where kind = 'value'").fetchone()[0],
            'ledger_fields_attributed': con.execute("select count(*) from attr").fetchone()[0]}
    tmp = {}
    for part, with_ledger in (('main', True), ('derived', False)):
        src = st / 'sections_and_statutes' / f'facts__{part}.parquet'
        dest = out / 'sections_and_statutes' / f'.facts__{part}.squash.parquet'
        arch = out / 'sections_and_statutes' / f'facts_archive__{part}.parquet'
        info[part] = squash_file(con, src, dest, arch, a.stage, with_ledger)
        tmp[dest] = out / 'sections_and_statutes' / f'facts__{part}.parquet'
    for d, final in tmp.items():
        os.replace(d, final)

    arch = out / 'corrections' / 'corrections_archive.parquet'
    if out == st:
        os.replace(ledger, arch)
    else:
        atomic_copy(shutil.copyfile, ledger, arch)
    os.chmod(arch, 0o444)
    write_table([], 'corrections', out / 'corrections' / 'corrections.parquet')
    info['stage'] = a.stage
    json.dump(info, atomic_open(out / 'corrections' / 'baseline_squash.json', 'w'), indent=1)
    print(json.dumps(info, indent=1))


if __name__ == '__main__':
    main()
