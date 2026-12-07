"""Check paragraph rules using example records or a supplied database."""


import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / 'us/sources/fetch'))


def _rows(xml, title='40'):
    from lxml import etree
    from us.sources.incremental import paragraphs as PG
    d8 = next(etree.fromstring(xml.encode()).iter('DIV8'))
    rows, facts, st = PG.section_rows(title, d8, '2026-11-14')
    addr = {f['node']: f['value'] for f in facts}
    out = []
    for r in rows:
        a = json.loads(r['attrs'])
        out.append({'id': r['id'], 'parent': r['parent'], 'text': r['text'], 'label': r['label'], 'attrs': a, 'address': addr.get(r['id'])})
    return out, st


def _by_text(rows, start):
    return next(r for r in rows if r['text'].startswith(start))


def _sec(body, n='20.81', title='29'):
    return f'<DIV1 N="{title}" TYPE="TITLE"><DIV8 N="{n}" TYPE="SECTION"><HEAD>§ {n}   Test.</HEAD>{body}</DIV8></DIV1>'


LIST_XML = _sec('''<P>(b) The debtor may ask for a hearing.</P>
<P>(c) The hearing ordinarily shall be based on written submissions, unless:</P>
<P>(1) A statute requires an oral hearing;</P>
<P>(2) The debtor asks for reconsideration; or</P>
<P>(3) In other situations the judge so decides.</P>
<FP>Unless otherwise required by law, any oral hearing under this section shall be conducted in person.</FP>
<P>(d) Agencies may effect a salary offset.</P>
<P>(1) First offset rule.</P>
<FP>A note between two items stays with the item before it.</FP>
<P>(2) Second offset rule, as follows:</P>
<FP>Text the item introduces stays with it.</FP>
<P>(e) Last paragraph.</P>''')


def test_text_after_a_list_continues_the_paragraph_that_opened_it():

    rows, st = _rows(LIST_XML)
    assert st == 'settled'
    c = _by_text(rows, '(c) The hearing')
    t = _by_text(rows, 'Unless otherwise required')
    assert t['parent'] == c['id'] and t['attrs']['continues'] == c['id'] and t['attrs'].get('after_list')


def test_text_inside_a_list_or_introduced_stays_with_the_item_before():

    rows, _ = _rows(LIST_XML)
    assert _by_text(rows, 'A note between')['parent'] == _by_text(rows, '(1) First offset')['id']
    t = _by_text(rows, 'Text the item introduces')
    assert t['parent'] == _by_text(rows, '(2) Second offset')['id'] and not t['attrs'].get('after_list')


def test_text_at_the_end_of_a_section_after_a_top_level_paragraph_stays():

    rows, _ = _rows(_sec('<P>(a) First.</P><P>(b) All labels printed shall be accounted for.</P><FP>Records shall include the disposition.</FP>'))
    assert _by_text(rows, 'Records shall')['parent'] == _by_text(rows, '(b) All labels')['id']


def test_indented_flush_lines_and_tables_after_the_last_item_stay_with_it():


    rows, _ = _rows(_sec('''<P>(a) Statutes.</P><P>(1) Chapter 3.1.</P><P>(2) Article 10, Petroleum Storage Tank Fund.</P>
<FP-1>Section 62.9-94.83:77 Definitions.</FP-1><P>(b) Formulas.</P><P>(1) First.</P><P>(2) Points.</P>
<FP-2>Equation 2 to Paragraph (b)(2)</FP-2><P>(c) Tables.</P><P>(1) First.</P><P>(2) Limits.</P>
<GPOTABLE><ROW><ENT>Limit</ENT><ENT>5</ENT></ROW></GPOTABLE><FP>The limits in the table apply daily.</FP><P>(d) End.</P>'''), title='29')
    assert _by_text(rows, 'Section 62.9-94.83:77')['parent'] == _by_text(rows, '(2) Article 10')['id']
    assert _by_text(rows, 'Equation 2')['parent'] == _by_text(rows, '(2) Points')['id']
    assert _by_text(rows, 'The limits in the table')['parent'] == _by_text(rows, '(2) Limits')['id']


