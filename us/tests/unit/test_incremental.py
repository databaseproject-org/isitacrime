"""Check incremental using example records or a supplied database."""


try:
    from us.build.atomic import atomic_write_text
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_write_text
import json
import os
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / 'us/sources/fetch'))


class Skip(Exception):
    pass


def _tmp():
    base = os.environ.get('TMPDIR') or str(Path(os.environ.get('RC_ROOT', Path.cwd())) / 'scratch')
    Path(base).mkdir(parents=True, exist_ok=True)
    return tempfile.mkdtemp(dir=base)


SECTION_XML = '''<?xml version="1.0"?>
<DIV1 N="21" TYPE="TITLE"><DIV5 N="1308" TYPE="PART"><HEAD>PART 1308</HEAD>
<AUTH><HED>Authority:</HED><PSPACE>21 U.S.C. 811, 812, 871(b). Link to an amendment published at 91 FR 68462, Oct. 30, 2026.</PSPACE></AUTH>
<DIV8 N="1308.13" TYPE="SECTION"><HEAD>§ 1308.13   Schedule III.</HEAD>
<P>(b) <I>Stimulants.</I> Any material containing the following:</P>
<DIV width="100%"><DIV class="gpotbl_div"><TABLE><THEAD></THEAD><TBODY>
<TR><TD class="left">(2) Benzphetamine</TD><TD class="right">1228</TD></TR>
<TR><TD class="left">(3) Centanafadine</TD><TD class="right">1641</TD></TR>
</TBODY></TABLE></DIV></DIV>
<FP-1>Flush text that is rule text.</FP-1>
<CITA TYPE="N">[39 FR 22142, June 20, 1974]</CITA>
</DIV8></DIV5></DIV1>'''


def _parse(xml):
    import cfr
    d = _tmp()
    p = Path(d) / 'title-21-2026-11-03.xml'
    atomic_write_text(p, xml)
    return cfr.parse_title(str(p))


def test_parser_keeps_table_text():

    s = _parse(SECTION_XML)[0]
    text = '\n'.join(p['text'] for p in s['paras'])
    assert '(3) Centanafadine | 1641' in text, text
    assert 'Flush text that is rule text.' in text, text
    assert '39 FR 22142' not in text
    assert [p['tag'] for p in s['paras']] == ['P', 'TABLE', 'TABLE', 'FP']


def test_parser_unchanged_without_tables():

    xml = SECTION_XML.split('<DIV width')[0] + '</DIV8></DIV5></DIV1>'
    s = _parse(xml)[0]
    assert s['paras'] == [{'tag': 'P', 'text': '(b) Stimulants. Any material containing the following:'}]


def test_authority_lines_fingerprinted():

    from us.sources.incremental import fingerprints as FP
    sec = {'n': '1.1', 'paras': [{'tag': 'P', 'text': 'x'}], 'authority': [{'level': 'part', 'text': 'Authority: 49 U.S.C. 5101-5128.'}]}
    sec_note = json.loads(json.dumps(sec))
    sec_note['authority'][0]['text'] += ' Link to an amendment published at 91 FR 49310, Aug. 4, 2026.'
    sec_new = json.loads(json.dumps(sec))
    sec_new['authority'][0]['text'] = 'Authority: 49 U.S.C. 5101-5128, 44701.'
    d = Path(_tmp())
    fps = {}
    for name, s in (('a', sec), ('b', sec_note), ('c', sec_new)):
        (d / name).mkdir()
        atomic_write_text(d / name / 'cfr_title49.json', json.dumps({'meta': {}, 'sections': [s]}))
        rows = FP._cfr_file_rows(str(d / name / 'cfr_title49.json'))
        fps[name] = {k: f for _, i, k, f, _, _ in rows}
    assert 'cfr_authority' in fps['a']
    assert fps['a']['cfr_authority'] == fps['b']['cfr_authority']
    assert fps['a']['cfr_authority'] != fps['c']['cfr_authority']
    assert fps['a']['cfr_section'] == fps['c']['cfr_section']


def test_fetch_method():

    import common
    from us.sources.incremental import sources
    assert sources.UA == common.UA == 'isitacrime.org research (contact: data@isitacrime.org)'
    assert sources.MIN_INTERVAL >= 1.0 and common.MIN_INTERVAL >= 1.0
    page = '<a href="releasepoints/us/pl/119/136/xml_usc01@119-136.zip">x</a> <a href="xml_uscAll@119-136.zip">all</a>'
    assert sources.olrc_release_point(page) == '119-136'
    assert 'govinfo' not in Path(sources.__file__).read_text().lower()


