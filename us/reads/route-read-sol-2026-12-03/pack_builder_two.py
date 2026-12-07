"""Read communications and energy laws and their citations. Write the excerpts and questions for the model."""

from us.build.resources import connect
import argparse, collections, hashlib, json, pathlib, random, re, subprocess
import duckdb


def save(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2))

def prepare(db, definition_selection, route_selection, excluded_parts_path, output):
    c=connect(str(db),read_only=True)
    result=c.execute('select max(build_number) from build_log').fetchone()[0]
    if result != 67:
        raise ValueError('Supply the original rules snapshot used for the selection.')
    E=json.loads(definition_selection.read_text())['sections']
    F=json.loads(route_selection.read_text())
    for group in ('evidence', 'definitions', 'routes'):
        (output / group).mkdir(parents=True, exist_ok=True)


    switches=json.loads(excluded_parts_path.read_text())
    ids=[x['section_id'] for x in E+F]
    nodes={r[0]:r for r in c.execute('select id,label,text,parent,attrs,source_url from nodes where id in (select unnest(?))',[ids]).fetchall()}
    paras=collections.defaultdict(list)
    for sid,i,txt,a in c.execute("select split_part(id,'#',1),id,text,attrs from nodes where kind='paragraph' and split_part(id,'#',1) in (select unnest(?))",[ids]).fetchall():
        at=json.loads(a or '{}');paras[sid].append((at.get('order',10**9),i.split('#',1)[1],txt or ''))
    parts={r[0]:r[1] for r in c.execute("select id, json_extract_string(attrs,'$.heading') from nodes where kind in ('cfr_part','cfr_subpart')").fetchall()}


    excluded_parts={ 'us:cfr:'+node.replace(' CFR ',':')
                     for decision in switches['decisions'] for node in decision['nodes'] }
    rows={}
    for sid in ids:
        if sid not in nodes: raise ValueError('Missing section '+sid)
        _,label,txt,parent,attrs,url=nodes[sid]; a=json.loads(attrs or '{}')
        pp=sorted(paras[sid],key=lambda x:(x[0] if isinstance(x[0],int) else 10**9,x[1]))
        rows[sid]=dict(section_id=sid,cite=label,heading=a.get('heading'),part_heading=a.get('part_head'),
                       authority=a.get('authority',[]),source_url=url,section_text=txt or '',
                       lines=[{'ref':ref,'text':text} for _,ref,text in pp])
        assert txt or pp, 'No text: '+sid
    counted={r[0] for r in c.execute("select cfr_section_id from prohibition_section_reaches where has_conduct and is_in_force and criminal_reach in ('settled route','read yes')").fetchall()}
    for group,source in [('definitions',E),('routes',F)]:
        dropped=[]; kept=[]
        for x in source:
            sid=x['section_id']; part=sid.rsplit(':',1)[0]+':'+sid.rsplit(':',1)[1].split('.')[0]
            if group=='definitions' and sid not in counted:
                dropped.append({'section_id':sid,'reason':'excluded procedural part' if part in excluded_parts else 'already outside current criminal headline','part':part})
            elif group=='routes' and part in excluded_parts: dropped.append({'section_id':sid,'reason':'excluded procedural part','part':part})
            else: kept.append(rows[sid])
        save(output/group/'population.json',kept);save(output/group/'dropped.json',dropped)
    allgrants=sorted({g for x in F for g in x['grants']}|{'us:usc:47:501','us:usc:47:502','us:usc:15:717t'})
    statutes={r[0]:dict(statute_id=r[0],heading=r[1],text=r[2],source_url=r[3]) for r in c.execute('select id,label,text,source_url from nodes where id in (select unnest(?))',[allgrants]).fetchall()}
    save(output/'routes/statutes.json',statutes)
    grants={x['section_id']:x['grants'] for x in F}
    save(output/'routes/candidate_grants.json',grants)
    save(output/'evidence/input_metadata.json',dict(build_number=result,
       definitions=len(E),routes=len(F),statutes=len(statutes),excluded_parts=sorted(excluded_parts),
       grant_chars=sum(len(x.get('text') or '') for x in statutes.values())))
    c.close()

if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', required=True, type=pathlib.Path, help='original rules snapshot')
    parser.add_argument('--definitions', required=True, type=pathlib.Path, help='selected sections for definition checks')
    parser.add_argument('--routes', required=True, type=pathlib.Path, help='selected sections and candidate grants')
    parser.add_argument('--exclude', required=True, type=pathlib.Path, help='excluded procedural parts')
    parser.add_argument('--out', required=True, type=pathlib.Path, help='destination for the prepared records')
    args = parser.parse_args()
    prepare(args.db, args.definitions, args.routes, args.exclude, args.out)