def test_section_notes_hang_on_the_section_and_paragraph_notes_on_their_paragraph():

    rows, _ = _rows(_sec('''<P>(a) The operator shall test.</P><P>(1) Each year.</P><P>(b) The provisions do not apply.</P>
<NOTE><HED>Note 1 to § 76.601:</HED><P>The local franchising authority shall notify the cable operator.</P></NOTE>
<NOTE><HED>Note to paragraph (a)(1):</HED><P>Tests run in the field.</P></NOTE>
<NOTE><HED>Note:</HED><P>A plain note.</P></NOTE>''', n='76.601', title='47'), title='47')
    sid = 'us:cfr:47:76.601'
    n1 = _by_text(rows, 'Note 1 to')
    assert n1['parent'] == sid and 'continues' not in n1['attrs'] and n1['attrs']['note_to'] == 'section'
    assert _by_text(rows, 'Note to paragraph (a)(1)')['parent'] == _by_text(rows, '(1) Each year')['id']
    assert _by_text(rows, 'Note: A plain')['parent'] == _by_text(rows, '(b) The provisions')['id']


FORM_XML = _sec('''<P>(a) An owner may obtain a surety bond.</P>
<P>(b) The surety bond must be worded as follows:</P>
<HD1>Performance Bond</HD1>
<FP>Date bond executed:</FP>
<P>Such obligation does not apply to any of the following:</P>
<P>(a) Any obligation under a workers' compensation law;</P>
<P>(b) Bodily injury to an employee;</P>
<P>(c) Bodily injury arising from the ownership of an aircraft;</P>
<P>The Surety shall become liable on this bond obligation only when the Principal has failed.</P>
<P>(c) Under the terms of the bond, the surety will become liable.</P>
<P>(d) The owner who uses a surety bond must also establish a standby trust fund.</P>''', n='280.98', title='40')


def test_a_quoted_form_does_not_take_the_sections_addresses():

    rows, st = _rows(FORM_XML)
    assert st == 'settled'
    b = _by_text(rows, '(b) The surety bond')
    for start in ('Performance Bond', 'Date bond', '(a) Any obligation', '(c) Bodily injury', 'The Surety shall'):
        r = _by_text(rows, start)
        assert r['parent'] == b['id'] and r['attrs']['quoted_form'] and r['address'] is None, start
    assert _by_text(rows, '(c) Under the terms')['address'] == '40 CFR 280.98(c)'
    assert _by_text(rows, '(d) The owner')['address'] == '40 CFR 280.98(d)'


def test_a_quoted_form_takes_no_page_address():
    from us.build.loaders import cfr_tree
    rows, _ = _rows(FORM_XML)
    rr = [{**r, 'address': r['address']} for r in rows]
    ec = [{'title': '(c)', 'text': x, '_key': cfr_tree.norm_key(x, 400), 'from_id': False}
          for x in ['(c) Bodily injury arising from the ownership of an aircraft;']]
    import collections
    upd, facts, patch, left, checks = cfr_tree.adopt_section('us:cfr:40:280.98', rr, ec, 'gap', '2026-11-03', collections.Counter())
    assert not facts


def test_a_list_right_after_a_form_word_is_not_a_quoted_form():

    rows, st = _rows(_sec('''<P>(d) Engines.</P><P>(1) Spark ignition.</P><P>(2) Meet the following certification requirements:</P>
<P>(1) Engines under 50 hp.</P><P>(2) Engines of 130 hp or more.</P><P>(e) Other engines.</P>''', n='49.164', title='40'))
    assert not any(r['attrs'].get('quoted_form') for r in rows)


def test_a_list_after_a_colon_is_not_a_quoted_form():

    rows, st = _rows(_sec('''<P>(m) A main-dish product is a food that:</P><P>(1) Makes a major contribution to the meal by:</P>
<P>(i) Weighing at least 6 ounces; and</P><P>(ii) Containing 40 grams of food from the following groups:</P>
<P>(A) Bread;</P><P>(B) Fruits;</P><P>(3) Is represented as a main dish.</P><P>(n) Nutrition labeling.</P>''', n='317.313', title='9'), title='9')
    assert not any(r['attrs'].get('quoted_form') for r in rows)
    assert _by_text(rows, '(i) Weighing')['address'] == '9 CFR 317.313(m)(1)(i)'


RUNIN_XML = _sec('''<P>(a) <I>Applicability.</I> This subpart applies.</P>
<P>(b) <I>Emissions monitoring, reporting, and recordkeeping requirements.</I> (1) The owners and operators shall comply.</P>
<P>(i) First duty.</P>
<P>(2) The owners shall keep records.</P>
<P>(c) <I>Heading.</I> (1)(i) Combined run-in text.</P>
<P>(ii) Its sibling.</P>
<P><I>Renewable biomass.</I> (1) Materials from planted trees.</P>''', n='97.1006', title='40')


