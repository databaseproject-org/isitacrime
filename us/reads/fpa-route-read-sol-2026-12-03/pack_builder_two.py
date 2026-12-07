"""Read energy statutes, regulations and citations. Write the excerpts and questions for the model."""

import pathlib,json
P=pathlib.Path(__file__).resolve().parent

def packet(selected):
 statutes=json.load(open(P/'statutes.json'));cm=json.load(open(P/'cfr_context_map.json'));ct=json.load(open(P/'cfr_context_text.json'));out=[]
 for row in selected:
  r=dict(row);lines=r.pop('lines',[]);missing=[x for x in lines if x['text'] not in r['section_text']]
  if missing:r['additional_paragraphs']=missing
  out.append(r)
 ids={i for r in selected for i in cm[r['section_id']]}-{r['section_id'] for r in selected}
 return (P/'prompt.txt').read_text()+json.dumps({'sections':out,'referenced_regulations':[ct[i] for i in sorted(ids)],'statutes':[statutes[i] for i in sorted(statutes)]},ensure_ascii=False)

def write(name,cites):
 import hashlib
 rows=[r for r in json.load(open(P/'population.json')) if r['cite'] in set(cites)];assert len(rows)==len(cites)
 D=P/name;D.mkdir(exist_ok=True);assert not (D/'manifest.json').exists();groups=[];part=[]
 for row in rows:
  if part and (len(part)>=40 or len(packet(part+[row]))>900000):groups.append(part);part=[]
  part.append(row)
 if part:groups.append(part)
 manifest=[]
 for n,g in enumerate(groups):
  path=D/f'packet_{n:03d}.txt';assert not path.exists();text=packet(g);assert len(text)<1000000
  path.write_text(text);manifest.append({'prompt':str(path),'cites':[r['cite'] for r in g],'chars':len(text),'sha256':hashlib.sha256(text.encode()).hexdigest()})
 (D/'manifest.json').write_text(json.dumps(manifest,indent=1));return manifest
