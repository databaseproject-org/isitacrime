"""Check reach review using example records or a supplied database."""


import sys
from us.build.resources import connect
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))


class Skip(Exception):
    pass


def _db():
    import duckdb
    from us.build.lib import RULES_DB
    con = connect(str(RULES_DB), read_only=True)
    if not con.execute("select count(*) from duckdb_tables() where table_name = 'reach_routes'").fetchone()[0] or \
            not con.execute("select count(*) from reach_routes where route = 'document_limit'").fetchone()[0]:
        raise Skip('the supplied rules database lacks this feature (no document_limit routes)')
    return con


def _status(con, sec, st):
    r = con.execute("""select case when bool_or(reach_status = 'settled') then 'settled' when bool_or(reach_status = 'unsettled') then 'unsettled'
                       else 'excluded' end, string_agg(distinct reach_basis, '; ') from regulation_reaches
                       where cfr_section_id = ? and statute_id = ? and role = 'conduct'""", [sec, st]).fetchone()
    return r if r and r[0] is not None and r[1] is not None else ('none', '')


def test_reach_sql_has_the_review_rules():
    from us.build.views import PRECISION_STANDINS, REACH_SQL
    q = REACH_SQL.format(unit='left join u on false', routes='reach_routes', terms='reach_subject_terms', r150_exempt='false', noduty="(select null::varchar cfr_section_id, null::varchar duty_label where false)", duty_all="(select null::varchar cfr_section_id, null::varchar duty_label where false)", unit_targets='(select null::varchar target_id where false)', **PRECISION_STANDINS)
    assert chr(8) not in q, 'a backspace in REACH_SQL (a word boundary written with one backslash in the plain string)'
    for s in ("route = 'document_limit'", 'doc_unshown', "'document duty not shown'", 'own_words', "split_part(quote, ' :: ', 1)"):
        assert s in q, s


def test_r135d_own_words_not_grant_heading():
    con = _db()
    assert _status(con, 'us:cfr:14:91.223', 'us:usc:49:46312')[0] != 'settled'
    assert con.execute("select count(*) from regulation_reaches where statute_id = 'us:usc:49:46312' and reach_status = 'settled' and role = 'conduct'").fetchone()[0] > 0


def test_document_limit_privacy_act_and_7203():
    con = _db()
    st, basis = _status(con, 'us:cfr:45:2106.5', 'us:usc:5:552a')
    assert st == 'unsettled' and 'document duty not shown' in basis, (st, basis)
    st, basis = _status(con, 'us:cfr:26:1.362-1', 'us:usc:26:7203')

    assert (st == 'unsettled' and 'document duty not shown' in basis) or (st == 'excluded' and basis.startswith('26 U.S.C. 7203 punishes')), (st, basis)
    for s in ('us:usc:5:552a', 'us:usc:26:7203'):
        assert con.execute("select count(*) from regulation_reaches where statute_id = ? and reach_status = 'settled' and role = 'conduct'", [s]).fetchone()[0] > 0, s


def test_section_names_its_grant():
    con = _db()
    st, basis = _status(con, 'us:cfr:38:1.218', 'us:usc:38:901')
    assert st == 'settled' and 'agency statement' in basis, (st, basis)


def test_no_statute_route_from_a_sentence_that_forbids_nothing():
    con = _db()
    n = con.execute("""select count(*) from reach_routes where route = 'statute_grant' and
                       ((target_id = 'us:usc:49:47126#1' and grant_statute_id = 'us:usc:49:47107') or
                        (target_id = 'us:usc:15:78ff!offense:1#1' and grant_statute_id = 'us:usc:15:78f'))""").fetchone()[0]
    assert n == 0, n


def test_beer_removal_penalty_settles_beer_rules_only():
    con = _db()
    st, basis = _status(con, 'us:cfr:27:31.136', 'us:usc:26:5674')
    assert st != 'settled', (st, basis)
    n = con.execute("""select count(*) from regulation_reaches where statute_id = 'us:usc:26:5674' and reach_status = 'settled'
                       and cfr_section_id like 'us:cfr:27:25.%'""").fetchone()[0]
    assert n > 0, n
