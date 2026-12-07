"""Load export control actions from Bureau of Industry and Security enforcement records."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
from us.build.atomic import atomic_open
import os as _os
_RC_ROOT = str(working_root())
import re
import os
import sys
import json
import html
import datetime
import collections
from urllib.parse import urljoin
from us.build.loaders.enforcement import common as lib
from us.build.loaders.enforcement import cite_text as ct
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/'
RAW = ROOT + 'raw/bis/'
RTYPE = {'no': 'organization', 'yes': 'individual', 'unknown': 'unknown'}
URL = 'https://www.bis.gov/enforcement/export-violations'
ASOF = '2026-10-25'
SOURCE = 'agency:bis'

def main():
    con = lib.found()
    con.executescript(Path(__file__).with_name('schema_bis.sql').read_text(encoding='utf-8'))
    ref = lib.Ref()
    stats = collections.Counter()
    INS = lib.INSERT_CHARGES

    def strip(s):
        return re.sub('\\s+', ' ', html.unescape(re.sub('<[^>]+>', ' ', s))).strip()

    def mdy(s):
        m = re.search('(\\d{1,2})/(\\d{1,2})/(\\d{4})', s)
        if not m:
            return None
        try:
            return datetime.date(int(m.group(3)), int(m.group(1)), int(m.group(2))).isoformat()
        except ValueError:
            return None
    rows = []
    x = open(RAW + 'ev_table.html', encoding='utf-8').read()
    for tr in re.findall('<tr[^>]*>(.*?)</tr>', x, re.S):
        c = re.findall('<td[^>]*>(.*?)</td>', tr, re.S)
        if len(c) != 3:
            continue
        lm = re.search('href="([^"]+)"', c[0])
        cid = strip(c[0])
        d = mdy(strip(c[2]))
        if not lm or not cid:
            stats['row_without_link_or_id'] += 1
            continue
        rows.append(dict(cid=cid, url=urljoin('https://www.bis.gov/', lm.group(1)), name=strip(c[1]), raw_date=strip(c[2]), date=d))
    print('rows', len(rows), flush=True)
    con.execute('delete from charge where source=?', (SOURCE,))
    con.execute("delete from agency_action where source_label='BIS'")
    con.execute('delete from bis_detail')
    con.commit()
    _proh = {}

    def prohib(rid, para):
        k = (rid, para)
        if k not in _proh:
            _proh[k] = ref.prohibition(rid, para)[:2]
        return _proh[k]

    def kind_of(text):
        h = ct.norm(text[:2500]).upper()
        if 'ORDER DENYING EXPORT PRIVILEGES' in h:
            return 'denial_order_conviction'
        if 'TEMPORARY DENIAL ORDER' in h or ('RENEWING' in h and 'DENIAL' in h):
            return 'temporary_denial_order'
        if 'DECISION AND ORDER' in h or 'RECOMMENDED DECISION' in h or 'FINAL DECISION' in h:
            return 'decision_and_order'
        if 'ORDER RELATING TO' in h or 'SETTLEMENT AGREEMENT' in h:
            return 'order_relating_to_respondent'
        if 'CHARGING LETTER' in h:
            return 'charging_letter'
        return 'other_order'

    def role(c, sec):
        ctx = c['ctx'].lower()
        if 'convict' in ctx:
            return 'conviction basis'
        if sec and sec.startswith('766.'):
            return 'procedural or authority provision'
        if re.search('violat|charge|committed', ctx):
            return 'provision charged or violated'
        return 'provision cited'

    def stat_ok(t, s):
        return t in ('50', '22', '18', '21') or (t == '13' and s.startswith('305'))
    seen_id = collections.Counter()
    acts, dets, chs = ([], [], [])
    for r in rows:
        seen_id[r['cid']] += 1
        aid = f'bis:order:{r['cid']}' + (f'~{seen_id[r['cid']]}' if seen_id[r['cid']] > 1 else '')
        if seen_id[r['cid']] > 1:
            stats['duplicate_case_id_suffixed'] += 1
        nm = r['name'] or None
        ind = lib.respondent_is_individual(nm)
        stats['respondent_is_individual_' + ind] += 1
        tp = RAW + 'txt/' + re.sub('[^A-Za-z0-9_-]', '', r['cid']) + '.txt'
        text, tstat = ('', 'no_pdf')
        if os.path.exists(tp):
            text = open(tp, encoding='utf-8', errors='replace').read()
            tstat = 'text_ok' if len(text.strip()) > 400 and (not text.startswith('__PDF_ERROR__')) else 'no_text'
        kind = kind_of(text) if tstat == 'text_ok' else 'no_text'
        pen = None
        cfr, stt = ([], [])
        if tstat == 'text_ok':
            if kind in ('order_relating_to_respondent', 'decision_and_order'):
                nt = ct.norm(text)
                o = re.search('ORDERED', nt)
                m = None
                for part in (nt[o.start():] if o else '', nt):
                    m = re.search('civil (?:monetary )?penalty (?:of|in the amount of|totaling|totalling) \\$\\s?(\\d[\\d, ]*?(?:\\.\\d+)?)(?=[^\\d, ]|\\s+(?![\\d]))(\\s+million)?', part)
                    if m:
                        break
                if m:
                    v = float(re.sub('[ ,]', '', m.group(1)))
                    pen = v * 1000000.0 if m.group(2) else v
                    if pen < 100:
                        pen = None
            seen = set()
            for c in ct.cfr_cites(text, '15', 730, 774):
                k = (c['sec'], c['para'], c['part_only'])
                if k not in seen:
                    seen.add(k)
                    cfr.append(c)
            seen = set()
            for c in ct.usc_cites(text):
                k = (c['title'], c['sec'])
                if stat_ok(c['title'], c['sec']) and k not in seen:
                    seen.add(k)
                    stt.append(c)
        stats['text_' + tstat] += 1
        stats['kind_' + kind] += 1
        acts.append((aid, 'BIS', 'export violations orders (bis.gov page, 2026-10-25)', r['cid'], kind, RTYPE[ind], nm, None, None, None, None, None, r['date'], None, None, pen, None, URL, ASOF, ind))
        dets.append((aid, r['cid'], r['raw_date'], r['url'], kind, tstat, pen, len(cfr), len(stt)))
        k = 0
        for c in cfr:
            k += 1
            if c['part_only']:
                rid, part, para, cm = ref.cfr_text(f'15 CFR part {c['sec']}')
            else:
                rid, part, para, cm = ref.cfr_text(f'15 CFR {c['sec']}{c['para'] or ''}')
            pid, pm = prohib(rid, para) if rid else (None, None)
            chs.append(('agency_action', None, aid, None, None, SOURCE, f'{aid}#{k}', 'cited', k, None, None, None, None, c['raw'], part, rid, para, cm, role(c, c['sec']), None, None, None, None, None, None, None, r['date'], 'ordered'))
            stats['cfr_rows'] += 1
            stats['cfr_method_' + str(cm)] += 1
        for c in stt:
            k += 1
            sid, ssub, sm = ref.statute_text(f'{c['title']} U.S.C. {c['sec']}')
            chs.append(('agency_action', None, aid, None, None, SOURCE, f'{aid}#{k}', 'cited', k, c['raw'], sid, ssub, sm, None, None, None, None, None, role(c, None) if role(c, None) != 'provision cited' else 'statute cited', None, None, None, None, None, None, None, r['date'], 'ordered'))
            stats['statute_rows'] += 1
            stats['statute_method_' + str(sm)] += 1
        stats['actions'] += 1
        if cfr or stt:
            stats['actions_with_cite'] += 1
    con.executemany(lib.INSERT_ACTIONS, acts)
    con.executemany('insert into bis_detail values (' + ','.join('?' * 9) + ')', dets)
    con.executemany(INS, chs)
    con.commit()
    stats = dict(stats)
    json.dump(stats, atomic_open(ROOT + 'work/load_stats/bis_load.json', 'w'), indent=1)
    print(stats)
if __name__ == '__main__':
    require_working_root()
    main()
