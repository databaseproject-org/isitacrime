"""Read energy statutes, regulations and citations. Write the excerpts and questions for the model."""

from us.build.resources import required_path
import sys,json,pathlib,re,hashlib,random,collections,math
sys.dont_write_bytecode=True
P=pathlib.Path(__file__).resolve().parent;R=P.parent;ROOT=R.parent
load=lambda p:json.loads(p.read_text())
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
allrows=load(R/'population.json');rows=[r for r in allrows if r['section_id'].startswith('us:cfr:18:')]
assert len(rows)==238 and len({r['cite'] for r in rows})==238
original=load(R/'statutes.json');grants=load(R/'candidate_grants.json');cm=load(R/'cfr_context_map.json');ct=load(R/'cfr_context_text.json')
rawpath=required_path('RC_TITLE_16_JSON');raw=load(rawpath)
fpaids=sorted(i for i in original if i.startswith('us:usc:16:') and 791<=int(re.match(r'\d+',i.split(':')[-1])[0])<=825)
for sid in ['us:usc:16:796']:
 if sid not in original:
  sec=sid.split(':')[-1];rr=raw['sections'][sec]
  original[sid]={'statute_id':sid,'heading':'16 U.S.C. '+sec,'text':'\n'.join(rr['paras']),'source_url':raw['section_url_template'].replace('{sec}',sec)}
  fpaids.append(sid)
fpaids=sorted(set(fpaids))
assert {'us:usc:16:825o','us:usc:16:825','us:usc:16:824','us:usc:16:824v','us:usc:16:796'}<=set(fpaids)
statutes={};source_differences=[]
for sid in fpaids:
 sec=sid.split(':')[-1];x=raw['sections'][sec];a=''.join((original[sid]['text'] or '').split());b=''.join(''.join(x['paras']).split());it=iter(b)
 assert all(any(ch==nextch for nextch in it) for ch in a),sid
 labelled='\n'.join(f'{label} {text}' if label else text for label,text in zip(x['ppath'],x['paras']))
 statutes[sid]=dict(statute_id=sid,heading=original[sid]['heading'],text=labelled,source_url=original[sid]['source_url'],structural_path=x['itempath'])
 if a!=b:source_differences.append({'statute_id':sid,'reason':'The official parsed paragraphs retain extra footnote-reference characters omitted from the snapshot text. Every original non-whitespace character is preserved in order; paragraph labels are supplied for precise citations.','extra_nonwhitespace_characters':len(b)-len(a)})
(P/'population.json').write_text(json.dumps(rows,ensure_ascii=False,indent=1))
(P/'statutes.json').write_text(json.dumps(statutes,ensure_ascii=False,indent=1))
(P/'statutes_original.json').write_text(json.dumps({i:original[i] for i in fpaids},ensure_ascii=False,indent=1))
(P/'source_differences.json').write_text(json.dumps(source_differences,indent=1))
(P/'candidate_grants.json').write_text(json.dumps({r['section_id']:grants[r['section_id']] for r in rows},indent=1))
used={i for r in rows for i in cm.get(r['section_id'],[])}
(P/'cfr_context_map.json').write_text(json.dumps({r['section_id']:cm.get(r['section_id'],[]) for r in rows},indent=1))
(P/'cfr_context_text.json').write_text(json.dumps({i:ct[i] for i in sorted(used)},ensure_ascii=False,indent=1))
sourcefiles=[R/'population.json',R/'statutes.json',R/'candidate_grants.json',R/'cfr_context_map.json',R/'cfr_context_text.json',rawpath]
(P/'source_hashes.json').write_text(json.dumps([{'path':str(f),'sha256':sha(f)} for f in sourcefiles],indent=1))
def packet(selected):
 compact=[]
 for row in selected:
  r=dict(row);lines=r.pop('lines',[]);missing=[x for x in lines if x['text'] not in r['section_text']]
  if missing:r['additional_paragraphs']=missing
  compact.append(r)
 related={i for r in selected for i in cm.get(r['section_id'],[])}-{r['section_id'] for r in selected}
 obj={'sections':compact,'referenced_regulations':[ct[i] for i in sorted(related)],'statutes':[statutes[i] for i in fpaids]}
 return (P/'prompt.txt').read_text()+json.dumps(obj,ensure_ascii=False)
def write(name,cites):
 chosen=[r for r in rows if r['cite'] in cites];assert len(chosen)==len(cites)
 out=P/name;out.mkdir(exist_ok=True);groups=[];part=[]
 for row in chosen:
  if part and (len(part)>=40 or len(packet(part+[row]))>900000):groups.append(part);part=[]
  part.append(row)
 if part:groups.append(part)
 manifest=[]
 for n,group in enumerate(groups):
  p=out/f'packet_{n:03d}.txt';assert not p.exists(),'No prompt overwrites';text=packet(group);assert len(text)<1000000
  p.write_text(text);manifest.append({'prompt':str(p),'cites':[r['cite'] for r in group],'chars':len(text),'sha256':sha(p)})
 (out/'manifest.json').write_text(json.dumps(manifest,indent=1));return manifest
mini=['18 CFR 367.1710','18 CFR 1c.2','18 CFR 260.9','18 CFR 225.3','18 CFR 158.11','18 CFR 260.300']
production=write('production',[r['cite'] for r in rows]);minis=write('mini',mini)
random_sample=random.Random(1203825).sample(sorted(r['cite'] for r in rows),40)
grade=write('grade',random_sample)
(P/'grade_sample.json').write_text(json.dumps({'seed':1203825,'selection':'Simple random sample of all238 FERC sections, selected before any FPA reader answer.','cites':random_sample},indent=1))
chars=sum(x['chars'] for x in production)+3*sum(x['chars'] for x in minis)+2*sum(x['chars'] for x in grade)
est=math.ceil((chars*.30+(238+3*6+2*40)*400)*1.25)
summary={'status':'PREPARATION ONLY; no model calls','sections':238,'full_fpa_sources':len(statutes),'cfr_context_sources':len(used),'production_packets':len(production),'mini_cases':len(mini),'mini_packets':len(minis),'blind_grade_cases':40,'grade_packets_per_key':len(grade),'total_input_characters_including_one_production_three_mini_two_grade_streams':chars,'conservative_tokens_with_25pct_headroom':est,'under_2million':est<2000000,'model_tokens_used':0,'estimate_basis':'0.30 input tokens per character (above observed related-route maximum~0.242),400 output tokens per answer,25% headroom. Actual FPA mini must verify this before scaling.','reader_stream':'Root launches after existing reader stream finishes; this preparation starts nothing.'}
(P/'preparation_summary.json').write_text(json.dumps(summary,indent=1));print(json.dumps(summary))
