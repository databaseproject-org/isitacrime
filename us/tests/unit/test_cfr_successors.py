"""Check cfr successors using example records or a supplied database."""


import datetime
from us.build.resources import connect
import json
import os
import sys
import tempfile
from pathlib import Path

import duckdb

from us.build.lib import write_typed
from us.build.loaders import cfr_successors as loader

RC_ROOT = Path(os.environ.get('RC_ROOT') or Path.cwd())
SCRIPTS = Path(os.environ.get('RC_SUCCESSORS') or '/nonexistent/successor-tools')


class Skip(Exception):
    pass


def _parser():
    if not (SCRIPTS / 'fr_text_parse.py').exists():
        raise Skip(f'no component scripts at {SCRIPTS}')
    sys.path.insert(0, str(SCRIPTS))
    import fr_text_parse
    return fr_text_parse


def _stmts(text):
    rows, _ = _parser().parse_doc('test-doc', text)
    return [(r['statement_kind'], r['text_part'], json.loads(r['old_items']) if r['old_items'] else None,
             json.loads(r['new_items']) if isinstance(r.get('new_items'), str) else None) for r in rows]


def test_amendatory_redesignation_and_removal():
    text = ('SUPPLEMENTARY INFORMATION: background.\n\nList of Subjects in 30 CFR Part 75\n\n'
            '0 15. Remove Sec. 75.383.\n0 16. Sections 1.30 through 1.34 are redesignated as Sec. Sec. 1.35 through 1.39.\n'
            '0 17. Redesignate Sec. Sec. 52.870, 52.871, and 52.872 as Sec. Sec. 52.880, 52.881, and 52.882, respectively.\n'
            'Sec. 9.4 [Removed and Reserved]\n')
    got = _stmts(text)
    kinds = {(k, p) for k, p, _, _ in got}
    assert ('removed', 'amendatory text') in kinds
    rm = [o for k, _, o, _ in got if k == 'removed']
    assert any(x[0][0] == '75.383' for x in rm) and any(x[0][0] == '9.4' for x in rm)
    red = [(o, n) for k, _, o, n in got if k == 'redesignated']
    assert any(o[0][0] == '1.30' and o[0][2] == '1.34' and n[0][0] == '1.35' and n[0][2] == '1.39' for o, n in red)
    assert any([x[0] for x in o] == ['52.870', '52.871', '52.872'] and [x[0] for x in n] == ['52.880', '52.881', '52.882'] for o, n in red)


def test_distribution_table_direction():
    table = ('Table 2.--Distribution of Moved or Removed Sections\n'
             '------------------------------------------------------------------------\n'
             '           ETS or existing section                 Final rule section\n'
             '------------------------------------------------------------------------\n'
             '75.383(a)..................................  75.1505.\n'
             '75.383(c)..................................  DELETED.\n'
             '------------------------------------------------------------------------\n')
    rows, _ = _parser().parse_doc('test-doc', 'List of Subjects\n' + table)
    t = [r for r in rows if r['statement_kind'] == 'table']
    assert len(t) == 2 and all(r['table_direction'] == 'old_to_new' for r in t)
    moved = [r for r in t if not r['table_says_deleted']][0]
    assert json.loads(moved['old_items'])[0][:2] == ['75.383', '(a)'] and json.loads(moved['new_items'])[0][0] == '75.1505'
    assert [r for r in t if r['table_says_deleted']][0]['new_items'] == '[]'


def test_three_column_and_wrapped_tables():


    occ = ('Derivation Table\n\n    This table directs readers to the original provision upon which the\nrevised provision is based.\n\n'
           '------------------------------------------------------------------------\n'
           '        Revised provision         Original provision       Comments     \n'
           '------------------------------------------------------------------------\n'
           'Sec.  28.2......................  Sec.  20.2........  Modified.         \n'
           'Sec.  28.3......................  Secs.  20.3, 20.4.  Significant       \n'
           '                                                       change.          \n'
           '------------------------------------------------------------------------\n')
    fws = ('               Table 1--Redesignations for 50 CFR Part 21\n'
           '------------------------------------------------------------------------\n'
           '         Old subpart or section               New subpart or section\n'
           '------------------------------------------------------------------------\n'
           'Subpart A--Introduction................  Subpart A--Introduction and\n'
           '                                          General Requirements.\n'
           'Sec. 21.1 Purpose of regulations.....  Sec. 21.2 Purpose of this\n'
           '                                          part.\n'
           'Sec. 21.3 Definitions................  Sec. 21.6 Definitions.\n'
           '------------------------------------------------------------------------\n')
    for text, want in ((occ, {('20.2', '28.2'), ('20.3', '28.3'), ('20.4', '28.3')}), (fws, {('21.1', '21.2'), ('21.3', '21.6')})):
        rows, _ = _parser().parse_doc('test-doc', 'List of Subjects\n' + text)
        got = {(o[0], n[0]) for r in rows if r['statement_kind'] == 'table' for o in json.loads(r['old_items']) for n in json.loads(r['new_items'])}
        assert got == want, got


