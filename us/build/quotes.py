"""Check quotations against their source text and return matching spans."""


import re

SPLIT = re.compile(r'\s*(?:\.\.\.|…)\s*')


def _norm(s):
    s = (s or '').replace('“', '"').replace('”', '"').replace('‘', "'").replace('’', "'")
    return re.sub(r'\s+', ' ', s).strip()


def pieces(quote):

    return [p for p in (_norm(x) for x in SPLIT.split(quote or '')) if p]


def _in_order(ps, text):
    pos = 0
    for p in ps:
        i = text.find(p, pos)
        if i < 0:
            return False
        pos = i + len(p)
    return True


def restore_marks(text, footnotes):


    for f in reversed([f for f in (footnotes or []) if 'in' not in f]):
        text = text[:f['at']] + f['printed'] + text[f['at']:]
    return text


def quote_in_text(quote, text, footnotes=None):


    ps = pieces(quote)
    if not ps:
        return None
    if _in_order(ps, _norm(text)):
        return 'text'
    if footnotes and _in_order(ps, _norm(restore_marks(text or '', footnotes))):
        return 'text with footnote numbers'
    return None
