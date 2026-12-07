"""Check external subsection references using example records or a supplied database."""


from us.build.loaders.usc_tree import USC_OF_SUB, USC_SCOPE, USC_SUB


def test_list_of_another_section_is_not_an_inside_reference():
    for t in ('subsections (a), (b), or (c)(1) of section 5803 of this title',
              'subsection (b)(2) of section 1 of title 18',
              'subsections (a) and (c)(1) of title 10'):
        assert not list(USC_SUB.finditer(t)), t
    assert not list(USC_OF_SUB.finditer('paragraph (1) of subsection (a)(2) of section 7 of this title'))


def test_inside_references_still_found():
    assert [m.group(1).strip() for m in USC_SUB.finditer('as provided in subsections (a) and (b), the Secretary')] == ['(a) and (b),'] or \
        [m.group(1).strip() for m in USC_SUB.finditer('as provided in subsections (a) and (b), the Secretary')] == ['(a) and (b)']

    assert not list(USC_SUB.finditer('under subsection (c)(1) of this section'))
    assert [m.group(2).strip() for m in USC_SCOPE.finditer('under subsection (c)(1) of this section')] == ['(c)(1)']
    assert len(list(USC_OF_SUB.finditer('paragraph (2) of subsection (b) shall apply'))) == 1
