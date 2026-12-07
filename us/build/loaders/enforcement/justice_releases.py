"""Load federal prosecution notices and cited provisions from Justice Department releases."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, connect_database, require_working_root
import os as _os
_RC_ROOT = str(working_root())
import json
import re
import duckdb
import collections
from us.build.loaders.enforcement import common as lib
from us.build.loaders.enforcement import release_links as release_links

def main():
    con = lib.found()
    keys = lib.Keys(con)
    ref = lib.Ref()
    dq = connect_database()
    F = _RC_ROOT + '/US/enforcement/agency_actions/raw/doj_releases/releases.parquet'
    rel = dq.execute(f"select uuid, date, office_type, office_abbrev, court_cl_id, coalesce(case_numbers,''), stage, criminal, regulatory,\n  n_individuals, n_organizations, coalesce(usc_cites,''), coalesce(cfr_cites,''), coalesce(reg_matches,''), prison_months, fine_usd,\n  sentence_attribution, in_scope, coalesce(office_cl_court_id, ''),\n  case when coalesce(case_numbers, '') <> '' then text else '' end from '{F}'").fetchall()
    ci = {}
    for u, court, t, y, n in con.execute('select case_uid, court, case_type, year, num from case_index'):
        ci.setdefault((court, t, y, n), []).append(u)
    linker = release_links.Linker(ci, keys, {k[0] for k in ci}, release_links.division_codes())
    st = collections.Counter()
    docs, links, rows = ([], [], [])
    for uuid, date, otype, oab, court, cn, stage, crim, regf, ni, no, usc, cfr, regm, pm, fine, attr, scope, office_court, text in rel:
        st['releases'] += 1
        st['regulatory'] += bool(regf)
        has_cn = bool(cn)
        st['with_case_number'] += has_cn
        if regf:
            st['regulatory_with_case_number'] += has_cn
        linked_any = False
        ls = []
        for u, raw, meth in linker.link(court, office_court, text, cn):
            st['case_numbers'] += 1
            st['cn_' + meth] += 1
            ls.append((f'doj:{uuid}', u, raw, meth, release_links.CONFIDENCE.get(meth) if u else None))
            linked_any = linked_any or u is not None
        st['releases_linked'] += linked_any
        if regf:
            st['regulatory_linked'] += linked_any
        if not (has_cn or regf or cfr):
            continue
        did = f'doj:{uuid}'
        docs.append((did, 'press_release', 'doj', f'https://www.justice.gov/api/v1/press_releases.json?parameters[uuid]={uuid}', date, court or None, 'district' if court else None, None, stage, int(bool(regf)), ni, no, None))
        links.extend(ls)
        pen = None
        if attr in ('single_defendant', 'release_single_or_unnamed') and (pm or fine):
            pen = 'release states for its one defendant: ' + ', '.join((x for x in (pm and f'prison {pm:g} months', fine and f'fine ${fine:,.0f}') if x))
        k = 0
        for s in [x for x in usc.split(';') if x]:
            sid, sub, sm = ref.statute_text(s)
            k += 1
            rows.append(('document', None, None, did, None, 'doj_release', uuid, 'release_' + (stage or 'other'), k, s, sid, sub, sm, None, None, None, None, None, None, None, None, None, None, None, None, pen if k == 1 else None, date, 'release date'))
        for c in [x for x in cfr.split(';') if x]:
            rid, part, para, cm = ref.cfr_text(c)
            pid, pmeth, _ = ref.prohibition(rid, para) if rid else (None, None, 0)
            k += 1
            rows.append(('document', None, None, did, None, 'doj_release', uuid, 'release_' + (stage or 'other'), k, None, None, None, None, c, part, rid, para, cm, None, None, None, None, None, None, None, pen if k == 1 else None, date, 'release date'))
        for m in [x for x in regm.split(';') if x]:
            k += 1
            rows.append(('document', None, None, did, None, 'doj_release', uuid, 'release_' + (stage or 'other'), k, None, None, None, None, None, None, None, None, 'removed_inferred_conduct_rule', None, None, None, None, None, None, None, pen if k == 1 else None, date, 'release date'))
    con.executemany('insert into document(document_id, kind, source, source_url, date, court, court_level, reporter_cite, stage, regulatory, n_individuals, n_organizations, store_case_node) values (' + ','.join('?' * 13) + ')', docs)
    con.executemany('insert into document_case values (?,?,?,?,?)', links)
    con.executemany(lib.INSERT_CHARGES, rows)
    con.commit()
    st['documents_loaded'] = len(docs)
    st['charge_rows'] = len(rows)
    json.dump(dict(st), open(_RC_ROOT + '/US/enforcement/agency_actions/work/load_stats/release_link_rates.json', 'w'), indent=1)
    print(dict(st))
if __name__ == '__main__':
    require_working_root()
    main()
