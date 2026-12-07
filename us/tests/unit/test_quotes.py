"""Check quotes using example records or a supplied database."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))


def test_quote_matches_clean_text():
    from us.build.quotes import quote_in_text
    assert quote_in_text('fined under this title ... not more than 1 year', 'shall be fined under this title or imprisoned not more than 1 year') == 'text'
    assert quote_in_text('“knowingly”', 'whoever "knowingly" does') == 'text'
    assert quote_in_text('not in it', 'some text') is None


def test_quote_with_a_footnote_number():

    from us.build.quotes import quote_in_text
    clean = 'imprisonment not more than 1 year'
    fns = [{'number': '2', 'at': 16, 'printed': ' 2', 'id': 'fn1', 'text': 'So in original.'}]
    assert quote_in_text('imprisonment not 2 more than 1 year', clean, fns) == 'text with footnote numbers'
    assert quote_in_text('imprisonment not more than 1 year', clean, fns) == 'text'
    assert quote_in_text('imprisonment not 2 more', clean, [dict(fns[0], **{'in': 'heading'})]) is None
