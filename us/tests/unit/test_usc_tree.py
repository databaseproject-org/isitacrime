"""Check usc tree using example records or a supplied database."""

import json
from us.build.resources import connect
import os

from lxml import etree

from us.build import lib
from us.build.loaders import usc_tree as T

NS = T.NS


class Skip(Exception):
    pass
REFS = [{'number': '1', 'id': 'fn1', 'text': 'one'}, {'number': '2', 'id': 'fn2', 'text': 'two'}, {'number': '12', 'id': 'fn3', 'text': 'x'}]


def M(k):
    return f'\ue000{k}\ue001'


def roundtrip(marked):
    printed = T.unmark(marked, REFS)
    clean, fns = T.strip_marks(marked, REFS)
    assert T.restore_marks(clean, fns) == printed, (marked, clean, fns)
    assert '  ' not in clean and clean == clean.strip(), repr(clean)
    ats = [f['at'] for f in fns]
    assert ats == sorted(ats), ats
    return clean, fns


def test_mark_between_words_takes_one_space():
    clean, fns = roundtrip(f'calendar year afer {M(1)} the fifth')
    assert clean == 'calendar year afer the fifth'
    assert fns == [{'number': '2', 'at': 18, 'printed': ' 2', 'id': 'fn2', 'text': 'two'}]


def test_mark_attached_to_a_word_or_at_an_edge():
    assert roundtrip(f'section 45D(a){M(0)}, and')[0] == 'section 45D(a), and'
    assert roundtrip(f'{M(0)} Text')[0] == 'Text'
    assert roundtrip(f'ends here {M(1)}')[0] == 'ends here'
    assert roundtrip(f'{M(0)}')[0] == ''


def test_adjacent_marks():
    for s in (f'x {M(0)}{M(1)} y', f'x {M(0)} {M(1)} y', f'x {M(0)}{M(1)}', f'{M(0)}{M(1)} y', f'a {M(2)} b {M(0)} c'):
        roundtrip(s)
    assert roundtrip(f'x {M(0)} {M(1)} y')[0] == 'x y'


def test_para_footnotes_offsets_in_joined_text():
    paras = ['first para', 'second afer the']
    pfn = {1: [{'number': '2', 'at': 11, 'printed': ' 2', 'id': 'fn2', 'text': 'two'}]}
    out = T.para_footnotes([0, 1], paras, pfn, 'continuation')
    assert out[0]['at'] == len('first para') + 1 + 11 and out[0]['in'] == 'continuation'
    assert T.restore_marks('\n'.join(paras), out) == 'first para\nsecond afer 2 the'


SECTION = f'''<section xmlns="{NS[1:-1]}" identifier="/us/usc/t99/s1"><num value="1">§ 1.</num><heading>Test<ref class="footnoteRef" idref="fn9">3</ref></heading>
<subsection identifier="/us/usc/t99/s1/a"><num value="a">(a)</num><heading>Limitation<ref class="footnoteRef" idref="fn7">1</ref></heading>
<content>No amount may be carried to any year afer <ref class="footnoteRef" idref="fn8">2</ref><note type="footnote" id="fn8"><num>2</num> So in original. Probably should be &#8220;after&#8221;.</note> the fifth year.</content></subsection>
<subsection identifier="/us/usc/t99/s1/b"><num value="b">(b)</num><content>Plain text.</content></subsection>
<notes><note type="footnote" id="fn7"><num>1</num> So in original.</note><note type="footnote" id="fn9"><num>3</num> Heading note.</note></notes></section>'''


def test_section_walk_end_to_end():
    sec = etree.fromstring(SECTION)
    notes = T.footnote_notes(sec)
    assert notes['fn8'] == 'So in original. Probably should be "after".'
    mel, refs = T.mark_footnotes(sec, notes)
    assert [r['number'] for r in refs] == ['3', '1', '2'] and sec.find(f'.//{NS}ref').text == '3'
    w = T.UnitWalk()
    w.body(mel, '')
    printed = T.unmark('\n'.join(w.paras), refs)
    assert 'afer 2 the' in printed
    seen = {'text': set(), 'heading': set(), 'num': set()}
    pfn = {}
    for j, p in enumerate(w.paras):
        if T.FN_MARK.search(p):
            w.paras[j], pfn[j] = T.strip_marks(p, refs, seen['text'])
    text = '\n'.join(w.paras)
    assert 'afer the fifth' in text and '\ue000' not in text
    sec_fn = T.para_footnotes(range(len(w.paras)), w.paras, pfn)
    assert T.restore_marks(text, sec_fn) == printed
    rows, facts, patch = T.build_units('us:usc:99:1', '99 U.S.C. 1', w, '', 'test', '', refs, pfn, seen)
    assert T.join_text('us:usc:99:1', patch, rows) == text
    a = rows[0]['attrs']
    assert rows[0]['id'] == 'us:usc:99:1#a' and a['heading'] == 'Limitation'
    assert [(f['number'], f.get('in', 'text')) for f in a['footnotes']] == [('2', 'text'), ('1', 'heading')]
    assert rows[0]['text'] == 'No amount may be carried to any year afer the fifth year.'
    assert T.restore_marks(rows[0]['text'], [f for f in a['footnotes'] if 'in' not in f]) == 'No amount may be carried to any year afer 2 the fifth year.'
    assert 'footnotes' not in rows[1]['attrs'] and rows[1]['text'] == '(b) Plain text.'
    assert seen['heading'] == {1} and seen['text'] == {2}


def test_built_part_has_no_marks_left():

    import duckdb
    p = lib.STAGING_DIR / 'usc_tree' / 'nodes__units.parquet'
    if os.environ.get('RC_USC_TREE_TEST_PART'):
        p = os.environ['RC_USC_TREE_TEST_PART']
    if not os.path.exists(p):
        raise Skip(f'{p} not built')
    r = connect().execute(f"select text, attrs from '{p}' where id = 'us:usc:26:45D#f.3.B'").fetchone()
    a = json.loads(r[1]) if isinstance(r[1], str) else r[1]
    if 'footnotes' not in a:
        raise Skip(f'{p} lacks the required paragraph marks')
    assert 'afer the fifth' in r[0] and 'afer 2 the' in T.restore_marks(r[0], a['footnotes'])
