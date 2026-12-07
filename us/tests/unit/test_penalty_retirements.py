"""Check penalty retirements using example records or a supplied database."""


import sys
from us.build.resources import connect
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))


class Skip(Exception):
    pass


def _xwalk(hand_now=None, successors=None, fate='conduct punished elsewhere'):
    hand = {'why': 'w'}
    if hand_now is not None:
        hand.update(fate=fate, now=hand_now)
    return {'1 U.S.C. 1': {'statute_node': 'us:usc:1:1',
                           'tiers': [{'label': '1 U.S.C. 1(a)', 'tier_id': 'us:usc:1:1!tier:2', 'sources': ['1 U.S.C. 1(b)'],
                                      'mapped_by_hand': []}],
                           'retired': [{'label': '1 U.S.C. 1(b)', 'tier_id': 'us:usc:1:1!tier:1', 'successors': successors or [],
                                        'hand': hand}]}}


def _raises(f, *a, **k):
    try:
        f(*a, **k)
    except SystemExit as e:
        return str(e)
    return None


def test_successor_rows():
    from us.build.loaders.usc_penalties import retirement_rows
    rows = retirement_rows(_xwalk(successors=['us:usc:1:1!tier:2']))
    assert [(r['tier_id'], r['fate'], r['now_kind'], r['now_id']) for r in rows] == \
        [('us:usc:1:1!tier:1', 'successor tier', 'tier', 'us:usc:1:1!tier:2')], rows
    assert rows[0]['provenance_kind'] == 'script'


def test_now_kinds_tier_step_enhancement_section_none():
    from us.build.loaders.usc_penalties import retirement_rows
    now = [{'kind': 'tier', 'target': 'us:usc:2:5!tier:1', 'quote': 'q'},
           {'kind': 'step', 'target': 'us:usc:2:5!tier:1', 'step': 2, 'quote': 'q'},
           {'kind': 'enhancement', 'target': 'us:usc:2:6!enhancement:1', 'quote': 'q'},
           {'kind': 'section', 'target': 'us:usc:2:7', 'quote': 'q'}]
    rows = retirement_rows(_xwalk(now), tier_steps={'us:usc:2:5!tier:1': 3}, enhancement_ids={'us:usc:2:6!enhancement:1'})
    assert [(r['now_kind'], r['now_id'], r['now_step']) for r in rows] == [
        ('tier', 'us:usc:2:5!tier:1', None), ('step', 'us:usc:2:5!tier:1', 2), ('enhancement', 'us:usc:2:6!enhancement:1', None),
        ('section', 'us:usc:2:7', None)], rows
    assert all(r['provenance_kind'] == 'hand fix' and r['fate'] == 'conduct punished elsewhere' for r in rows)
    rows = retirement_rows(_xwalk([{'kind': 'none', 'target': None, 'quote': 'q'}], fate='not a crime'))
    assert rows[0]['now_kind'] == 'none' and rows[0]['now_id'] is None and rows[0]['fate'] == 'not a crime'


def test_undecided_or_bad_targets_stop_the_load():
    from us.build.loaders.usc_penalties import retirement_rows
    assert 'no decision' in _raises(retirement_rows, _xwalk())
    assert 'not a tier of the map' in _raises(retirement_rows, _xwalk([{'kind': 'tier', 'target': 'us:usc:9:9!tier:1', 'quote': 'q'}]),
                                              tier_steps={}, enhancement_ids=set())
    assert 'step 4' in _raises(retirement_rows, _xwalk([{'kind': 'step', 'target': 'us:usc:2:5!tier:1', 'step': 4, 'quote': 'q'}]),
                               tier_steps={'us:usc:2:5!tier:1': 3}, enhancement_ids=set())
    assert 'not an enhancement' in _raises(retirement_rows, _xwalk([{'kind': 'enhancement', 'target': 'us:usc:2:6!enhancement:9', 'quote': 'q'}]),
                                           tier_steps={}, enhancement_ids=set())
    assert 'bad now entry' in _raises(retirement_rows, _xwalk([{'kind': 'none', 'target': 'us:usc:2:7', 'quote': 'q'}]))
    assert 'successor' in _raises(retirement_rows, _xwalk([{'kind': 'tier', 'target': 'us:usc:1:1!tier:2', 'quote': 'q'}]))


def _db():
    import duckdb
    from us.build.lib import RULES_DB
    con = connect(str(RULES_DB), read_only=True)
    if not con.execute("select count(*) from duckdb_tables() where table_name = 'penalty_tier_retirements'").fetchone()[0]:
        raise Skip('no penalty_tier_retirements table')
    return con


def test_retired_ids_are_not_live_tiers_and_targets_resolve():
    con = _db()
    assert con.execute("select count(*) from penalty_tier_retirements r join penalty_tiers t using (tier_id)").fetchone()[0] == 0
    bad = con.execute("""select r.tier_id, r.now_kind, r.now_id from penalty_tier_retirements r
        where (r.now_kind = 'tier' and r.now_id not in (select tier_id from penalty_tiers))
           or (r.now_kind = 'step' and not exists (select 1 from flat_penalty_steps s where s.tier_id = r.now_id and s.step = r.now_step))
           or (r.now_kind = 'enhancement' and r.now_id not in (select enhancement_id from penalty_enhancements))
           or (r.now_kind = 'section' and r.now_id not in (select id from nodes))
           or (r.now_kind = 'none' and r.now_id is not null)
           or r.statute_id not in (select id from nodes)""").fetchall()
    assert not bad, bad[:10]


def test_every_retired_tier_has_a_row():

    con = _db()
    n = con.execute("select count(*) from penalty_tier_retirements where fate is null or now_kind is null").fetchone()[0]
    assert n == 0, n


def test_retirement_quotes_match_the_text():
    import json
    from us.build.quotes import quote_in_text
    con = _db()
    rows = con.execute("""select q.tier_id, q.quote, q.node, n.text, json_extract(n.attrs, '$.footnotes')
        from (select tier_id, quote, quote_statute_id as node from penalty_tier_retirements where quote is not null
              union all select tier_id, target_quote, target_quote_statute_id from penalty_tier_retirements where target_quote is not null) q
        left join nodes n on n.id = q.node""").fetchall()
    bad = [(t, q[:60]) for t, q, node, text, fn in rows
           if not quote_in_text(q, text, json.loads(fn) if fn else None)]
    assert not bad, bad[:10]
