"""Check local place rule reads using example records or a supplied database."""


import sys
from us.build.resources import connect
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))


class Skip(Exception):
    pass


def _db():
    import duckdb
    from us.build.lib import REFERENCE_DB, RULES_DB
    con = connect(str(RULES_DB), read_only=True)
    from us.build.reference import attach
    attach(con, REFERENCE_DB)
    if not con.execute("select count(*) from duckdb_tables() where database_name = 'federal_reference' and table_name = 'place_rule_readings'").fetchone()[0]:
        raise Skip('the supplied reference database lacks this feature')
    return con


def _n(con, sql, p=None):
    return con.execute(sql, p or []).fetchone()[0]


def test_refused_reads_and_old_rows():
    from us.build import local_rules
    con = _db()
    assert not _n(con, f"select count(*) from federal_reference.place_rule_readings where read_id in {local_rules.REFUSED_READS}")
    old = ' or '.join(local_rules.OLD.values())
    assert not _n(con, f"select count(*) from federal_reference.place_rules where ({old}) and load_id not like 'local-rules-read%'")


def test_slice():
    con = _db()
    rows = {r[2]: r[3:] for r in con.execute('select * from local_rule_slices').fetchall()}
    tot = rows.pop('all')
    assert tot[0] == sum(v[0] for v in rows.values()) and tot[1] == sum(v[1] for v in rows.values()) and tot[0] > 1000
    nc = _n(con, """select count(*) from federal_reference.place_rule_readings where cfr_relation = 'new conduct'
                    and not coalesce(is_cfr_text, false)""")
    assert tot[0] == nc
    fc = {r[0]: r[1:] for r in con.execute("select source, n_sections, n_paragraph_items, n_acts from federal_crime_counts where sort_order <= 3").fetchall()}
    assert all(t == u + c for t, u, c in zip(fc['USC and CFR'], fc['USC'], fc['CFR'])) and 'local' not in fc


def test_links():
    con = _db()
    assert not _n(con, """select count(*) from federal_reference.place_rules p where p.load_id like 'local-rules-read%'
                          and not exists (select 1 from federal_reference.place_rule_readings g where g.place_rule_id = p.place_rule_id)""")
    assert not _n(con, """select count(*) from place_rule_sections s where s.load_id = 'local-rules-read'
                          and not exists (select 1 from nodes n where n.id = s.cfr_section_id)""")

    assert not _n(con, "select count(*) from federal_reference.place_rule_readings where n_new_conduct_acts > 0 and cfr_relation <> 'new conduct'")


def test_activities():
    con = _db()
    assert not _n(con, """select count(*) from federal_reference.activity_matches m join federal_reference.place_rules p using (place_rule_id)
                          where p.load_id like 'local-rules-read%' and m.evidence like '%cfr basis only%'""")
    assert not _n(con, """select count(*) from federal_reference.activity_matches m join federal_reference.place_rules p using (place_rule_id)
                          where p.load_id like 'local-rules-read%' and m.activity_id = 'us:activity:foraging'
                          and regexp_matches(p.text, '(?i)weed[- ]free')""")


def test_matcher():
    from us.build import local_rules
    pats = local_rules.activity_patterns([('us:activity:foraging', 'Forage for food', ['foraging', 'forage', 'hay', 'gather berries']),
                                          ('us:activity:exotic-pets', 'Bring an exotic pet', ['turtle', 'snake', 'exotic pet'])])
    assert local_rules.match_activities(pats, 'Possessing hay or forage not certified weed-free is prohibited.') == []
    assert local_rules.match_activities(pats, 'We prohibit the taking of any turtle species.') == []
    assert [m[0] for m in local_rules.match_activities(pats, 'No exotic pet may be released.')] == ['us:activity:exotic-pets']