def test_run_in_subparagraph_gets_its_own_row_and_address():

    rows, st = _rows(RUNIN_XML)
    assert st == 'settled'
    b = next(r for r in rows if r['address'] == '40 CFR 97.1006(b)')
    b1 = next(r for r in rows if r['address'] == '40 CFR 97.1006(b)(1)')
    assert b['text'] == '(b) Emissions monitoring, reporting, and recordkeeping requirements.' and b['attrs']['run_in_heading']
    assert b1['text'] == '(1) The owners and operators shall comply.' and b1['parent'] == b['id'] and b1['attrs']['run_in']
    assert 'embedded' not in b['attrs']
    assert _by_text(rows, '(i) First duty')['parent'] == b1['id']
    assert _by_text(rows, '(2) The owners')['parent'] == b['id']


def test_run_in_markers_printed_together_and_after_a_term():
    rows, _ = _rows(RUNIN_XML)
    ci = next(r for r in rows if r['address'] == '40 CFR 97.1006(c)(1)(i)')
    assert ci['text'] == '(1)(i) Combined run-in text.' and ci['attrs']['implicit'] == ['(1)']
    assert _by_text(rows, '(ii) Its sibling')['parent'] == ci['parent']
    t1 = next(r for r in rows if r['address'] == '40 CFR 97.1006 “Renewable biomass” (1)')
    assert t1['text'] == '(1) Materials from planted trees.'
    assert _by_text(rows, 'Renewable biomass.')['text'] == 'Renewable biomass.'


def test_split_rows_keep_every_word():

    from lxml import etree
    import cfr
    rows, _ = _rows(RUNIN_XML)
    d8 = next(etree.fromstring(RUNIN_XML.encode()).iter('DIV8'))
    assert ' '.join(r['text'] for r in rows).split() == ' '.join(p['text'] for p in cfr.section_paras(d8)).split()


def test_labeled_flush_paragraphs_are_addressed():

    rows, st = _rows(_sec('''<P>(d) Statement.</P><P>(1) The regulatory provisions include:</P>
<FP-2>(i) Section 9EXM25-971-10 Definitions;</FP-2><FP-2>(ii) Section 9EXM25-971-40 Permitting.</FP-2>
<P>(2) Statement of legal authority.</P>''', n='282.96', title='40'))
    assert st == 'settled'
    assert _by_text(rows, '(i) Section 9EXM25-971-10')['address'] == '40 CFR 282.96(d)(1)(i)'
    assert _by_text(rows, '(ii) Section 9EXM25-971-40')['address'] == '40 CFR 282.96(d)(1)(ii)'
    assert _by_text(rows, '(2) Statement')['address'] == '40 CFR 282.96(d)(2)'


def test_labeled_flush_paragraph_read_only_when_it_fits():

    rows, st = _rows(_sec('<P>(a) First.</P><P>(b) Second, worded:</P><FP>(a) Quoted line.</FP><P>(c) Third.</P>'), title='29')
    assert st == 'settled'
    assert _by_text(rows, '(a) Quoted line')['attrs']['role'] == 'continuation'
    assert _by_text(rows, '(c) Third')['address'] == '29 CFR 20.81(c)'


FOOT_XML = _sec('''<P>(e) The ham was processed in one establishment; <SU>15</SU><FTREF/></P>
<FTNT><P><SU>15</SU> As a condition of entry, pork must also meet the Federal Meat Inspection Act.</P></FTNT>
<P>(f) Other rules.</P>
<P>(g) <I>Slicing.</I> (1) <I>The facility.</I> (i) The facility <SU>16</SU><FTREF/> must be inspected.</P>
<P>(ii) The facility must be separate.</P>
<FTNT><P><SU>16</SU> See footnote 15.</P></FTNT>''', n='94.17', title='9')


def test_parser_reads_footnotes():

    from lxml import etree
    import cfr
    assert cfr.PARSER_VERSION >= 5
    d8 = next(etree.fromstring(FOOT_XML.encode()).iter('DIV8'))
    ps = list(cfr.section_paras(d8))
    f = [p for p in ps if p['tag'] == 'FTNT']
    assert [p['footnote'] for p in f] == ['15', '16'] and 'Federal Meat Inspection Act' in f[0]['text']


def test_footnote_continues_the_paragraph_that_cites_it():
    rows, _ = _rows(FOOT_XML, title='9')
    assert _by_text(rows, '15 As a condition')['parent'] == _by_text(rows, '(e) The ham')['id']
    gi = next(r for r in rows if r['address'] == '9 CFR 94.17(g)(1)(i)')
    assert _by_text(rows, '16 See footnote')['parent'] == gi['id']


def test_text_check_ignores_the_space_at_a_split():

    src = (REPO / 'us/build/loaders/cfr_tree.py').read_text(encoding='utf-8')
    assert "''.join(''.join(joined.get(sid, [])).split()) != ''.join(txt.split())" in src
