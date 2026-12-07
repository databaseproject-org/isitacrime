"""Classify charge links by the detail supported by regulation and statute citations."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import require_working_root
import os
import sys
from us.build.loaders.enforcement import derived as D
from us.build.loaders.enforcement import link_rules as L

def main():
    con = D.connect(rules=True)
    n0 = con.execute('select count(*) filter (where link_level is null), count(*) filter (where cfr_section_id is not null and rule_version_id is null) from charges').fetchone()
    con.execute(f'update charges set link_level = ({L.AGENCY_LEVEL}), link_basis = ({L.AGENCY_BASIS}) where link_level is null')
    if 'ferc_cite_bases' in D.tables(con):
        for b, lb in (('tariff', 'tariff'), ('reliability_standard', 'reliability_standard'), ('other_text', 'other'), ('no_cite', 'other')):
            con.execute("update charges set link_basis = ? where link_level = 'none' and charge_id in (select charge_id from ferc_cite_bases where basis = ?)", [lb, b])
    con.execute("""update charges set link_basis = 'subject_line' where source_id = 'ed_clery' and charge_date_kind = 'list_year_end' and statute_id is not null
                   and link_basis = 'cite'""")
    D.log('link levels set', n0[0])
    con.execute('create or replace temp table rv as select rule_version_id, cfr_section_id, valid_from_date, valid_to_date from federal_rules.rule_versions')
    con.execute(f'update charges ch set rule_version_id = {L.VERSION.replace('from rule_versions v', 'from rv v')} where cfr_section_id is not null and rule_version_id is null and charge_date is not null')
    D.log('rule versions set (rows that had none)', n0[1])
    rows = [('charges.link_level', 'definition', 'level of the best link the charge carries. Order: CFR link first, then U.S.C. link, else none. Values: paragraph (a paragraph is carried in cfr_paragraph or statute_sub), section, part, act, none. A level names what the cite points at, including sections whose node is a stub or missing. Set by charge_link_levels.py'), ('charges.link_basis', 'definition', 'how the link was made: cite (the order or filing prints the cite); part_subpart_code, family_code, basis_code, act_column (a code or column in the source mapped by a table); subject_line (Clery list rows: the statute named from the list scope); reliability_standard, tariff (FERC, from ferc_cite_basis); permit; international_convention; other (keyword rule, no cite, or an unmapped code). Set by charge_link_levels.py')]
    for t, m, txt in rows:
        D.method_def(con, t, [(m, txt)])
    D.method_def(con, 'link_map:cfr_method', [(k, 'level=%s; basis=%s; %s' % v) for k, v in L.CFR.items()])
    D.method_def(con, 'link_map:statute_method', [(k, 'level=%s; basis=%s; %s' % v) for k, v in L.STAT.items()] + [('mine_act_section_to_usc:<result>', 'level=section; basis=cite; Mine Act section mapped to U.S.C.; any result suffix')])
    con.execute('checkpoint')
    for r in con.execute('select link_level, link_basis, count(*), count(rule_version_id) from charges group by all order by 3 desc').fetchall():
        print(r)
    print('null levels', con.execute('select count(*) from charges where link_level is null or link_basis is null').fetchone()[0])
if __name__ == '__main__':
    require_working_root()
    main()
