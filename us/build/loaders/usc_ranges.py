"""Expand statutory range citations into section identifiers for the rules database."""


import re

_NUM = re.compile(r'^(.*?)(\d+)$')
_LET = re.compile(r'^(\d+)([a-z]+)$')


def is_range(key):
    return ',_' in key or '_to_' in key


def _span(a, b):

    ma, mb = _NUM.match(a), _NUM.match(b)
    if ma and mb and ma.group(1) == mb.group(1):
        i, j = int(ma.group(2)), int(mb.group(2))
        if i < j and j - i <= 1000:
            return [f'{ma.group(1)}{k}' for k in range(i, j + 1)], 'number span'
        return None, 'number span runs backwards or is too long'
    la, lb = _LET.match(a), _LET.match(b)
    if la and lb and la.group(1) == lb.group(1):
        base, x, y = la.group(1), la.group(2), lb.group(2)
        if len(x) == len(y) == 1 and x < y:
            return [base + chr(c) for c in range(ord(x), ord(y) + 1)], 'letter span'
        if len(x) == len(y) and len(set(x)) == len(set(y)) == 1 and x[0] < y[0]:
            return [base + chr(c) * len(x) for c in range(ord(x[0]), ord(y[0]) + 1)], 'letter span'
        return None, 'letter span of another form'
    if re.fullmatch(r'\d+', a) and lb and lb.group(1) == a and len(lb.group(2)) == 1:
        return [a] + [a + chr(c) for c in range(ord('a'), ord(lb.group(2)) + 1)], 'letter span'
    return None, 'span of another form'


def _named(member, note):
    return re.search(rf'(?<![\w\-–]){re.escape(member)}(?![\w\-–])', note.replace('–', '-')) is not None


def members_of(key, note=''):

    out, hows = [], []
    for item in key.split(',_'):
        if '_to_' in item:
            a, _, b = item.partition('_to_')
            ms, how = _span(a, b)
            if ms is None:
                return None, how
            if how == 'letter span' and not all(_named(m, note) for m in ms[1:-1]):
                return None, 'letter span whose members the note does not name'
            out += ms
            hows.append(how)
        else:
            out.append(item)
            hows.append('list')
    return out, ' + '.join(dict.fromkeys(hows))


_SEC = re.compile(r'^(\d+)([A-Za-z]*)((?:-[0-9A-Za-z]+)*)$')
_DASH = re.compile(r'^(\d*)([A-Za-z]*)$')


def sort_key(sec):


    m = _SEC.match(sec or '')
    if not m:
        return None
    parts = []
    for p in m.group(3).split('-')[1:]:
        d = _DASH.match(p)
        if not d:
            return None
        parts.append((int(d.group(1)) if d.group(1) else -1, (len(d.group(2)), d.group(2).lower())))
    return (int(m.group(1)), (len(m.group(2)), m.group(2).lower()), tuple(parts))


def spans_of(key):


    out = []
    for item in key.split(',_'):
        a, _, b = item.partition('_to_')
        out.append((a, b or a))
    return out


def span_bounds(key):

    s = spans_of(key)
    return s[0][0], s[-1][1]


class Ranges:


    def __init__(self, keys):
        self.items = []
        for k in keys:
            for a, b in spans_of(k):
                ka, kb = sort_key(a), sort_key(b)
                if ka is not None and kb is not None and ka <= kb:
                    self.items.append((ka, kb, k))

    def containing(self, sec):

        k = sort_key(sec)
        if k is None:
            return None
        hits = [(kb[0] - ka[0], key) for ka, kb, key in self.items if ka <= k <= kb]
        return min(hits)[1] if hits else None

    def containing_span(self, a, b):

        ka, kb = self.containing(a), self.containing(b)
        return ka if ka is not None and ka == kb else None


def range_members(sections, order=None):


    real = {k for k in sections if not is_range(k)}
    taken, out = set(), {}
    for k in (order or list(sections)):
        if not is_range(k):
            continue
        rec = sections[k]
        if rec.get('paras'):
            continue
        ms, how = members_of(k, rec.get('notes') or '')
        if ms is None:
            continue
        ms = [m for m in ms if m not in real and m not in taken]
        if not ms:
            continue
        taken.update(ms)
        out[k] = (ms, how)
    return out
