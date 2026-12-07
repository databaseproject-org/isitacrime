"""Read Federal Register notices from the Bureau of Reclamation. Write the excerpts and questions for the model."""


from us.build.resources import connect, required_path
import json, os, re
import duckdb
C = required_path('RC_RECLAMATION_NOTICES')
notices = {n['document_number']: n for n in json.load(open(os.path.join(C, 'notices.json')))}
STATUS = {
    '02-31416': ('ended', 'temporary closure of Shell Road, December 15, 2002 to about April 15, 2003, by its own dates'),
    '03-2391': ('ended', 'closure ran until November 1, 2007, by its own dates; no later notice (Federal Register search, 11/30/26)'),
    '03-9575': ('in force (presumed)', 'indefinite closure from March 31, 2003; no later Federal Register notice for Folsom changes or ends it (search, 11/30/26); a closure in place on April 17, 2006 stays closed under 43 CFR 423.11(a) and 423.63; usbr.gov pages say nothing either way'),
    '03-16843': ('ended', 'closed Ridges Basin during construction of the Animas-La Plata Project; usbr.gov (Animas-La Plata page, fetched 11/30/26) says the Lake Nighthorse Recreation Area is now open, managed by the City of Durango'),
    '04-10297': ('in force (presumed)', 'indefinite closure from April 19, 2004; no later notice; 43 CFR 423.11(a) and 423.63'),
    '04-19427': ('in force', 'indefinite closure from August 25, 2004; usbr.gov "Access across Shasta Dam" (fetched 11/30/26) still sets the crossing hours, licence and registration and security inspection the order describes'),
    '04-26666': ('not a rule', 'notice of a Draft Environmental Impact Statement on restricting Folsom Dam Road; it closes nothing'),
    '04-27522': ('in force (presumed)', 'indefinite closure from December 31, 2004; no later notice; 43 CFR 423.11(a) and 423.63'),
    '05-6112': ('in force (presumed)', 'indefinite closure from April 10, 2005; no later notice; 43 CFR 423.11(a) and 423.63'),
    '05-8238': ('not a rule', 'notice of the Final Environmental Impact Statement on restricting Folsom Dam Road; it closes nothing'),
    '08-650': ('in force (presumed)', 'change of use effective April 1, 2008, indefinite, made under 43 CFR 423.60; no later notice; usbr.gov New Melones pages silent'),
    '08-649': ('in force (presumed)', 'change of use effective February 1, 2008, indefinite, under 43 CFR 423.60; no later notice; usbr.gov Lake Berryessa boating page still treats electric-motor craft separately'),
    'E9-8468': ('ended', 'temporary camping at Oak Shores until a new concessioner began; usbr.gov Lake Berryessa day-use page (fetched 11/30/26) lists Oak Shores as a day use area with day hours'),
}


def clean(t):
    t = re.sub(r'<[^>]+>', '', t); t = t.replace('&#160;', ' ')
    t = re.sub(r'\[\[Page \d+\]\]', ' ', t)
    return re.sub(r'\s+', ' ', t).strip()


ents, packs = [], {}
con = connect(os.environ['RULES_DB'], read_only=True)


def sec(s):
    rows = con.execute("""select text, try_cast(json_extract_string(attrs, '$.order') as integer) o, id from nodes where id like ? and id not like '%@%'
        and kind = 'paragraph' order by o, id""", ['us:cfr:43:' + s + '#%']).fetchall()
    h = con.execute("select json_extract_string(attrs, '$.head') from nodes where id = ?", ['us:cfr:43:' + s]).fetchone()
    return ((h[0] if h else '') + '\n' + '\n'.join(t for t, _, _ in rows if t)).strip()


general = {f'43 CFR {s}': sec(s) for s in ['423.10', '423.11', '423.12', '423.13', '423.14', '423.16', '423.20', '423.21', '423.22', '423.23', '423.24', '423.25',
                                           '423.29', '423.30', '423.31', '423.32', '423.33', '423.34', '423.35', '423.36', '423.38', '423.39', '423.40',
                                           '423.41', '423.43', '423.44', '423.60', '423.61', '423.63', '423.70', '423.71']}
os.makedirs(os.path.join(C, 'packs'), exist_ok=True)
for num, (st, why) in STATUS.items():
    if not st.startswith('in force'):
        continue
    t = clean(open(os.path.join(C, 'text', num + '.txt'), encoding='utf-8', errors='replace').read())
    body = t[t.find('SUMMARY'):]
    end = body.find('Dated:')
    sig = body[end:end + 300] if end >= 0 else ''
    body = body[:end] if end >= 0 else body
    parts = []
    m = re.search(r'SUMMARY:(.*?)(?:EFFECTIVE DATES?:|DATES?:|Dates and Times of Closure:)', body)
    parts.append(('summary', (m.group(1) if m else body[:1500]).strip()))
    m = re.search(r'(?:EFFECTIVE DATES?:|DATES?:|Dates and Times of Closure:)(.*?)ADDRESSES:', body)
    if m:
        parts.append(('dates', m.group(1).strip()))
    si = body.find('SUPPLEMENTARY INFORMATION:')
    supp = body[si + len('SUPPLEMENTARY INFORMATION:'):] if si >= 0 else ''
    pieces = re.split(r'\s(?=(?:\([a-z]\)|\([A-Z]\)|[A-H]\.|\d\.)\s+[A-Z])', supp)
    for p in pieces:
        p = p.strip()
        if not p:
            continue
        k = 'act' if re.match(r'(\([a-zA-Z]\)|[A-H]\.|\d\.)\s', p) else 'body'
        if re.search(r'^This (order|notice) is posted|Violation of this prohibition', p):
            k = 'penalty'
        parts.append((k, p))
    title = notices[num]['title']
    pk = {'unit': title, 'kind': 'Reclamation closure or change-of-use notice',
          'documents': [{'notice': num, 'title': title, 'published': notices[num]['publication_date'], 'in_effect': st + ': ' + why, 'link': notices[num]['html_url']}],
          'cfr_general': general, 'cfr': {}, 'cfr_paragraphs': {}, 'cfr_headings': [], 'entries': []}
    for i, (k, p) in enumerate(parts, 1):
        eid = f'usbr-{num}:{i:04d}'
        sents = [s for s in re.split(r'(?<=[.;:])\s+(?=[A-Z(])', p) if s]
        e = {'entry_id': eid, 'source': 'reclamation', 'document': num, 'part': k, 'unit': 'usbr-' + num, 'unit_name': title, 'text': p, 'lines': sents}
        ents.append(e)
        pk['entries'].append({'id': eid, 'cite': '', 'head': title if i == 1 else '', 'lines': [f'[L{j}] {s}' for j, s in enumerate(sents, 1)]})
    json.dump(pk, open(os.path.join(C, 'packs', 'usbr-' + num + '.json'), 'w'), indent=0, ensure_ascii=False)
    print(num, len(parts), sig[:160])
with open(os.path.join(C, 'entries.jsonl'), 'w') as f:
    for e in ents:
        f.write(json.dumps(e, ensure_ascii=False) + '\n')
json.dump(STATUS, open(os.path.join(C, 'status.json'), 'w'), indent=1)
print('entries', len(ents))
