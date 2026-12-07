"""Check reviewed rule routes using example records or a supplied database."""


import os
from us.build.resources import connect
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))


def _con():
    import duckdb
    c = connect()
    c.execute("create table nodes (id varchar, parent varchar, kind varchar)")
    rows = [('us:usc:49', None, 'usc_title'), ('us:usc:49:ch:447', 'us:usc:49', 'usc_chapter'), ('us:usc:49:ch:421', 'us:usc:49', 'usc_chapter'),
            ('us:usc:49:ch:421:subch:II', 'us:usc:49:ch:421', 'usc_subchapter'), ('us:usc:49:ch:421:subch:III', 'us:usc:49:ch:421', 'usc_subchapter')]
    rows += [(f'us:usc:49:{n}', 'us:usc:49:ch:447', 'statute') for n in ('44701', '44702', '44717', '44719', '44720', '44723', '44724')]
    rows += [('us:usc:49:42111', 'us:usc:49:ch:421:subch:II', 'statute'), ('us:usc:49:42121', 'us:usc:49:ch:421:subch:III', 'statute')]
    c.executemany("insert into nodes values (?, ?, ?)", rows)
    c.execute("""create table penalty_targets (target_id varchar, owner_id varchar, target_kind varchar, subject_words varchar,
                 target_text varchar, quote varchar)""")
    c.execute("""insert into penalty_targets values ('o#13', 'o', 'unit', 'chapter 447 (except sections 44717 and 44719–44723)', null, null),
                 ('o#7', 'o', 'unit', 'subchapter II of chapter 421', null, null)""")
    return c


def test_unit_id_reads_the_subchapter():
    from us.build.civil_routing import unit_id
    c = _con()
    assert unit_id(c, '49 U.S.C. chapter 447') == 'us:usc:49:ch:447'
    assert unit_id(c, '49 U.S.C. chapter 421, subchapter II (SOMETHING)') == 'us:usc:49:ch:421:subch:II'
    assert unit_id(c, 'chapter 447 of title 49') == 'us:usc:49:ch:447'
    assert unit_id(c, 'Securities Act of 1933') is None
    assert unit_id(c, '49 U.S.C. chapter 999') is None


def test_unit_grant_less_the_sibling_exceptions():
    from us.build.civil_routing import grant_of_unit
    c = _con()
    g, rule = grant_of_unit(c, 'o', '49 U.S.C. chapter 447', 'a regulation prescribed under any provision to which clause (A) applies', False)
    assert g == ['us:usc:49:44701', 'us:usc:49:44702', 'us:usc:49:44724'], g
    assert 'less 4 excepted' in rule
    assert grant_of_unit(c, 'o', '49 U.S.C. chapter 447', 'rules thereunder', False) == (None, None)
    assert grant_of_unit(c, 'o', '49 U.S.C. chapter 447', 'x', True) == (None, None)
    g, _ = grant_of_unit(c, 'o', '49 U.S.C. chapter 421, subchapter II', 'x', False)
    assert g == ['us:usc:49:42111'], g


def test_retire_hand_keeps_the_other_ids():
    from us.build.loaders.usc_penalties import retire_hand
    st = 'us:usc:16:707'
    h = {'tiers': [dict(tier_id=f'{st}!tier:{i}', statute_node=st, offense_id=f'{st}!offense:{o}', base_grade_id=f'{st}!grade:{g}')
                   for i, o, g in ((1, 1, 1), (2, 2, 2), (3, 3, 3))],
         'offenses': [dict(offense_id=f'{st}!offense:{i}', statute_node=st, tier_count=1) for i in (1, 2, 3)],
         'grades': [dict(grade_id=f'{st}!grade:{i}', statute_node=st, grade_kind='base') for i in (1, 2, 3)],
         'targets': [dict(target_id=f'{st}!offense:2#1', owner_id=f'{st}!offense:2'), dict(target_id=f'{st}!offense:1#1', owner_id=f'{st}!offense:1')],
         'sections': [dict(statute_node=st, offense_count=3, grade_count=3)]}
    fix = {'statute': '16 U.S.C. 707', 'tier': '16 U.S.C. 707(a) clause 2', 'date': '2026-11-15', 'why': 'w', 'quote': 'q',
           'retire': {'fate': 'successor tier', 'now': '16 U.S.C. 707(a)'}}
    rows = retire_hand(h, {f'{st}!tier:2': fix}, {('16 U.S.C. 707', '16 U.S.C. 707(a)'): f'{st}!tier:1'})
    assert [t['tier_id'] for t in h['tiers']] == [f'{st}!tier:1', f'{st}!tier:3']
    assert [o['offense_id'] for o in h['offenses']] == [f'{st}!offense:1', f'{st}!offense:3']
    assert [g['grade_id'] for g in h['grades']] == [f'{st}!grade:1', f'{st}!grade:3']
    assert [x['target_id'] for x in h['targets']] == [f'{st}!offense:1#1']
    assert h['sections'][0]['offense_count'] == 2
    assert rows[0]['now_id'] == f'{st}!tier:1' and rows[0]['fate'] == 'successor tier' and rows[0]['provenance_kind'] == 'hand fix'


def test_former_appendix_cite_is_not_the_current_title():
    from us.sources.cites.cites import normalize, parse_authority
    assert normalize('49 App. U.S.C. 1801 et seq.') == '49 U.S.C. App. 1801 et seq.'
    items, _ = parse_authority('49 App. U.S.C. 1801 et seq.; 49 U.S.C. 5101')
    assert [(i['title'], i['sec']) for i in items] == [('49', '5101')]


def test_registry_overlay_first():
    from us.build import build_decisions
    with tempfile.TemporaryDirectory() as d:
        rel = 'section_reviews/section_reviews.csv'
        os.makedirs(os.path.dirname(os.path.join(d, rel)))
        open(os.path.join(d, rel), 'w').write('x')
        old = os.environ.get('REGISTRY_OVERLAY')
        os.environ['REGISTRY_OVERLAY'] = d
        try:
            assert build_decisions.registry_file(rel) == Path(d) / rel
            assert str(build_decisions.registry_file('other.csv')).endswith('other.csv')
        finally:
            if old is None:
                del os.environ['REGISTRY_OVERLAY']
            else:
                os.environ['REGISTRY_OVERLAY'] = old
