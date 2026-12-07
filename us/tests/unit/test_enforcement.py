"""Check enforcement using example records or a supplied database."""

import os
from us.build.resources import connect
import sys
from pathlib import Path

RC_ROOT = Path(os.environ.get('RC_ROOT') or Path.cwd())
EF = Path(os.environ.get('RC_EF') or '/nonexistent/enforcement-loaders')
sys.path.insert(0, str(EF))
import lib

V = ' v. '


class Skip(Exception):
    pass


def test_dockets():
    assert lib.docket_parse('1:14-cr-00069') == ('1', 2014, 'cr', 69)
    assert lib.docket_parse('14-cr-69') == (None, 2014, 'cr', 69)
    assert lib.docket_parse('CR-14-00583') == (None, 2014, 'cr', 583)
    assert lib.docket_parse('1:2014-cr-00069') == ('1', 2014, 'cr', 69)
    assert lib.docket_parse('2:13-cv-02299') == ('2', 2013, 'cv', 2299)
    assert lib.docket_parse('3:25-cr-00474-ABC') == ('3', 2025, 'cr', 474)
    assert lib.docket_parse('Case 3:17-cv-00026-SDD-RLB') is None
    assert lib.docket_parse('3:17-cv-00026') == ('3', 2017, 'cv', 26)


def test_docket_two_digit_future_year_refused():
    assert lib.docket_parse('49-cr-1') is None
    assert lib.docket_parse('50-cr-1') == (None, 1950, 'cr', 1)


def test_respondent_is_individual():
    want = {
        'Republic of Lorvek' + V + 'Rellan Vosk': 'unknown',
        'Republic of Lorvek' + V + 'Duvren Sprocket Works Inc.': 'no',
        'Lirven Twell': 'unknown',
        'Fenrik Dravel': 'unknown',
        'Veskar, Lomi': 'yes',
        'Tarniv, Nella': 'yes',
        'Rimvo Q. Caldren': 'yes',
        'Mr. Linden Rookwell': 'yes',
        'Lerfen Orvik d/b/a Zovren Kilns': 'unknown',
        'Pelrin, Navo d/b/a Embriv Tools': 'yes',
        'Qorvix, LLC': 'no',
        'Taren Vols; Ravnov Sprockets, LLC.': 'unknown',
        'Trelvon Gears Inc d/b/a Vernix Copper Works': 'no',
        'Volnix Ridge Alloy Works Inc': 'no',
        'Frevak Hinges Inc': 'no',
        'Lyrvek Fasteners Inc': 'no',
        "Zelvo's Bolts Inc": 'no',
        "Mavren's Presses": 'unknown',
        'Velnox Co': 'no',
        'State of Veylor': 'no',
        'University of Talvorn': 'no',
        'Krelvin Mospar': 'unknown',
        '': 'unknown',
    }
    got = {n: lib.respondent_is_individual(n) for n in want}
    bad = {n: (got[n], w) for n, w in want.items() if got[n] != w}
    assert not bad, bad


def test_org_name_ok_never_passes_a_caption_or_surname_institution():
    assert lib.org_name_ok('Republic of Lorvek' + V + 'Rellan Vosk') is False
    assert lib.org_name_ok('Lirven Church') is False


from us.build.lib import ENFORCEMENT_DB, RULES_DB


def _ref():
    if not RULES_DB.exists():
        raise Skip('no rules database')
    if not hasattr(_ref, 'r'):
        _ref.r = lib.Ref()
    return _ref.r


def test_statute_paragraph_only_node_is_the_section():


    import duckdb
    con = connect(str(RULES_DB), read_only=True)
    folded = con.execute("select count(*) from nodes where id = 'us:usc:5:1007'").fetchone()[0] > 0
    if folded:
        assert _ref().statute('5', '1007') == ('us:usc:5:1007', None, 'exact')
        assert _ref().statute('5', '1007(b)') == ('us:usc:5:1007', '(b)', 'exact')
    else:
        assert _ref().statute('5', '1007') == ('us:usc:5:1007(b)', None, 'paragraph_only_in_store')
        assert _ref().statute('5', '1007(b)') == ('us:usc:5:1007(b)', '(b)', 'paragraph_only_in_store')


def test_prohibition_matcher_ignores_rows_counted_only_after_triage():

    raise Skip('the legacy prohibitions table is outside the release')
    pid, m, _ = _ref().prohibition('us:cfr:10:501.123', None)
    assert (pid, m) == (None, 'no_prohibition_in_store'), (pid, m)


def _found():
    if not ENFORCEMENT_DB.exists():
        raise Skip('no enforcement database')
    sys.path.insert(0, str(EF))
    import duck
    return connect(ENFORCEMENT_DB, read_only=True)


