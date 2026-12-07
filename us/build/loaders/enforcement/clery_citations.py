"""Add campus safety citations that apply to the federal review list."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import require_working_root
import os
import sys
from us.build.loaders.enforcement import derived as D
TEXT = 'Clery Act program review: 34 CFR 668.46 named at section level from the scope of the FSA list (it covers only reviews focused entirely on the Clery Act). The determination text was not read, so the specific findings and sections are not known.'
SET = {
    'seq': '2',
    'statute_raw': 'null',
    'statute_id': 'null',
    'statute_sub': 'null',
    'statute_method': 'null',
    'cfr_raw': "'34 CFR 668.46'",
    'cfr_part': "'34 CFR Part 668'",
    'rule_node_id': "'us:cfr:34:668.46'",
    'cfr_paragraph': 'null',
    'cfr_method': "'list_scope'",
    'link_level': "'section'",
    'link_basis': "'other'",
    'charge_text': '$text',
}

def main():
    con = D.connect()
    cols = [c for c, in con.execute("select column_name from information_schema.columns where table_schema = 'main' and table_name = 'charge' order by ordinal_position").fetchall() if c != 'charge_id']
    sel = ', '.join((SET.get(c, f'b.{c}') for c in cols))
    n = con.execute(f"insert into charge ({', '.join(cols)})\n        select {sel} from charge b join agency_action a using (action_id)\n        where a.dataset like 'Clery Act reports by year%' and b.statute_raw = '20 U.S.C. 1092(f)'\n          and not exists (select 1 from charge x where x.action_id = b.action_id and x.cfr_raw = '34 CFR 668.46')\n        order by b.charge_id", {'text': TEXT}).fetchone()[0]
    acts = con.execute("select count(*) from agency_action where dataset like 'Clery Act reports by year%'").fetchone()[0]
    tot = con.execute("select count(*) from charge where source = 'agency:ed_clery'").fetchone()[0]
    con.execute('checkpoint')
    print({'list_rows': acts, 'charges_added': n, 'ed_clery_charges': tot})
if __name__ == '__main__':
    require_working_root()
    main()
