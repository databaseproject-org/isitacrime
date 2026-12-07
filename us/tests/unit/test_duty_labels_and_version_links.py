"""Check duty labels and version links using example records or a supplied database."""


import sys
from us.build.resources import connect
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))


class Skip(Exception):
    pass


NO_DUTY = ('procedure or organization', 'grant or program criteria', 'empty')


def test_duty_labels_compact_and_plain():
    from us.build.loaders.cfr_duty_map import labels
    packs = {'duty_00000': ['us:cfr:1:1.1', 'us:cfr:1:1.2'], 'duty_00001': ['us:cfr:2:2.1']}
    answers = {'duty_00000': {'answer': {'sections': {'1': 'D', '2': 'p'}}},
               'duty_00001': {'answer': {'sections': {'us:cfr:2:2.1': 'X'}}}}
    lab, bad = labels(answers, packs)
    assert lab == {'us:cfr:1:1.1': 'D', 'us:cfr:1:1.2': 'P', 'us:cfr:2:2.1': 'X'} and bad == []
    lab, bad = labels({'duty_00000': {'answer': {'sections': {'1': 'Q'}}}}, packs)
    assert bad == ['us:cfr:1:1.1', 'us:cfr:1:1.2', 'us:cfr:2:2.1']


def test_duty_filter_switch_and_unit_grants():
    from us.build.views import DUTY_FILTER, REACH_SQL
    from us.build.civil_routing import UNIT_GRANTS
    assert DUTY_FILTER is True and UNIT_GRANTS is True
    assert 'no_duty_broad' in REACH_SQL and "'old_numbering_cite', 'act_section_cite', 'public_law_cite'" in REACH_SQL


def _db():
    import duckdb
    from us.build.lib import RULES_DB
    con = connect(str(RULES_DB), read_only=True)
    if not con.execute("select count(*) from duckdb_tables() where table_name = 'cfr_section_duties'").fetchone()[0]:
        raise Skip('the supplied rules database lacks this feature (no cfr_section_duties)')
    return con


def _status(con, sec, st, kind):
    r = con.execute("""select count(*), case when bool_or(reach_status = 'settled') then 'settled' when bool_or(reach_status = 'unsettled') then 'unsettled'
                       else 'excluded' end from regulation_reaches where cfr_section_id = ? and statute_id = ? and penalty_kind = ?""",
                    [sec, st, kind]).fetchone()
    return r[1] if r[0] else 'none'


def test_db_duty_map_covers_every_section():
    from us.build.lib import DUTY_LABELS
    con = _db()
    n_sec = con.execute("select count(*) from nodes where kind = 'cfr_section'").fetchone()[0]
    n, n_ids = con.execute("select count(*), count(distinct cfr_section_id) from cfr_section_duties").fetchone()
    assert n == n_ids
    left = con.execute("""select count(*) from nodes n where n.kind = 'cfr_section'
                          and n.id not in (select cfr_section_id from cfr_section_duties)""").fetchone()[0]

    assert left <= n_sec - n_ids, left
    labels = {r[0] for r in con.execute("select distinct duty_label from cfr_section_duties").fetchall()}
    assert labels <= set(DUTY_LABELS), labels
    bad = con.execute("""select count(*) from cfr_section_duties where (provenance_kind = 'model read') <> (read_id is not null)
                         or (provenance_kind = 'script') <> (load_id is not null)""").fetchone()[0]
    assert bad == 0, bad


def test_db_broad_grants_never_live_on_no_duty_sections():
    con = _db()
    n = con.execute(f"""select count(*) from regulation_reaches r join cfr_section_duties d on d.cfr_section_id = r.cfr_section_id
        where d.duty_label in {NO_DUTY} and r.reach_status <> 'excluded' and r.grant_from = 'issued_under'
          and r.target_id in (select target_id from penalty_targets where issued_under_rule like '%the unit the civil read names%')
          and r.reach_basis not in (select reach_basis from reach_decisions where reach_basis is not null)""").fetchone()[0]
    assert n == 0, n
    n = con.execute(f"""select count(*) from regulation_reaches r join cfr_section_duties d on d.cfr_section_id = r.cfr_section_id
        join (select distinct src, dst from edges where kind = 'authorizes' and route in ('old_numbering_cite', 'act_section_cite', 'public_law_cite')) e
          on e.src = r.grant_statute_id and e.dst = r.cfr_section_id
        where d.duty_label in {NO_DUTY} and r.reach_status <> 'excluded' and r.grant_from <> 'decision'""").fetchone()[0]
    assert n == 0, n


