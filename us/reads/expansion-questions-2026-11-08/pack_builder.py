"""Read regulatory authority lines and statutory grants. Write the excerpts and questions for the model."""


from us.build.resources import connect
import json, os, re, sys
import duckdb

db, outd = sys.argv[1], sys.argv[2]
os.makedirs(outd, exist_ok=True)
c = connect(db, read_only=True)


def node(i):
    r = c.execute("select id, kind, label, text, json_extract_string(attrs, '$.heading') from nodes where id = ?", [i]).fetchone()
    return r


def cand(i, excerpt=250):
    _, k, l, t, h = node(i)
    d = {'id': i, 'label': l, 'heading': h}
    if k == 'statute' and t:
        d['text_start'] = re.sub(r'\s+', ' ', t)[:excerpt]
    return d


def children(u, kinds=('usc_chapter', 'usc_subchapter', 'usc_part', 'usc_subpart', 'statute')):
    return [r[0] for r in c.execute("select id from nodes where parent = ? and kind in (select unnest(?)) order by id", [u, list(kinds)]).fetchall()]


def section_window(s, q, before=900, after=600):
    t = re.sub(r'\s+', ' ', node(s)[3] or '')
    i = t.find(q[:30])
    return t[max(0, i - before): i + after] if i >= 0 else t[:1500]


def target(tid):
    return dict(zip(('target_id', 'statute_node', 'subject_words', 'quote'),
                    c.execute("select target_id, statute_node, subject_words, quote from penalty_targets where target_id = ?", [tid]).fetchone()))


cases = []


def case(name, tids, candidates, extra_text=None):
    t0 = target(tids[0])
    cases.append({'case': name, 'targets': tids, 'penalty_section': node(t0['statute_node'])[2], 'words': t0['subject_words'],
                  'quote': t0['quote'], 'section_text': section_window(t0['statute_node'], t0['quote'] or ''),
                  'related_text': extra_text or [], 'candidates': candidates})


case('form_8k', ['us:usc:15:78m-2#3'],
     [cand('us:usc:15:78m-2'), {'id': 'us:usc:15:ch:2B', 'label': '15 U.S.C. chapter 2B', 'heading': 'SECURITIES EXCHANGES (the Securities Exchange Act of 1934, classified principally to this chapter)'},
      cand('us:usc:15:78m'), cand('us:usc:15:78o')])
case('postal_service_regulations', ['us:usc:18:1711#3', 'us:usc:18:1712!offense:1#2', 'us:usc:18:1721!offense:1#2'],
     [cand(x) for x in children('us:usc:39:part:I', ('usc_chapter',))] + [cand('us:usc:39:401'), cand('us:usc:39:404')])
case('competitive_service_rules', ['us:usc:18:1917!offense:1#1'],
     [cand('us:usc:5:1302')] + [cand(x) for x in children('us:usc:5:part:III:subpart:B', ('usc_chapter',))] + [cand('us:usc:5:3301'), cand('us:usc:5:3302')])
faa = [cand(x) for x in children('us:usc:49:subtitle:VII:part:A', ('usc_subpart',))]
faa_ch = []
for sp in children('us:usc:49:subtitle:VII:part:A', ('usc_subpart',)):
    faa_ch += [cand(x) for x in children(sp, ('usc_chapter',))]
case('faa_fuel_tank_requirements', ['us:usc:49:46306!offense:2#1', 'us:usc:49:46306!offense:2#2'], faa_ch + [cand('us:usc:49:44701'), cand('us:usc:49:46306')])
case('faa_anticollision_lights', ['us:usc:49:46315#1', 'us:usc:49:46315#2'], faa_ch + [cand('us:usc:49:44701'), cand('us:usc:49:46315')])
case('customs_in_transit_regulations', ['us:usc:19:1464#1'], [cand('us:usc:19:1462', 600), cand('us:usc:19:1463', 900), cand('us:usc:19:1464', 300), cand('us:usc:19:1465', 300)])
case('passport_rules', ['us:usc:18:1542!offense:1#2', 'us:usc:18:1542!offense:2#2', 'us:usc:18:1542!offense:3#2',
                        'us:usc:18:1544!offense:1#2', 'us:usc:18:1544!offense:2#2', 'us:usc:18:1544!offense:3#2'],
     [cand('us:usc:22:ch:4')] + [cand(x, 300) for x in children('us:usc:22:ch:4', ('statute',))])
for n, k in enumerate(cases, 1):
    k['pack'] = f'{n:03d}_{k["case"]}'
    json.dump(k, open(os.path.join(outd, k['pack'] + '.json'), 'w'), indent=1, ensure_ascii=False)
    print(k['pack'], len(k['candidates']), 'candidates', len(json.dumps(k)), 'chars')
