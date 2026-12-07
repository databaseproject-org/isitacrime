"""Load Treasury civil penalty notices from the Office of Foreign Assets Control."""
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
from us.build.loaders.enforcement import common as lib
from us.build.loaders.enforcement import cite_text as ct
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/'
RAW = ROOT + 'raw/ofac/'
RTYPE = {'no': 'organization', 'yes': 'individual', 'unknown': 'unknown'}
URL = 'https://ofac.treasury.gov/civil-penalties-and-enforcement-information'
ASOF = '2026-10-25'

def main():
    con = lib.found()
    con.executescript(Path(__file__).with_name('schema_ofac.sql').read_text(encoding='utf-8'))
    ref = lib.Ref()
    stats = collections.Counter()
    INS = lib.INSERT_CHARGES
    SOURCE = 'agency:ofac'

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

    def num(s):
        try:
            return float(s.replace(',', '').replace('$', '').strip())
        except ValueError:
            return None
    rows = []
    for y in range(2003, 2027):
        h = open(RAW + f'years/{y}.html', encoding='utf-8', errors='replace').read()
        for tr in re.findall('<tr[^>]*>(.*?)</tr>', h, re.S):
            c = re.findall('<td[^>]*>(.*?)</td>', tr, re.S)
            if len(c) < 4:
                continue
            lm = re.search('href="/media/(\\d+)/download', c[0])
            d = mdy(strip(c[0]))
            if not d or not lm:
                stats['row_without_date_or_link'] += 1
                continue
            rows.append(dict(media=lm.group(1), date=d, raw_date=strip(c[0]), name=strip(c[1]), n=strip(c[2]), amt=num(strip(c[3])), year=y))
    share = collections.Counter((r['media'] for r in rows))
    print('rows', len(rows), flush=True)
    con.execute('delete from charge where source=?', (SOURCE,))
    con.execute("delete from agency_action where source_label='OFAC'")
    con.execute('delete from ofac_detail')
    con.commit()
    _proh = {}

    def prohib(rid, para):
        k = (rid, para)
        if k not in _proh:
            _proh[k] = ref.prohibition(rid, para)[:2]
        return _proh[k]

    def kind_of(text, shared):
        if shared > 1:
            return 'monthly_listing_pdf'
        h = text[:1500].lower()
        if 'finding of violation' in h:
            return 'finding_of_violation'
        if 'settle' in h:
            return 'settlement'
        if 'penalty' in h:
            return 'penalty_notice'
        return 'enforcement_release'
    STAT_OK = lambda t, s: t == '50' and (re.match('^170[1-7]', s) or re.match('^43[0-3]\\d|^4340|^4341', s)) or (t == '21' and re.match('^190[1-8]', s)) or (t == '22' and s.startswith('287c'))
    seen_media = collections.Counter()
    acts, dets, chs = ([], [], [])
    for r in rows:
        seen_media[r['media']] += 1
        aid = f'ofac:release:{r['media']}:{seen_media[r['media']]}'
        nm = r['name'] or None
        if nm and re.match('^an individual$', nm, re.I):
            ind = 'yes'
        else:
            ind = lib.respondent_is_individual(nm)
        stats['respondent_is_individual_' + ind] += 1
        tp = RAW + f'txt/{r['media']}.txt'
        text, tstat = ('', 'no_pdf')
        if os.path.exists(tp):
            text = open(tp, encoding='utf-8', errors='replace').read()
            tstat = 'text_ok' if len(text.strip()) > 400 and (not text.startswith('__PDF_ERROR__')) else 'no_text'
        elif os.path.exists(RAW + f'pdf/{r['media']}.pdf'):
            tstat = 'no_text'
        sh = share[r['media']]
        kind = kind_of(text, sh)
        cfr, stt = ([], [])
        if tstat == 'text_ok' and sh > 1:
            tstat = 'shared_pdf_charges_skipped'
        elif tstat == 'text_ok':
            seen = set()
            for c in ct.cfr_cites(text, '31', 501, 599):
                k = (c['sec'], c['para'], c['part_only'])
                if k not in seen:
                    seen.add(k)
                    cfr.append(c)
            seen = set()
            for c in ct.usc_cites(text):
                k = (c['title'], c['sec'])
                if STAT_OK(c['title'], c['sec']) and k not in seen:
                    seen.add(k)
                    stt.append(c)
        stats['text_' + tstat] += 1
        stats['kind_' + kind] += 1
        acts.append((aid, 'OFAC', 'civil penalties and enforcement information (year pages, 2026-10-25)', f'{r['date']}|{r['media']}', kind, RTYPE[ind], nm, None, None, None, None, None, r['date'], None, None, r['amt'], None, URL, ASOF, ind))
        dets.append((aid, r['media'], r['raw_date'], int(r['n']) if r['n'].isdigit() else None, r['amt'], kind, sh, tstat, len(cfr), len(stt)))
        k = 0
        for c in cfr:
            k += 1
            role = 'procedural provision (Part 501)' if c['sec'].startswith('501') else 'provision named in an apparent violation' if 'violat' in c['ctx'].lower() else 'provision cited'
            if c['part_only']:
                rid, part, para, cm = ref.cfr_text(f'31 CFR part {c['sec']}')
            else:
                rid, part, para, cm = ref.cfr_text(f'31 CFR {c['sec']}{c['para'] or ''}')
            pid, pm = prohib(rid, para) if rid else (None, None)
            chs.append(('agency_action', None, aid, None, None, SOURCE, f'{aid}#{k}', 'cited', k, None, None, None, None, c['raw'], part, rid, para, cm, role, None, None, None, None, None, None, None, r['date'], 'released'))
            stats['cfr_rows'] += 1
            stats['cfr_method_' + str(cm)] += 1
        for c in stt:
            k += 1
            sid, ssub, sm = ref.statute_text(f'{c['title']} U.S.C. {c['sec']}')
            chs.append(('agency_action', None, aid, None, None, SOURCE, f'{aid}#{k}', 'cited', k, c['raw'], sid, ssub, sm, None, None, None, None, None, 'statute cited', None, None, None, None, None, None, None, r['date'], 'released'))
            stats['statute_rows'] += 1
            stats['statute_method_' + str(sm)] += 1
        stats['actions'] += 1
        if cfr or stt:
            stats['actions_with_cite'] += 1
    con.executemany(lib.INSERT_ACTIONS, acts)
    con.executemany('insert into ofac_detail values (' + ','.join('?' * 10) + ')', dets)
    con.executemany(INS, chs)
    con.commit()
    stats = dict(stats)
    stats['note'] = 'penalty_assessed holds the year-page total (settled or assessed); pre-2009 rows carry no charges'
    json.dump(stats, atomic_open(ROOT + 'work/load_stats/ofac_load.json', 'w'), indent=1)
    print(stats)
if __name__ == '__main__':
    require_working_root()
    main()
