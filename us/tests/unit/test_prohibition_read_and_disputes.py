"""Check prohibition read and disputes using example records or a supplied database."""


import sys
from us.build.resources import connect
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[3]))


class Skip(Exception):
    pass


def test_section_ids():
    from us.build.loaders.prohibition_read import section_id, statute_id
    assert section_id('40 CFR 60.2245') == 'us:cfr:40:60.2245'
    assert section_id('39 CFR 956.1 (Rule 1)') == 'us:cfr:39:956.1 (Rule 1)'
    assert statute_id('42 U.S.C. 7413') == 'us:usc:42:7413'
    assert statute_id('§ 18 U.S.C. 1001') == 'us:usc:18:1001'
    assert statute_id('the Act') is None


def test_switch_and_bases():
    from us.build.views import DISPUTED_BASIS, NO_DUTY_BASIS, READ_LINK_CHECKS, PROHIBITION_VIEWS
    assert READ_LINK_CHECKS is True
    assert NO_DUTY_BASIS == 'the section imposes no duty (model read)'
    assert DISPUTED_BASIS.startswith('disputed')
    assert {'prohibition_section_reaches', 'prohibition_counts', 'disputed_links'} <= set(PROHIBITION_VIEWS)


def _db():
    import duckdb
    from us.build.lib import RULES_DB
    con = connect(str(RULES_DB), read_only=True)
    if not con.execute("select count(*) from duckdb_tables() where table_name = 'prohibition_route_answers'").fetchone()[0]:
        raise Skip('the supplied rules database lacks this feature (no prohibition read)')
    return con


def test_link_checks_match_the_read():
    con = _db()


    got = dict(con.execute("select link_check, count(*) from prohibition_route_answers where link_check is not null "
                           "and read_id not in ('prohibition-read-sol-2026-11-23', 'prohibition-read-sol-2026-11-24', 'prohibition-read-sol-2026-11-25', 'prohibition-read-sol-2026-12-03') "
                           "group by 1").fetchall())


    assert got['kept'] == 67995 and got['disputed'] == 24230
    assert got['no duty'] == 53618
    assert not con.execute("select count(*) from prohibition_route_answers where (asked_as = 'open') = (link_check is not null)").fetchone()[0]


def test_one_row_per_section_and_types():
    con = _db()
    n, d = con.execute("select count(*), count(distinct cfr_section_id) from prohibition_sections").fetchone()
    assert n == d

    assert con.execute("select count(*) from prohibition_sections where read_id not in ('prohibition-read-sol-2026-11-23', "
                       "'prohibition-read-sol-2026-11-24', 'prohibition-read-sol-2026-11-25', 'prohibition-read-sol-2026-12-03')").fetchone()[0] == 112585

    assert not con.execute("select count(*) from prohibition_sections where cfr_section_id is null").fetchone()[0]

    assert con.execute("select count(*) from prohibition_sections where has_conduct is null").fetchone()[0] <= 5
    assert dict(con.execute("select column_name, data_type from duckdb_columns() where table_name = 'prohibition_sections'").fetchall())['has_conduct'] == 'BOOLEAN'


def test_every_row_names_a_registered_read():
    con = _db()
    reads = {r[0] for r in con.execute("select read_id from reads").fetchall()}
    for t in ('prohibition_sections', 'prohibition_items', 'prohibition_route_answers'):
        used = {r[0] for r in con.execute(f"select distinct read_id from {t}").fetchall()}
        assert None not in used, t
        assert used <= reads, (t, used - reads)
    assert 'queue-sample-check-2026-11-22' in reads


