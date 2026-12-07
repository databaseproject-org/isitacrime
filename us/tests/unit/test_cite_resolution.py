"""Check cite resolution using example records or a supplied database."""


import os
from us.build.resources import connect
import sys
from pathlib import Path

RC_ROOT = Path(os.environ.get('RC_ROOT') or Path.cwd())
EF = Path(os.environ.get('RC_EF') or '/nonexistent/enforcement-loaders')
sys.path.insert(0, str(EF))
import cite_resolution as cr


class Skip(Exception):
    pass


def tree():

    t = cr.Tree.__new__(cr.Tree)
    t.cfr = {'us:cfr:16:310.3', 'us:cfr:17:15.01', 'us:cfr:17:240.10b-5', 'us:cfr:17:240.13a-1', 'us:cfr:17:242.102',
             'us:cfr:17:275.206(4)-8', 'us:cfr:17:240.13', 'us:cfr:33:151.2025', 'us:cfr:12:1024.15', 'us:cfr:12:1024.1',
             'us:cfr:31:530.101', 'us:cfr:31:530.809', 'us:cfr:46:164.018-1'}
    t.cfr_units = {'us:cfr:46:164:subpart:164.018': 'us:cfr:46:164', 'us:cfr:46:164': 'us:cfr:46',
                   'us:cfr:31:530:subpart:A': 'us:cfr:31:530', 'us:cfr:31:530:subpart:I': 'us:cfr:31:530', 'us:cfr:31:530': 'us:cfr:31'}
    t.parent = dict(t.cfr_units)
    t.parent.update({'us:cfr:31:530.101': 'us:cfr:31:530:subpart:A', 'us:cfr:31:530.809': 'us:cfr:31:530:subpart:I'})
    t.usc = {'28': {'1391': '1391'}, '15': {'1692l': '1692l', '1692': '1692', '8401': '8401', '8405': '8405', '6101': '6101', '8': '8'},
             '12': {'1831': '1831', '1831o': '1831o', '181': '181', '182': '182'}, '7': {'1': '1', '26': '26'}}
    t.parent.update({'us:usc:7:1': 'us:usc:7:ch:1', 'us:usc:7:26': 'us:usc:7:ch:1', 'us:usc:7:ch:1': 'us:usc:7',
                     'us:usc:12:181': 'us:usc:12:ch:2:subch:XII', 'us:usc:12:182': 'us:usc:12:ch:2:subch:XII',
                     'us:usc:12:ch:2:subch:XII': 'us:usc:12:ch:2', 'us:usc:12:ch:2': 'us:usc:12',
                     'us:usc:15:8401': 'us:usc:15:ch:110', 'us:usc:15:8405': 'us:usc:15:ch:110', 'us:usc:15:ch:110': 'us:usc:15',
                     'us:usc:15:6101': 'us:usc:15:ch:87', 'us:usc:15:8': 'us:usc:15:ch:1', 'us:usc:15:ch:87': 'us:usc:15', 'us:usc:15:ch:1': 'us:usc:15'})
    t.nodes_usc = {f'us:usc:{k}:{s}' for k, d in t.usc.items() for s in d.values()}
    return t


def test_cfr_lookalike_character():
    assert cr.correct_cfr(tree(), '16', '31O.3') == ('us:cfr:16:310.3', 'lookalike_character')
    assert cr.correct_cfr(tree(), '17', '15.0l') == ('us:cfr:17:15.01', 'lookalike_character')


def test_cfr_subpart_cited():
    assert cr.correct_cfr(tree(), '46', '164.018') == ('us:cfr:46:164:subpart:164.018', 'subpart_cited')


def test_cfr_sec_rule_part():
    assert cr.correct_cfr(tree(), '17', '275.10b-5') == ('us:cfr:17:240.10b-5', 'sec_rule_part')
    assert cr.correct_cfr(tree(), '17', '240.10(b)-5') == ('us:cfr:17:240.10b-5', 'sec_rule_part')
    assert cr.correct_cfr(tree(), '17', '240.10B-5') == ('us:cfr:17:240.10b-5', 'sec_rule_part')
    assert cr.correct_cfr(tree(), '17', '240.102') == ('us:cfr:17:242.102', 'sec_rule_part')
    assert cr.correct_cfr(tree(), '17', '240.206(4)-8') == ('us:cfr:17:275.206(4)-8', 'sec_rule_part')


def test_cfr_dash_dropped():
    assert cr.correct_cfr(tree(), '17', '240.13a1') == ('us:cfr:17:240.13a-1', 'dash_dropped')
    assert cr.correct_cfr(tree(), '17', '240.10b05') == ('us:cfr:17:240.10b-5', 'dash_dropped')


def test_cfr_letter_trimmed_not_in_sec_parts():
    assert cr.correct_cfr(tree(), '33', '151.2025A') == ('us:cfr:33:151.2025', 'letter_trimmed')
    assert cr.correct_cfr(tree(), '17', '240.13a') == (None, None)


def test_cfr_two_candidates_not_applied():
    assert cr.correct_cfr(tree(), '12', '1024.1S') == (None, None)


def test_cfr_span_to_unit():
    assert cr.correct_cfr(tree(), '31', '530.101-530.809') == ('us:cfr:31:530', 'span_to_unit')


def test_usc_lookalike():
    assert cr.correct_usc(tree(), '28', '139l') == ('us:usc:28:1391', 'lookalike_character')
    assert cr.correct_usc(tree(), '15', '16921') == ('us:usc:15:1692l', 'lookalike_character')
    assert cr.correct_usc(tree(), '12', '183l') == (None, None)


