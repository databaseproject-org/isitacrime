"""Load classifications of CFR prohibitions and the provisions that reach them."""


import argparse
from us.build.resources import connect
import collections
import gzip
import hashlib
import json
import re
from pathlib import Path

import duckdb

from us.build.lib import write_typed

COUNTED = ('public duty', 'regulated duty')
KINDS = ('public duty', 'regulated duty', 'pointer', 'condition', 'government duty')
ANSWERS = ('yes', 'no', 'unclear')
YN = {'yes': True, 'no': False}


def statute_id(cite):
    m = re.fullmatch(r'(\d+)\s+U\.S\.C\.\s+(\S+)', (cite or '').replace('§', '').strip())
    return f'us:usc:{m.group(1)}:{m.group(2)}' if m else None


def section_id(cite):


    m = re.fullmatch(r'(\d+)\s+CFR\s+(.+)', (cite or '').strip())
    return f'us:cfr:{m.group(1)}:{m.group(2)}' if m else None


def as_list(v):

    if isinstance(v, str):
        import ast
        return ast.literal_eval(v) if v.strip().startswith('[') else []
    return v or []


def ref_key(ref):
    return re.sub(r'#\d+$', '', (ref or '').strip().strip('[]').strip())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--component', required=True)
    ap.add_argument('--tree', required=True)
    ap.add_argument('--db', required=True)
    ap.add_argument('--staging', required=True)
    a = ap.parse_args()
    comp, tree = Path(a.component), Path(a.tree)
    man = json.load(open(comp / 'out' / 'answer_sets.json', encoding='utf-8'))
    con = connect()
    con.execute(f"attach '{a.db}' as rb (read_only)")
    rep = collections.Counter()


    secs, links = {}, []
    order = {s['set']: i for i, s in enumerate(man['sets'])}
    for s in man['sets']:
        f = tree / s['file']
        if hashlib.sha256(f.read_bytes()).hexdigest() != s['sha256']:
            raise SystemExit(f'{f}: SHA-256 differs from the manifest')
        d = json.load(open(f, encoding='utf-8'))
        if s['shape'] == 'link_answers':
            links += [dict(x, _set=s['set']) for x in d['answers']]
            continue
        recs = d if s['shape'] == 'by_cite' else d['sections']
        gone = set()


        held = set()
        if s.get('hold_sections'):
            held = {x['cite'] for x in json.load(open(tree / s['hold_sections'], encoding='utf-8'))['sections']}
        if s.get('drop_questions'):
            gone = {(g['cite'], g['kind'], g['statute']) for g in json.load(open(tree / s['drop_questions'], encoding='utf-8'))}
        for cite, e in recs.items():
            if cite.startswith('_'):
                continue
            if cite in held:
                rep[f"{s['set']}: sections held at the earlier read's call"] += 1
                continue
            if cite in secs:
                rep[f"{s['set']} replaces {secs[cite]['_set']}"] += 1
            e = dict(e, _set=s['set'], _gone=gone, _prov=s.get('provenance_kind'))
            secs[cite] = e
        rep[f"set {s['set']}"] += len([c for c in recs if not c.startswith('_') and c not in held])


    acts = {}
    for name, rel in man['acts'].items():
        with gzip.open(tree / rel, 'rt', encoding='utf-8') as fh:
            for line in fh:
                r = json.loads(line)
                acts[r['cite']] = r
    ids = {r[0] for r in con.execute("select id from rb.nodes where kind = 'cfr_section'").fetchall()}
    stat_ids = {r[0] for r in con.execute("select id from rb.nodes where kind = 'statute'").fetchall()}

    sec_rows, item_rows, ans_rows = [], [], []
    for cite, e in sorted(secs.items()):
        sid = section_id(cite)
        if sid not in ids:
            rep['sections not in the tree (kept)'] += 1
        rid = e.get('read_id')
        prov = e.get('_prov') or ('model read + script' if e['_set'] == 'tiers_missing3' else 'model read')
        ac = acts.get(cite)
        if ac is None:
            raise SystemExit(f'{cite}: no act counts')
        cnt = ac['counts']['counted']
        sec_rows.append(dict(cfr_section_id=sid, has_conduct={'yes': True, 'no': False}.get(e.get('conduct')),
                             has_government_conduct={'yes': True, 'no': False}.get(e.get('government_conduct')),
                             binds=e.get('binds') or None, reader_notes=e.get('notes') or None,
                             n_counted_items=cnt['items'] if e.get('conduct') == 'yes' else 0,
                             n_acts=cnt['acts'] if e.get('conduct') == 'yes' else 0,
                             read_id=rid, provenance_kind=prov))

        share = {}
        for p in ac.get('paragraphs', []):
            refs = [ref_key(x) for x in p.get('refs', [])]
            n = len(refs)
            if not n:
                continue
            base, extra = divmod(p['acts'], n)
            for i, r in enumerate(refs):
                share.setdefault(r, []).append(base + (1 if i < extra else 0))
        alone = {ref_key(x['ref']): x.get('alone_acts') for x in ac.get('items', []) if x.get('alone_acts') is not None}
        for it in as_list(e.get('items')):
            kind = it.get('kind')
            pr = ref_key(it.get('ref'))
            pid = f'{sid}#{pr}' if pr else None
            counted = kind in COUNTED and e.get('conduct') == 'yes'
            n_acts = None
            if counted:
                lst = share.get(pr)
                n_acts = lst.pop(0) if lst else alone.get(pr, 1)
            item_rows.append(dict(cfr_section_id=sid, paragraph_printed=it.get('ref'), paragraph_id=pid, item_kind=kind,
                                  subject=it.get('subject') or None, quote=it.get('quote') or None, is_counted=counted,
                                  n_acts=n_acts, read_id=rid, provenance_kind=prov))
            rep['items'] += 1
            if kind not in KINDS:
                rep['items of an unknown kind'] += 1
        for kind in ('criminal', 'civil'):
            for x in as_list(e.get(f'{kind}_answers')):
                if (cite, kind, x.get('statute')) in e['_gone']:
                    rep['answers excluded because their questions are absent'] += 1
                    continue
                st = statute_id(x.get('statute'))
                asked = 'script-made link' if x.get('asked_as') == 'settled' else 'open'
                fits = x.get('fits') if x.get('fits') in ANSWERS else None
                check = None
                if asked == 'script-made link':
                    check = 'kept' if fits == 'yes' else ('no duty' if e.get('conduct') != 'yes' else 'disputed')
                ans_rows.append(dict(cfr_section_id=sid, statute_id=st, penalty_kind=kind, asked_as=asked, is_reached=YN.get(fits), reason=x.get('why') or None,
                                     has_conduct_in_pack=None, link_check=check, read_id=x.get('read_id') or rid,
                                     provenance_kind=prov, _order=order[e['_set']]))
                rep[f'answers {asked}'] += 1

    call = {'kept': 'kept', 'harmless': 'no duty', 'queued': 'disputed'}
    for x in links:
        st = x.get('statute_id') or statute_id(x.get('statute'))
        ans_rows.append(dict(cfr_section_id=x.get('section_id') or section_id(x['cite']), statute_id=st, penalty_kind=x['kind'],
                             asked_as='script-made link', is_reached=YN.get(x.get('answer')),
                             reason=x.get('why') or None, has_conduct_in_pack={'yes': True, 'no': False}.get(x.get('conduct')),
                             link_check=call[x['call']], read_id=x['read_id'], provenance_kind='model read', _order=order[x['_set']]))
        rep['answers script-made link (settled-only packs)'] += 1


    last = {}
    for i, r in enumerate(ans_rows):
        k = (r['cfr_section_id'], r['statute_id'], r['penalty_kind'], r['asked_as'])
        if k not in last or r['_order'] >= ans_rows[last[k]]['_order']:
            last[k] = i
    n0 = len(ans_rows)
    ans_rows = [r for i, r in enumerate(ans_rows) if last[(r['cfr_section_id'], r['statute_id'], r['penalty_kind'], r['asked_as'])] == i]
    for r in ans_rows:
        r.pop('_order')
    rep['answers replaced by a later set on the same key'] = n0 - len(ans_rows)
    pids = {r[0] for r in con.execute("select id from rb.nodes where kind = 'paragraph'").fetchall()}
    for r in item_rows:
        if r['paragraph_id'] not in pids:
            r['paragraph_id'] = None
            rep['items whose paragraph is no node (paragraph_id null, printed kept)'] += 1
    bad = sorted({r['statute_id'] for r in ans_rows if r['statute_id'] not in stat_ids})
    if bad:
        raise SystemExit(f'{len(bad)} answered statutes are no node of the tree, e.g. {bad[:5]}')

    smp = json.load(open(tree / man['link_sample'], encoding='utf-8'))
    smp = smp if isinstance(smp, list) else (smp.get('results') or smp.get('links'))
    cat = {'both_no': 'both say no', 'both_yes': 'both say yes', 'split': 'split or unclear'}
    smp_rows = [dict(cfr_section_id=section_id(x['section']), statute_id=statute_id(x['statute']), penalty_kind=x['kind'],
                     sample_result=cat[x['category']], is_reached_astra=YN.get(x['astra'].get('answer')), is_reached_sol=YN.get(x['sol61'].get('answer')),
                     astra_reason=x['astra'].get('reason'), sol_reason=x['sol61'].get('reason'))
                for x in smp]

    lc = collections.Counter(r['link_check'] for r in ans_rows if r['link_check'])
    rep.update({f'link_check {k}': v for k, v in lc.items()})


    dk = comp / 'out' / 'duty_kind_calls.parquet'
    calls = {}
    if dk.exists():
        calls = {r[0]: r[1:] for r in connect().execute(
            f"select cfr_section_id, duty_kind_provisional, duty_kind_basis, duty_kind_rule from '{dk}'").fetchall()}
    for r in sec_rows:
        c = calls.get(r['cfr_section_id'])
        r['duty_kind_provisional'], r['duty_kind_basis'] = (c[0], f'{c[2]}: {c[1]}') if c else (None, None)
    rep['duty kind calls (provisional)'] = sum(1 for r in sec_rows if r['duty_kind_provisional'])
    out = Path(a.staging) / 'prohibition_read'
    out.mkdir(parents=True, exist_ok=True)
    write_typed(sec_rows, 'prohibition_sections', out / 'prohibition_sections.parquet')
    write_typed(item_rows, 'prohibition_items', out / 'prohibition_items.parquet')
    write_typed(ans_rows, 'prohibition_route_answers', out / 'prohibition_route_answers.parquet')
    write_typed(smp_rows, 'prohibition_link_sample_checks', out / 'prohibition_link_sample_checks.parquet')
    rep.update({'sections': len(sec_rows), 'route answers': len(ans_rows), 'sample checks': len(smp_rows)})
    (out / 'load_report.json').write_text(json.dumps(dict(rep), indent=1), encoding='utf-8')
    print(json.dumps(dict(rep), indent=1))


if __name__ == '__main__':
    main()