def test_disputed_status():
    con = _db()
    statuses = {r[0] for r in con.execute("select distinct reach_status from regulation_reaches").fetchall()}
    assert statuses <= {'settled', 'unsettled', 'disputed', 'excluded'}
    assert 'disputed' in statuses


    assert not con.execute("""select count(*) from regulation_reaches r where r.reach_status = 'disputed' and EXISTS (SELECT 1 FROM prohibition_route_answers a WHERE a.cfr_section_id = r.cfr_section_id AND a.statute_id = r.statute_id AND a.penalty_kind = r.penalty_kind AND a.link_check = 'disputed') and (r.reach_rank <> 8 or not exists (
        select 1 from prohibition_route_answers a where a.cfr_section_id = r.cfr_section_id and a.statute_id = r.statute_id
        and a.penalty_kind = r.penalty_kind and a.link_check = 'disputed'))""").fetchone()[0]

    assert not con.execute("""with lc as (select cfr_section_id, statute_id, penalty_kind, bool_or(link_check = 'kept') kept,
                                                 bool_or(link_check in ('disputed', 'no duty')) other
                                          from prohibition_route_answers where link_check is not null group by all)
        select count(*) from regulation_reaches r join lc using (cfr_section_id, statute_id, penalty_kind)
        where r.reach_status = 'settled' and lc.other and not lc.kept
          and not exists (select 1 from reach_decisions d where d.action in ('set', 'ensure') and d.reach_status = 'settled'
                          and d.statute_id = r.statute_id and d.reach_basis = r.reach_basis)""").fetchone()[0]

    assert con.execute("select count(*) from regulation_reaches where reach_basis = 'the section imposes no duty (model read)'").fetchone()[0] > 0


def test_counts_view_keeps_disputed_apart():
    con = _db()
    rows = {r[0]: r[1:] for r in con.execute("select reach_group, n_sections, n_paragraph_items, n_acts from prohibition_counts").fetchall()}
    for g in ('sections with a duty', 'criminal', 'civil', 'both', 'criminal or civil', 'neither', 'criminal: disputed links only', 'civil: disputed links only'):
        assert g in rows, g
    assert rows['criminal'][0] + rows['civil'][0] - rows['both'][0] == rows['criminal or civil'][0]

    tax = con.execute("""select count(*) from prohibition_section_reaches where has_conduct and coalesce(is_tax_general_only, false)
                          and coalesce(civil_reach in ('settled route', 'read yes'), false) = false""").fetchone()[0] if 'is_tax_general_only' in {
        r[0] for r in con.execute("select column_name from duckdb_columns() where table_name = 'prohibition_section_reaches'").fetchall()} else 0
    assert rows['criminal or civil'][0] + rows['neither'][0] + tax == rows['sections with a duty'][0]

    assert not con.execute("""select count(*) from prohibition_section_reaches where criminal_reach = 'disputed only'
        and exists (select 1 from regulation_reaches r where r.cfr_section_id = prohibition_section_reaches.cfr_section_id
                    and r.penalty_kind = 'criminal' and r.role = 'conduct' and r.reach_status = 'settled')""").fetchone()[0]


def test_decided_penalty_scope():
    con = _db()
    examples = (
        ('us:usc:49:524','us:cfr:49:173','criminal','unsettled'),
        ('us:usc:49:524','us:cfr:49:180.3','criminal','excluded'),
        ('us:usc:49:524','us:cfr:49:178.607','criminal','excluded'),
        ('us:usc:46:2115','us:cfr:46:555','civil','unsettled'),
        ('us:usc:42:263a','us:cfr:42:491.8','criminal','excluded'),
        ('us:usc:33:1321','us:cfr:46:97.50-1','civil','excluded'),
    )
    for decision in examples:
        assert con.execute("""
            SELECT count(*) FROM reach_decisions
            WHERE statute_id=? AND cfr_node_id=? AND penalty_kind=? AND reach_status=? AND action='set'
        """,decision).fetchone()[0], decision


def test_hand_decisions_not_overruled():
    con = _db()
    assert not con.execute("""select count(*) from regulation_reaches r join (select distinct statute_id, reach_basis from reach_decisions
        where action in ('set', 'ensure') and reach_status = 'settled') d on d.statute_id = r.statute_id and d.reach_basis = r.reach_basis
        where r.reach_status = 'disputed'""").fetchone()[0]