def test_count_group_keeps_defendants_and_cfr_sections_apart():
    c = _found()
    cols = {r[1] for r in c.execute('pragma table_info(charges)')}
    assert 'offense_group_id' in cols, 'The enforcement database is missing offense groups'
    two_parties = c.execute('select count(*) from (select count_group_id from charges where count_group_id is not null '
                            'group by count_group_id having count(distinct party_key) > 1)').fetchone()[0]
    two_rules = c.execute('select count(*) from (select count_group_id from charges where count_group_id is not null '
                          'group by count_group_id having count(distinct cfr_section_id) > 1)').fetchone()[0]
    assert (two_parties, two_rules) == (0, 0), (two_parties, two_rules)


def test_respondent_flag_present():
    c = _found()
    t = {r[1]: r[2] for r in c.execute('pragma table_info(agency_actions)')}
    assert t.get('is_respondent_individual') == 'BOOLEAN', t.get('is_respondent_individual')


def test_published_shape():

    c = _found()
    tables = {r[0] for r in c.execute("select table_name from duckdb_tables() where database_name = current_database()").fetchall()}
    assert {'charges', 'agency_actions', 'cases', 'documents', 'entities', 'enforcement_tier_rules', 'loads', 'table_sources',
            'column_sources', 'reads', 'opinions', 'opinion_links', 'statute_caseloads'} <= tables, tables
    id_changes = c.execute("select old_id, new_id from id_changes limit 1").fetchone()
    assert id_changes and all(id_changes)
    assert not {'charge', 'agency_action', 'case_index', 'tier_rule'} & tables
    cols = {r[1] for r in c.execute('pragma table_info(agency_actions)')}
    assert not {'tier', 'tier_rule_no', 'action_kind', 'source_label'} & cols
    n, tiered = c.execute('select (select count(*) from agency_actions), count(*) filter (where enforcement_tier is not null) from tiered_agency_actions').fetchone()
    assert n == tiered, (n, tiered)

    missing = c.execute("select count(*) from duckdb_tables() t where database_name = current_database() and table_name not in "
                        "('build_log', 'database_notes', 'loads', 'table_sources', 'column_sources', 'reads') and table_name not in "
                        "(select table_name from table_sources)").fetchone()[0]
    assert missing == 0, missing


def test_tier_paths_read_every_own_paragraph():


    sys.path.insert(0, str(EF))
    import penalty_links as pl

    def paths(cite, section, paragraphs):
        return sorted(pl.tier_paths(cite, section, paragraphs))

    assert paths('21 U.S.C. 843(d)(2)', '21 U.S.C. 843', ['(d)(2)', 'applied to (a)(6) and (a)(7)']) == [('a', '6'), ('a', '7'), ('d', '2')]
    assert paths('21 U.S.C. 843(a)(2) clause 2', '21 U.S.C. 843',
                 ['(a)(2) (use for the purpose of acquiring or obtaining); punished by (d)(1)']) == [('a', '2'), ('d', '1')]

    assert ('b',) in pl.tier_paths('18 U.S.C. 1791(a)', '18 U.S.C. 1791', ['(a)(1)', '(a)(2); punishment in (b)(1)-(5)'])

    assert paths('21 U.S.C. 841(a)(1) clause 1', '21 U.S.C. 841', ['(a)(1)', '(a)(2)', '(b)(1)-(b)(5)']) == [('a', '1'), ('a', '2'), ('b',)]
    assert paths('18 U.S.C. 2291(d)', '18 U.S.C. 2291', ['(d)', 'applied to (a)(1) through (a)(9)']) == [('a',), ('d',)]
    assert pl.labels('(a)(1) through (a)(9)') == ['a']

    assert paths('18 U.S.C. 844(a)(1) clause 1', '18 U.S.C. 844', ['844(a)(1)', 'as applied to 842(a)(1)', '842(a)(4)']) == [('a', '1')]
    assert paths('18 U.S.C. 844(a)(1) clause 1', '18 U.S.C. 844', ['844(a)(1)', 'incorporating 842(a)(1) and (a)(4); 844(k)', '(l)']) == [
        ('a', '1'), ('k',), ('l',)]
    assert paths('26 U.S.C. 7203 sentence 3', '26 U.S.C. 7203',
                 ['third sentence', 'applied to 26 U.S.C. 6050I(f)(1)(A)', '(B)', '(C) through 6050I(f)(2)']) == []

    assert paths('18 U.S.C. 924(c)(1)(A)', '18 U.S.C. 924', ['(c)(1)(A)', '(A)(i)', '(B)(ii)']) == [('c', '1', 'a')]
    assert paths('22 U.S.C. 2778(c)', '22 U.S.C. 2778', ['(c)', 'reaching the registration duties in (b)(1)(A)(i) and (ii)(I)']) == [
        ('b', '1', 'a', 'i'), ('c',)]

    assert paths('49 U.S.C. 46306(b)(2)', '49 U.S.C. 46306', ['(b)(2)', '(b)(9); penalties in (b)', '(c)(2)-(3)']) == [('b', '2'), ('b', '9'), ('c',)]

    assert pl.charge_path('(a)(1)') == ['a', '1'] and pl.charge_path('b1A') == ['b', '1', 'a']