def test_reference_revision_table_is_no_map():
    text = ('0 c. In the redesignated sections listed in the first column of the following table, the reference in the second column is '
            'revised to read as shown in the third column:\n'
            '------------------------------------------------------------------------\n'
            '      Section                Old reference            New reference\n'
            '------------------------------------------------------------------------\n'
            '68.29..................  68.05-3..............  68.27\n'
            '------------------------------------------------------------------------\n')
    rows, _ = _parser().parse_doc('test-doc', 'List of Subjects\n' + text)
    assert not [r for r in rows if r['statement_kind'] == 'table']


def test_list_stops_at_its_clause():
    text = ('List of Subjects\n0 2. In 30 CFR part 250, subpart D, Sec. 250.417 is redesignated as Sec. 250.490, Sec. Sec. 250.400 through 250.416 '
            'are revised, and Sec. Sec. 250.417 through 250.428 are added.\n')
    red = [(o, n) for k, _, o, n in _stmts(text) if k == 'redesignated']
    assert [(x[0][0], [y[0] for y in n]) for x, n in [(o, n) for o, n in red]] == [('250.417', ['250.490'])]


def test_keyer_run1_failures():


    p = _parser()
    text = ('List of Subjects in 7 CFR Part 1944\n0 3. Paragraph (b)(3)(ii) of section 1944.181 is removed and reserved.\n'
            '0 4. Supplement No. 2 to Part 746 is removed and reserved.\n'
            '0 5. Effective April 14, 2025, remove Sec. 90.205.\n'
            'Title 22--Foreign Relations\nPART 226--[REMOVED]\n0 1. Remove part 226.\n'
            'Title 15--Commerce and Foreign Trade\n0 2. Remove and reserve part 14.\n')
    rows, _ = p.parse_doc('test-doc', text)
    rm = [(json.loads(r['old_items'])[0][0], r.get('stated_effective')) for r in rows if r['statement_kind'] == 'removed']
    assert ('1944.181', None) not in rm and ('90.205', 'April 14, 2025') in rm
    parts = {(json.loads(r['old_items'])[0][0], r['context_title']) for r in rows if r['statement_kind'] == 'part_removed'}
    assert ('746', 15) not in {(a, b) for a, b in parts} and not any(a == '746' for a, _ in parts)
    assert ('226', 22) in parts and ('14', 15) in parts


def test_wrapped_table_rows_merge():

    text = ('Table 1--Derivation of part 5001\n'
            '------------------------------------------------------------------------\n'
            '         New section                        Source (old section)\n'
            '------------------------------------------------------------------------\n'
            'Sec.   5001.521 Loss calculations and    CF: Sec.   3575.34 Terms of\n'
            ' payment.                                 loan repayment; Sec.   3575.94\n'
            '                                          Determination of loss.\n'
            'Sec.   5001.517 Liquidation...........  CF: Sec.   3575.81 Liquidation.\n'
            '------------------------------------------------------------------------\n')
    rows, _ = _parser().parse_doc('test-doc', 'List of Subjects\n' + text)
    got = {(o[0], n[0]) for r in rows if r['statement_kind'] == 'table' for o in json.loads(r['old_items']) for n in json.loads(r['new_items'])}
    assert ('3575.94', '5001.521') in got and ('3575.81', '5001.517') in got, got


