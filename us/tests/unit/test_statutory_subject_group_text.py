"""Check statutory subject group text using example records or a supplied database."""


import os
import tempfile

from us.sources.incremental import paragraphs as PG

XML = """<?xml version="1.0" encoding="UTF-8"?>
<DIV1 N="30" TYPE="TITLE"><DIV5 N="75" TYPE="PART"><HEAD>PART 75</HEAD>
<DIV6 N="B" TYPE="SUBPART"><HEAD>Subpart B</HEAD>
<P>Subpart lead text that stays on the subpart.</P>
<DIV8 N="75.159" TYPE="SECTION"><HEAD>§ 75.159 Records.</HEAD><P>(a) Keep records.</P></DIV8>
<DIV8 N="75.160" TYPE="SECTION"><HEAD>§ 75.160 Training programs.</HEAD></DIV8>
<DIV7 TYPE="SUBJGRP"><HEAD>[Statutory Provision]</HEAD>
<P>Every operator of a coal mine shall provide a program, approved by the Secretary, of training.</P>
<P>The program shall include instruction.</P>
<DIV8 N="75.161" TYPE="SECTION"><HEAD>§ 75.161 Plans.</HEAD><P>(a) File a plan.</P></DIV8>
</DIV7>
<DIV8 N="75.170" TYPE="SECTION"><HEAD>§ 75.170 Empty, no group after it.</HEAD></DIV8>
<DIV7 TYPE="SUBJGRP"><HEAD>[Other Group]</HEAD><P>Group lead that stays on the subpart.</P>
<DIV8 N="75.171" TYPE="SECTION"><HEAD>§ 75.171 X.</HEAD><P>(a) Y.</P></DIV8></DIV7>
<DIV8 N="75.180" TYPE="SECTION"><HEAD>§ 75.180 Has text.</HEAD><P>(a) Own text.</P></DIV8>
<DIV7 TYPE="SUBJGRP"><HEAD>[Statutory Provisions]</HEAD><P>Statutory text after a section with text of its own.</P>
<DIV8 N="75.181" TYPE="SECTION"><HEAD>§ 75.181 Z.</HEAD><P>(a) W.</P></DIV8></DIV7>
</DIV6></DIV5></DIV1>"""


def _xml():
    d = tempfile.mkdtemp(prefix='test_rul179_', dir=os.environ.get('TMPDIR') or None)
    p = os.path.join(d, 'title-30.xml')
    open(p, 'w', encoding='utf-8').write(XML)
    return d, p


def test_empty_section_takes_the_statutory_group_lead():
    d, p = _xml()
    try:
        P, F, status = PG.title_rows('30', p, ['75.159', '75.160', '75.161', '75.170', '75.171', '75.180', '75.181'])
        by = {}
        for r in P:
            by.setdefault(r['id'].split('#', 1)[0], []).append(r)
        got = ' '.join(r['text'] for r in by.get('us:cfr:30:75.160', []))
        assert got.startswith('Every operator of a coal mine shall provide a program') and 'instruction' in got, got
        assert all('statutory_provision_group' in r['attrs'] for r in by['us:cfr:30:75.160'])
        assert status['75.160'] != 'empty' and status['75.170'] == 'empty'
        assert 'us:cfr:30:75.170' not in by
        assert ' '.join(r['text'] for r in by['us:cfr:30:75.180']) == '(a) Own text.'
        assert ' '.join(r['text'] for r in by['us:cfr:30:75.161']) == '(a) File a plan.'
    finally:
        import shutil
        shutil.rmtree(d)


def test_the_subpart_no_longer_takes_that_lead():
    d, p = _xml()
    try:
        P, F, status = PG.container_title_rows('30', p, lambda el: ('us:cfr:30:75' if el.tag == 'DIV5' else 'us:cfr:30:75:subpart:B',
                                                                     '30 CFR 75'))
        txt = ' '.join(r['text'] for r in P if r['id'].startswith('us:cfr:30:75:subpart:B'))
        assert 'Every operator' not in txt and 'instruction' not in txt, txt
        assert 'Subpart lead text that stays on the subpart.' in txt
        assert 'Group lead that stays on the subpart.' in txt
        assert 'Statutory text after a section with text of its own.' in txt
    finally:
        import shutil
        shutil.rmtree(d)
