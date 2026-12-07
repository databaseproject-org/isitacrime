"""Load agency actions and charges from tabulations of public enforcement records."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
from us.build.atomic import atomic_open
import os as _os
_RC_ROOT = str(working_root())
import os
import re
import sys
import json
import collections
from us.build.loaders.enforcement import common as lib
from us.build.loaders.enforcement import cites as C
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/'
TAGS = {'phmsa_pipeline': 'agency:phmsa'}
AS_OF = os.environ.get('AS_OF', '2026-10-26')
INS = lib.INSERT_CHARGES

def one(src, con, ref):
    tag = TAGS.get(src, 'agency:' + src)
    stats = collections.Counter()
    acts, kinds, rows = ([], [], [])
    skip_ids = set()
    seen = set()
    proh = {}
    agencies = set()
    path = ROOT + f'raw/{src}/parsed_actions.jsonl'
    if not os.path.exists(path):
        path = ROOT + f'raw/fda_dashboard/{src}/parsed_actions.jsonl'
    for line in open(path):
        d = json.loads(line)
        aid = d['action_id']
        if aid in seen:
            stats['duplicate_action_id'] += 1
            continue
        seen.add(aid)
        agencies.add(d['agency'])
        ind = d.get('respondent_is_individual') or lib.respondent_is_individual(d.get('respondent'))
        stats['respondent_is_individual_' + ind] += 1
        acts.append((aid, d['agency'], d['dataset'], str(d['native_id']), d.get('action_type'), {'no': 'organization', 'yes': 'individual', 'unknown': 'unknown'}[ind], d.get('respondent'), d.get('state'), None, d.get('docket_raw'), None, None, d.get('date'), d.get('closed_date'), d.get('penalty_proposed'), d.get('penalty_assessed'), d.get('penalty_paid'), d.get('url'), AS_OF, ind))
        kinds.append((aid, d.get('kind') or 'unknown', src))
        if d.get('existing_action'):
            skip_ids.add(aid)
        cs = d.get('cites') or [None]
        if cs == [None]:
            stats['no_cite'] += 1
        stats['actions'] += 1
        seq = 0
        cts = d.get('charge_texts')
        for raw in cs:
            seq += 1
            sid = ssub = sm = craw = cpart = rid = cpar = cm = pid = pm = sraw = None
            if raw is None:
                sm = 'no_cite'
            else:
                found = C.find(raw)
                if len(found) >= 1 and found[0]['kind'] == 'cfr':
                    c = C.resolve(found[0], ref)
                    craw, cpart, rid, cpar, cm = (c['raw'], f'{int(c['title'])} CFR Part {c['part']}', c['id'], c['para'], c['method'])
                    if cm in C.LINKED_CFR:
                        k = (rid, cpar)
                        if k not in proh:
                            proh[k] = ref.prohibition(rid, cpar)[:2]
                        pid, pm = proh[k]
                    stats['cfr_' + cm] += 1
                elif len(found) >= 1 and found[0]['kind'] == 'cfr_part':
                    c = found[0]
                    craw, cpart, cm = (c['raw'], f'{int(c['title'])} CFR Part {c['part']}', 'part_only')
                    stats['cfr_part_only'] += 1
                elif len(found) >= 1 and found[0]['kind'] == 'usc':
                    c = C.resolve(found[0], ref)
                    sraw, sid, ssub, sm = (c['raw'], c['id'], c['sub'], c['method'])
                    stats['usc_' + sm] += 1
                elif src == 'fmcsa_closed_cases' and C.fmcsa_usc(raw, ref):
                    c = C.fmcsa_usc(raw, ref)
                    sraw, sid, ssub, sm = (raw, c['id'], c['sub'], c['method'])
                    stats['usc_title_49_' + sm] += 1
                else:
                    sraw, sm = (raw, 'other_body_rule')
                    stats['other_body_rule'] += 1
            rows.append(('agency_action', None, aid, None, None, tag, aid if len(cs) == 1 else f'{aid}#{seq}', 'cited', seq, sraw, sid, ssub, sm, craw, cpart, rid, cpar, cm, cts[seq - 1] if cts else d.get('charge_text'), None, d.get('charge_disposition'), None, None, None, None, None, d.get('date'), d.get('date_kind') or 'action_date'))
            stats['charge_rows'] += 1
    acts = [a for a in acts if a[0] not in skip_ids]
    kinds = [k for k in kinds if k[0] not in skip_ids]
    con.execute('delete from charge where source=?', (tag,))
    ids = [(a[0],) for a in acts]
    con.executemany('delete from agency_action where action_id = ?', [(a[0],) for a in acts])
    con.executemany(lib.INSERT_ACTIONS, acts)
    lib.set_action_kinds(con, kinds)
    con.executemany(INS, rows)
    con.commit()
    q = lambda s: con.execute(s, (tag,)).fetchone()[0]
    stats = dict(stats)
    stats['charge_rows_linked_to_cfr_section_with_text'] = q("select count(*) from charge where source=? and cfr_method in ('exact','suffix_trimmed','letter_trimmed')")
    stats['charge_rows_linked_to_statute_in_store'] = q("select count(*) from charge where source=? and statute_method in ('exact','paragraph_only_in_store','prefix_subsection')")
    stats['actions_with_any_link'] = q("select count(distinct action_id) from charge where source=? and (cfr_method in ('exact','suffix_trimmed','letter_trimmed') or statute_method in ('exact','paragraph_only_in_store','prefix_subsection'))")
    json.dump(stats, atomic_open(ROOT + f'work/load_stats/{src}_load.json', 'w'), indent=1)
    print(src, json.dumps(stats, indent=1))
if __name__ == '__main__':
    require_working_root()
    con = lib.found()
    con.execute('pragma synchronous=off')
    ref = lib.Ref()
    for s in sys.argv[1:]:
        one(s, con, ref)