def test_fetch_only_amended_titles():

    from us.sources.incremental import sources
    titles = {'titles': [{'number': 1, 'latest_amended_on': '2026-10-01', 'up_to_date_as_of': '2026-11-04'},
                         {'number': 2, 'latest_amended_on': '2026-11-04', 'up_to_date_as_of': '2026-11-04'},
                         {'number': 35, 'reserved': True, 'up_to_date_as_of': '2026-11-04'}]}
    saved = sources.http_get, sources.ecfr_files, sources.releases_on_disk, sources.current_release
    try:
        sources.http_get = lambda url, **k: json.dumps(titles).encode() if url.endswith('titles.json') else b'xml_usc01@119-136.zip'
        sources.ecfr_files = lambda: {1: {'2026-11-03': Path('a')}, 2: {'2026-11-03': Path('b')}}
        sources.releases_on_disk = lambda: {'119-136': set(sources.USC_TITLES)}
        sources.current_release = lambda: '119-136'
        todo, (rp, missing) = sources.fetch(run=False, log=lambda *a: None)
    finally:
        sources.http_get, sources.ecfr_files, sources.releases_on_disk, sources.current_release = saved
    assert todo == [(2, '2026-11-04')], todo
    assert rp == '119-136' and missing == []


def test_pipeline_has_no_stub_steps():

    from us.sources.incremental import deps, run
    src = Path(run.__file__).read_text() + Path(deps.__file__).read_text()
    assert 'STUB' not in src
    names = [s[0] for s in deps.STEPS]
    for n in ('fetch', 'parse', 'plan', 'text', 'store', 'promote', 'fingerprints'):
        assert n in names, n
    for n in names:
        assert f"name == '{n}'" in Path(run.__file__).read_text(), f'step {n} not handled in run.py'


def test_run_executes_steps_in_order():

    from us.sources.incremental import run, update
    called = []
    saved = {k: getattr(update, k) for k in ('step_parse', 'step_usc', 'step_plan', 'step_text')}
    saved_report = run.plan_report
    try:
        update.step_parse = lambda *a, **k: called.append('parse')
        update.step_usc = lambda *a, **k: called.append('usc')
        update.step_plan = lambda *a, **k: called.append('plan') or {}
        update.step_text = lambda *a, **k: called.append('text')
        run.plan_report = lambda plan: ('plan', 3)
        from us.sources.incremental import paths
        saved_work = paths.UPDATE_WORK
        paths.UPDATE_WORK = Path(_tmp())
        run.main(['--to', 'text'])
        paths.UPDATE_WORK = saved_work
    finally:
        for k, v in saved.items():
            setattr(update, k, v)
        run.plan_report = saved_report
    assert called == ['parse', 'usc', 'plan', 'text'], called


def test_paths_need_no_archived_inputs():


    from us.sources.incremental import paths
    text = ''.join(Path(paths.__file__).with_name(n).read_text() for n in ('paths.py', 'fingerprints.py', 'deps.py', 'run.py', 'update.py'))
    for bad in ('local_rules/out', 'placetype_v2', 'all_titles_v'):
        assert bad not in text, bad
    assert 'RC_COLD_STAGE' in Path(paths.__file__).read_text()


def test_place_entries_from_staging():

    from us.sources.incremental import fingerprints as FP, paths
    if not list(paths.PLACES_STAGING.glob('nodes__place_entries_*.parquet')):
        raise Skip('no staged places layer')
    rows = FP.entry_rows()
    assert len(rows) > 1000 and all(r['kind'] == 'place_entry' for r in rows[:10])


def test_outline_and_paragraph_rows():

    from lxml import etree
    from us.sources.incremental import paragraphs as PG
    d8 = next(etree.fromstring(SECTION_XML.encode()).iter('DIV8'))
    rows, facts, st = PG.section_rows('21', d8, '2026-11-05')
    assert st == 'settled'
    a = [json.loads(r['attrs']) for r in rows]
    assert a[0]['role'] == 'structural' and a[1]['role'] == 'continuation' and rows[1]['parent'] == rows[0]['id']
    assert any(f['value'] == '21 CFR 1308.13(b)' for f in facts)


DROPPED_XML = '''<?xml version="1.0"?>
<DIV1 N="7" TYPE="TITLE"><DIV5 N="93" TYPE="PART"><HEAD>PART 93</HEAD>
<DIV8 N="93.12" TYPE="SECTION"><HEAD>§ 93.12   Test.</HEAD>
<P>(a) <I>Testing services.</I> Analyses are made at:</P>
<FP-2>(1) USDA, AMS, S&amp;T</FP-2>
<FP1-2>1211 Schley Avenue, Albany, GA 31707.</FP1-2>
<P-2>Genus Pseudomonas</P-2>
<P>(b) The value is computed by the following equation:</P>
<MATH DEEP="29" SPAN="2"><img src="/graphics/er26ja04.012.gif"/></MATH>
<EXAMPLE><HED>Example 1.</HED><PSPACE>See <MATH><img src="/graphics/er01ja01.001.gif"/></MATH> above.</PSPACE></EXAMPLE>
<CITA TYPE="N">[59 FR 29372, June 7, 1994]</CITA>
<HED1>Group 4200—Grazing Administration</HED1>
</DIV8></DIV5><DIV5 N="94" TYPE="PART"><HEAD>PART 94</HEAD></DIV5></DIV1>'''


