"""Map dependencies among federal regulatory sources for the update command."""


import json
from us.build.resources import connect
from collections import defaultdict

import duckdb

from . import paths

STEPS = [
    ('fetch', 'download what is new into dated files beside the current ones (FETCH=1)', 'python -m us.sources.incremental.sources fetch'),
    ('parse', 'parse each title whose newest eCFR file or parser version differs from the stored parse', 'update parse'),
    ('usc', 'parse the newest U.S. Code release from the local XML', 'update usc'),
    ('plan', 'fingerprints of the new sources against the stored ones', 'update plan'),
    ('text', 'the trees rebuilt from the new sources into the staging folder: hierarchy, cfr_tree (with the eCFR pages it needs), usc_tree, cfr_history (every title; prints its review list)',
     'update text'),
    ('store', 'the rules databases from the staging folder (the one they replace kept in build/previous_database/)', 'make assemble'),
    ('compare', 'what moved, table by table, against the database this one replaced (build/previous_database/); JSON beside the build',
     'python -m us.build.compare_builds'),
    ('promote', 'archive the old snapshot, mark the new one current, move the new parse in place', 'update promote'),
    ('fingerprints', "store the new sources' fingerprints", 'make fingerprints'),
    ('review', 'the review list: new address checks, flat sections, page errors, lagging titles, new stubs and placeholders, unparsed statute ids, parser warnings (build/review_list.txt)', 'update review'),
]


def place_entries_citing(sections):

    f = paths.PLACES_STAGING / 'edges__implements.parquet'
    if not f.exists() or not sections:
        return {}
    c = connect()
    c.execute('create table s (id varchar)')
    c.executemany('insert into s values (?)', [[x] for x in sections])
    out = defaultdict(list)
    for src, dst in c.execute(f"select src, dst from '{f}' e join s on s.id = e.dst").fetchall():
        out[src].append(dst)
    return dict(out)


def ai_reviews_on(sections):

    if not paths.AI_CACHE.exists() or not sections:
        return {}
    c = connect()
    c.execute('create table s (id varchar)')
    c.executemany('insert into s values (?)', [[x] for x in sections])
    return dict(c.execute(f"select task, count(*) from '{paths.AI_CACHE}' a join s on s.id = a.id group by 1 order by 1").fetchall())
