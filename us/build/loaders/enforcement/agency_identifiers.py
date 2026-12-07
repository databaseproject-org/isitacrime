"""Assign agency identifiers using the federal agency register."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root, connect_database, input_folder, require_working_root
from us.build.atomic import atomic_open
import os as _os
_RC_ROOT = str(working_root())
import argparse
import collections
import csv
import json
import sys
from pathlib import Path
from us.build.loaders.enforcement import build_helpers as build_helpers
from us.build import reference
REL = Path(input_folder('RC_DOJ_RELEASES', working_root() / 'US/enforcement/agency_actions/raw/doj_releases/releases.parquet'))
READ_PLAN = Path(_RC_ROOT + '/US/enforcement/agency_actions/out/read_plan')
REG = {
    'msha': 'mine-safety-and-health-administration',
    'epa_icis_fec': 'environmental-protection-agency',
    'epa_air': 'environmental-protection-agency',
    'epa_rcra': 'environmental-protection-agency',
    'epa_sdwa': 'environmental-protection-agency',
    'epa_npdes': 'environmental-protection-agency',
    'phmsa_pipeline': 'pipeline-and-hazardous-materials-safety-administration',
    'phmsa_hazmat': 'pipeline-and-hazardous-materials-safety-administration',
    'phmsa_hazmat_penalty': 'pipeline-and-hazardous-materials-safety-administration',
    'fda_warning_letters_list': 'food-and-drug-administration',
    'fda_openfda': 'food-and-drug-administration',
    'fda_dd_citations': 'food-and-drug-administration',
    'fda_dd_classifications': 'food-and-drug-administration',
    'fda_dd_compliance': 'food-and-drug-administration',
    'fda_dd_refusals': 'food-and-drug-administration',
    'osha': 'occupational-safety-and-health-administration',
    'osha_accident_events': 'occupational-safety-and-health-administration',
    'bis': 'industry-and-security-bureau',
    'ofac': 'foreign-assets-control-office',
    'cpsc': 'consumer-product-safety-commission',
    'sec_litigation': 'securities-and-exchange-commission',
    'sec_admin_proceedings': 'securities-and-exchange-commission',
    'ftc': 'federal-trade-commission',
    'aphis': 'animal-and-plant-health-inspection-service',
    'cftc': 'commodity-futures-trading-commission',
    'fincen': 'financial-crimes-enforcement-network',
    'cfpb': 'consumer-financial-protection-bureau',
    'frb': 'federal-reserve-system',
    'occ': 'comptroller-of-the-currency',
    'fmcsa_counts': 'federal-motor-carrier-safety-administration',
    'fmcsa_closed_cases': 'federal-motor-carrier-safety-administration',
    'dol_whd': 'wage-and-hour-division',
    'fra': 'federal-railroad-administration',
    'nhtsa': 'national-highway-traffic-safety-administration',
    'faa': 'federal-aviation-administration',
    'nrc': 'nuclear-regulatory-commission',
    'nps': 'national-park-service',
    'blm': 'land-management-bureau',
    'uscg': 'coast-guard',
    'fcc': 'federal-communications-commission',
    'ferc': 'federal-energy-regulatory-commission',
    'noaa': 'national-oceanic-and-atmospheric-administration',
    'fws': 'fish-and-wildlife-service',
    'fsis': 'food-safety-and-inspection-service',
    'fdic': 'federal-deposit-insurance-corporation',
    'fta': 'federal-transit-administration',
    'fec_mur': 'federal-election-commission',
    'tsa_enforcement': 'transportation-security-administration',
    'ed_clery': 'office-of-postsecondary-education',
    'fns_fad': 'food-and-nutrition-service',
    'doj_press_releases': 'justice-department',
    'ussc': 'united-states-sentencing-commission',
}
REG_ROLE = {'doj_press_releases': 'prosecuting', 'ussc': 'data_publisher'}
REG_NONE = {
    'finra': 'self-regulatory organization, not a federal agency (not in the agency table)',
    'fjc_criminal': 'Federal Judicial Center bulk file of court cases; not an enforcer and not an agency in the table',
    'fjc_civil': 'Federal Judicial Center bulk file of court cases; not an enforcer and not an agency in the table',
    'courtlistener_bulk': 'court dockets, no single agency',
    'courtlistener_recap': 'court filings, no single agency',
    'pacer_wy': 'court dockets, no single agency',
    'caselaw': 'court opinions, no single agency',
    'caselaw2': 'court opinions, no single agency',
    'caselaw_key': 'court opinions, no single agency',
}
ACTION = {
    'EPA': 'environmental-protection-agency',
    'MSHA': 'mine-safety-and-health-administration',
    'DOL WHD': 'wage-and-hour-division',
    'FDA classifications': 'food-and-drug-administration',
    'FDA import refusals': 'food-and-drug-administration',
    'DOL OSHA': 'occupational-safety-and-health-administration',
    'FDA compliance actions': 'food-and-drug-administration',
    'FDA citations': 'food-and-drug-administration',
    'USCG': 'coast-guard',
    'FRA': 'federal-railroad-administration',
    'FMCSA': 'federal-motor-carrier-safety-administration',
    'CPSC': 'consumer-product-safety-commission',
    'FSIS': 'food-safety-and-inspection-service',
    'FDIC': 'federal-deposit-insurance-corporation',
    'SEC': 'securities-and-exchange-commission',
    'PHMSA': 'pipeline-and-hazardous-materials-safety-administration',
    'FEC': 'federal-election-commission',
    'occ': 'comptroller-of-the-currency',
    'NOAA': 'national-oceanic-and-atmospheric-administration',
    'frb': 'federal-reserve-system',
    'cftc': 'commodity-futures-trading-commission',
    'FTC': 'federal-trade-commission',
    'USDA APHIS': 'animal-and-plant-health-inspection-service',
    'BIS': 'industry-and-security-bureau',
    'OFAC': 'foreign-assets-control-office',
    'TSA': 'transportation-security-administration',
    'cfpb': 'consumer-financial-protection-bureau',
    'NRC': 'nuclear-regulatory-commission',
    'FCC': 'federal-communications-commission',
    'FERC': 'federal-energy-regulatory-commission',
    'ED': 'office-of-postsecondary-education',
    'fincen': 'financial-crimes-enforcement-network',
    'NHTSA': 'national-highway-traffic-safety-administration',
}
DOC = {
    'FBI': ('federal-bureau-of-investigation', 'agency'),
    'ATF': ('alcohol-tobacco-firearms-and-explosives-bureau', 'agency'),
    'DEA': ('drug-enforcement-administration', 'agency'),
    'HSI': ('u-s-immigration-and-customs-enforcement', 'agency'),
    'ICE': ('u-s-immigration-and-customs-enforcement', 'agency'),
    'ICE-ERO': ('u-s-immigration-and-customs-enforcement', 'agency'),
    'IRS-CI': ('internal-revenue-service', 'agency'),
    'IRS': ('internal-revenue-service', 'agency'),
    'USPIS': ('postal-inspection-service', 'agency'),
    'USMS': ('united-states-marshals-service', 'agency'),
    'CBP': ('u-s-customs-and-border-protection', 'agency'),
    'USSS': ('secret-service', 'agency'),
    'DHS': ('homeland-security-department', 'department'),
    'DCIS': ('defense-department', 'department'),
    'HHS-OIG': ('office-of-inspector-general-health-care', 'agency'),
    'DOL-OIG': ('labor-department', 'department'),
    'BIA': ('indian-affairs-bureau', 'agency'),
    'SSA-OIG': ('social-security-administration', 'department'),
    'DSS': ('state-department', 'department'),
    'FDA-OCI': ('food-and-drug-administration', 'agency'),
    'USPS-OIG': ('postal-service', 'department'),
    'SEC': ('securities-and-exchange-commission', 'agency'),
    'VA-OIG': ('veterans-affairs-department', 'department'),
    'FDA': ('food-and-drug-administration', 'agency'),
    'NCIS': ('navy-department', 'department'),
    'TIGTA': ('treasury-department', 'department'),
    'ARMY-CID': ('army-department', 'department'),
    'SBA-OIG': ('small-business-administration', 'department'),
    'EPA': ('environmental-protection-agency', 'agency'),
    'USDA-OIG': ('inspector-general-office-agriculture-department', 'agency'),
    'HUD-OIG': ('office-of-inspector-general-housing-and-urban-development', 'agency'),
    'FWS-OLE': ('fish-and-wildlife-service', 'agency'),
    'CGIS': ('coast-guard', 'agency'),
    'FDIC-OIG': ('federal-deposit-insurance-corporation', 'department'),
    'USCG': ('coast-guard', 'agency'),
    'BIS-OEE': ('industry-and-security-bureau', 'agency'),
    'DOT-OIG': ('transportation-department', 'department'),
    'AFOSI': ('air-force-department', 'department'),
    'EPA-CID': ('environmental-protection-agency', 'agency'),
    'DHS-OIG': ('homeland-security-department', 'department'),
    'EBSA': ('employee-benefits-security-administration', 'agency'),
    'USFS': ('forest-service', 'agency'),
    'ED-OIG': ('education-department', 'department'),
    'TSA': ('transportation-security-administration', 'agency'),
    'OPM-OIG': ('personnel-management-office', 'department'),
    'NPS': ('national-park-service', 'agency'),
    'DOL-OLMS': ('labor-management-standards-office', 'agency'),
    'FPS': ('homeland-security-department', 'department'),
    'BLM': ('land-management-bureau', 'agency'),
    'DOE-OIG': ('energy-department', 'department'),
    'FAA': ('federal-aviation-administration', 'agency'),
    'CFTC': ('commodity-futures-trading-commission', 'agency'),
    'USPP': ('national-park-service', 'agency'),
    'FAMS': ('transportation-security-administration', 'agency'),
    'DOI-OIG': ('interior-department', 'department'),
    'NOAA': ('national-oceanic-and-atmospheric-administration', 'agency'),
    'VA-POLICE': ('veterans-affairs-department', 'department'),
    'DOL-WHD': ('wage-and-hour-division', 'agency'),
    'NOAA-OLE': ('national-oceanic-and-atmospheric-administration', 'agency'),
    'TREAS-OFAC': ('foreign-assets-control-office', 'agency'),
    'NHTSA': ('national-highway-traffic-safety-administration', 'agency'),
    'EPA-OIG': ('environmental-protection-agency', 'department'),
    'OSHA': ('occupational-safety-and-health-administration', 'agency'),
    'FINCEN': ('financial-crimes-enforcement-network', 'agency'),
    'MSHA': ('mine-safety-and-health-administration', 'agency'),
    'PHMSA': ('pipeline-and-hazardous-materials-safety-administration', 'agency'),
    'RRB-OIG': ('railroad-retirement-board', 'department'),
    'USDA-APHIS': ('animal-and-plant-health-inspection-service', 'agency'),
    'NRC': ('nuclear-regulatory-commission', 'agency'),
    'FMCSA': ('federal-motor-carrier-safety-administration', 'agency'),
    'USDA-FSIS': ('food-safety-and-inspection-service', 'agency'),
    'FCC': ('federal-communications-commission', 'agency'),
}
NOT_AGENCY = {'STATE_LOCAL': 'state or local agency', 'OIG-OTHER': 'an inspector general office not named by the source'}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--db', default=build_helpers.WORK_DB)
    a = ap.parse_args()
    build_helpers.guard()
    c = build_helpers.connect(a.db)
    from us.build import reference_columns
    have = {r[0] for r in c.execute('select view_name from duckdb_views() where not internal')}
    missing = [t for t in reference_columns.PASS_THROUGH if t not in have]
    if missing:
        for t in missing:
            c.execute(f'create view {t} as select * from {reference.ALIAS}.{t}')
        c.commit()
    ids = {r[0] for r in c.execute(f'select agency_id from {reference.ALIAS}.agencies')}
    for d in (REG, ACTION):
        bad = {v for v in d.values() if v not in ids}
        assert not bad, bad
    assert not {v[0] for v in DOC.values()} - ids, {v[0] for v in DOC.values()} - ids
    cols = [r[1] for r in c.execute('pragma table_info(source_register)')]
    if 'agency_id' not in cols:
        c.execute('alter table source_register add column agency_id text')
        c.execute('alter table source_register add column agency_id_role text')
    unm = []
    for sid, in c.execute('select source_id from source_register').fetchall():
        if sid in REG:
            c.execute('update source_register set agency_id=?, agency_id_role=? where source_id=?', (REG[sid], REG_ROLE.get(sid, 'enforcing'), sid))
        elif sid in REG_NONE:
            c.execute('update source_register set agency_id=NULL, agency_id_role=NULL where source_id=?', (sid,))
        else:
            unm.append(('source_register.source_id', sid, ''))
    c.commit()
    cols = [r[1] for r in c.execute('pragma table_info(agency_action)')]
    if 'agency_id' not in cols:
        c.execute('alter table agency_action add column agency_id text')
        c.commit()
    c.execute('drop table if exists temp.agency_map')
    c.execute('create temp table agency_map(source_label text primary key, agency_id text)')
    c.executemany('insert into agency_map values (?,?)', list(ACTION.items()))
    lo, hi = c.execute('select min(rowid), max(rowid) from agency_action').fetchone()
    n = build_helpers.batched(c, 'update agency_action set agency_id=(select m.agency_id from temp.agency_map m where m.source_label=agency_action.source_label) where rowid between {a} and {b}', lo, hi, 500000, 'agency_action')
    for ag, cnt in c.execute('select source_label, count(*) from agency_action where agency_id is null group by 1'):
        unm.append(('agency_action.source_label', ag, cnt))
    import duckdb
    rel = connect_database().execute("select uuid, agencies from '%s' where agencies is not null and agencies <> ''" % REL).fetchall()
    c.execute('drop table if exists document_agency')
    c.execute('create table document_agency(document_id text, agency_id text, code text, level text, ord integer, primary key(document_id, code))')
    have = {r[0] for r in c.execute("select document_id from document where source='doj'")}
    rows, ncodes, unmapped_codes = ([], collections.Counter(), collections.Counter())
    for uuid, ag in rel:
        did = 'doj:' + uuid
        if did not in have:
            continue
        for i, code in enumerate(ag.split(';')):
            if code in DOC:
                rows.append((did, DOC[code][0], code, DOC[code][1], i + 1))
                ncodes[code] += 1
            else:
                unmapped_codes[code] += 1
    c.executemany('insert or ignore into document_agency values (?,?,?,?,?)', rows)
    cols = [r[1] for r in c.execute('pragma table_info(document)')]
    if 'agency_id' not in cols:
        c.execute('alter table document add column agency_id text')
    c.execute("update document set agency_id=NULL where source='doj'")
    c.execute("""update document set agency_id=(select min(agency_id) from document_agency da where da.document_id=document.document_id)
                 where source='doj' and (select count(distinct agency_id) from document_agency da where da.document_id=document.document_id)=1""")
    c.commit()
    for code, cnt in unmapped_codes.items():
        if code in NOT_AGENCY:
            continue
        unm.append(('document_agency.code', code, cnt))
    build_helpers.done(c)
    READ_PLAN.mkdir(parents=True, exist_ok=True)
    with atomic_open(READ_PLAN / 'unmapped_agency_values.csv', 'w', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(['where', 'value', 'rows'])
        w.writerows(unm)
    out = {
        'agency_action_updated': n,
        'unmapped_values': len(unm),
        'doc_agency_rows': len(rows),
        'not_agency_codes_skipped': {k: unmapped_codes[k] for k in NOT_AGENCY if unmapped_codes[k]},
        'docs_with_sole_agency': c.execute('select count(*) from document where agency_id is not null').fetchone()[0],
        'docs_with_any_agency': c.execute('select count(distinct document_id) from document_agency').fetchone()[0],
        'agency_action_null_agency_id': c.execute('select count(*) from agency_action where agency_id is null').fetchone()[0],
    }
    print(json.dumps(out, indent=1))
if __name__ == '__main__':
    require_working_root()
    main()
