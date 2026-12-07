"""Check reach precision using example records or a supplied database."""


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
    if not con.execute("select count(*) from information_schema.tables where table_catalog = current_database() and table_name = 'reach_decisions'").fetchone()[0]:
        raise Skip('the supplied rules database lacks this feature (no reach_decisions)')
    return con


def _status(con, sec, st, kind='criminal'):
    r = con.execute("""select count(*), case when bool_or(reach_status = 'settled') then 'settled' when bool_or(reach_status = 'unsettled') then 'unsettled'
                       else 'excluded' end from regulation_reaches where cfr_section_id = ? and statute_id = ? and penalty_kind = ?""",
                    [sec, st, kind]).fetchone()
    return r[1] if r[0] else 'none'


def test_sql_has_the_precision_rules():
    from us.build.views import DECISION_SQL, PRECISION_STANDINS, REACH_SQL
    q = REACH_SQL.format(unit='left join u on false', routes='reach_routes', terms='reach_subject_terms', r150_exempt='false', noduty="(select null::varchar cfr_section_id, null::varchar duty_label where false)", duty_all="(select null::varchar cfr_section_id, null::varchar duty_label where false)", unit_targets='(select null::varchar target_id where false)', **PRECISION_STANDINS)
    for s in ("'other law named (' || k.other_law || ')'", "'outside the named agency''s chapters'", 'is_subject_test_replaced', 'agency_in'):
        assert s in q, s
    d = DECISION_SQL.format(decisions=PRECISION_STANDINS['decisions'])
    for s in ("action = 'ensure'", "'decision' as grant_from", "coalesce(best.action, '') <> 'drop'", "when_status = 'not settled'"):
        assert s in d, s
    assert chr(8) not in q and chr(8) not in d


def test_paperwork_only_note():
    from us.sources.incremental.authority import _paperwork_only
    assert _paperwork_only('(Pub. L. No. 96-511, 94 Stat. 2812 (44 U.S.C. 3501 et seq. )')
    assert not _paperwork_only('30 U.S.C. 811; Pub. L. 96-511')
    assert not _paperwork_only('Authority: 30 U.S.C. 811.')


def test_rul141_joint_lines():
    con = _db()
    assert _status(con, 'us:cfr:17:240.15fk-1', 'us:usc:15:77x') != 'settled'
    assert con.execute("select count(*) from act_heading_cites").fetchone()[0] > 100000


def test_rul150_agency_limits():
    con = _db()
    n_civ = con.execute("select count(*) from target_agency_limits where target_id like '%!civil%'").fetchone()[0]
    assert n_civ > 0
    left = con.execute("""select count(*) from target_agency_limits l join penalty_targets t using (target_id)
                          where t.target_id like '%!civil%' and t.issuing_agencies is null""").fetchone()[0]
    assert left == 0


def test_sunday_decisions():
    con = _db()
    sec = con.execute("""select cfr_section_id from regulation_reaches where statute_id = 'us:usc:22:287c' and cfr_part_id = 'us:cfr:31:510'
                         and reach_status = 'settled' and (reach_basis like 'bare cite read as 22 U.S.C. 287c(a)%'
                              or reach_basis like '22 U.S.C. 287c(b) punishes%this rule applies such a measure%') limit 1""").fetchone()
    assert sec, 'A bare cite in 31 CFR 510 should settle the 287c route'
    assert not con.execute("""select count(*) from regulation_reaches where statute_id = 'us:usc:22:287c' and cfr_part_id = 'us:cfr:15:730'
                              and reach_status = 'settled'""").fetchone()[0]
    assert _status(con, 'us:cfr:21:1306.04', 'us:usc:21:841') == 'settled'
    assert _status(con, 'us:cfr:6:139.20', 'us:usc:40:1315') == 'settled'
    assert _status(con, 'us:cfr:6:139.1', 'us:usc:40:1315') == 'none'
    assert _status(con, 'us:cfr:46:161.002-2', 'us:usc:46:4311') in ('excluded', 'none')
    assert con.execute("""select count(*) from regulation_reaches where statute_id = 'us:usc:50:1705' and cfr_part_id = 'us:cfr:15:758'
                          and reach_status = 'settled'""").fetchone()[0] == 0
    assert _status(con, 'us:cfr:36:261.21', 'us:usc:7:1011') == 'excluded'
    assert _status(con, 'us:cfr:21:101.4', 'us:usc:21:333') == 'settled'


def test_rul137_and_rul153():
    con = _db()
    assert con.execute("""select count(*) from regulation_reaches where statute_id = 'us:usc:40:3708' and cfr_part_id = 'us:cfr:29:1926'
                          and reach_status = 'settled'""").fetchone()[0] > 100
    assert con.execute("select count(*) from penalty_limits where tier_id = 'us:usc:40:3708!tier:1' and limit_kind = 'persons'").fetchone()[0] == 1
    assert con.execute("""select count(*) from regulation_reaches where statute_id = 'us:usc:7:8313' and reach_status = 'settled'
                          and cfr_part_id = 'us:cfr:9:93'""").fetchone()[0] > 0
    assert con.execute("""select count(*) from edges where kind = 'authorizes' and dst = 'us:cfr:30:77.1110'
                          and json_extract_string(attrs, '$.precision') = 'general_part_line_section_has_own_note'""").fetchone()[0] == 0


def test_registers():
    con = _db()
    r = con.execute("select max_term_days, cfr_node_ids from regulation_stated_penalties where cfr_section_id = 'us:cfr:36:1001.3'").fetchone()
    assert r and r[0] == 180 and 'us:cfr:36:1004' in r[1]
    n, k = con.execute("select count(*), count(distinct subject_id) from section_reviews").fetchone()
    assert n > 800
    assert con.execute("select count(*) from deepest_section_reviews").fetchone()[0] == k
    assert con.execute("select count(*) from section_reviews where review_date is null and coalesce(notes, '') not like '%date not recorded%'").fetchone()[0] == 0