def test_db_this_chapter_rows_skip_no_duty_sections():
    con = _db()
    n = con.execute(f"""select count(*) from reach_decisions r join cfr_section_duties d on d.cfr_section_id = r.cfr_node_id
                        where r.decision_id = 'TC' and d.duty_label in {NO_DUTY}""").fetchone()[0]
    assert n == 0, n


def test_db_decision_rows_on_reserved_sections_exclude():
    from us.build.views import RESERVED_SQL
    con = _db()
    n = con.execute(f"""select count(*) from reach_decisions r join ({RESERVED_SQL}) rs on rs.id = r.cfr_node_id
                        where r.node_level = 'section' and r.action in ('set', 'ensure') and r.reach_status in ('settled', 'unsettled')""").fetchone()[0]
    assert n == 0, n


def test_db_decisions_of_build_52():
    con = _db()
    assert con.execute("""select count(*) from reach_decisions where decision_id = 'T4_38' and reach_status <> 'excluded'""").fetchone()[0] == 0
    assert _status(con, 'us:cfr:16:3.37', 'us:usc:15:45', 'civil') in ('none', 'excluded')
    for sec in ('us:cfr:10:30.7', 'us:cfr:10:50.7', 'us:cfr:10:70.7', 'us:cfr:10:71.9'):
        assert _status(con, sec, 'us:usc:42:2282a', 'civil') in ('none', 'excluded'), sec
    assert _status(con, 'us:cfr:42:55a.106', 'us:usc:30:820', 'civil') in ('none', 'excluded')
    assert _status(con, 'us:cfr:12:238.12', 'us:usc:15:78u', 'civil') in ('none', 'excluded')
    n = con.execute("""select count(*) from regulation_reaches r join reach_decisions d on d.cfr_node_id = r.cfr_section_id
                       and d.statute_id = r.statute_id and (d.penalty_kind is null or d.penalty_kind = r.penalty_kind)
                       where d.decision_id like 'PL8_%' and r.reach_status <> 'excluded'""").fetchone()[0]
    assert n == 0, n


def test_db_penalty_fixes():
    con = _db()

    n = con.execute("""select count(distinct target_statute_id) from penalty_targets where statute_id = 'us:usc:18:924'
                       and target_text ilike 'Export Control Reform Act%'""").fetchone()[0]
    assert 0 < n <= 52, n

    for rid in ('penalty-fix4-reread-2026-11-15', 'penalty-reach-reread-2026-11-15'):
        assert con.execute("select count(*) from reads where read_id = ?", [rid]).fetchone()[0] == 1, rid
    assert con.execute("select count(*) from penalty_tiers where read_id = 'penalty-fix4-reread-2026-11-15'").fetchone()[0] > 0
    assert con.execute("select count(*) from penalty_targets where read_id = 'penalty-reach-reread-2026-11-15'").fetchone()[0] > 0

    n = con.execute("""select count(*) from penalty_targets t where t.read_id = 'reach-read-2026-11-06' and t.owner_id in
                       (select owner_id from penalty_targets where read_id = 'penalty-reach-reread-2026-11-15' and owner_level = 'section')""").fetchone()[0]
    assert n == 0, n


def test_db_recovered_versions_and_removed_sections():
    con = _db()
    n = con.execute("select count(*) from rule_versions where rule_version_id like 'us:cfr:41:102-74.380@%'").fetchone()[0]
    assert n >= 1, n

    assert con.execute("""select count(*) from edges where kind = 'authorizes' and route in ('removed_section_part_line', 'removed_section_successor')""").fetchone()[0] == 0

    assert con.execute("""select count(*) from regulation_reaches where cfr_section_id = 'us:cfr:15:746.5' and reach_status <> 'excluded'""").fetchone()[0] == 0


