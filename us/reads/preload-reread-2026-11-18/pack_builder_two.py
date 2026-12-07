"""Read penalty text and selected regulations. Write the excerpts and questions for the model."""


from us.build.resources import connect
import duckdb, json, sys, collections, os

db, cites_f, defs_f, out_f = sys.argv[1:5]
c = connect(db, read_only=True)
cites = [x['cite'] if isinstance(x, dict) else x for x in json.load(open(cites_f, encoding='utf-8'))]
defs = json.load(open(defs_f, encoding='utf-8'))


def sid(cite):
    t, _, rest = cite.partition(' CFR ')
    return f'us:cfr:{t}:{rest}'


def usc_cite(i):
    p = i.split(':')
    return f'{p[2]} U.S.C. {p[3]}' if len(p) >= 4 else i


limits = collections.defaultdict(set)
for tier, txt in c.execute("select tier_id, quote from penalty_limits where limit_kind='excludes' and quote is not null").fetchall():
    limits[tier.split('!')[0]].add(txt)
node_text = {}
STATUTORY = json.load(open(os.environ['STATUTORY'])) if os.environ.get('STATUTORY') else {}
RECOVERED = {}
if os.environ.get('RECOVERED'):
    for vid, kind, text, url, parent, attrs in connect().execute(
            f"select id, kind, text, source_url, parent, attrs from '{os.environ['RECOVERED']}' order by id").fetchall():
        if kind == 'rule_version':
            RECOVERED[parent] = {'id': vid, 'text': text, 'source_url': url, 'attrs': json.loads(attrs), 'paras': []}
    for vid, text, attrs in connect().execute(
            f"select id, text, attrs from '{os.environ['RECOVERED']}' where kind='paragraph'").fetchall():
        a = json.loads(attrs)
        sec = vid.split('@', 1)[0]
        if sec in RECOVERED:
            RECOVERED[sec]['paras'].append({'id': vid, 'text': text, 'order': a.get('order', 0)})
    for r in RECOVERED.values():
        r['paras'].sort(key=lambda p: p['order'])


def ntext(i):
    if i not in node_text:
        r = c.execute("select text from nodes where id=?", [i]).fetchone()
        node_text[i] = (r[0] if r else '') or ''
    return node_text[i]


def label_id(statute, lab):

    import re
    parts = re.findall(r'\(([^)]+)\)', lab or '')
    return f"{statute}#{'.'.join(parts)}" if parts else statute


subtree_cache = {}


def subtree(i):

    if i not in subtree_cache:
        if '#' not in i:
            subtree_cache[i] = ntext(i)
        else:
            rows = c.execute("select id, text from nodes where id = ? or id like ? order by id", [i, i + '.%']).fetchall()
            subtree_cache[i] = ' '.join(t for _, t in rows if t)
    return subtree_cache[i]


