"""Classify enforcement notices from the Commodity Futures Trading Commission."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
import os as _os
_RC_ROOT = str(working_root())
import os
import sys
import re
import json
import collections
from us.build.loaders.enforcement import common as lib
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/'
BASE = 'Press release (no linked order on the list)'
CRIMINAL = BASE + ': criminal case named in the title'
COURT = BASE + ': court action named in the title'
ADMIN = re.compile('\\bADMINISTRATIVE\\b', re.I)
CRIM = re.compile('\\b(?:INDICT\\w*|SENTENC\\w*|PLEADS? GUILTY|PLEADED GUILTY|PLED GUILTY|CONVICT\\w*|CRIMINAL\\w*)\\b', re.I)
CRT = re.compile("\\b(?:SUES?|SUED|COURTS?|COURT\\'S|COMPLAINTS?|JUDGMENTS?|INJUNCTIONS?|ENJOIN\\w*|RESTRAINING|LAWSUITS?|LITIGATION|ASSET FREEZE|VERDICT|CIRCUIT|JUDGE)\\b", re.I)

def release_type(title):
    t = title or ''
    if ADMIN.search(t):
        return BASE
    if CRIM.search(t):
        return CRIMINAL
    if CRT.search(t):
        return COURT
    return BASE

def main():
    titles = {}
    for l in open(ROOT + 'raw/cftc/parsed_actions.jsonl'):
        r = json.loads(l)
        if r['action_type'] == BASE:
            titles[r['action_id']] = r.get('charge_text') or ''
    con = lib.found()
    have = {a for a, in con.execute('select action_id from agency_action where action_id like ? and action_type in (?, ?, ?)', ('cftc:%', BASE, CRIMINAL, COURT)).fetchall()}
    upd = collections.Counter()
    rows = []
    for aid, t in titles.items():
        if aid not in have:
            upd['parsed_release_not_loaded'] += 1
            continue
        nt = release_type(t)
        upd[nt] += 1
        rows.append((nt, aid))
    con.executemany('update agency_action set action_type = ? where action_id = ?', rows)
    con.commit()
    st = dict(upd, releases=len(titles))
    json.dump(st, open(ROOT + 'work/load_stats/cftc_release_types.json', 'w'), indent=1)
    print(st)
if __name__ == '__main__':
    require_working_root()
    main()
