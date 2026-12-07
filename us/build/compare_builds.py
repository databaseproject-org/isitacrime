"""Compare two supplied rules databases and report changes in classifications and counts."""


try:
    from us.build.atomic import atomic_open, atomic_write_text
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[2]))
    from us.build.atomic import atomic_open, atomic_write_text
import argparse
from us.build.resources import connect
import csv
import json
import os
import sys
from pathlib import Path

import duckdb


COLUMN_RENAMES = {
    'statute_node': 'statute_id', 'target_node': 'target_statute_id', 'target_paragraph': 'target_paragraph_id',
    'hand_fixed': 'is_hand_corrected', 'tier_count': 'n_tiers', 'offense_count': 'n_offenses', 'grade_count': 'n_grades',
    'ladder_count': 'n_ladders', 'enhancement_count': 'n_enhancements', 'also_willful': 'is_also_willful',
    'life_term': 'is_life_term', 'fine_max_dollars': 'fine_max_usd', 'issued_under': 'issued_under_statute_ids',
    'officer_definition_node': 'officer_definition_statute_id', 'cfr_chapters': 'chapter_cfr_node_ids',
    'entry_id': 'place_rule_id', 'canonical_name': 'agency_name', 'name': 'agency_name',
}

PROVENANCE_COLUMNS = {'provenance', 'provenance_kind', 'read_id', 'load_id', 'jurisdiction', 'source', 'build', 'build_number'}

TYPED_HOMES = {'acts': 'law_id', 'fr_documents': 'fr_document_id', 'incorporated_standards': 'standard_id',
               'rule_versions': 'rule_version_id'}

KEYS = ('tier_id', 'target_id', 'offense_id', 'grade_id', 'ladder_id', 'enhancement_id', 'scope_id', 'limit_id', 'raise_id',
        'agency_id', 'place_rule_id', 'entry_id', 'place_id', 'restriction_type_id', 'activity_id', 'designation_id')
TABLE_KEYS = {'penalty_sections': ('statute_id',), 'penalty_tier_retirements': ('tier_id',)}
EXAMPLES = 5


def qi(n):
    return '"' + n.replace('"', '""') + '"'


