"""Check rule citations in opinion text and record the links removed."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import connect_database, database_path, require_working_root
import gzip
import json
import os
import re
import sys
import duckdb
HERE = os.path.dirname(os.path.abspath(__file__))
from us.build.loaders.enforcement import database as duck
from us.build.loaders.enforcement import paths as paths
RAW = f'{paths.CASELAW}/opinions/raw/opinions'
DEFAULT_DB = duck.ENFORCEMENT_DB
RAW = os.environ.get('RC_OPINION_TEXTS') or RAW
EXTRA = os.environ.get('RC_EXTRA_TEXTS') or os.path.join(RAW, 'extra_texts')
DB = database_path('RC_DB') or DEFAULT_DB
CHARGE = re.compile('charg|convict|indict|count[s]?\\b|plead|plea\\b|guilty|violat|sentenc|prosecut|informatio|offen[cs]e|constru|interpret|element|willful|knowing|mens rea|penalt|unconstitution|vague|delegat|held|hold|we conclude|requires?\\b|prohibit|forfeit|fine[sd]?\\b', re.I)
SIGNAL = re.compile('\\b(see|e\\.\\s?g\\.|cf\\.|accord|compare|see also)\\b[^.;]{0,120}$', re.I)
FOOT_LINE = re.compile('^\\s*(?:\\[?\\d{1,3}\\]?|n\\.\\s?\\d{1,3}|FN\\s?\\d{1,3}|\\*\\d{1,3})\\s+(?!U\\.|C\\.|F\\.|S\\.|Stat|L\\.|Fed|CFR|USC|[0-9])[A-Z"\\u201c(]')
SEP = re.compile('\\s*(?:,\\s*(?:and|or)\\b|,|;?\\s*\\band\\b|&|\\bor\\b|\\bthrough\\b|\\bto\\b)\\s*')
NEXT_TITLE = '(?!\\s*(?:U\\.?\\s?S\\.?\\s?C|C\\.?\\s?F\\.?\\s?R|U\\.\\s?S\\.|F\\.\\s?\\d|S\\.\\s?Ct|Stat\\.))'

def texts_for(clusters):
    out = {}
    with gzip.open(f'{RAW}/op_full.jsonl.gz', 'rt') as f:
        for line in f:
            r = json.loads(line)
            c = r['cluster_id']
            if c in clusters and len(r['text']) > len(out.get(c, ('', ''))[0]):
                out[c] = (r['text'], 'full')
    ctx = {}
    with open(f'{RAW}/op_ctx.jsonl') as f:
        for line in f:
            r = json.loads(line)
            c = r['cluster_id']
            if c in clusters and c not in out:
                ctx.setdefault(c, []).extend(r['usc_ctx'] + r['cfr_ctx'])
    for c, ws in ctx.items():
        out[c] = ('\n[...]\n'.join(ws), 'context windows')
    return out

def full_cite_re(kind, title):
    if kind == 'usc':
        head = f'(?<![\\d.]){title}\\s*U\\.?\\s?S\\.?\\s?C\\.?\\s?(?:A\\.?|S\\.?)?'
        item = '\\d+[a-zA-Z]{0,4}(?:-\\d+[a-zA-Z]?)?(?:\\s?\\([^)\\s]{1,6}\\))*'
    else:
        head = f'(?<![\\d.]){title}\\s*C\\.?\\s?F\\.?\\s?R\\.?'
        item = '\\d+(?:\\.\\d+[a-z]?(?:-\\d+)?)?(?:\\s?\\([^)\\s]{1,6}\\))*'
    return re.compile(head + '\\s*(?:§§?|&sect;|SS?(?=\\s\\d)|[Ss]ec(?:tions?|s?)\\.?|[Pp]arts?|[Pp]t\\.)?\\s*' + f'({item}(?!\\d)(?:{SEP.pattern}(?:§\\s*)?{item}(?!\\d){NEXT_TITLE})*)')

def base_of(item):
    return re.sub('\\s*\\(.*', '', item, flags=re.S).strip().lower()

def named_spans(text, kind, title, sec):
    spans = []
    for m in full_cite_re(kind, title).finditer(text):
        items = [x for x in SEP.split(m.group(1)) if x]
        for it in items:
            it = it.lstrip('§ ').strip()
            b = base_of(it)
            if b == sec.lower() or (kind == 'cfr' and b == sec.lower()):
                spans.append(m.span())
                break
    return spans

def bare_spans(text, sec):
    s = re.escape(sec)
    return [m.span() for m in re.finditer(f'(?:§§?|[Ss]ection|[Ss]ec\\.)\\s*{s}(?![0-9A-Za-z.])', text)]
NUM_LINE = re.compile('\\n[ \\t]*(\\d{1,3})[ \\t]*\\n(?:[ \\t]*\\n)*(?:[ \\t]*\\.[ \\t]*\\n)?')
_zone = {}

def footnote_zone(text):
    k = id(text)
    if k not in _zone:
        z = len(text) + 1
        for m in NUM_LINE.finditer(text, int(len(text) * 0.4)):
            if m.group(1) == '1':
                rest = text[m.end():]
                if re.search('\\n[ \\t]*2[ \\t]*\\n', rest) or len(rest) < len(text) * 0.25:
                    z = m.start()
                    break
        f = text.find('FOOTNOTES')
        if f >= 0:
            z = min(z, f)
        _zone[k] = z
    return _zone[k]

def in_footnote(text, pos):
    if pos >= footnote_zone(text):
        return True
    last = None
    for m in NUM_LINE.finditer(text, max(0, pos - 4000), pos):
        last = m
    if last is not None and (not re.search('\\n[ \\t]*\\n', text[last.end():pos])):
        return True
    line_start = text.rfind('\n', 0, pos) + 1
    para_start = max(text.rfind('\n\n', 0, pos), 0)
    return bool(FOOT_LINE.match(text[line_start:pos])) or bool(FOOT_LINE.match(text[para_start:pos].lstrip('\n')))

def sentence(text, a, b):
    s = max(text.rfind('. ', 0, a), text.rfind('\n\n', 0, a), 0)
    e = text.find('. ', b)
    return text[s:e if e > 0 else b + 300][:900]

def classify(text, kind, title, sec, other_titles):
    named = named_spans(text, kind, title, sec)
    if not named and kind == 'usc' and bare_spans(text, sec) and re.search(f'(?<![\\d.]){title}\\s*U\\.?\\s?S\\.?\\s?C', text) and (not other_titles(text, sec)):
        named = bare_spans(text, sec)
    if not named:
        if other_titles(text, sec):
            return ('section number only under another title', 'none', None, False)
        if re.search(f'(?<![\\w.]){re.escape(sec)}(?![0-9A-Za-z])', text):
            return ('section number only as a page or other number', 'none', None, False)
        return ('target not named', 'none', None, False)
    mentions = named + [s for s in bare_spans(text, sec) if not any((a <= s[0] < b for a, b in named))]
    body, charge = (0, False)
    for a, b in mentions:
        if in_footnote(text, a):
            continue
        sent = sentence(text, a, b)
        string_cite = bool(SIGNAL.search(text[max(0, a - 160):a])) and (not CHARGE.search(text[max(0, a - 160):a]))
        if string_cite:
            continue
        body += 1
        if CHARGE.search(sent):
            charge = True
    loc = 'body' if body else 'footnote or string cite only'
    strength = 'about' if body and (charge or len(mentions) >= 3) else 'passing'
    return ('named with title', loc, strength, charge)

def main():
    con = connect_database(DB)
    cols = [r[0] for r in con.execute('describe opinion_links').fetchall()]
    if 'link_strength' in cols:
        if con.execute("select count(*) from information_schema.tables where table_name = 'dropped_opinion_links'").fetchone()[0]:
            keep = [c for c in cols]
            con.execute(f'insert into opinion_links ({', '.join(keep)}) select {', '.join(keep)} from dropped_opinion_links')
            con.execute('drop table dropped_opinion_links')
        con.execute('update opinion_links set holding_or_dicta = holding_or_dicta_as_read')
        for c in ('match_basis', 'mention_location', 'link_strength', 'holding_or_dicta_as_read', 'drop_reason'):
            con.execute(f'alter table opinion_links drop column if exists {c}')
    con.execute('alter table opinion_links add column link_key bigint')
    con.execute('create or replace temp sequence _s start 1')
    con.execute("update opinion_links set link_key = nextval('_s')")
    rows = con.execute('select link_key, document_id, coalesce(statute_id, cfr_section_id), link_route, holding_or_dicta, relevance from opinion_links').fetchall()
    clusters = {d.split(':', 1)[1] for _, d, *_ in rows if d.startswith('cl-opinion:')}
    texts = texts_for(clusters)
    for fn in os.listdir(EXTRA) if os.path.isdir(EXTRA) else []:
        if fn.endswith('.txt'):
            texts['opinion:' + fn[:-4]] = (open(os.path.join(EXTRA, fn), errors='replace').read(), 'full')

    def other_titles(text, sec):
        return bool(re.search(f'\\d+\\s*(?:U\\.?\\s?S\\.?\\s?C|C\\.?\\s?F\\.?\\s?R)\\.?\\s*(?:§§?|[Ss]ec\\w*\\.?|[Pp]art)?\\s*{re.escape(sec)}(?![0-9A-Za-z])', text))
    out = []
    for key, doc, target, route, hd, rel in rows:
        _, kind, title, sec = target.split(':', 3)
        if route == 'caselaw_candidate' and (rel or '') == 'none':
            out.append((key, 'not checked', 'unknown', None, hd, "the reader graded this opinion not relevant to the provision (relevance 'none')"))
            continue
        t = texts.get(doc.split(':', 1)[1] if doc.startswith('cl-opinion:') else doc)
        if not t:
            out.append((key, 'no text stored', 'unknown', None, hd, None))
            continue
        basis, loc, strength, charge = classify(t[0], kind, title, sec, other_titles)
        if basis != 'named with title':
            reason = basis
            if doc == 'opinion:findlaw-2094745':
                reason = 'literature row without a CourtListener id, attached to another opinion; ' + basis
            out.append((key, basis, loc, None, hd, reason))
            continue
        if (rel or '') == 'incidental':
            strength = 'passing'
        new_hd = hd
        if hd == 'holding' and strength != 'about':
            new_hd = 'passing mention'
        if hd == 'description of the charge' and (not (strength == 'about' and charge)):
            new_hd = 'passing mention'
        out.append((key, basis, loc, strength, new_hd, None))
    con.execute('create or replace temp table _chk (link_key bigint, match_basis varchar, mention_location varchar, link_strength varchar, new_hd varchar, drop_reason varchar)')
    con.executemany('insert into _chk values (?, ?, ?, ?, ?, ?)', out)
    con.execute('alter table opinion_links add column holding_or_dicta_as_read varchar')
    con.execute('update opinion_links set holding_or_dicta_as_read = holding_or_dicta')
    for c in ('match_basis', 'mention_location', 'link_strength', 'drop_reason'):
        con.execute(f'alter table opinion_links add column {c} varchar')
    con.execute("""update opinion_links l set match_basis = c.match_basis, mention_location = c.mention_location, link_strength = c.link_strength,
                   holding_or_dicta = c.new_hd, drop_reason = c.drop_reason from _chk c where c.link_key = l.link_key""")
    con.execute('create or replace table dropped_opinion_links as select * from opinion_links where drop_reason is not null')
    con.execute('delete from opinion_links where drop_reason is not null')
    con.execute('alter table opinion_links drop column drop_reason')
    con.execute('alter table opinion_links drop column link_key')
    con.execute('alter table dropped_opinion_links drop column link_key')
    stats = {'kept': con.execute('select link_route, count(*) from opinion_links group by 1 order by 1').fetchall(), 'dropped': con.execute('select link_route, drop_reason, count(*) from dropped_opinion_links group by all order by all').fetchall(), 'retagged': con.execute('select link_route, holding_or_dicta_as_read, holding_or_dicta, count(*) from opinion_links where holding_or_dicta is distinct from holding_or_dicta_as_read group by all order by all').fetchall(), 'strength': con.execute('select link_route, link_strength, count(*) from opinion_links group by all order by all').fetchall()}
    print(json.dumps(stats, indent=1, default=str))
    con.close()
if __name__ == '__main__':
    require_working_root()
    main()
