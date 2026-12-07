"""Resolve stored charge citations against the supplied rules."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import require_working_root
import importlib.util
import os
import re
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.environ.get('RC_ENF_SCRIPTS') or HERE
from us.build.loaders.enforcement import common as lib
from us.build.loaders.enforcement import cites as C
from us.build.loaders.enforcement import cite_resolution as CR
from us.build.loaders.enforcement import epa_crosswalk as epa_xw
FIELDS = ('statute_raw', 'statute_id', 'statute_sub', 'statute_method', 'cfr_raw', 'cfr_part', 'rule_node_id', 'cfr_paragraph', 'cfr_method')
ST_OUT = ('statute_id', 'statute_sub', 'statute_method')
CFR_OUT = ('rule_node_id', 'cfr_part', 'cfr_paragraph', 'cfr_method')
SOURCE_IDS = {
    'aphis': 'agency:aphis',
    'bis': 'agency:bis',
    'cfpb': 'agency:cfpb',
    'cftc': 'agency:cftc',
    'cpsc': 'agency:cpsc',
    'dol_whd': 'agency:dol_whd',
    'ed_clery': 'agency:ed_clery',
    'epa_icis_fec': 'agency:epa',
    'epa_air': 'agency:epa_air',
    'epa_rcra': 'agency:epa_rcra',
    'epa_sdwa': 'agency:epa_sdwa',
    'fcc': 'agency:fcc',
    'fda_dd_citations': 'agency:fda_citations',
    'fda_dd_classifications': 'agency:fda_classifications',
    'fda_dd_compliance': 'agency:fda_compliance',
    'fda_dd_refusals': 'agency:fda_refusals',
    'fdic': 'agency:fdic_orders',
    'fec_mur': 'agency:fec_mur',
    'ferc': 'agency:ferc_civil_penalty',
    'fincen': 'agency:fincen',
    'fmcsa_closed_cases': 'agency:fmcsa_closed_cases',
    'fra': 'agency:fra_enforcement',
    'frb': 'agency:frb',
    'fsis': 'agency:fsis_qer',
    'ftc': 'agency:ftc',
    'msha': 'agency:msha',
    'nhtsa': 'agency:nhtsa_consent_orders',
    'noaa': 'agency:noaa_civil_admin',
    'nrc': 'agency:nrc_prints',
    'nrc_adams_search': 'agency:nrc_adams_search',
    'occ': 'agency:occ',
    'ofac': 'agency:ofac',
    'osha': 'agency:osha',
    'phmsa_pipeline': 'agency:phmsa',
    'phmsa_hazmat_penalty': 'agency:phmsa_hazmat_penalty',
    'sec_litigation': 'agency:sec',
    'sec_admin_proceedings': 'agency:sec_admin_proceedings',
    'tsa_enforcement': 'agency:tsa_enforcement',
    'uscg': 'agency:uscg_deficiencies',
    'caselaw': 'caselaw',
    'caselaw2': 'caselaw2',
    'caselaw_key': 'caselaw_key',
    'doj_press_releases': 'doj_release',
    'fjc_criminal': 'fjc_criminal',
    'pacer_wy': 'pacer_wy',
    'courtlistener_recap': 'recap_doc',
}
NOT_RESOLVED_ST = {None, 'read_from_held_text', 'no_cite', 'other_body_rule', 'act_level', 'basis_code', 'international_convention', 'cfr_range', 'non_cfr_reference', 'state_plan_or_other_standard', 'epa_label_not_a_section', 'epa_section_not_mapped', 'wyoming_statute_id', 'program_code_part', 'part_subpart_code', 'unmapped_code', 'permit', 'standard', 'several_provisions', 'non_usc_title', 'unparsed', 'mine_act_section_not_mapped', 'no_statute'}
NOT_RESOLVED_CFR = {None, 'part_only', 'family_multi_part', 'family_not_mapped', 'no_family_code', 'list_scope', 'unparsed', 'part_subpart_code', 'program_code_part', 'unmapped_code', 'epa_label_not_a_section'}
FMCSA_KEEP = {'read_from_held_text', 'title_from_same_record', 'former_section_successor'}
TEXT_SOURCES = {'caselaw', 'caselaw2', 'caselaw_key', 'doj_release', 'recap_doc', 'pacer_wy'}
RELEASE_TITLE = {'agency:ofac': '31', 'agency:bis': '15'}

def load_ref():
    return lib.Ref()

def charge_source(source):
    return SOURCE_IDS.get(source, source)

def cfr_part_id(cfr_part):
    m = re.match('^\\s*(\\d+)\\s+CFR\\s+Part\\s+(\\S+)\\s*$', cfr_part or '')
    return f'us:cfr:{int(m.group(1))}:{m.group(2)}' if m else None

def _part_label(ref, title, printed_part, rid, meth):
    f = getattr(ref, 'cfr_part_label', None)
    if f:
        return f(title, printed_part, rid, meth)
    return f'{int(title)} CFR Part {printed_part}'

def _after_07a_usc(ref, sid, sub, meth, printed_sec):
    if not sid or not sid.startswith('us:usc:') or sid.count(':') != 3:
        return (sid, sub, meth)
    tree = ref.tree()
    _, _, t, sec = sid.split(':', 3)
    if tree.usc_id(t, sec):
        return (sid, sub, meth)
    new, rule = (None, None)
    if printed_sec:
        new, rule = CR.correct_usc(tree, t, printed_sec)
    if not new and printed_sec != sec:
        new, rule = CR.correct_usc(tree, t, sec)
    return (new, sub, rule) if new else (sid, sub, meth)

def _range_07a(ref, r, raw=None):
    f = getattr(CR, 'range_entry', None)
    sid = r[0]
    if not f or not sid or (not sid.startswith('us:usc:')) or (sid.count(':') != 3) or _is_node_usc(ref, sid):
        return r
    _, _, t, sec = sid.split(':', 3)
    new, rule = f(ref.tree(), t, sec)
    return (new, r[1] or CR.raw_usc_paragraph(raw), rule) if new else r

def _printed_usc_sec(raw):
    return CR.raw_usc_section(raw) if raw else None

def _mine_act(ref, sec):
    m = re.match('^(\\d{3})((?:\\([0-9A-Za-z]+\\))*)', sec.replace(' ', ''))
    if not m:
        return (None, None, 'unparsed')
    n = int(m.group(1))
    if 101 <= n <= 120:
        u = 710 + n
    elif 301 <= n <= 318:
        u = 560 + n
    else:
        return (None, m.group(2) or None, 'mine_act_section_not_mapped')
    i, sub, meth = ref.statute('30', str(u))
    return (i, m.group(2) or None, 'mine_act_section_to_usc:' + meth)
_WHD = None

def _whd_acts():
    global _WHD
    if _WHD is None:
        spec = importlib.util.spec_from_file_location('whd64', os.path.join(SCRIPTS, 'wage_and_hour.py'))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _WHD = {a[0].upper(): (a[3], a[4]) for a in mod.ACTS}
    return _WHD

def _cites_usc(ref, raw):
    f = C.find(raw or '')
    if not f or f[0]['kind'] != 'usc':
        return None
    c = C.resolve(f[0], ref)
    return (c['id'], c['sub'], c['method'])
_REL_USC = re.compile('(\\d+)\\s*U\\.S\\.C\\.\\s*(?:§§?|[Ss]ections?)?\\s*(\\d+[a-z]?)((?:\\s?\\([A-Za-z0-9]{1,5}\\))*)')

def statute(ref, source, st):
    src = charge_source(source)
    raw, meth0 = (st.get('statute_raw'), st.get('statute_method'))
    kept = ((st.get('statute_id'), st.get('statute_sub'), meth0), 'kept', None)
    if src == 'agency:fmcsa_closed_cases' and raw is not None and (not C.find(raw)) and (meth0 not in FMCSA_KEEP):
        c = C.fmcsa_usc(raw, ref)
        if not c:
            return ((None, None, 'other_body_rule'), 'fmcsa_title_49', 'not a 49 U.S.C. section')
        r = _after_07a_usc(ref, c['id'], c['sub'], c['method'], c['section'])
        return (_range_07a(ref, r, c['raw']), 'fmcsa_title_49', None)
    if meth0 in NOT_RESOLVED_ST or raw is None:
        return kept
    if src == 'eousa_lions':
        return (kept[0], 'kept', 'justice_caseload.py --cites reads the code')
    if meth0 == 'title_from_same_record':
        return (kept[0], 'kept_07a_record', '07a title_from_same_record reapplies')
    if src == 'fjc_criminal':
        r = _after_07a_usc(ref, *ref.statute_fjc(raw)[:3], None)
        return (_range_07a(ref, r), 'fjc', None)
    if src == 'agency:msha':
        r = _mine_act(ref, re.sub('^Mine Act\\s+', '', raw))
        return (_range_07a(ref, _after_07a_usc(ref, *r, None)), 'msha', None)
    if src == 'agency:epa':
        stc, code = (raw.split(' ', 1) + [''])[:2]
        parts = epa_xw.resolve(stc, code)
        k = None
        rid = st.get('source_record_id') or ''
        m = re.search('#[^.]*\\.(\\d+)$', rid)
        if m:
            k = int(m.group(1))
        if k is None and len(parts) == 1:
            k = 0
        if k is None or k >= len(parts):
            return (kept[0], 'kept', 'epa part index unknown')
        pr = parts[k]
        if not pr['usc_title']:
            return kept
        sid, sm = epa_xw.lookup(ref, pr['usc_title'], pr['usc_section'])
        return (_range_07a(ref, _after_07a_usc(ref, sid, pr['usc_sub'], sm, None)), 'epa_xw', None)
    if src == 'agency:dol_whd':
        a = _whd_acts().get(raw.upper())
        if not a or not a[0]:
            return kept
        sid, sub, _ = ref.statute(a[0], a[1])
        return ((sid, sub, 'act_column' if sid else 'act_column_unlinked'), 'whd_act', None)
    if src == 'agency:cpsc':
        if meth0 == 'vgba_sec_1404_to_usc_8003':
            mm = re.match('^Sec\\.\\s*1404((?:\\([0-9A-Za-z]+\\))*)', raw.replace(' ', ''))
            sid = ref.statute('15', '8003')[0]
            return ((sid, mm.group(1) or None if mm else None, 'vgba_sec_1404_to_usc_8003'), 'cpsc', None)
        m = re.match('^(\\d+) U\\.S\\.C\\. (.+)$', raw)
        if not m:
            return (kept[0], 'kept', 'cpsc statute not reparsed')
        title, sec = (m.group(1), m.group(2))
        sid, ssub, sm = ref.statute(title, sec)
        if sm == 'prefix_subsection' and '(' not in sec and re.search('[0-9][A-Za-z]$', sec.strip()):
            sid, ssub, sm = (None, None, 'lettered_section_not_in_store')
        r = _after_07a_usc(ref, sid, ssub, sm, sec)
        return (_range_07a(ref, r, raw), 'cpsc', None)
    if src == 'agency:osha':
        m = re.match('^29 U\\.S\\.C\\. 654(.*)$', raw)
        if not m:
            return (kept[0], 'kept', 'osha statute not reparsed')
        return (_range_07a(ref, _after_07a_usc(ref, *ref.statute('29', '654' + m.group(1)), None)), 'osha', None)
    if src in RELEASE_TITLE:
        m = _REL_USC.search(raw.replace('\xa0', ' '))
        if not m:
            return (kept[0], 'kept', 'release cite not reparsed')
        para = re.sub('\\s', '', m.group(3) or '')
        sid, sub, sm = ref.statute_text(f'{m.group(1)} U.S.C. {m.group(2)}{para}')
        return (_range_07a(ref, _after_07a_usc(ref, sid, sub, sm, m.group(2)), raw), 'release_text', None)
    if src in TEXT_SOURCES:
        sid, sub, sm = ref.statute_text(raw)
        r = _after_07a_usc(ref, sid, sub, sm, _printed_usc_sec(raw))
    else:
        r = _cites_usc(ref, raw)
        if r is None:
            return (kept[0], 'kept', 'cites.find reads no U.S.C. cite in statute_raw')
        r = _after_07a_usc(ref, *r, _printed_usc_sec(raw))
    return (_range_07a(ref, r, raw), 'text' if src in TEXT_SOURCES else 'cites', None)

def _is_node_usc(ref, sid):
    if sid.count(':') != 3:
        return sid in ref.tree().parent
    _, _, t, sec = sid.split(':', 3)
    return bool(ref.tree().usc_id(t, sec))
_MSHA_SEC = re.compile('^(\\d+[a-z]?\\.\\d+[a-z]?(?:-\\d+)?)((?:\\([0-9A-Za-z]+\\))*)(.*)$')

def _msha_cites(ref, ps):
    out = []
    s = ps.replace(' ', '')
    if not s:
        return out
    parts = [s]
    m = re.match('^(\\d+)\\.5001(\\([a-z]\\))?', s)
    if m and ('5005' in s or '/5' in s or '(a/5)' in s):
        parts = [f'{m.group(1)}.5001{m.group(2) or ''}', f'{m.group(1)}.5005']
    elif '/' in s:
        a, b = s.split('/', 1)
        part = a.split('.')[0]
        parts = [a, part + b if b.startswith('.') else b]
    for p in parts:
        mm = _MSHA_SEC.match(p)
        if not mm:
            out.append((ps, None, None, None, 'unparsed'))
            continue
        sec, para, tail = (mm.group(1), mm.group(2) or None, mm.group(3))
        rid, meth = ref.cfr('30', sec)
        if meth == 'constructed_not_in_store':
            base = re.match('^(\\d+[a-z]?\\.\\d+[a-z]?)', sec).group(1)
            rid2, meth2 = ref.cfr('30', base)
            if meth2 in ('exact', 'stub_in_store'):
                rid, meth = (rid2, meth2 + '_tail_dropped')
        elif tail:
            meth = meth + '_tail_dropped'
        out.append((ps if len(parts) == 1 else p, rid, _part_label(ref, '30', sec.split('.')[0], rid, meth), para, meth))
    return out
_REL_SEC = re.compile('(?<![\\d.$,])(\\d{3})\\.(\\d{1,4}[a-z]?)((?:\\s?\\([A-Za-z0-9]{1,5}\\))*)')

def _text_cfr(ref, raw):
    rid, part, para, cm = ref.cfr_text(raw)
    return (rid, part, para, cm)

def cfr(ref, source, st):
    src = charge_source(source)
    raw, meth0 = (st.get('cfr_raw'), st.get('cfr_method'))
    stored = (st.get('rule_node_id'), st.get('cfr_part'), st.get('cfr_paragraph'), meth0)
    if meth0 in NOT_RESOLVED_CFR or raw is None:
        return (stored, 'kept', None)
    if src == 'eousa_lions':
        return (stored, 'kept', 'justice_caseload.py --cites reads the code')
    if src == 'agency:msha':
        out = _msha_cites(ref, raw)
        if len(out) != 1:
            return (stored, 'kept', 'msha pair not reparsed')
        _, rid, part, para, cm = out[0]
        return ((rid, part, para, cm), 'msha', None)
    if src == 'agency:cpsc':
        m = re.match('^16 CFR (\\.?\\d[^()]*?)((?:\\([0-9A-Za-z]+\\))*)$', raw)
        if not m:
            return (stored, 'kept', 'cpsc cfr not reparsed')
        tok, para = (m.group(1), m.group(2) or None)
        if tok.startswith('.'):
            pp = (st.get('cfr_part') or '').rsplit(' ', 1)[-1]
            sec = pp + tok
        else:
            sec = tok
        if '.' not in sec:
            return (stored, 'kept', None)
        rid, cm = ref.cfr('16', sec)
        return ((rid, _part_label(ref, '16', sec.split('.')[0], rid, cm), para, cm), 'cpsc', None)
    if src == 'agency:osha':
        m = re.match('^29 CFR (\\d+\\.\\d+)((?:\\([0-9A-Za-z]+\\))*)$', raw)
        if not m:
            return (stored, 'kept', 'osha cfr not reparsed')
        rid, cm = ref.cfr('29', m.group(1))
        return ((rid, _part_label(ref, '29', m.group(1).split('.')[0], rid, cm), m.group(2) or None, cm), 'osha', None)
    if src in RELEASE_TITLE:
        t = RELEASE_TITLE[src]
        hits = list(_REL_SEC.finditer(raw.replace('\xa0', ' ')))
        if not hits:
            return (stored, 'kept', 'release cite not reparsed')
        h = hits[-1]
        para = re.sub('\\s', '', h.group(3) or '')
        r = _text_cfr(ref, f'{t} CFR {h.group(1)}.{h.group(2)}{para}')
        return (r, 'release_text', None)
    if src == 'recap_doc':
        rid0 = st.get('rule_node_id') or ''
        if meth0 in ('exact', 'stub_in_store', 'constructed_not_in_store') and rid0.startswith('us:cfr:') and (rid0.count(':') == 3):
            _, _, t, sec = rid0.split(':', 3)
            rid, cm = ref.cfr(t, sec)
            return ((rid, st.get('cfr_part'), st.get('cfr_paragraph'), cm), 'recap_section', None)
        return (stored, 'kept', 'recap_doc: the cite resolved is not stored')
    if src in TEXT_SOURCES or (meth0 or '').startswith('inferred_conduct_rule'):
        r = _text_cfr(ref, raw)
        if src == 'pacer_wy' and st.get('cfr_paragraph'):
            r = (r[0], r[1], st.get('cfr_paragraph'), r[3])
        if (meth0 or '').startswith('inferred_conduct_rule'):
            r = (r[0], r[1], r[2], meth0)
        return (r, 'text', None)
    f = C.find(raw)
    if not f or f[0]['kind'] != 'cfr':
        return (stored, 'kept', 'cites.find reads no CFR section in cfr_raw')
    c = C.resolve(f[0], ref)
    return ((c['id'], _part_label(ref, c['title'], c['part'], c['id'], c['method']), c['para'], c['method']), 'cites', None)

def reresolve(ref, source, stored):
    s, sp, sn = statute(ref, source, stored)
    if stored.get('statute_method') == 'former_section_successor' and (s[0] is None or (s[0].startswith('us:usc:') and (not _is_node_usc(ref, s[0])))):
        s, sp, sn = ((stored.get('statute_id'), stored.get('statute_sub'), stored.get('statute_method')), 'kept_07a_successor', '07a former_section_successor reapplies')
    c, cp, cn = cfr(ref, source, stored)
    out = dict(zip(ST_OUT, s))
    out.update(zip(CFR_OUT, c))
    out.update(statute_path=sp, cfr_path=cp, statute_note=sn, cfr_note=cn)
    return out

def differs(stored, today):
    return [f for f in ST_OUT + CFR_OUT if (stored.get(f) or None) != (today.get(f) or None)]

def report_unreproducible():
    return {'title_from_same_record': 'resolve_citations.py reads the other cites of the same action or document; kept as stored while the re-resolution is still outside the tree', 'agency:msha pairs': "msha.py splits a paired PART_SECTION ('56.5001(a)/.5005'); cfr_raw keeps one half, which re-resolves alone", 'agency:epa part index': "epa.py writes one row per '/'-part of the law-section code; the part comes from source_record_id", 'recap_doc CFR': 'document_agencies.py resolves cfr_cite + paragraph but stores the longer printed cite; the stored section is re-resolved, and a trimmed or corrected one is kept', 'pacer_wy paragraph': "wyoming_federal_cases.py prefers the file's paragraph column, which is not stored apart from cfr_paragraph"}
SELF_TEST = [
    ('fjc_criminal', dict(statute_raw='21:846=NP.F', statute_method='exact_stub'), dict(statute_id='us:usc:21:846', statute_method='exact')),
    ('fjc_criminal', dict(statute_raw='21:841A=CD.F', statute_method='prefix_subsection'), dict(statute_id='us:usc:21:841', statute_sub='a', statute_method='prefix_subsection')),
    ('msha', dict(statute_raw='Mine Act 104(a)', statute_method='mine_act_section_to_usc:exact', cfr_raw='75.400', cfr_method='exact'), dict(statute_id='us:usc:30:814', statute_sub='(a)', statute_method='mine_act_section_to_usc:exact', rule_node_id='us:cfr:30:75.400', cfr_part='30 CFR Part 75', cfr_method='exact')),
    ('agency:sec', dict(cfr_raw='17 CFR 275.10b-5', cfr_method='sec_rule_part'), dict(rule_node_id='us:cfr:17:240.10b-5', cfr_method='sec_rule_part')),
    ('osha', dict(cfr_raw='29 CFR 1910.22(a)(1)', cfr_method='exact'), dict(rule_node_id='us:cfr:29:1910.22', cfr_part='29 CFR Part 1910', cfr_paragraph='(a)(1)', cfr_method='exact')),
    ('doj_press_releases', dict(statute_raw='18 U.S.C. 371', statute_method='exact'), dict(statute_id='us:usc:18:371', statute_method='exact')),
    ('epa_icis_fec', dict(statute_raw='CAA 113', statute_method='exact', source_record_id='epa:x#1.0'), dict(statute_id='us:usc:42:7413', statute_method='exact')),
    ('dol_whd', dict(statute_raw='FLSA_CL', statute_method='act_column'), dict(statute_id='us:usc:29:216', statute_sub='(e)')),
    ('uscg', dict(statute_method='no_cite'), dict(statute_method='no_cite', statute_id=None)),
    ('fmcsa_closed_cases', dict(statute_raw='14901(d)(3)', statute_method='other_body_rule'), dict(statute_id='us:usc:49:14901', statute_sub='(d)(3)', statute_method='exact')),
    ('fmcsa_closed_cases', dict(statute_raw='usc 13902', statute_method='other_body_rule'), dict(statute_id='us:usc:49:13902', statute_method='exact')),
    ('fmcsa_closed_cases', dict(statute_raw='1005', statute_method='other_body_rule'), dict(statute_id=None, statute_method='other_body_rule')),
    ('fmcsa_closed_cases', dict(statute_raw='40.309(a)', statute_method='other_body_rule'), dict(statute_id=None, statute_method='other_body_rule')),
    ('fmcsa_closed_cases', dict(statute_raw='49 U.S.C. 31310', statute_method='exact'), dict(statute_id='us:usc:49:31310', statute_method='exact')),
    ('epa_sdwa', dict(cfr_raw='40 CFR Part 141 Subpart Y', cfr_part='40 CFR Part 141', cfr_method='part_subpart_code'), dict(cfr_part='40 CFR Part 141', cfr_method='part_subpart_code', statute_id=None, statute_method=None)),
]
SELF_TEST_FIXED = [
    ('fjc_criminal', dict(statute_raw='42:1320A7B.F', statute_method='prefix_subsection'), dict(statute_id='us:usc:42:1320a-7b', statute_sub=None, statute_method='exact')),
    ('cftc', dict(statute_raw='7 U.S.C. 1-26', statute_method='span_to_unit'), dict(statute_id='us:usc:7:ch:1', statute_method='span_to_unit')),
    ('fdic', dict(statute_raw='12 U.S.C. 2901-2907', statute_method='range_to_enclosing_unit'), dict(statute_id='us:usc:12:ch:30', statute_method='span_to_unit')),
    ('ftc', dict(statute_raw='28 U.S.C. 139l(b)', statute_method='lookalike_character'), dict(statute_id='us:usc:28:1391', statute_sub='(b)', statute_method='lookalike_character')),
    ('ftc', dict(statute_raw='15 U.S.C. 4S(a)', statute_method='constructed_not_in_store'), dict(statute_id=None, statute_method='lettered_section_not_in_store')),
    ('cftc', dict(statute_raw='7 U.S.C. 4(b)', statute_method='moved_to_range_entry:exact'), dict(statute_id='us:usc:7:2a_to_4a', statute_sub='(b)', statute_method='moved_to_range_entry:exact')),
    ('cftc', dict(statute_raw='7 U.S.C. 4b(a)(2)(A)', statute_method='moved_to_range_entry:prefix_subsection'), dict(statute_id='us:usc:7:4b', statute_method='constructed_not_in_store')),
    ('agency:sec', dict(cfr_raw='17 CFR 275.10b-5', cfr_method='sec_rule_part'), dict(cfr_part='17 CFR Part 240')),
    ('fjc_criminal', dict(statute_raw='47:223A.F', statute_method='ambiguous_lettered_section'), dict(statute_id='us:usc:47:223', statute_sub='a', statute_method='prefix_subsection')),
]

def self_test(ref=None, fixed=False):
    ref = ref or load_ref()
    bad = 0
    cases = SELF_TEST + (SELF_TEST_FIXED if fixed else [])
    for src, st, want in cases:
        got = reresolve(ref, src, st)
        miss = {k: (got.get(k), v) for k, v in want.items() if got.get(k) != v}
        if miss:
            bad += 1
            print('FAIL', src, st, miss)
    print(f'self-test: {len(cases) - bad} of {len(cases)} passed')
    return bad == 0
if __name__ == '__main__':
    require_working_root()
    if '--self-test' in sys.argv:
        sys.exit(0 if self_test(fixed='--fixed' in sys.argv) else 1)