class Compare:
    def __init__(self, renames=None, tmp=None):
        self.c = connect()
        tmp = Path(tmp or os.environ.get('TMPDIR') or '.')
        self.c.execute(f"SET threads=2; SET temp_directory='{tmp}'; SET preserve_insertion_order=false")
        self.renames = dict(COLUMN_RENAMES, **(renames or {}))
        self.rows = []
        self.md = []
        self.summary = {}

    def q(self, sql):
        return self.c.execute(sql).fetchall()

    def one(self, sql):
        return self.q(sql)[0][0]

    def add(self, part, table, what, detail='', old=None, new=None, n=None, example=''):
        self.rows.append((part, table, what, detail, old, new, n, str(example or '')[:300]))

    def attach(self, old, new, prefix=''):
        from us.build.lib import refuse_live
        refuse_live(old, 'the older build'), refuse_live(new, 'the newer build')
        self.c.execute(f"attach '{old}' as {prefix}o (read_only)")
        self.c.execute(f"attach '{new}' as {prefix}n (read_only)")

    def cols(self, db, t):
        return {r[0]: r[1] for r in self.q(f"select column_name, data_type from duckdb_columns() where database_name = '{db}' "
                                           f"and table_name = '{t}' order by column_index")}

    def tables(self, db):
        return {r[0] for r in self.q(f"select table_name from duckdb_tables() where database_name = '{db}'")}

    def views(self, db):
        return {r[0] for r in self.q(f"select view_name from duckdb_views() where database_name = '{db}' and not internal")}

    def mapped(self, oc):

        return self.renames.get(oc, oc)


    def table_counts(self, label, o='o', n='n'):
        to, tn = self.tables(o), self.tables(n)
        self.md += [f'## {label}: tables', '', '| table | old rows | new rows | change |', '|---|---:|---:|---:|']
        counts = {}
        for t in sorted(to | tn):
            a = self.one(f'select count(*) from {o}.{qi(t)}') if t in to else None
            b = self.one(f'select count(*) from {n}.{qi(t)}') if t in tn else None
            counts[t] = [a, b]
            what = 'table added' if a is None else 'table dropped' if b is None else 'rows' if a != b else 'rows unchanged'
            self.add(label, t, what, '', a, b, None if a is None or b is None else b - a)
            ch = '' if a is None or b is None else f'{b - a:+,}'
            self.md.append(f"| {t} | {'' if a is None else f'{a:,}'} | {'' if b is None else f'{b:,}'} | {ch or what} |")
            if a is not None and b is not None:
                co, cn = self.cols(o, t), self.cols(n, t)
                ren = {c: self.mapped(c) for c in co if self.mapped(c) != c and self.mapped(c) in cn and c not in cn}
                for c in co:
                    if c in ren:
                        self.add(label, t, 'column renamed', c, c, ren[c])
                    elif c not in cn:
                        self.add(label, t, 'column dropped', c, co[c], None)
                    elif co[c] != cn[c]:
                        self.add(label, t, 'column retyped', c, co[c], cn[c])
                for c in cn:
                    if c not in co and c not in ren.values():
                        self.add(label, t, 'column added', c, None, cn[c])
        vo, vn = self.views(o), self.views(n)
        for v in sorted(vo - vn):
            self.add(label, v, 'view dropped')
        for v in sorted(vn - vo):
            self.add(label, v, 'view added')
        sch = [r for r in self.rows if r[0] == label and r[2].startswith(('column', 'view'))]
        if sch:
            self.md += ['', f'Columns and views: {len(sch)} changes (changes.csv, part "{label}", what "column ..." and "view ...").']
            for r in sch[:40]:
                self.md.append(f'- {r[1]}: {r[2]} {r[3]} ' + (f'({r[4]} -> {r[5]})' if r[4] or r[5] else ''))
            if len(sch) > 40:
                self.md.append(f'- ... {len(sch) - 40} more')
        self.md.append('')
        self.summary[f'{label}_tables'] = counts


    def tree(self):
        if not {'nodes'} <= self.tables('o') or not {'nodes'} <= self.tables('n'):
            return
        co, cn = self.cols('o', 'nodes'), self.cols('n', 'nodes')
        txt = lambda c: "md5(coalesce(text, ''))" if 'text' in c else "''"
        lab = lambda c: "coalesce(label, '')" if 'label' in c else "''"
        for side, c in (('o', co), ('n', cn)):
            self.c.execute(f"create or replace temp table t_{side} as select id, kind, parent, {lab(c)} lab, {txt(c)} h from {side}.nodes")
        moved = []
        for t, k in TYPED_HOMES.items():
            if t in self.tables('n') and k in self.cols('n', t):
                moved.append(f"select {qi(k)} id, '{t}' home from n.{qi(t)}")
        if 'node_id_changes' in self.tables('n'):
            moved.append("select old_id id, 'node_id_changes (retired id)' home from n.node_id_changes")
        self.c.execute('create or replace temp table t_moved as ' + (' union all '.join(moved) if moved else
                                                                     "select null::varchar id, null::varchar home where false"))
        r = self.q("""
            with k as (select kind from t_o union select kind from t_n),
            a as (select kind, count(*) n from t_o group by 1), b as (select kind, count(*) n from t_n group by 1),
            rem as (select o.kind, count(*) n, count(m.id) moved, min(o.id) ex from t_o o anti join t_n x using (id)
                    left join (select id, min(home) home from t_moved group by 1) m using (id) group by 1),
            ad as (select x.kind, count(*) n, min(x.id) ex from t_n x anti join t_o using (id) group by 1),
            both_ as (select x.kind, count(*) filter (where o.kind <> x.kind) kind_ch,
                             count(*) filter (where o.parent is distinct from x.parent) parent_ch,
                             count(*) filter (where o.lab <> x.lab) label_ch, count(*) filter (where o.h <> x.h) text_ch,
                             min(x.id) filter (where o.parent is distinct from x.parent) parent_ex,
                             min(x.id) filter (where o.h <> x.h) text_ex
                      from t_o o join t_n x using (id) group by 1)
            select k.kind, a.n, b.n, coalesce(ad.n, 0), coalesce(rem.n, 0), coalesce(rem.moved, 0), coalesce(both_.kind_ch, 0),
                   coalesce(both_.parent_ch, 0), coalesce(both_.label_ch, 0), coalesce(both_.text_ch, 0), ad.ex, rem.ex,
                   both_.parent_ex, both_.text_ex
            from k left join a using (kind) left join b using (kind) left join ad using (kind) left join rem using (kind)
            left join both_ using (kind) order by coalesce(b.n, a.n) desc nulls last""")
        homes = dict(self.q("select o.kind, string_agg(distinct m.home, ', ') from t_o o anti join t_n x using (id) "
                            "join t_moved m using (id) group by 1"))
        self.md += ['## Tree (nodes)', '', '| kind | old | new | added | removed | of which moved out of the graph | '
                    'kind changed | parent changed | label changed | text changed |', '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
        tree = {}
        f = lambda x: '' if x is None else f'{x:,}'
        for kind, a, b, ad, rm, mv, kc, pc, lc, tc, adx, rmx, pex, tex in r:
            tree[kind] = dict(old=a, new=b, added=ad, removed=rm, moved=mv, kind_changed=kc, parent_changed=pc, label_changed=lc,
                              text_changed=tc)
            self.md.append(f'| {kind} | {f(a)} | {f(b)} | {f(ad)} | {f(rm)} | {f(mv)}{" (" + homes[kind] + ")" if kind in homes else ""} '
                           f'| {f(kc)} | {f(pc)} | {f(lc)} | {f(tc)} |')
            for what, n, ex in (('nodes added', ad, adx), ('nodes removed', rm - mv, rmx), ('nodes moved to a typed table or retired', mv, None),
                                ('kind changed', kc, None), ('parent changed', pc, pex), ('label changed', lc, None), ('text changed', tc, tex)):
                if n:
                    self.add('tree', 'nodes', what, kind, a, b, n, ex if what != 'nodes moved to a typed table or retired' else homes.get(kind, ''))
        ex = self.q(f"select o.id, o.parent, x.parent from t_o o join t_n x using (id) where o.parent is distinct from x.parent "
                    f"order by 1 limit {EXAMPLES}")
        if ex:
            self.md += ['', 'Parent changes, first ids: ' + '; '.join(f'{i} ({p0} -> {p1})' for i, p0, p1 in ex)]
        self.md.append('')
        self.summary['tree'] = tree
        for side in ('o', 'n', 'moved'):
            self.c.execute(f'drop table t_{side}')


    def keyed(self, label, tables, o='o', n='n'):

        res = {}
        lines = []
        for t in tables:
            if t not in self.tables(o) or t not in self.tables(n):
                continue
            co, cn = self.cols(o, t), self.cols(n, t)
            pairs, seen = [], set()
            for c in co:
                b = self.mapped(c) if (self.mapped(c) in cn and c not in cn) else c
                if b in cn and b not in seen and c not in PROVENANCE_COLUMNS and b not in PROVENANCE_COLUMNS:
                    pairs.append((c, b))
                    seen.add(b)
            newnames = [b for _, b in pairs]
            key = self.pick_key(t, pairs, o, n)
            sel_o = ', '.join(f'{qi(a)}::varchar as {qi(b)}' for a, b in pairs)
            sel_n = ', '.join(f'{qi(b)}::varchar as {qi(b)}' for _, b in pairs)
            if not pairs:
                continue
            if not key:
                a = self.one(f'select count(*) from (select {sel_o} from {o}.{qi(t)} except all select {sel_n} from {n}.{qi(t)})')
                b = self.one(f'select count(*) from (select {sel_n} from {n}.{qi(t)} except all select {sel_o} from {o}.{qi(t)})')
                res[t] = {'key': None, 'rows_only_old': a, 'rows_only_new': b}
                if a or b:
                    self.add(label, t, 'rows differ (no key)', ', '.join(newnames[:8]), a, b, a + b)
                lines.append(f'| {t} | (whole rows) | | | | {a:,} only old, {b:,} only new |')
                continue
            ko = ', '.join(a for k in key for a, b in pairs if b == k)
            self.c.execute(f'create or replace temp table k_o as select {sel_o} from {o}.{qi(t)}')
            self.c.execute(f'create or replace temp table k_n as select {sel_n} from {n}.{qi(t)}')
            kq = ', '.join(qi(k) for k in key)
            key = ', '.join(key)
            added = self.one(f'select count(*) from (select {kq} from k_n except select {kq} from k_o)')
            removed = self.one(f'select count(*) from (select {kq} from k_o except select {kq} from k_n)')
            others = [b for _, b in pairs if b not in key.split(', ')]
            diff = ' or '.join(f'o.{qi(c)} is distinct from x.{qi(c)}' for c in others) or 'false'
            changed = self.one(f'select count(*) from k_o o join k_n x using ({kq}) where {diff}')
            bycol = {}
            if changed and others:
                r = self.q('select ' + ', '.join(f'count(*) filter (where o.{qi(c)} is distinct from x.{qi(c)})' for c in others) +
                           f' from k_o o join k_n x using ({kq})')[0]
                bycol = {c: v for c, v in zip(others, r) if v}
            exs = {w: [x[0] for x in self.q(s)] for w, s in (
                ('added', f"select concat_ws(' | ', {kq}) from (select {kq} from k_n except select {kq} from k_o) order by 1 limit {EXAMPLES}"),
                ('removed', f"select concat_ws(' | ', {kq}) from (select {kq} from k_o except select {kq} from k_n) order by 1 limit {EXAMPLES}"),
                ('changed', f"select concat_ws(' | ', {', '.join('o.' + qi(k) for k in key.split(', '))}) from k_o o join k_n x using ({kq}) "
                            f"where {diff} order by 1 limit {EXAMPLES}"))}
            res[t] = {'key': key if key == ko else f'{ko} -> {key}', 'added': added, 'removed': removed, 'changed': changed,
                      'changed_columns': bycol, 'examples': exs}
            for w, nn in (('rows added', added), ('rows removed', removed), ('rows changed', changed)):
                if nn:
                    self.add(label, t, w, key, None, None, nn, '; '.join(map(str, exs[w.split()[1]])))
            for c, v in bycol.items():
                self.add(label, t, 'column values changed', c, None, None, v)
            lines.append(f'| {t} | {key} | {added:,} | {removed:,} | {changed:,} | '
                         + ', '.join(f'{c} {v:,}' for c, v in sorted(bycol.items(), key=lambda x: -x[1])[:6]) + ' |')
            self.c.execute('drop table k_o')
            self.c.execute('drop table k_n')
        if lines:
            self.md += [f'## {label}: rows by key', '', 'Columns compared as text after the renames; provenance columns '
                        f'({", ".join(sorted(PROVENANCE_COLUMNS))}) left out.', '',
                        '| table | key | added | removed | changed | changed columns (rows) |', '|---|---|---:|---:|---:|---|'] + lines + ['']
        self.summary[f'{label}_keyed'] = res

    def pick_key(self, t, pairs, o, n):


        names = [b for _, b in pairs]
        back = {b: a for a, b in pairs}
        own = t[len('penalty_'):] if t.startswith('penalty_') else t
        own = (own[:-1] if own.endswith('s') else own) + '_id'
        cands = [k for k in (own,) + TABLE_KEYS.get(t, ()) + KEYS if k in names]
        tries = [(k,) for k in dict.fromkeys(cands)] + [(k, 'statute_id') for k in dict.fromkeys(cands) if k != 'statute_id' and 'statute_id' in names]
        for key in tries:
            ok = True
            for db, cols in ((o, [back[k] for k in key]), (n, list(key))):
                c = ', '.join(qi(x) for x in cols)
                if self.one(f'select count(*) - count(distinct ({c})) from {db}.{qi(t)}') or                         self.one(f"select count(*) from {db}.{qi(t)} where " + ' or '.join(f'{qi(x)} is null' for x in cols)):
                    ok = False
                    break
            if ok:
                return key
        return None

    def build_numbers(self, o='o', n='n'):
        out = []
        for d in (o, n):
            if 'build_log' in self.tables(d):
                out.append(self.one(f'select max(build_number) from {d}.build_log'))
            else:
                out.append(None)
        return out


def main(argv=None):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from us.build import lib
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--old', required=True)
    ap.add_argument('--new', required=True)
    ap.add_argument('--old-reference')
    ap.add_argument('--new-reference')
    ap.add_argument('--out', required=True)
    ap.add_argument('--rename', action='append', default=[], help='OLD=NEW column name')
    a = ap.parse_args(argv)
    for p in (a.old, a.new) + ((a.old_reference, a.new_reference) if a.old_reference else ()):
        if not p or not Path(p).exists():
            ap.error(f'no such database: {p}')
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cmp = Compare(renames=dict(x.split('=', 1) for x in a.rename), tmp=lib.TMP)
    lib.TMP.mkdir(parents=True, exist_ok=True)
    cmp.attach(a.old, a.new)
    bo, bn = cmp.build_numbers()
    cmp.md += [f'# Rules database: build {bo} against build {bn}', '', f'Old: `{a.old}`  ', f'New: `{a.new}`', '']
    cmp.summary['builds'] = {'rules': [bo, bn]}
    cmp.table_counts('rules')
    cmp.tree()
    both = cmp.tables('o') & cmp.tables('n')
    penalty = sorted(t for t in both if t.startswith('penalty_'))
    cmp.keyed('penalty map', penalty)
    if a.old_reference and a.new_reference:
        cmp.attach(a.old_reference, a.new_reference, prefix='r')
        rb = cmp.build_numbers('ro', 'rn')
        cmp.summary['builds']['reference'] = rb
        cmp.md += [f'# Reference database: build {rb[0]} against build {rb[1]}', '']
        cmp.table_counts('reference', 'ro', 'rn')
        cmp.keyed('reference', sorted((cmp.tables('ro') & cmp.tables('rn')) - {'build_log'}), 'ro', 'rn')
    atomic_write_text(out / 'report.md', '\n'.join(cmp.md) + '\n', encoding='utf-8')
    with atomic_open(out / 'changes.csv', 'w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh)
        w.writerow(['part', 'table_name', 'what', 'detail', 'old', 'new', 'n', 'example'])
        w.writerows(cmp.rows)
    atomic_write_text(out / 'summary.json', json.dumps(cmp.summary, indent=1, default=str), encoding='utf-8')
    print(f'{len(cmp.rows)} change rows; {out / "report.md"}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
