"""Read selected CFR sections and statutory citations. Write the excerpts and questions for the model."""
import argparse
import hashlib
import json
import re
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('inputs', type=Path, help='JSON list of sections with cite, pack and packet_file fields')
parser.add_argument('output', type=Path, help='directory for the split packets')
args = parser.parse_args()
J = args.output
(J / 'missing' / 'packs').mkdir(parents=True, exist_ok=True)
missing = json.loads(args.inputs.read_text(encoding='utf-8'))
manifest = []
tasks = []
diagnostics = []
for d in missing:
 pack = d['pack']
 if not re.fullmatch(r'[A-Za-z0-9_.-]+', pack):
  raise SystemExit('Use letters, digits, dots, underscores or hyphens in packet identifiers')
 source = args.inputs.parent / d['packet_file']
 p = json.loads(source.read_text(encoding='utf-8'))
 s = next(x for x in p['sections'] if x['cite'] == d['cite'])
 pieces = []
 coverage = []

 for li,line in enumerate(s['lines']):
  chunks=[];off=0
  while off<len(line):
   end=min(len(line),off+70000)
   if end<len(line):
    candidates=[m.start()+off for m in re.finditer(r'\([0-9]+\) ',line[off:end]) if m.start()>35000]
    if candidates:end=candidates[-1]
    else:
     at=line.rfind(' ',off+35000,end)
     if at>off:end=at+1
   chunks.append((off,end,line[off:end]));off=end
  assert ''.join(x[2] for x in chunks)==line
  for a,b,txt in chunks:
   prefix='' if a==0 else line[:line.index(']')+1]+' [continuation of same source paragraph] '
   pieces.append(prefix+txt);coverage.append(dict(line=li,start=a,end=b,source_length=len(line)))
 groups=[];cur=[];cov=[];size=0
 for piece,c in zip(pieces,coverage):
  if cur and size+len(piece)>110000:groups.append((cur,cov));cur=[];cov=[];size=0
  cur.append(piece);cov.append(c);size+=len(piece)
 if cur:groups.append((cur,cov))
 for n,(lines,cov) in enumerate(groups,1):
  ident=f"{d['pack']}_part{n:03d}";q=json.loads(json.dumps(p));q['statute']=ident;q['sections']=[dict(s,lines=lines)];q['split_note']=f"Part {n} of {len(groups)} of {s['cite']}. Judge duties and links for only the supplied paragraphs. Other parts are read separately and merged by section. Continuations retain their source paragraph ref."
  f=J/'missing/packs'/f'{ident}.json';f.write_text(json.dumps(q,ensure_ascii=False,indent=1));manifest.append(dict(id=ident,source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),cite=s['cite'],original_pack=d['pack'],part=n,parts=len(groups),coverage=cov))
  tasks.append(dict(id=ident,pack=str(f),prompt=str(J/'missing/prompt.txt'),model='gpt-6.2-sol',effort='low'))
 diagnostics.append(dict(
  cite=d['cite'], pack=pack, source_chars=len(json.dumps(p)),
  source_lines=len(s['lines']), parts=len(groups),
 ))
(J/'missing/diagnosis.json').write_text(json.dumps(diagnostics,indent=1));(J/'missing/manifest.json').write_text(json.dumps(manifest,indent=1));(J/'missing/tasks.json').write_text(json.dumps(tasks,indent=1))
(J / 'missing' / 'prompt.txt').write_text(Path(__file__).with_name('prompt.txt').read_text(encoding='utf-8'), encoding='utf-8')
print('parts',len(tasks),'per section',[(d['cite'],d['parts']) for d in missing])