def test_usc_span_to_unit():
    assert cr.correct_usc(tree(), '7', '1-26') == ('us:usc:7:ch:1', 'span_to_unit')
    assert cr.correct_usc(tree(), '12', '181-82') == ('us:usc:12:ch:2:subch:XII', 'span_to_unit')
    assert cr.correct_usc(tree(), '15', '8401-05') == ('us:usc:15:ch:110', 'span_to_unit')
    assert cr.correct_usc(tree(), '15', '8-6101') == (None, None)


def test_raw_usc_section():
    assert cr.raw_usc_section('15 U.S.C. 1679-1679j') == '1679-1679j'
    assert cr.raw_usc_section('28 U.S.C. § 139l(b)') == '139l'
    assert cr.raw_usc_section('36:728.P') is None


DISPOSITION = """<uscDoc><note topic="enacting" id="x"><p>This title was enacted by <ref href="/us/pl/105/225/s1">Pub. L. 105-225, 1</ref>,
<date date="1998-08-12">Aug. 12, 1998</date>.</p></note>
<table><thead><tr><th><p><span style="font-variant:small-caps">Table Showing Disposition of All Sections of Former Title </span>36</p></th></tr>
</thead><tbody>
<tr><td><p>1, 1a, 2 (1st sentence words before 2d comma)</p></td><td><p>300101</p></td></tr>
<tr><td><p>10&#8211;12</p></td><td><p>Rep.</p></td></tr>
<tr><td><p>728 (1st, 2d sentences)</p></td><td><p>506</p></td></tr>
<tr><td><p>728 (3d, last sentences)</p></td><td><p>509</p></td></tr>
<tr><td><p>800</p></td><td><p>T. 10 &#167; 311</p></td></tr>
</tbody></table></uscDoc>"""


def test_usc_former_section_disposition():
    t = tree()
    t.usc['36'] = {'506': '506', '509': '509', '300101': '300101'}
    t.usc['10'] = {'311': '311'}
    t.nodes_usc |= {'us:usc:36:506', 'us:usc:36:509', 'us:usc:36:300101', 'us:usc:10:311'}
    h = cr.UscHistory()
    h.add_title('36', DISPOSITION)
    assert h.enacted['36'][0] == '1998-08-12'
    r = h.explain(t, 'us:usc:36:728', [2013], {'fjc_criminal'})
    assert (r['outcome'], r['rule'], r['successor_ids'], r['removed_on']) == ('renumbered', 'former_section_disposition', 'us:usc:36:506;us:usc:36:509', '1998-08-12')
    assert h.explain(t, 'us:usc:36:11', [1997], {'fjc_criminal'})['outcome'] == 'repealed'
    assert h.explain(t, 'us:usc:36:800', [1997], {'agency:ftc'})['successor_ids'] == 'us:usc:10:311'

    r = h.explain(t, 'us:usc:36:1a', [2021], {'agency:occ'})
    assert (r['outcome'], r['rule']) == ('not_found', 'former_number_cited_long_after')


def test_usc_not_found_reasons():
    h = cr.UscHistory()
    t = tree()
    assert h.explain(t, 'us:usc:15:0', [2020], {'agency:ftc'})['rule'] == 'not_a_section_number'
    assert h.explain(t, 'us:usc:99:42', [], {'fjc_criminal'})['rule'] == 'not_a_code_title'
    assert h.explain(t, 'fictional:example-code:1', [], {'court_records'})['outcome'] == 'outside_rules'
    assert h.explain(t, 'us:usc:12:183l', [2015], {'agency:fdic_orders'})['rule'] == 'lookalike_ambiguous'
    assert h.explain(t, 'us:usc:15:621', [2020], {'agency:ftc'})['rule'] == 'no_section_or_placeholder'


def test_heading_generic_words():
    assert set(cr._norm_heading('§ 1.1 Scope, purpose, and effective date.').split()) <= cr.GENERIC_HEADING_WORDS
    assert not set(cr._norm_heading('§ 203.6 Enforcement.').split()) <= cr.GENERIC_HEADING_WORDS


def test_database_every_cited_id_explained():


    enf, rules = os.environ.get('RC_ENFORCEMENT_DB'), os.environ.get('RC_RULES_DB')
    if not (enf and rules and os.path.exists(enf) and os.path.exists(rules)):
        raise Skip('set RC_ENFORCEMENT_DB and RC_RULES_DB to built files')
    import duckdb
    c = connect(enf, read_only=True)
    if not c.execute("select count(*) from duckdb_tables() where table_name = 'cited_ids_not_in_rules'").fetchone()[0]:
        raise Skip('supply an enforcement database with unresolved citation records')
    c.execute(f"attach '{rules}' as federal_rules (read_only)")
    n = c.execute("""select count(*) from charges where cfr_section_id <> '' and cfr_section_id not in (select id from federal_rules.nodes)
                     and cfr_section_id not in (select cited_id from cited_ids_not_in_rules)""").fetchone()[0]
    assert n == 0, f'{n} charge rows cite a CFR id that is neither a node nor explained'
    n = c.execute("""select count(*) from charges c join statute_id_respellings m on m.printed_statute_id = c.statute_id
                     where m.statute_id not in (select id from federal_rules.nodes)
                       and m.statute_id not in (select cited_id from cited_ids_not_in_rules)""").fetchone()[0]
    assert n == 0, f'{n} charge rows cite a statute id that is neither a node nor explained'
    bad = c.execute("""select count(*) from cited_ids_not_in_rules where outcome not in ('removed', 'moved', 'renumbered', 'repealed', 'not_found',
                       'outside_rules') or rule is null or reason is null""").fetchone()[0]
    assert bad == 0, f'{bad} rows of cited_ids_not_in_rules lack an outcome, rule or reason'
    assert c.execute("select count(*) from table_sources where table_name = 'cited_ids_not_in_rules'").fetchone()[0] == 1