def test_keyer_run2_failures():


    p = _parser()
    table = ('X. Derivation Table\n'
             '------------------------------------------------------------------------\n'
             '      Revised provision          Original provision        Comments\n'
             '------------------------------------------------------------------------\n'
             '303.44(a).....................  303.6(f)(1)..........  Revised.\n'
             '(c)...........................  303.6(f)(2)..........  Revised.\n'
             '------------------------------------------------------------------------\n')
    rows, _ = p.parse_doc('test-doc', 'List of Subjects\n' + table)
    got = {(o[0] + (o[1] or ''), n[0] + (n[1] or '')) for r in rows if r['statement_kind'] == 'table'
           for o in json.loads(r['old_items']) for n in json.loads(r['new_items'])}
    assert got == {('303.6(f)(1)', '303.44(a)'), ('303.6(f)(2)', '303.44(c)')}, got
    text = ('This rule moves the definition of ``crude oil,\'\' which previously appeared in Sec. 754.2(a) of the EAR, to Sec. 772.1. '
            'The definitions for berm and mobile equipment have been moved to Sec. 56.2. Accordingly, Sec. 56.9000 has now been deleted.\n'
            'List of Subjects\n0 4. The authority citations following Sec. Sec. 270.17a-8 and 270.17d-1 are removed.\n')
    got = _stmts(text)
    moved = {(o[0][0], n[0][0]) for k, _, o, n in got if k == 'moved'}
    assert moved == {('754.2', '772.1'), ('56.9000', '56.2')}, moved
    assert not [o for k, _, o, _ in got if k == 'removed' and o[0][0] == '270.17a-8']


def test_keyer_run3_failures():


    p = _parser()
    text = ('We have recodified Sec. 405.2180, Sec. 405.2181, and Sec. 405.2182 as Sec. 488.604, Sec. 488.606, and Sec. 488.608. '
            'This final rule relocates the restrictions of Sec. 746.5(a)(1)(ii) to Sec. 746.8(a)(5). '
            'The changes include consolidation of requirements for reporting violations into a new section at DFARS 203.070. '
            'This results in elimination of DFARS sections 203.103 and 203.104-10.\n'
            'List of Subjects\n37. The cited sections of part 173 listed in Column 1 of the following table are amended by removing the existing '
            'reference, listed in Column 2, and adding in its place the new reference listed in Column 3.\n'
            '------------------------------------------------------------------------\n'
            '     Column 1, cite          Column 2, existing reference     Column 3, new reference\n'
            '------------------------------------------------------------------------\n'
            '173.063(a)..............  171.035..............  170.170 and 171.050\n'
            '------------------------------------------------------------------------\n')
    rows, _ = p.parse_doc('test-doc', text)
    pairs = {(o[0], n[0]) for r in rows if r['statement_kind'] in ('redesignated', 'moved')
             for o, n in zip(json.loads(r['old_items']), json.loads(r['new_items']))}
    assert {('405.2180', '488.604'), ('405.2182', '488.608'), ('746.5', '746.8')} <= pairs, pairs
    words = {it[0] for r in rows if r['statement_kind'] == 'move_words' for it in json.loads(r['old_items'])}
    assert {'203.104-10', '171.035'} <= words, words
    assert not [r for r in rows if r['statement_kind'] == 'table']


def test_preamble_reference_change_is_no_move():
    text = ('FDA redesignated the cross-reference previously provided in Sec. 640.72(a)(2) from Sec. 640.63 to Sec. 630.10.\n'
            'The reorganization moved the requirements for identification numbers from Sec. 262.12 to Sec. 262.18.\n\nList of Subjects\n')
    moved = [(o, n) for k, _, o, n in _stmts(text) if k == 'moved']
    assert [(o[0][0], n[0][0]) for o, n in moved] == [('262.12', '262.18')]


def test_section_numbers_with_parentheses():
    p = _parser()
    import re
    assert re.match(p.SECX, '1.1092(c)-2').group(0) == '1.1092(c)-2'
    assert re.match(p.SECX, '1.401(a)(4)-1').group(0) == '1.401(a)(4)-1'
    assert re.match(p.SECX, '75.383(a) to').group(0) == '75.383'


