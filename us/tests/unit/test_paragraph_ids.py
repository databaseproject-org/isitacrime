"""Check paragraph ids using example records or a supplied database."""


try:
    from us.build.atomic import own
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import own
import json
from us.build.resources import connect
import os
import tempfile

S = 'us:cfr:7:868.252'


def _db(paras, address=()):

    import duckdb
    con = connect()
    con.execute("""create table nodes (jurisdiction varchar, id varchar, kind varchar, label varchar, text varchar, source_url varchar,
                   fingerprint varchar, parent varchar, attrs varchar)""")
    con.execute("""create table facts (jurisdiction varchar, node varchar, field varchar, item varchar, value varchar, source varchar,
                   source_kind varchar, evidence varchar, date varchar, build integer, status varchar, fingerprint varchar, provenance varchar)""")
    con.execute("insert into nodes values ('us', ?, 'cfr_section', null, null, null, null, null, '{}')", [S])
    for lid, role, order, text, extra in paras:
        a = {'role': role, 'section': S, 'order': order, **extra}
        con.execute("insert into nodes values ('us', ?, 'paragraph', null, ?, null, md5(coalesce(?, '')), ?, ?)",
                    [lid, text, text, S, json.dumps(a)])
    for lid, val in address:
        con.execute("insert into facts (jurisdiction, node, field, item, value, build) values ('us', ?, 'address', '', ?, 1)", [lid, val])
    return con


def _tree(insert_before=False):


    p = [(S + '#p1', 'structural', 1, '(d) Classes. Rice is divided into classes.', {}),
         (S + '#p2', 'continuation', 2, 'Classes shall be based on whole kernels.', {'continues': S + '#p1'}),
         (S + '#p3', 'continuation', 3, 'Types shall be based on the length.', {'continues': S + '#p1'}),
         (S + '#p4', 'structural', 4, '(e) Grades.', {})]
    if insert_before:
        p.insert(1, (S + '#p9', 'continuation', 0, 'Table 1 follows.', {'continues': S + '#p1'}))
    p = [(lid, role, k + 1, text, extra) for k, (lid, role, _, text, extra) in enumerate(p)]
    adr = [(S + '#p1', '7 CFR 868.252(d)'), (S + '#p4', '7 CFR 868.252(e)')]
    return p, adr


def test_unaddressed_ids_hash_section_and_text():
    from us.build import tidy
    con = _db(*_tree())
    tidy.paragraph_ids(con)
    ids = dict(con.execute("select text, id from nodes where kind = 'paragraph'").fetchall())
    assert ids['(d) Classes. Rice is divided into classes.'] == S + '#d', ids
    h = tidy.text_hash(S, 'Classes shall be based on whole kernels.')
    assert ids['Classes shall be based on whole kernels.'] == f'{S}#d.continued~t{h}', ids
    assert all('~t' in v for k, v in ids.items() if not k.startswith('(')), ids
    assert tidy.paragraph_id_reuse(con) == {}, tidy.paragraph_id_reuse(con)


def test_a_block_added_before_moves_no_id():

    from us.build import tidy
    a = _db(*_tree())
    b = _db(*_tree(insert_before=True))
    tidy.paragraph_ids(a)
    tidy.paragraph_ids(b)
    ia = dict(a.execute("select text, id from nodes where kind = 'paragraph'").fetchall())
    ib = dict(b.execute("select text, id from nodes where kind = 'paragraph'").fetchall())
    assert all(ib[t] == i for t, i in ia.items()), (ia, ib)
    assert ib['Table 1 follows.'] not in ia.values()


def test_same_text_twice_takes_an_ordinal_and_spacing_does_not_count():
    from us.build import tidy
    p = [(S + '#p1', 'structural', 1, '(d) Classes.', {}),
         (S + '#p2', 'continuation', 2, 'See note.', {'continues': S + '#p1'}),
         (S + '#p3', 'continuation', 3, 'See  note. ', {'continues': S + '#p1'})]
    con = _db(p, [(S + '#p1', '7 CFR 868.252(d)')])
    tidy.paragraph_ids(con)
    got = [r[0] for r in con.execute("select id from nodes where kind = 'paragraph' order by cast(json_extract(attrs, '$.order') as int)").fetchall()]
    h = tidy.text_hash(S, 'See note.')
    assert got[1:] == [f'{S}#d.continued~t{h}', f'{S}#d.continued~t{h}-2'], got


def test_a_repeated_address_keeps_the_first_plain():
    from us.build import tidy
    p = [(S + '#p1', 'structural', 1, '(a) One.', {}), (S + '#p2', 'structural', 2, '(a) Two.', {})]
    con = _db(p, [(S + '#p1', '7 CFR 868.252(a)'), (S + '#p2', '7 CFR 868.252(a)')])
    tidy.paragraph_ids(con)
    got = dict(con.execute("select text, id from nodes where kind = 'paragraph'").fetchall())
    assert got['(a) One.'] == S + '#a' and got['(a) Two.'] == f"{S}#a~t{tidy.text_hash(S, '(a) Two.')}", got


