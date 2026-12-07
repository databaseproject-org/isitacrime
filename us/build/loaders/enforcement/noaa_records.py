"""Build fisheries case records from parsed enforcement reports."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, connect_database, require_working_root
from us.build.atomic import atomic_open
import os as _os
_RC_ROOT = str(working_root())
import json
import re
import sys
import csv
import collections
NOTES = sys.argv[2] if len(sys.argv) > 2 else None
MON = {m: i + 1 for i, m in enumerate('January February March April May June July August September October November December'.split())}
SMAP = {
    'Magnuson-Stevens Act': ('16 U.S.C. 1857', 'prohibited_acts_section', 'Magnuson-Stevens Act section 307 (prohibited acts), 16 U.S.C. 1857; store text opens "It is unlawful ... to violate any provision of this chapter or any regulation or permit"'),
    'Endangered Species Act': ('16 U.S.C. 1538', 'prohibited_acts_section', 'ESA section 9 (prohibited acts), 16 U.S.C. 1538; store text is the take and import prohibitions'),
    'Marine Mammal Protection Act': ('16 U.S.C. 1372', 'prohibited_acts_section', 'MMPA section 102 (prohibitions), 16 U.S.C. 1372; store text opens "Except as provided in sections 1371, 1373 ..."'),
    'National Marine Sanctuaries Act': ('16 U.S.C. 1436', 'prohibited_acts_section', 'NMSA section 306 (prohibited activities), 16 U.S.C. 1436; store text opens "It is unlawful for any person to"'),
    'Northern Pacific Halibut Act': ('16 U.S.C. 773e', 'prohibited_acts_section', 'Halibut Act section 7 (unlawful acts), 16 U.S.C. 773e; store text opens "It is unlawful"'),
    'Atlantic Coastal Fisheries Cooperative Management Act': ('16 U.S.C. 5106', 'unlawful_acts_during_moratorium', 'ACFCMA section 806 (federal action when a State is out of compliance), 16 U.S.C. 5106; the store text lists unlawful acts only "during the time in which a moratorium ... is in effect" and for implementing regulations; the cases cite the Act without a section, so this pairing is the nearest unlawful-acts section, medium confidence'),
    'Atlantic Striped Bass Conservation Act': (None, 'no_node', 'Atlantic Striped Bass Conservation Act is codified as a note to 16 U.S.C. 1851 (Public Law 98-613); the store has no node for it, so the cite stays as text'),
    'Lacey Act': ('16 U.S.C. 3372', 'prohibited_acts_section', 'Lacey Act Amendments section 3 (prohibited acts), 16 U.S.C. 3372; store text opens "It is unlawful for any person"'),
    'Land Remote Sensing Policy Act': ('51 U.S.C. 60122', 'license_section', 'Land Remote Sensing Policy Act, 51 U.S.C. 60122 (license required for operation); store text "License Required for Operation"; the reports charge licensee violations, so medium confidence'),
    'Western and Central Pacific Fisheries Convention Implementation Act': ('16 U.S.C. 6906', 'prohibited_acts_section', 'WCPFC Implementation Act section 506 (prohibited acts), 16 U.S.C. 6906; store text opens "It is unlawful for any person"'),
    'Antarctic Marine Living Resources Convention Act': ('16 U.S.C. 2435', 'prohibited_acts_section', 'AMLRC Act section 307 (unlawful activities), 16 U.S.C. 2435; store text opens "It is unlawful for any person"'),
    'Atlantic Tunas Convention Act': ('16 U.S.C. 971e', 'prohibited_acts_section', 'ATCA section 8 (unlawful activities), 16 U.S.C. 971e; store text opens "It shall be unlawful"'),
    'High Seas Fishing Compliance Act': ('16 U.S.C. 5505', 'prohibited_acts_section', 'HSFCA section 106 (unlawful activities), 16 U.S.C. 5505; store text opens "It is unlawful for any person subject to the jurisdiction of the United States"'),
    'Tuna Conventions Act': ('16 U.S.C. 957', 'prohibited_acts_section', 'Tuna Conventions Act of 1950 section 7 (unlawful acts), 16 U.S.C. 957; store text opens "It shall be unlawful for any master or other person in charge of a fishing vessel"'),
    'National and Commercial Space Programs Act': (None, 'no_single_section', 'Title 51 as a whole; the entries name the Act, not a section, so no single section is paired'),
    'Frank LoBiondo Coast Guard Authorization Act': (None, 'no_node', 'a session law, not a Code section; kept as text'),
}

def charged_type(a):
    if (a.get('nova') or 0) > 0:
        return 'Charged (NOVA)'
    if a.get('nops'):
        return 'Charged (NOPS)'
    if a.get('written_warning'):
        return 'Charged (written warning)'
    return 'Charged (no instrument recorded)'

def pdate(period):
    m = re.match('([A-Z][a-z]+)(?: and [A-Z][a-z]+)? (\\d{4})', period or '')
    return f'{m.group(2)}-{MON[m.group(1)]:02d}-01' if m and m.group(1) in MON else None
BUCKETS = [
    ('right whale', 'North Atlantic right whale vessel speed restriction'),
    ('(?:greater|longer|more) than N meters|ATBA|area to be avoided', 'vessel over 50 meters inside a sanctuary Area To Be Avoided'),
    ('remote sensing|license|licence|compliance certification|annual compliance|modif|written notification within', 'remote sensing licensee conditions (certification, notice, modification approval)'),
    ('gulf reef fish|reef fish|red snapper|grouper|gag|queen conch', 'Gulf and South Atlantic reef fish and snapper-grouper violations (seasons, permits, gear)'),
    ('seafood import monitoring|importing species', 'importing species under the Seafood Import Monitoring Program'),
    ('bluefin|highly migratory|HMS|atlantic tuna', 'Atlantic bluefin tuna and highly migratory species reporting and permits'),
    ('monterey bay|channel islands|discharg|depositing|sanctuary', 'discharging or injuring resources in a national marine sanctuary'),
    ('IFQ|individual fishing quota|shorebased|catch monitor|quota share|pollock|maximum retainable', 'IFQ and trawl rationalization program violations (landings, deficits, monitoring)'),
    ('vessel monitoring|VMS', 'vessel monitoring system violations'),
    ('closed area|closed to|closed season|out of season|during a closed', 'fishing in a closed area or closed season'),
    ('false|inaccurate|required information|failing to report|failing to submit|logbook|reports', 'false information or failing to report or submit required information'),
    ('lobster|v-notch|berried|oversized|undersized', 'lobster size and condition violations'),
    ('striped bass', 'Atlantic striped bass in the EEZ'),
    ('harass|spinner dolphin|approach|marine mammal|seal|sea lion|whale', 'harassing or approaching marine mammals'),
    ('observer', 'interfering with or harassing observers or officers'),
    ('halibut|sablefish|crab', 'Alaska halibut, sablefish and crab landings'),
    ('longline|trawl|gear|trap|net', 'fishing with prohibited or non-compliant gear'),
    ('permit', 'fishing or operating without the required permit'),
]

def norm_conduct(c):
    if not c:
        return ''
    t0 = re.sub('\\b\\d[\\d,.]*\\b', 'N', c)
    for rx, lab in BUCKETS:
        if re.search(rx, t0, re.I):
            return lab
    t = c.lower()
    t = re.sub('\\b\\d[\\d,.]*\\b', 'N', t)
    t = re.sub('[^a-z/ N-]', ' ', t)
    return ' '.join(t.split()[:9])

def main():
    W = sys.argv[1]
    d = json.load(open(W + '/noaa_entries.json'))
    ents = d['entries']
    acts = collections.OrderedDict()
    for e in ents:
        k = (e['case'], e['stage'])
        if k in acts:
            acts[k]['dups'].append(e['file'])
            continue
        a = dict(e)
        a['dups'] = []
        acts[k] = a
    sm_counter = collections.Counter()
    out = []
    for (case, stage), a in acts.items():
        aid = f'noaa:civil_admin:{case}:{stage}'
        cites, texts, bases = ([], [], [])
        for s in a['statutes']:
            cite, kind, basis = SMAP.get(s, (None, 'unmapped', ''))
            cites.append(cite if cite else s)
            bases.append('statute_map:' + kind)
            sm_counter[s] += 1
        resp = a['respondent_text'] or a['vessel'] or None
        pa = a['settlement'] if a['settlement'] is not None else a['amended']
        rec = dict(action_id=aid, agency='NOAA', dataset='civil administrative enforcement reports', native_id=f'{case}:{stage}', action_type=charged_type(a) if stage == 'charged' else 'Resolved (' + a['outcome'] + ')', kind='administrative', respondent=resp, date=pdate(a['period']), date_kind='report_period_start', closed_date=None, penalty_proposed=a['nova'], penalty_assessed=pa, penalty_paid=a['amended'] if a['paid_in_full'] else None, url='https://www.noaa.gov/enforcement-actions (monthly Civil Administrative Enforcement Report Agency download)', state=None, docket_raw=case, cites=cites, bases=bases, charge_text=a['conduct'][:300] or None, charge_disposition=a['outcome'])
        out.append(rec)
    with atomic_open(W + '/noaa_parsed_actions.jsonl', 'w') as f:
        for r in out:
            f.write(json.dumps(r) + '\n')
    json.dump([dict(case=a['case'], stage=a['stage'], period=a['period'], region=a['region'], vessel=a['vessel'], respondent=a['respondent_text'], statutes='; '.join(a['statutes']), conduct=a['conduct'], nova=a['nova'], settlement=a['settlement'], amended=a['amended'], outcome=a['outcome'], written_warning=a['written_warning'], nops=a['nops'], file=a['file'], case_group=a.get('case_group'), dup_files='; '.join(a['dups'])) for a in acts.values()], atomic_open(W + '/noaa_cases.json', 'w'))
    import duckdb
    c = connect_database(_os.environ.get('RC_RULES_DB') or _RC_ROOT + '/US/federal_rules.duckdb', read_only=True)
    rows = []
    for s, n in sm_counter.most_common():
        cite, kind, basis = SMAP.get(s, (None, 'unmapped', 'not mapped'))
        start = ''
        if cite:
            t, sec = cite.split(' U.S.C. ')
            r = c.execute("select substr(coalesce(text,''),1,90) from nodes where id=?", [f'us:usc:{t}:{sec}']).fetchone()
            start = r[0].replace('\n', ' ') if r else 'NOT IN STORE'
        rows.append([s, cite or '', kind, n, start, basis])
    with atomic_open(W + '/noaa_statute_map.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['statute_named_in_words', 'u_s_code_cite_used', 'kind', 'actions_naming_it', 'store_text_start', 'basis'])
        w.writerows(rows)
    cc = collections.Counter()
    ex = {}
    st = collections.defaultdict(collections.Counter)
    for a in acts.values():
        p = norm_conduct(a['conduct'])
        if not p:
            continue
        cc[p] += 1
        ex.setdefault(p, a['case'])
        for s in a['statutes']:
            st[p][s] += 1
    with atomic_open(W + '/noaa_conduct_leads.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['conduct_group (keyword group; the first matching group wins)', 'actions', 'statutes_named', 'example_case_number'])
        for p, n in cc.most_common(30):
            w.writerow([p, n, '; '.join((k for k, _ in st[p].most_common(3))), ex[p]])
    print(len(out), 'actions;', collections.Counter((a['stage'] for a in acts.values())), 'duplicates dropped', sum((len(a['dups']) for a in acts.values())))
    print(len(cc), 'distinct conduct phrases')
if __name__ == '__main__':
    require_working_root()
    main()