def test_loader_checks():
    rows = [dict(cfr_successor_id=1, old_cfr_section_id='us:cfr:30:75.383', successor_status='named', new_cfr_section_id='us:cfr:30:75.1505'),
            dict(cfr_successor_id=2, old_cfr_section_id='us:cfr:30:75.383', successor_status='no successor found', new_cfr_section_id='us:cfr:30:75.1'),
            dict(cfr_successor_id=3, old_cfr_section_id='us:cfr:14:13.21 through 13.29', successor_status='not stated', new_cfr_section_id=None)]
    cur = [dict(cfr_successor_id=1, current_cfr_section_id='us:cfr:30:75.1505', chain_outcome='current successor'),
           dict(cfr_successor_id=9, current_cfr_section_id=None, chain_outcome='current successor')]
    bad = {b[0] for b in loader.check(rows, cur)}
    assert 'successor named only on named rows' in bad and 'old_cfr_section_id' in bad
    assert 'current id only on a current successor' in bad and 'cfr_successor_id not a row' in bad and 'rows that start no chain' in bad
    assert not loader.check(rows[:1], cur[:1])

    mr = [dict(rows[0], provenance_kind='model read', read_id='cited-removals-read-2026-11-20'),
          dict(rows[0], cfr_successor_id=4, provenance_kind='model read', read_id=None),
          dict(rows[0], cfr_successor_id=5, provenance_kind='official source + script', read_id='cited-removals-read-2026-11-20')]
    cur2 = cur[:1] + [dict(cur[0], cfr_successor_id=4), dict(cur[0], cfr_successor_id=5)]
    bad = [b for b in loader.check(mr, cur2) if b[0].startswith('provenance_kind')]
    assert [b[1] for b in bad] == [4, 5]


def test_relabel_and_load_filter():


    from us.build.lib import CHAIN_OUTCOMES, SUCCESSOR_LOAD_STATUSES, SUCCESSOR_STATUSES
    assert 'no successor found' in SUCCESSOR_STATUSES and 'no successor found' in CHAIN_OUTCOMES
    assert not [x for x in SUCCESSOR_STATUSES + CHAIN_OUTCOMES if 'removed' in x]
    assert SUCCESSOR_LOAD_STATUSES == ('named',)
    src = Path(loader.__file__).read_text(encoding='utf-8')
    assert "'removed, no successor'" not in src and '--statuses' in src


def test_write_typed_date():
    with tempfile.TemporaryDirectory(dir=os.environ.get('TMPDIR')) as d:
        f = Path(d) / 'cfr_section_current_successors.parquet'
        write_typed([dict(cfr_successor_id=1, current_cfr_section_id='us:cfr:30:75.1505',
                          chain_outcome='current successor', chain_cfr_section_ids=['us:cfr:30:75.383', 'us:cfr:30:75.1505'], n_changes=1,
                          last_change_date='2006-12-08')], 'cfr_section_current_successors', f)
        t, v = connect().execute(f"select typeof(last_change_date), last_change_date from read_parquet('{f}')").fetchone()
        assert t == 'DATE' and v == datetime.date(2006, 12, 8)


def _db():
    p = os.environ.get('RC_RULES_DB')
    if not p or not os.path.exists(p):
        raise Skip('RC_RULES_DB not set to a copy')
    con = connect(p, read_only=True)
    if not con.execute("select count(*) from information_schema.tables where table_name = 'cfr_section_successors'").fetchone()[0]:
        raise Skip('supply a rules database with CFR successors')
    return con


def test_db_current_successors_are_in_force():
    con = _db()
    n = con.execute("""select count(*) from cfr_section_current_successors c where c.current_cfr_section_id is not null and not exists (
                         select 1 from nodes n where n.id = c.current_cfr_section_id and (coalesce(trim(n.text), '') <> '' or exists (
                           select 1 from nodes p where p.parent = n.id and p.kind = 'paragraph' and coalesce(trim(p.text), '') <> '')))""").fetchone()[0]
    assert n == 0, f'{n} current successors are not sections in force'
    n = con.execute("""select count(*) from cfr_section_successors s where change_fr_document_id is not null
                       and change_fr_document_id not in (select fr_document_id from fr_documents)""").fetchone()[0]
    assert n == 0, f'{n} change documents are not in fr_documents'


def test_db_known_cases():
    con = _db()

    def cur(old):
        return {r[0] for r in con.execute('select c.current_cfr_section_id from cfr_section_current_successors c join cfr_section_successors s '
                                          'using (cfr_successor_id) where s.old_cfr_section_id = ? and c.current_cfr_section_id is not null',
                                          [old]).fetchall()}
    assert 'us:cfr:31:1010.100' in cur('us:cfr:31:103.11')
    assert {'us:cfr:30:75.1504', 'us:cfr:30:75.1505'} <= cur('us:cfr:30:75.383')
    assert 'us:cfr:6:139.25' in cur('us:cfr:41:102-74.380')