def test_reuse_check_fails_on_the_old_forms_and_a_retired_id():
    from us.build import tidy
    con = _db([(S + '#d.continued~2', 'continuation', 1, 'x', {}), (S + '#lead', 'lead', 0, 'y', {}),
               (S + '#a~tdeadbeef', 'structural', 2, 'z', {})])
    con.execute("create table node_id_changes (old_id varchar, new_id varchar, kind varchar, why varchar)")
    con.execute("insert into node_id_changes values (?, ?, 'paragraph', 'test')", [S + '#lead', S + '#a~tdeadbeef'])
    bad = tidy.paragraph_id_reuse(con)
    assert bad['position_based_form']['count'] == 2, bad
    assert bad['hash_does_not_match_text']['count'] == 1, bad
    assert bad['retired_id_given_again']['examples'] == [S + '#lead'], bad


def test_id_changes_carry_history_and_first_meaning_wins():


    import duckdb
    from us.build import tidy
    from us.build.lib import ROOT
    with tempfile.TemporaryDirectory(dir=os.environ.get('TMPDIR') or str(ROOT / 'scratch')) as d:
        prev = os.path.join(d, 'prev.duckdb')
        pc = connect(own(prev))
        pc.execute("create table nodes (jurisdiction varchar, id varchar, kind varchar, label varchar, text varchar, source_url varchar, fingerprint varchar, parent varchar, attrs varchar)")
        rows = [(S, 'cfr_section', None, None, '{}'),
                (S + '#d', 'paragraph', '(d) Classes.', 'f0', json.dumps({'section': S, 'order': 1})),
                (S + '#d.continued', 'paragraph', 'P1 text', 'f1', json.dumps({'section': S, 'order': 2})),
                (S + '#d.continued~2', 'paragraph', 'P2 text', 'f2', json.dumps({'section': S, 'order': 3}))]
        pc.executemany("insert into nodes values ('us', ?, ?, null, ?, null, ?, null, ?)", rows)
        pc.execute("create table node_id_map (old_id varchar, new_id varchar, kind varchar, why varchar)")
        pc.close()
        ledger = os.path.join(d, 'ledger.parquet')
        lc = connect()
        lc.execute(f"""copy (select '{S}#d.continued~2' as old_id, '{S}#d.continued' as new_id, 'paragraph' as kind, 'older build' as why)
                       to '{ledger}' (format parquet)""")
        con = connect()
        con.execute("create table nodes (jurisdiction varchar, id varchar, kind varchar, label varchar, text varchar, source_url varchar, fingerprint varchar, parent varchar, attrs varchar)")
        h1, h2 = tidy.text_hash(S, 'P1 text'), tidy.text_hash(S, 'P2 text')
        rows = [(S, 'cfr_section', None, None, '{}'),
                (S + '#d', 'paragraph', '(d) Classes.', 'f0', json.dumps({'section': S, 'order': 1})),
                (f'{S}#d.continued~t{h1}', 'paragraph', 'P1 text', 'f1', json.dumps({'section': S, 'order': 2})),
                (f'{S}#d.continued~t{h2}', 'paragraph', 'P2 text', 'f2', json.dumps({'section': S, 'order': 3}))]
        con.executemany("insert into nodes values ('us', ?, ?, null, ?, null, ?, null, ?)", rows)
        st = tidy.paragraph_id_changes(con, prev, ledger)
        m = {o: (n, w) for o, n, w in con.execute("select old_id, new_id, why from node_id_changes").fetchall()}
        assert m[S + '#d.continued~2'][0] == f'{S}#d.continued~t{h1}', m
        assert f'now {S}#d.continued~t{h2}' in m[S + '#d.continued~2'][1], m
        assert m[S + '#d.continued'][0] == f'{S}#d.continued~t{h1}', m
        assert st['old_ids_the_previous_build_gave_to_another_paragraph'] == 1, st
        assert tidy.paragraph_id_reuse(con) == {}


def test_a_flat_label_is_hashed():


    from us.build import tidy
    con = _db([(S + '#p1', 'structural', 1, '(2) Temperature shall be read.', {'structure': 'flat', 'chain': '(2)'})])
    tidy.paragraph_ids(con)
    got = con.execute("select id from nodes where kind = 'paragraph'").fetchone()[0]
    assert got == f"{S}#2~t{tidy.text_hash(S, '(2) Temperature shall be read.')}", got
    assert tidy.paragraph_id_reuse(con) == {}
