"""Load Food and Drug Administration warning letters and classify their subject matter."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, require_working_root
from us.build.atomic import atomic_open, atomic_copy
import os as _os
_RC_ROOT = str(working_root())
import os
import re
import sys
import json
import csv
import shutil
import hashlib
import datetime
import difflib
import collections
from us.build.loaders.enforcement import common as lib
from us.build.loaders.enforcement import workbook_rows as xlsx_min
ROOT = _RC_ROOT + '/US/enforcement/agency_actions/'
SRC = sys.argv[1] if len(sys.argv) > 1 else (os.environ.get('RC_DOWNLOAD_INBOX') or 'unconfigured_inputs') + '/fda/warning-letters.xlsx'
RAW = ROOT + 'raw/fda_warning_letters/'
NOTE = 'FDA site subject: '
SUF = '\\b(inc|incorporated|llc|l l c|ltd|limited|corp|corporation|co|company|lp|llp|plc|pllc|pc|the|gmbh|sa|pvt|private|pty|bv|ag|sdn|bhd|de|cv|srl|dds|md|do|dmd)\\b'

def norm(s):
    s = (s or '').lower().replace('&', ' and ').replace('’', "'")
    s = re.sub('[^a-z0-9 ]+', ' ', s)
    s = re.sub(SUF, ' ', s)
    return re.sub('\\s+', ' ', s).strip()

def aliases(s):
    s = (s or '').replace('"', '')
    parts = re.split('\\bd\\s*/\\s*b\\s*/\\s*a\\b|\\bdba\\b|\\ba/k/a\\b|\\baka\\b|/|;|\\bf/k/a\\b|\\bt/a\\b', s, flags=re.I)
    return {a for a in {norm(s)} | {norm(p) for p in parts} if a}

def dt(s):
    try:
        return datetime.datetime.strptime((s or '').strip(), '%m/%d/%Y').date()
    except ValueError:
        return None

def split_subject(s):
    out, depth, cur = ([], 0, '')
    s = re.sub('\\bW/O\\b', 'W\x00O', s or '', flags=re.I)
    for ch in s:
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth = max(0, depth - 1)
        if ch == '/' and depth == 0:
            out.append(cur.strip())
            cur = ''
        else:
            cur += ch
    out.append(cur.strip())
    return [t.replace('\x00', '/') for t in out if t]
FOOD_OFFICE = re.compile('food|human foods|seafood', re.I)
DRUG_OFFICE = re.compile('drug|pharmaceutical|cder|biologics|cber|device|cdrh|radiological|veterinary|cvm', re.I)
FOOD_SUBJ = re.compile('\\bfood|seafood|haccp|insanitary|fsvp|dietary supplement|juice|infant formula', re.I)
COSM_SUBJ = re.compile('cosmetic', re.I)

def product_class(office, subject):
    if re.search('tobacco', office or '', re.I) or re.search('tobacco|tobacco control', subject or '', re.I):
        return 'tobacco'
    if COSM_SUBJ.search(subject or ''):
        return 'cosmetic'
    if re.search('new drug', subject or '', re.I) and (not re.search('seafood|haccp|insanitary|fsvp', subject or '', re.I)):
        return 'drug_or_device'
    if FOOD_SUBJ.search(subject or '') or FOOD_OFFICE.search(office or ''):
        return 'food'
    if DRUG_OFFICE.search(office or '') or re.search('drug|pharmac|device|cgmp|qsr|api\\b', subject or '', re.I):
        return 'drug_or_device'
    return 'unresolved'
CATEGORY = {'tobacco': ('387b', '387c'), 'food': ('342', '343'), 'cosmetic': ('361', '362'), 'drug_or_device': ('351', '352')}

def map_term(term, pc):
    t = term.lower()
    out = []
    adul, misb = CATEGORY.get(pc, (None, None))
    has = lambda w: re.search(w, t)
    if has('\\badulterated'):
        if adul:
            out.append((adul, ''))
    if has('\\bmisbranded'):
        if misb:
            out.append((misb, ''))
    if has('unapproved new drug|^new drug$|\\bnew drug\\b') and (not has('new drug application')):
        out.append(('355', ''))
    if has('^cgmp$|\\bcgmp\\b') and pc == 'drug_or_device' and (not has('food')):
        out.append(('351', '(a)(2)(B)'))
    if has('^qsr$|quality system'):
        out.append(('351', '(h)'))
    if has('insanitary|cgmp for foods?'):
        out.append(('342', '(a)(4)'))
    if has('failure to register and list'):
        out.append(('360', ''))
    return out

def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as fh:
        for b in iter(lambda: fh.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()

def main():
    os.makedirs(RAW, exist_ok=True)
    dst = RAW + 'warning-letters.xlsx'
    if os.path.exists(SRC):
        atomic_copy(shutil.copyfile, SRC, dst)
    with atomic_open(RAW + 'MANIFEST.tsv', 'w') as m:
        m.write('path\tbytes\tsha256\tcopied\tsource\n')
        m.write(f'{dst}\t{os.path.getsize(dst)}\t{sha(dst)}\t2026-10-26\t Agency download\n')
    rows = list(xlsx_min.rows(dst))
    hdr, data = (rows[0], rows[1:])
    assert hdr[:5] == ['Posted Date', 'Letter Issue Date', 'Company Name', 'Issuing Office', 'Subject'], hdr
    con = lib.found()
    ref = lib.Ref()
    api = con.execute("select action_id, respondent_org, opened_date from agency_action where action_id like 'fda:ca:%' and action_type='Warning Letter' and opened_date>='2020-12-01'").fetchall()
    byal, bydate = (collections.defaultdict(list), collections.defaultdict(list))
    for a in api:
        rec = (a[0], datetime.date.fromisoformat(a[2]), aliases(a[1]))
        for al in rec[2]:
            byal[al].append(rec)
        bydate[rec[1]].append(rec)
    st = collections.Counter()
    letters, links = ([], [])
    done_all = set()
    keyseen = collections.Counter()
    for r in data:
        r = list(r) + [None] * (7 - len(r))
        posted, issued, company, office, subject, resp, close = [(x or '').strip() or None for x in r[:7]]
        pd_, idt = (dt(posted), dt(issued))
        base = f'{(idt.isoformat() if idt else issued)}|{company}|{posted}'
        keyseen[base] += 1
        key = base + (f'#{keyseen[base]}' if keyseen[base] > 1 else '')
        st['letters'] += 1
        al = aliases(company)
        cand = {rec[0]: rec for a in al for rec in byal.get(a, [])}
        tier, hit = (None, [])
        if idt:
            hit = [v for v in cand.values() if v[1] == idt]
            if hit:
                tier = 'tier1_name_and_issue_date'
        if not tier and idt:
            near = [(abs((v[1] - idt).days), v) for v in cand.values() if abs((v[1] - idt).days) <= 14]
            if near:
                dmin = min((n[0] for n in near))
                hit, tier = ([n[1] for n in near if n[0] == dmin], 'tier2_name_issue_date_within_14d')
        if not tier and pd_:
            near = [(abs((v[1] - pd_).days), v) for v in cand.values() if abs((v[1] - pd_).days) <= 14]
            if near:
                dmin = min((n[0] for n in near))
                hit, tier = ([n[1] for n in near if n[0] == dmin], 'tier2b_name_posted_date_within_14d')
        if not tier and idt:
            best = None
            for dd in range(-3, 4):
                for rec in bydate.get(idt + datetime.timedelta(days=dd), []):
                    for a in al:
                        for b in rec[2]:
                            ra = difflib.SequenceMatcher(None, a, b).ratio()
                            if ra >= 0.85 and (not best or ra > best[0]):
                                best = (ra, rec)
            if best:
                hit, tier = ([best[1]], 'tier3_fuzzy_name_within_3d')
        if not tier:
            tier = 'unmatched_name_in_api_other_date' if cand else 'unmatched_no_name_in_api'
        st[tier] += 1
        aids = sorted({h[0] for h in hit})
        pc = product_class(office, subject)
        letters.append((key, posted, idt.isoformat() if idt else issued, company, office, subject, resp, close, tier, ';'.join(aids) or None, len(aids), pc))
        terms = split_subject(subject)
        mapped_any = False
        done = done_all
        for t in terms:
            ms = map_term(t, pc)
            if not ms:
                st['terms_unmapped'] += 1
                continue
            for sec, sub in ms:
                if (key, sec, sub) in done:
                    continue
                done.add((key, sec, sub))
                mapped_any = True
                sid, ssub, sm = ref.statute('21', sec + sub)
                links.append((key, ';'.join(aids) or None, t, f'21 U.S.C. {sec}{sub}', sid, sm, pc, 'subject_line'))
                st['links'] += 1
        if mapped_any:
            st['letters_with_subject_link'] += 1
        elif pc == 'unresolved' and re.search('adulterated|misbranded', subject or '', re.I):
            st['letters_adulterated_or_misbranded_product_unresolved'] += 1
    con.execute('drop table if exists fda_warning_letter')
    con.execute('drop table if exists fda_wl_subject_link')
    con.execute('create table fda_warning_letter(letter_key text primary key, posted_date text, issue_date text, company text, issuing_office text, subject text, response_letter text, closeout_letter text, match_tier text, action_ids text, n_api_actions integer, product_class text)')
    con.execute('create table fda_wl_subject_link(letter_key text, action_ids text, subject_term text, statute_raw text, statute_id text, statute_method text, product_class text, basis text)')
    con.executemany('insert into fda_warning_letter values (?,?,?,?,?,?,?,?,?,?,?,?)', letters)
    con.executemany('insert into fda_wl_subject_link values (?,?,?,?,?,?,?,?)', links)
    upd = 0
    for L in letters:
        if not L[9] or not L[5]:
            continue
        for aid in L[9].split(';'):
            cur = con.execute("select charge_id, charge_text from charge where action_id=? and source='agency:fda_compliance'", (aid,)).fetchall()
            for cid, txt in cur:
                base = (txt or '').split('; ' + NOTE)[0]
                con.execute('update charge set charge_text=? where charge_id=?', (base + '; ' + NOTE + L[5], cid))
                upd += 1
    con.commit()
    st['charge_texts_updated'] = upd
    st['api_warning_letters_since_2020_12'] = len(api)
    json.dump(dict(st), atomic_open(ROOT + 'work/load_stats/fda_warning_letters_load.json', 'w'), indent=1)
    print(json.dumps(dict(st), indent=1))
if __name__ == '__main__':
    require_working_root()
    main()
