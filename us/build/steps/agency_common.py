"""Read federal agencies and CFR section records and return section-to-agency assignments."""


from us.build.resources import configured_path, required_path
import json
import os
from pathlib import Path

from us.build.lib import ROOT, STAGING_DIR
from us.build.steps.common import (con_, fingerprint, jdump, jload, read_rows, write_csv, write_table)

WORK = Path(os.environ.get('RC_STEP_WORK') or ROOT / 'scratch/agencies')
STAGING = Path(os.environ.get('RC_STAGING') or WORK / 'staging')
REPORTS = WORK / 'reports'
LANE = STAGING / 'agencies'
STAGE = 'v88'
SRC = 'pipeline:v8.8'
TODAY = os.environ.get('RC_TODAY') or '2026-10-27'
AGENCY_DIR = configured_path('RC_AGENCY_DIR')


LIVE_TABLES = os.environ.get('RC_LIVE_TABLES')
PREVIOUS_DB = os.environ.get('RC_AGENCY_PREVIOUS_DB')


def load_agency():
    return json.load(open(required_path('RC_AGENCY_DIR') / 'agency_table.json'))


def agency_node(agency_id):
    return 'us:agency:%s' % agency_id


def chapter_node(title, chapter):
    return 'us:cfrch:%s:%s' % (title, chapter or 'subtitle-A')


def node_source(con, tables=None):

    if tables or LIVE_TABLES:
        return "read_parquet('%s/nodes/*.parquet', union_by_name=true)" % (tables or LIVE_TABLES)
    if not PREVIOUS_DB:
        raise SystemExit('Set RC_AGENCY_PREVIOUS_DB to a rules database copy with agency assignments. Set RC_STAGING '
                         'to the folder with the CFR hierarchy extract')
    if not con.execute("select count(*) from duckdb_databases() where database_name = 'agency_prev'").fetchone()[0]:
        con.execute(f"attach '{PREVIOUS_DB}' as agency_prev (read_only)")
        tree = f"read_parquet('{STAGING_DIR}/cfr_tree/nodes__sections.parquet')"
        con.execute(f"""create or replace temp view agency_nodes as
            select jurisdiction, id, kind, attrs from {tree} where kind = 'cfr_section'
            union all
            select 'us' as jurisdiction, n.id, 'cfr_section' as kind, n.attrs from agency_prev.nodes n
            where (n.kind = 'cfr_section' or (n.kind = 'cfr_part' and n.id in (select cfr_node_id from agency_prev.section_agencies))

                   or (n.kind = 'cfr_part' and json_extract_string(n.attrs, '$.stub') = 'true'
                       and json_extract(n.attrs, '$.referenced_by')::varchar like '%facts.node%'))
              and n.id not in (select id from {tree})""")
    return 'agency_nodes'


def section_agency_rows(con, fin, tables=None):


    rows = con.execute("""select id, split_part(id, ':', 3) t, coalesce(json_extract_string(attrs, '$.chapter'), '') ch, coalesce(json_extract_string(attrs, '$.part'), '') part,
                          split_part(id, ':', 4) sec, json_extract_string(attrs, '$._title') has_title
                          from %s where kind = 'cfr_section' and jurisdiction = 'us'""" % node_source(con, tables)).fetchall()
    prim, co = {}, {}
    for r in fin['chap_rows']:
        k = (r['title'], r['chapter'] if r['basis'] != 'subtitle_a' else '', r['part'])
        if r['role'] == 'primary':
            prim[k] = r
        else:
            co.setdefault((r['title'], r['chapter'], ''), []).append(r['agency_id'])
    learned = {}
    for _id, t, ch, part, sec, ht in rows:
        if ch and part:
            learned.setdefault((t, part), {}).setdefault(ch, 0)
            learned[(t, part)][ch] += 1
    out = []
    for _id, t, ch, part, sec, ht in rows:
        basis_extra = ''
        if not part:
            part = sec.split('.')[0]
        if not ch and ht is None:
            cand = learned.get((t, part))
            if cand:
                ch = max(cand, key=cand.get)
                basis_extra = '+chapter from part'
        r = prim.get((t, ch, part)) or prim.get((t, ch, ''))
        if r is None:
            out.append((_id, None, 'unmapped', []))
            continue
        out.append((_id, r['agency_id'], r['basis'] + basis_extra, co.get((t, ch, ''), [])))
    if not (tables or LIVE_TABLES):


        prev = {r[0]: r[1:] for r in con.execute(f"""select cfr_node_id, agency_id, basis, co_issuer_agency_ids from agency_prev.section_agencies
                    where cfr_node_id not in (select id from read_parquet('{STAGING_DIR}/cfr_tree/nodes__sections.parquet'))""").fetchall()}
        out = [(i, prev[i][0], prev[i][1], list(prev[i][2] or [])) if i in prev else (i, a, b, c) for i, a, b, c in out]
    return out