def test_fingerprint_source_is_the_tree_place():

    import json
    import os
    import tempfile
    from us.sources.incremental import fingerprints
    d = os.environ.get('TMPDIR') or str(Path(__file__).resolve().parents[3] / 'scratch')
    os.makedirs(d, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=d) as t:
        f = os.path.join(t, 'cfr_title40.json')
        json.dump({'meta': {'xml_path': '/sample/raw/cfr/ecfr/title-40-2026-11-12.xml'},
                   'sections': [{'n': '60.1', 'heading': 'Applicability.', 'paras': []}]}, open(f, 'w'))
        rows = fingerprints._cfr_file_rows(f)
    assert rows and all(r[4] == 'title-40-2026-11-12.xml' for r in rows), rows[:1]


def test_hand_decisions_win_over_the_duty_filter():

    import duckdb
    from us.build import views
    c = connect()
    c.execute("""create table penalty_targets as select * from (values ('s!c:1#1', 's!c:1', 'us:usc:49:521', 'conduct')) t(target_id, owner_id, statute_id, role)""")
    c.execute("create table edges (src varchar, dst varchar, kind varchar, attrs json)")
    cols = ('cfr_section_id varchar, target_id varchar, owner_id varchar, statute_id varchar, role varchar, grant_statute_id varchar, '
            'grant_from varchar, scope_id varchar, cfr_part_id varchar, precision_rank integer, precision varchar, pair_check varchar, '
            'unit_check varchar, is_cite_within_grants boolean, in_agency_chapters boolean, is_subject_matched boolean, reach_status varchar, '
            'reach_rank integer, reach_basis varchar, penalty_kind varchar, cfr_subpart_id varchar')
    c.execute(f"create table reach_engine_rows ({cols})")
    rows = [('us:cfr:49:384.101', 's!c:1#1', 's!c:1', 'us:usc:49:521', 'conduct', 'us:usc:49:31311', 'issued_under', None, 'us:cfr:49:384', 6, 'x',
             None, None, False, None, None, 'excluded', 9, 'no duty: grant or program criteria (duty map; a broad grant gives it no route)', 'civil', None),
            ('us:cfr:49:384.201', 's!c:1#1', 's!c:1', 'us:usc:49:521', 'conduct', 'us:usc:49:31311', 'issued_under', None, 'us:cfr:49:384', 6, 'x',
             None, None, False, None, None, 'settled', 1, 'exact cite', 'civil', None)]
    c.executemany(f"insert into reach_engine_rows values ({', '.join('?' * 21)})", rows)
    dcols = ('decision_id varchar, statute_id varchar, target_id varchar, grant_statute_id varchar, grant_from varchar, penalty_kind varchar, '
             'cfr_node_id varchar, node_level varchar, cfr_part_id varchar, when_status varchar, when_basis varchar, action varchar, '
             'reach_status varchar, reach_rank integer, reach_basis varchar, priority integer')
    c.execute(f"create table dec ({dcols})")

    def run(status):
        c.execute("delete from dec")
        c.execute("insert into dec values ('T4_35', 'us:usc:49:521', null, null, null, 'civil', 'us:cfr:49:384', 'part', null, null, null, 'set', ?, 5, 'program condition', 20)", [status])
        out = c.execute(f"select cfr_section_id, reach_status from ({views.DECISION_SQL.format(decisions='dec')})").fetchall()
        return dict(out)
    r = run('unsettled')
    assert r['us:cfr:49:384.101'] == 'unsettled' and r['us:cfr:49:384.201'] == 'unsettled', r
    r = run('settled')
    assert r['us:cfr:49:384.101'] == 'settled', r

def test_gather_uses_held_duty_map_until_restaged():
    from tempfile import TemporaryDirectory
    from us.build.build import gather

    with TemporaryDirectory() as folder:
        root = Path(folder)
        parts = root / 'staging' / 'cfr_duty_map'
        parts.mkdir(parents=True)
        held = parts / 'cfr_section_duty.parquet'
        held.write_bytes(b'held')
        assembled = root / 'assembled'
        first = gather(parts.parent, assembled, ['cfr_duty_map'], link=False)
        assert len(first) == 1
        assert first[0][1] == 'cfr_section_duties' and first[0][2].read_bytes() == b'held'

        current = parts / 'cfr_section_duties.parquet'
        current.write_bytes(b'current')
        second = gather(parts.parent, assembled, ['cfr_duty_map'], link=False)
        assert len(second) == 1
        assert second[0][1] == 'cfr_section_duties' and second[0][2].read_bytes() == b'current'
