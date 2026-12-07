"""Read CFR text and cited standards. Write the excerpts and questions for the model."""


from us.build.resources import connect
import duckdb, json, random, os, re
J = os.environ['READ_WORK']
c = connect(os.environ['RULES_DB'], read_only=True)
pop = c.execute("""with crim as (select cfr_section_id from prohibition_section_reaches
                                 where has_conduct and is_in_force and criminal_reach in ('settled route', 'read yes'))
    select i.cfr_section_id, i.standard_id, list(distinct i.link_route order by i.link_route) routes, any_value(i.evidence) ev
    from cfr_incorporations i join crim using (cfr_section_id) group by 1, 2 order by 1, 2""").fetchall()
rng = random.Random(20261125)
draw = rng.sample(pop, 30)
def text(sid):
    r = c.execute("select json_extract_string(attrs, '$.heading'), text from nodes where id = ?", [sid]).fetchone()
    paras = c.execute("""select text from nodes where kind = 'paragraph' and id like ? || '#%' order by ord""", [sid]).fetchall() if False else []
    return (r[0] if r else ''), (r[1] if r else '')
os.makedirs(f'{J}/checks/ibr/packets', exist_ok=True)
out = []
for k, (sid, std, routes, ev) in enumerate(draw, 1):
    s = c.execute("select title, publisher, edition, year, designation_evidence from incorporated_standards where standard_id = ?", [std]).fetchone()
    head, body = text(sid)
    cite = f"{sid.split(':')[2]} CFR {sid.split(':', 3)[3]}"
    extra = ''
    if 'ibr_list_entry' in routes and ev:
        extra = f"\n\nThe part's incorporation-by-reference list includes this entry:\n> {ev[:1500]}\n"
    open(f'{J}/checks/ibr/packets/p{k:02d}.md', 'w').write(
        f"# Packet p{k:02d}\n\nRegulation: {cite} {head or ''}\n\nStandard named: {s[0]} (publisher {s[1]}; edition {s[2] or 'not given'}; year {s[3] or 'not given'})\n"
        f"How the regulation names it, as indexed: {s[4] or 'not recorded'}\n{extra}\nRegulation text:\n\n{(body or '[no text in the database]')[:30000]}\n")
    out.append({'packet': f'p{k:02d}', 'cfr_section_id': sid, 'standard_id': std, 'routes': routes, 'title': s[0], 'publisher': s[1]})
json.dump({'population': len(pop), 'seed': 20261125, 'draw': out}, open(f'{J}/checks/ibr/sample.json', 'w'), indent=1)
print('population', len(pop), 'drawn', len(out))