def test_parser_keeps_dropped_types():


    s = _parse(DROPPED_XML)[0]
    tags = [p['tag'] for p in s['paras']]
    texts = [p['text'] for p in s['paras']]
    assert tags == ['P', 'FP', 'FP', 'P-2', 'P', 'MATH', 'EXAMPLE'], tags
    m = s['paras'][5]
    assert m['text'] == '[Equation image ER26JA04.012]' and m['image_url'] == 'https://img.federalregister.gov/ER26JA04.012/ER26JA04.012_large.png'
    assert '[Equation image ER01JA01.001]' in texts[6]
    assert not any('Group 4200' in t for t in texts)
    assert s['trailing_headings'] == [{'text': 'Group 4200—Grazing Administration', 'introduces': 'part 94'}]


def test_example_addresses():


    from us.build.loaders import cfr_tree as CT
    sid = 'us:cfr:26:1.1-1'
    rows = [{'id': f'{sid}#p0', 'text': '(f) Examples. The following examples illustrate this section:', 'label': '(f)', 'parent': sid,
             'attrs': {'role': 'structural', 'depth': 0, 'chain': '(f)', 'tag': 'P'}},
            {'id': f'{sid}#p1', 'text': 'Example 1. A is a taxpayer.', 'label': None, 'parent': f'{sid}#p0',
             'attrs': {'role': 'continuation', 'continues': f'{sid}#p0', 'tag': 'EXAMPLE'}},
            {'id': f'{sid}#p2', 'text': 'Year | Amount', 'label': None, 'parent': f'{sid}#p0',
             'attrs': {'role': 'continuation', 'continues': f'{sid}#p0', 'tag': 'TABLE'}},
            {'id': f'{sid}#p3', 'text': 'Example (2). B is not.', 'label': None, 'parent': f'{sid}#p0',
             'attrs': {'role': 'continuation', 'continues': f'{sid}#p0', 'tag': 'EXAMPLE'}}]
    addr = {f'{sid}#p0': {'value': '26 CFR 1.1-1(f)'}}
    import collections
    new = CT.example_addresses(sid, '26 CFR 1.1-1', rows, addr, collections.Counter())
    assert new == {f'{sid}#p1': '26 CFR 1.1-1(f) “Example 1”', f'{sid}#p3': '26 CFR 1.1-1(f) “Example (2)”'}
    assert rows[2]['parent'] == f'{sid}#p1' and rows[2]['attrs']['continues'] == f'{sid}#p1'
    assert rows[1]['attrs']['role'] == 'structural' and rows[1]['attrs']['depth'] == 1


ACCOUNTS_XML = '''<?xml version="1.0"?>
<DIV1 N="18" TYPE="TITLE"><DIV5 N="101" TYPE="PART"><HEAD>PART 101</HEAD>
<HED1>Definitions</HED1>
<P>5. A. Associated companies means companies that control the utility.</P>
<P>B. Control means the power to direct.</P>
<CITA TYPE="N">[32 FR 20241] <HD1>General Instructions</HD1></CITA>
<P>1-1 Classification. (a) Carriers are grouped as follows:</P>
<P>(b) The class is set by revenue.</P>
<HED1>Balance Sheet Accounts <HD5>101 Electric plant in service.</HD5></HED1>
<P>A. This account shall include:</P>
<P>(1) Land;</P>
<P>(2) Structures. <HD5>101.1 Property under capital leases.</HD5></P>
<P>A. This account shall include leased plant.</P>
<P>(1) Records shall be kept.</P>
</DIV5></DIV1>'''


def test_accounts_rows():

    from lxml import etree
    from us.sources.incremental import paragraphs as PG
    part = next(etree.fromstring(ACCOUNTS_XML.encode()).iter('DIV5'))
    blocks = PG.container_blocks(part)
    texts = [p['text'] for _, p in blocks]
    assert texts[-3] == '101.1 Property under capital leases.' and texts[-4] == '(2) Structures.', texts
    assert PG.is_accounts(blocks)
    rows, facts, st = PG.accounts_rows('us:cfr:18:101', '18 CFR part 101', blocks, '2026-11-08', {'cite': '18 CFR part 101'})
    got = {f['value'] for f in facts}
    for want in ('18 CFR part 101 Definitions', '18 CFR part 101 Definition 5', '18 CFR part 101 Definition 5(B)',
                 '18 CFR part 101 General Instructions', '18 CFR part 101 General Instruction 1-1(b)',
                 '18 CFR part 101 Account 101(A)(2)', '18 CFR part 101 Account 101.1(A)(1)'):
        assert want in got, (want, sorted(got))
    assert st == 'settled'


def test_page_ids_read_as_addresses():

    from us.build.loaders import cfr_tree as CT
    ec = CT.ecfr_paras('<p class="indent-2" id="p-310.4(a)(1)"><span>(1)</span> Text.</p><p data-title="1.4(a)">(a) X</p>')
    assert [e['title'] for e in ec] == ['310.4(a)(1)', '1.4(a)']