out = []
for cite in cites:
    s = sid(cite)
    row = c.execute("select id, label, text, parent, attrs from nodes where id=?", [s]).fetchone()
    if not row:
        out.append({'cite': cite, 'id': s, 'missing': True}); continue
    attrs = json.loads(row[4]) if row[4] else {}
    part = c.execute("select label from nodes where id=?", [row[3]]).fetchone() if row[3] else None

    def para_walk(root, prefix=''):
        kids = collections.defaultdict(list)
        for i, addr, text, parent, order in c.execute(
                "select id, address, text, parent, try_cast(json_extract_string(attrs,'$.order') as integer) from nodes "
                "where kind='paragraph' and (id like ? )", [root + '#%']).fetchall():
            kids[parent].append((order if order is not None else 10**9, i, addr, text))
        got = []

        def walk(p):
            for order, i, addr, text in sorted(kids.get(p, [])):
                got.append({'ref': prefix + i.split('#', 1)[1], 'address': addr, 'text': text or ''})
                walk(i)
        walk(root)
        return got, sum(len(v) for v in kids.values())
    paras, n_all = para_walk(s)
    sec_text = row[2] or ''
    text_source = {'kind': 'current'}
    if not sec_text.strip() and not paras:
        rv = c.execute("select rule_version_id, valid_from, valid_to, text_source from rule_versions where cfr_section_id=? "
                       "order by valid_from desc limit 1", [s]).fetchone()
        dash = c.execute("select id, text from nodes where kind='cfr_section' and id like ? and regexp_matches(id, ?) order by id",
                         [s + '-%', '^' + s.replace('.', '[.]') + '-[0-9A-Za-z]+$']).fetchall()
        if rv:
            vt = c.execute("select text, source_url from nodes where id=?", [rv[0]]).fetchone()
            sec_text = vt[0] or ''
            paras, n_all = para_walk(rv[0])
            text_source = {'kind': 'rule_version', 'rule_version_id': rv[0], 'valid_from': str(rv[1]), 'valid_to': str(rv[2]),
                           'text_source': rv[3], 'source_url': vt[1]}
        elif s in RECOVERED:
            r = RECOVERED[s]
            sec_text = r['text']
            paras = [{'ref': p['id'].split('#', 1)[1], 'address': None, 'text': p['text']} for p in r['paras']]
            n_all = len(paras)
            text_source = {'kind': 'recovered_version', 'rule_version_id': r['id'], 'source_url': r['source_url'],
                           'attrs': r['attrs'], 'provenance': 'official source + script (rv_recover.py)'}
        elif dash:
            paras, n_all = [], 0
            for did, dtext in dash:
                suffix = did.rsplit(':', 1)[1]
                got, n = para_walk(did, suffix + '/')
                if not got and dtext:
                    got, n = [{'ref': suffix + '/text', 'address': None, 'text': dtext}], 1
                paras += [{'ref': suffix + '/head', 'address': None, 'text': '\u00a7 ' + suffix}] + got
                n_all += n + 1
            text_source = {'kind': 'dash_sections', 'sections': [d[0] for d in dash]}
        elif s in STATUTORY:
            sec_text = STATUTORY[s]['text']
            paras, n_all = [{'ref': 'statutory_provision', 'address': None, 'text': sec_text}], 1
            text_source = {'kind': 'statutory_provision', 'group_head': STATUTORY[s]['group_head'], 'source_file': STATUTORY[s]['file']}
        else:
            text_source = {'kind': 'no_text', 'heading': attrs.get('heading') or '', 'stub': bool(attrs.get('stub'))}
    auth_stat = sorted({r[0] for r in c.execute("select src from edges where kind='authorizes' and dst=?", [s]).fetchall()})
    reach = collections.defaultdict(lambda: {'status': set(), 'basis': set(), 'phrases': set(), 'punishes': set(), 'grants': set(), 'paras': set()})
    for kind, st, basis, statute, phrase, act, ttext, tquote, subj, cconduct, cliable, grant, tparas, cpara in c.execute(
            "select r.penalty_kind, r.reach_status, r.reach_basis, r.statute_id, s.phrase, t.act_quote, g.target_text, g.quote, "
            "g.subject_words, cp.conduct_quote, cp.liable, r.grant_statute_id, t.paragraphs, cp.paragraph_id from regulation_reaches r "
            "left join penalty_scopes s on s.scope_id=r.scope_id left join penalty_targets g on g.target_id=r.target_id "
            "left join penalty_tiers t on (t.offense_id = r.owner_id or t.tier_id = r.owner_id) "
            "left join civil_penalties cp on cp.civil_penalty_id = r.owner_id "
            "where r.cfr_section_id=? and r.role='conduct'", [s]).fetchall():
        d = reach[(kind, statute)]; d['status'].add(st); d['basis'].add(basis)
        if grant:
            d['grants'].add(grant)
        if phrase:
            d['phrases'].add(phrase)
        if st in ('settled', 'unsettled'):
            sp = d.setdefault('by_status', {}).setdefault(st, {'paras': set(), 'punishes': set(), 'phrases': set()})
            if phrase:
                sp['phrases'].add(phrase)
            for x in ([label_id(statute, l) for l in (tparas or [])] if kind == 'criminal' else ([cpara] if cpara else [])):
                sp['paras'].add(x)
            sp['punishes'].add(((act if kind == 'criminal' else cconduct) or '', ttext or tquote or '', subj or '',
                                (cliable or '') if kind == 'civil' else ''))
        if st == 'unsettled':

            for x in ([label_id(statute, l) for l in (tparas or [])] if kind == 'criminal' else ([cpara] if cpara else [])):
                d['paras'].add(x)
            d['punishes'].add(((act if kind == 'criminal' else cconduct) or '', ttext or tquote or '', subj or '',
                               (cliable or '') if kind == 'civil' else ''))
    heads = dict(c.execute("select id, label from nodes where id in (select unnest(?))", [list({k[1] for k in reach})]).fetchall()) if reach else {}
    routes = {k: {'settled': [], 'unsettled': [], 'excluded': []} for k in ('criminal', 'civil')}
    for (kind, statute), d in sorted(reach.items()):
        e = {'statute_id': statute, 'cite': usc_cite(statute), 'heading': heads.get(statute, ''),
             'basis': sorted(x for x in d['basis'] if x), 'grants': sorted(d['grants'])}
        if 'settled' in d['status']:
            sp = d['by_status']['settled']
            e.update(scope_phrases=sorted(sp['phrases']),
                     punishes=[{'act': a, 'violating': t, 'subject_words': w, **({'liable': l} if l else {})}
                               for a, t, w, l in sorted(sp['punishes'])])
            paras_s = set(sp['paras'])
            if not paras_s:
                if kind == 'criminal':
                    for (pl,) in c.execute("select paragraphs from penalty_tiers where statute_id=?", [statute]).fetchall():
                        paras_s.update(label_id(statute, l) for l in (pl or []))
                else:
                    paras_s.update(x for (x,) in c.execute("select paragraph_id from civil_penalties where statute_id=? and paragraph_id is not null", [statute]).fetchall())
            ids = sorted(paras_s)
            ids = [x for x in ids if not any(x.startswith(y + '.') for y in ids)]
            pt = [subtree(x) for x in ids]
            e['penalty_text'] = [t for t in pt if t] or ([ntext(statute)] if ntext(statute) else [])
            if kind == 'criminal' and limits.get(statute):
                e['excludes'] = sorted(limits[statute])
            routes[kind]['settled'].append(e)
        elif 'unsettled' in d['status']:
            e.update(scope_phrases=sorted(d['phrases']),
                     punishes=[{'act': a, 'violating': t, 'subject_words': w, **({'liable': l} if l else {})}
                               for a, t, w, l in sorted(d['punishes'])])
            if not d['paras']:
                if kind == 'criminal':
                    for (pl,) in c.execute("select paragraphs from penalty_tiers where statute_id=?", [statute]).fetchall():
                        d['paras'].update(label_id(statute, l) for l in (pl or []))
                else:
                    d['paras'].update(x for (x,) in c.execute("select paragraph_id from civil_penalties where statute_id=? and paragraph_id is not null", [statute]).fetchall())
            ids = sorted(d['paras'])
            ids = [x for x in ids if not any(x.startswith(y + '.') for y in ids)]
            pt = [subtree(x) for x in ids]
            e['penalty_text'] = [t for t in pt if t] or ([ntext(statute)] if ntext(statute) else [])
            if kind == 'criminal' and limits.get(statute):
                e['excludes'] = sorted(limits[statute])
            routes[kind]['unsettled'].append(e)
        else:
            routes[kind]['excluded'].append(e)
    route_statutes = {e['statute_id'] for k in ('settled', 'unsettled') for e in routes['criminal'][k]}
    dctx = []
    for df in defs:
        if df['family'] not in ('deemed', 'status'):
            continue
        users = {st: u for st, u in df['users'].items() if st in route_statutes}
        if not users:
            continue
        hit = [cd for cd in df['conditions'] if set(cd['cites']) & set(auth_stat) or (not cd['cites'] and df['def_statute'] in auth_stat)]
        if not hit:
            continue
        dctx.append({'term': df['term'], 'family': df['family'], 'defined_in': usc_cite(df['def_statute']), 'def_id': df['def_id'],
                     'definition': (ntext(df['def_paragraph']) if df['def_paragraph'] != df['def_statute'] else df['quote']),
                     'conditions': [{'paragraph': cd['paragraph'].split('#', 1)[-1], 'text': ntext(cd['paragraph'])} for cd in hit],
                     'used_in_conduct_of': [{'statute': usc_cite(st), 'using_text': u['context']} for st, u in users.items()]})

    heading = attrs.get('heading') or row[1]
    part_heading = ' / '.join(x for x in (attrs.get('part_head'), (part[0] if part else '')) if x)
    out.append({'cite': cite, 'id': s, 'heading': heading, 'part_heading': part_heading,
                'authority': attrs.get('authority', []), 'authorizing_statutes': [usc_cite(x) for x in auth_stat],
                'section_text': sec_text, 'chars': len(sec_text) if text_source['kind'] == 'current' else max(len(sec_text), sum(len(p['text']) for p in paras)), 'paragraphs': paras, 'text_source': text_source,
                'n_paragraph_nodes': n_all, 'n_paragraphs_walked': len(paras), 'routes': routes, 'definitions': dctx})
tmp = out_f + '.tmp'
json.dump(out, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
os.replace(tmp, out_f)
ok = [x for x in out if not x.get('missing')]
print('sections', len(out), 'missing', len(out) - len(ok),
      'paragraph walk short', sum(1 for x in ok if x['n_paragraphs_walked'] != x['n_paragraph_nodes']),
      'no authority', sum(1 for x in ok if not x['authority']), 'chars', sum(x['chars'] for x in ok),
      'criminal unsettled', sum(len(x['routes']['criminal']['unsettled']) for x in ok),
      'civil unsettled', sum(len(x['routes']['civil']['unsettled']) for x in ok),
      'civil settled', sum(len(x['routes']['civil']['settled']) for x in ok),
      'max civil unsettled', max(len(x['routes']['civil']['unsettled']) for x in ok),
      'sections with definitions', sum(1 for x in ok if x['definitions']), 'definitions', sum(len(x['definitions']) for x in ok))
