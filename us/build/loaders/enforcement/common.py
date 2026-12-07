"""Share source-record and citation lookups across the enforcement loaders."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, connect_database
import os as _os
_RC_ROOT = str(working_root())
import re
import duckdb
import collections
import datetime
import os
import sys
from us.build.loaders.enforcement import database as duck
STORE = duck.RULES_DB
UNIV = os.environ.get('RC_CASE_INDEX_DB') or _RC_ROOT + '/US/enforcement/case_index/out/case_index.duckdb'
FIRST_DOCKET_YEAR = 2010
CASE_INDEX_NOTE = "US/enforcement/case_index/out/case_index.duckdb (the national court-case index initialize.py copies, docket years 2010 on; built by US/enforcement/case_index/scripts/build_case_index.py from CourtListener's list and the FJC files)"
FOUND = duck.ENFORCEMENT_DB
THIS_YEAR = datetime.date.today().year
ACTION_COLS = ('action_id', 'source_label', 'dataset', 'native_id', 'action_type', 'respondent_type', 'respondent_org', 'state', 'court', 'docket_raw', 'case_uid', 'case_link_method', 'opened_date', 'closed_date', 'penalty_proposed', 'penalty_assessed', 'penalty_paid', 'source_url', 'as_of', 'respondent_is_individual')
INSERT_ACTIONS = 'insert into agency_action(' + ', '.join(ACTION_COLS) + ') values (' + ','.join('?' * len(ACTION_COLS)) + ')'
CHARGE_COLS = ('subject_kind', 'case_uid', 'action_id', 'document_id', 'party_key', 'source', 'source_record_id', 'stage', 'seq', 'statute_raw', 'statute_id', 'statute_sub', 'statute_method', 'cfr_raw', 'cfr_part', 'rule_node_id', 'cfr_paragraph', 'cfr_method', 'charge_text', 'offense_level', 'disposition', 'disposition_code', 'prison_months', 'probation_months', 'fine_usd', 'penalty_text', 'date', 'date_kind')
INSERT_CHARGES = 'insert into charge(' + ', '.join(CHARGE_COLS) + ') values (' + ','.join('?' * len(CHARGE_COLS)) + ')'
INSERT_CHARGES_CODE = 'insert into charge(' + ', '.join(CHARGE_COLS + ('source_rule_code',)) + ') values (' + ','.join('?' * (len(CHARGE_COLS) + 1)) + ')'

def move_check_to_out(con, table):
    from us.build.loaders.enforcement import paths as paths
    os.makedirs(paths.CHECKS, exist_ok=True)
    dest = f'{paths.CHECKS}/{table}.csv'
    con.execute(f"copy (select * from {table}) to '{dest}.part' (format csv, header)")
    os.replace(dest + '.part', dest)
    con.execute(f'drop table {table}')

def attach_checks(con):
    import glob
    from us.build.loaders.enforcement import paths as paths
    for p in sorted(glob.glob(f'{paths.CHECKS}/report_check_*.csv')):
        name = os.path.basename(p)[:-4]
        con.execute(f"create or replace temp view {name} as select * from read_csv('{p}', header = true)")

def set_action_kinds(con, kinds):
    return

def store():
    return connect_database(STORE, read_only=True)

def found(read_only=False):
    return duck.connect(FOUND, read_only=read_only)
FJC_LETTER_IS_SUBSECTION = {('47', '223a'): '47 U.S.C. 223a (notice and removal of intimate depictions, enacted May 19, 2025) is enforced by the FTC as an unfair or deceptive practice and has no fine or prison term; 47 U.S.C. 223 does ("fined under title 18"), so FJC 47:223A is 223(a), also for the dockets of 2010 to 2014 and 2025 to 2026'}

class Ref:

    def __init__(self):
        s = store()
        self.cfr_ids = {r[0] for r in s.execute("select id from nodes where kind='cfr_section'").fetchall()}
        self.cfr_stubs = {r[0] for r in s.execute("select id from nodes where kind='cfr_section' and json_extract_string(attrs, '$.stub') = 'true'").fetchall()}
        self.usc_stubs = {r[0] for r in s.execute("select id from nodes where kind='statute' and json_extract_string(attrs, '$.stub') = 'true'").fetchall()}
        self.usc = collections.defaultdict(dict)
        for i, in s.execute("select id from nodes where kind='statute'").fetchall():
            _, _, t, sec = i.split(':', 3)
            cur = self.usc[t].get(sec.lower())
            if cur is None or f'us:usc:{t}:{cur}' in self.usc_stubs:
                self.usc[t][sec.lower()] = sec
        self.usc_bylen = {t: sorted(v, key=len, reverse=True) for t, v in self.usc.items()}
        self._s = s
        self._tree = None

    def tree(self):
        if self._tree is None:
            from us.build.loaders.enforcement import cite_resolution as cite_resolution
            self._tree = cite_resolution.Tree(self._s)
        return self._tree

    def _prefix(self, t, raw):
        for cand in self.usc_bylen.get(t, []):
            if raw.startswith(cand):
                nxt = raw[len(cand):len(cand) + 1]
                if cand[-1].isdigit() and nxt.isdigit():
                    continue
                if cand[-1].isalpha() and nxt.isalpha():
                    continue
                return (cand, raw[len(cand):])
        return (None, None)

    def statute(self, title, raw_sec, printed=False):
        t = str(int(title)) if str(title).strip().isdigit() else str(title).strip().upper()
        raw = raw_sec.strip().lower().replace(' ', '').replace('§', '')
        raw = raw.split('=')[0]
        m = re.match('^([0-9a-z\\-\\.]+?)((?:\\([0-9a-z]+\\))*)$', raw)
        sub = ''
        if m and m.group(2):
            raw, sub = (m.group(1), m.group(2))
        if not t.isdigit():
            return (None, sub or None, 'non_usc_title')
        if re.fullmatch('0+', raw):
            return (None, None, 'not_a_section_number')
        secs = self.usc.get(t, {})
        m2 = re.match('^(.+?)-(\\d{4})$', raw)
        if m2 and raw not in secs and (not printed):
            raw = m2.group(1)
        if raw in secs:
            i = f'us:usc:{t}:{secs[raw]}'
            return (i, sub or None, 'exact_stub' if i in self.usc_stubs else 'exact')
        para_only = [k for k in secs if k.startswith(raw + '(')]
        if len(para_only) == 1:
            i = f'us:usc:{t}:{secs[para_only[0]]}'
            return (i, sub or None, 'paragraph_only_stub' if i in self.usc_stubs else 'paragraph_only_in_store')
        if len(para_only) > 1:
            return (None, sub or None, 'several_paragraph_nodes')
        from us.build.loaders.enforcement import cite_resolution as cite_resolution
        if printed:
            sp = cite_resolution._span_ends(raw)
            if sp and sp[0].lower() == sp[1].lower() and (sp[0].lower() in secs):
                i = f'us:usc:{t}:{secs[sp[0].lower()]}'
                return (i, sub or None, 'exact_stub' if i in self.usc_stubs else 'exact')
        cand, rest = self._prefix(t, raw)
        if printed and (cand is None or (rest or '')[:1] in ('-', 'l', 'o')):
            new, rule = cite_resolution.correct_usc(self.tree(), t, raw)
            if new:
                return (new, sub or None, rule)
            if rest and rest.startswith('-'):
                cand = None
        if printed and cand is not None and rest[:1].isalpha():
            return (None, None, 'lettered_section_not_in_store')
        if cand is not None:
            i = f'us:usc:{t}:{secs[cand]}'
            return (i, rest or None if not sub else sub, 'prefix_subsection_stub' if i in self.usc_stubs else 'prefix_subsection')
        new, rule = cite_resolution.correct_usc(self.tree(), t, raw)
        if new:
            return (new, sub or None, rule)
        base = re.match('^(\\d+[a-z]?(?:-\\d+)?)', raw)
        if base:
            return (f'us:usc:{t}:{base.group(1)}', None, 'constructed_not_in_store')
        return (None, None, 'unparsed')

    def statute_text(self, s):
        m = re.match('^\\s*(\\d+[A-Za-z]?)\\s*U\\.?\\s*S\\.?\\s*C\\.?\\s*(?:A\\.?)?\\s*§*\\s*([0-9A-Za-z\\-\\.\\(\\)]+)', s)
        if not m:
            return (None, None, 'unparsed')
        tok = m.group(2).rstrip('.')
        sid, sub, meth = self.statute(m.group(1), tok, printed=True)
        sec = re.match('^[0-9A-Za-z\\-\\.]*', tok).group(0)
        if meth in ('prefix_subsection', 'prefix_subsection_stub') and re.search('[0-9][A-Za-z]+$', sec):
            return (None, None, 'lettered_section_not_in_store')
        return (sid, sub, meth)

    def statute_fjc(self, s):
        s0 = s.strip()
        lvl = None
        if ':' in s0:
            t, rest = s0.split(':', 1)
            m = re.match('^(.*)\\.([FMP])$', rest)
            if m:
                rest, lvl = (m.group(1), m.group(2))
        elif '.' in s0:
            t, rest = s0.split('.', 1)
        else:
            return (None, None, 'unparsed', None)
        c0 = rest.split('=')[0].strip()
        hy = re.match('^(\\d+[A-Za-z]+)(\\d+[A-Za-z]?)$', c0)
        tt0 = str(int(t)) if t.strip().isdigit() else t
        if hy and f'{hy.group(1)}-{hy.group(2)}'.lower() in self.usc.get(tt0, {}):
            rest = f'{hy.group(1)}-{hy.group(2)}' + rest[len(rest.split('=')[0]):]
        ls = re.match('^(\\d+)([a-z])$', c0.lower())
        if ls and (tt0, c0.lower()) in FJC_LETTER_IS_SUBSECTION and (ls.group(1) in self.usc.get(tt0, {})):
            i = f'us:usc:{tt0}:{self.usc[tt0][ls.group(1)]}'
            return (i, ls.group(2), 'prefix_subsection_stub' if i in self.usc_stubs else 'prefix_subsection', lvl)
        code = re.match('^(\\d+)-(\\d{4})$', rest.split('=')[0].strip())
        if code:
            i, sub, meth = self.statute(t, code.group(1))
            return (i, f'offense code {code.group(2)}', meth, lvl)
        i, sub, meth = self.statute(t, rest)
        base = re.match('^(\\d+)([A-Za-z])$', rest.split('=')[0].strip())
        if base and meth in ('exact', 'exact_stub') and (base.group(1) in self.usc.get(str(int(t)) if t.strip().isdigit() else t, {})):
            meth = 'ambiguous_lettered_section'
        bare = rest.split('=')[0].strip().lower()
        if bare.isdigit() and meth in ('exact', 'exact_stub'):
            tt = str(int(t)) if t.strip().isdigit() else t
            if any((k.startswith(bare) and k[len(bare):len(bare) + 1].isalpha() and (f'us:usc:{tt}:{v}' not in self.usc_stubs) for k, v in self.usc.get(tt, {}).items())):
                meth = 'ambiguous_lettered_section'
        return (i, sub, meth, lvl)

    def cfr(self, title, section):
        t = str(int(title))
        sec = section.strip().rstrip('.').replace('§', '').strip()
        i = f'us:cfr:{t}:{sec}'
        if i in self.cfr_stubs:
            return (i, 'stub_in_store')
        if i in self.cfr_ids:
            return (i, 'exact')
        from us.build.loaders.enforcement import cite_resolution as cite_resolution
        m = re.match('^(\\d+)\\.(\\d+)-(\\d+)$', sec)
        span_ok = t != '40' and (t not in ('33', '46') or (m and len(m.group(2)) >= 3 and (len(m.group(3)) == len(m.group(2)))))
        if span_ok and m and (int(m.group(3)) > int(m.group(2))):
            a, b = (f'us:cfr:{t}:{m.group(1)}.{m.group(2)}', f'us:cfr:{t}:{m.group(1)}.{m.group(3)}')
            if a in self.cfr_ids and b in self.cfr_ids:
                u = self.tree().common_unit(a, b)
                if u:
                    return (u, 'span_to_unit')
        m = re.match('^(\\d+[a-z]?\\.\\d+[a-z]?)-\\d+$', sec)
        if t not in ('33', '46') and m and (f'us:cfr:{t}:{m.group(1)}' in self.cfr_ids):
            return (f'us:cfr:{t}:{m.group(1)}', 'suffix_trimmed')
        m = re.match('^(\\d+[a-z]?\\.\\d+)[a-z]$', sec)
        if m and t == '17' and (sec.split('.')[0] in cite_resolution.SEC_PARTS):
            if not cite_resolution.correct_cfr(self.tree(), t, sec)[0]:
                return (None, 'sec_rule_number_cut_short')
        elif m and f'us:cfr:{t}:{m.group(1)}' in self.cfr_ids:
            return (f'us:cfr:{t}:{m.group(1)}', 'letter_trimmed')
        new, rule = cite_resolution.correct_cfr(self.tree(), t, sec)
        if new:
            return (new, rule)
        return (i, 'constructed_not_in_store')
    CFR_RX = re.compile('(\\d+)\\s*CFR\\s*(parts?\\b|sections?\\b|§+)?\\s*(\\d+[A-Za-z]?(?:[\\.\\-][0-9A-Za-z]+)*)\\s*((?:\\s*\\([0-9A-Za-z]+\\))*)', re.I)

    @staticmethod
    def _norm(s):
        s = re.sub('\\s+', ' ', s)
        s = re.sub('C\\.?\\s?F\\.?\\s?R\\.?|Code of Federal Regulations', 'CFR', s, flags=re.I)
        s = re.sub('Title (\\d+),? (?:of the )?CFR,?', '\\1 CFR', s, flags=re.I)
        return s

    def cfr_text(self, s):
        s = self._norm(s)
        m = self.CFR_RX.search(s)
        if m:
            t, kw, sec, para = (m.group(1), (m.group(2) or '').lower(), m.group(3).rstrip('.-'), m.group(4))
        else:
            m2 = re.match('^\\s*(\\d+)\\s+(\\d+[a-z]?(?:[\\.\\-][0-9a-z]+)*)\\s*((?:\\([0-9a-z]+\\))*)\\s*$', s, re.I)
            if not m2:
                return (None, None, None, 'unparsed')
            t, kw, sec, para = (m2.group(1), '', m2.group(2).rstrip('.-'), m2.group(3))
        if kw.startswith('part') or '.' not in sec:
            p = sec.split('-')[0] if kw.startswith('part') and re.match('^\\d+-\\d+$', sec) else sec
            if re.match('^\\d+-\\d+$', sec) and (not kw.startswith('part')) and ('.' not in sec):
                p = sec
            return (None, f'{int(t)} CFR Part {p}', None, 'part_only')
        rid, meth = self.cfr(t, sec)
        para = re.sub('\\((?:old)\\)$', '', para.replace(' ', ''), flags=re.I)
        return (rid, self.cfr_part_label(t, sec.split('.')[0], rid, meth), para or None, meth)
    PART_MOVING = ('sec_rule_part', 'lookalike_character')

    def cfr_part_label(self, title, printed_part, rid, meth):
        if meth in self.PART_MOVING and rid and (rid.count(':') == 3):
            p = rid.split(':')[3].split('.')[0]
            if p:
                return f'{int(title)} CFR Part {p}'
        return f'{int(title)} CFR Part {printed_part}'

    def cfr_dotless(self, t, digits):
        hits = set()
        d = digits.lower().strip()
        if '-' in d:
            cand = f'us:cfr:{int(t)}:{d.replace('-', '.', 1)}'
            if cand in self.cfr_ids and cand not in self.cfr_stubs:
                return (cand, 'dotless_hyphen_as_dot')
            d = d.replace('-', '')
        for i in range(1, len(d)):
            for j in range(i + 1, len(d) + 1):
                cand = f'us:cfr:{int(t)}:{d[:i]}.{d[i:j]}'
                if cand in self.cfr_ids and cand not in self.cfr_stubs:
                    hits.add(cand)
        if len(hits) == 1:
            return (hits.pop(), 'dotless_unique')
        return (None, f'dotless_{('ambiguous' if hits else 'no_candidate')}')

    def prohibition(self, sec_id, para):
        return (None, None, 0)
DIST_CODES = '00 med|01 mad|02 nhd|03 rid|04 prd|05 ctd|06 nynd|07 nyed|08 nysd|09 nywd|10 vtd|11 ded|12 njd|13 paed|14 pamd|15 pawd|16 mdd|17 nced|18 ncmd|19 ncwd|20 scd|22 vaed|23 vawd|24 wvnd|25 wvsd|26 alnd|27 almd|28 alsd|29 flnd|3A flmd|3C flsd|3E gand|3G gamd|3J gasd|3L laed|3N lamd|36 lawd|37 msnd|38 mssd|39 txnd|40 txed|41 txsd|42 txwd|43 kyed|44 kywd|45 mied|46 miwd|47 ohnd|48 ohsd|49 tned|50 tnmd|51 tnwd|52 ilnd|53 ilcd|54 ilsd|55 innd|56 insd|57 wied|58 wiwd|60 ared|61 arwd|62 iand|63 iasd|64 mnd|65 moed|66 mowd|67 ned|68 ndd|69 sdd|7- akd|7A akd|70 azd|71 cand|72 caed|73 cacd|74 casd|75 hid|76 idd|77 mtd|78 nvd|79 ord|80 waed|81 wawd|82 cod|83 ksd|84 nmd|85 oknd|86 oked|87 okwd|88 utd|89 wyd|90 dcd|91 vid|93 gud|94 nmid'
DIST = dict((x.split(' ') for x in DIST_CODES.split('|')))

class Keys:

    def __init__(self, con):
        tabs = {r[0] for r in con.execute('select table_name from duckdb_tables() where database_name = current_database()').fetchall()}
        sql = 'select court, case_type, docket_year, mode from case_number_schemes' if 'case_number_schemes' in tabs else 'select court, case_type, year, mode from case_number_scheme'
        self.mode = {(c, t, y): m for c, t, y, m in con.execute(sql).fetchall()}
        self.known = None

    def uid(self, court, office, t, y, n):
        m = self.mode.get((court, t, y), 'court')
        off = str(office).strip() or '-' if m == 'office' else '-'
        return f'{court}:{off}:{y}:{t}:{int(n):05d}'

def docket_parse(raw):
    s = raw.strip().lower().replace(' ', '')
    m = re.match('^(?:(\\d{1,2}):)?(\\d{2}|\\d{4})-?(cr|mj|po|cv|m|r)-?(\\d{1,6})', s)
    if m:
        off, y, t, n = m.groups()
    else:
        m = re.match('^(?:(\\d{1,2}):)?(cr|mj|po|cv)-?(\\d{2}|\\d{4})-(\\d{1,6})', s)
        if not m:
            return None
        off, t, y, n = m.groups()
    y = int(y)
    y = y if y > 1900 else 2000 + y if y < 50 else 1900 + y
    if y > THIS_YEAR:
        return None
    t = {'m': 'mj', 'r': 'cr'}.get(t, t)
    return (off, y, t, int(n))
_ENTITY = re.compile('\\b(inc|incorporated|llc|l\\.l\\.c|llp|lp|l\\.p|ltd|limited|corp|corporation|co|company|companies|cooperative|coop|association|assn|partners|partnership|group|holdings|enterprises|industries|international|plc|trust|bank|railroad|railway|county|city|town|village|township|municipality|municipal|department|dept|authority|district|board|commission|utility|utilities|water system|water works|public works|state of|united states|army|navy|air force|mobile home park|trailer park|campground|wwtp|pws)\\b', re.I)
_INSTITUTION = re.compile('\\b(university|college|school|church|hospital|agency|bureau)\\b', re.I)
_CAPTION = re.compile('\\s(v\\.?|vs\\.?|versus)\\s', re.I)
_ALIAS = re.compile('d\\s*/\\s*b\\s*/\\s*a|\\bdba\\b|\\ba\\s*/\\s*k\\s*/\\s*a\\b|\\baka\\b|\\bf\\s*/\\s*k\\s*/\\s*a\\b|\\bfka\\b|\\bt\\s*/\\s*a\\b|\\bo\\s*/\\s*a\\b', re.I)
_LAST_FIRST = re.compile("^[A-Za-z'\\-]+,\\s*[A-Za-z]+(\\s+[A-Za-z]\\.?)?(\\s+(jr|sr|ii|iii|iv)\\.?)?$", re.I)
_PERSON_MARK = re.compile('\\b(mr|mrs|ms|dr|jr|sr|ii|iii|iv)\\b\\.?|\\bet\\s+(al|ux|vir)\\b', re.I)
_FIRST_MI_LAST = re.compile("^[A-Z][a-z'\\-]+\\s+[A-Z]\\.?\\s+[A-Z][A-Za-z'\\-]+$")
_POSSESSIVE = re.compile("[A-Za-z]'s\\b", re.I)

def _org_marker(name):
    if _ENTITY.search(name):
        return True
    m = _INSTITUTION.search(name)
    return bool(m and (re.search('\\b(of|for)\\b', name, re.I) or len(name.split()) >= 3))

def respondent_is_individual(name):
    n = re.sub('\\s+', ' ', name or '').strip()
    if not n:
        return 'unknown'
    m = _CAPTION.search(n)
    if m:
        n = n[m.end():].strip()
        if not n:
            return 'unknown'
    n = re.sub(',?\\s*\\bet\\s+al\\b\\.?', '', n, flags=re.I).strip() or n
    a = _ALIAS.search(n)
    if a:
        left = n[:a.start()].strip(' ,;(')
        if left and _ENTITY.search(left):
            return 'no'
        if left and (_LAST_FIRST.match(left) or _FIRST_MI_LAST.match(left) or _PERSON_MARK.search(left)):
            return 'yes'
        return 'unknown'
    if ';' in n:
        return 'unknown'
    if (_LAST_FIRST.match(n) or _FIRST_MI_LAST.match(n)) and (not _ENTITY.search(n)):
        return 'yes'
    if _PERSON_MARK.search(n) and (not _ENTITY.search(n)):
        return 'yes'
    if _org_marker(n):
        if _POSSESSIVE.search(n) and (not _ENTITY.search(n)):
            return 'unknown'
        return 'no'
    return 'unknown'

def org_name_ok(name):
    return respondent_is_individual(name) == 'no'
