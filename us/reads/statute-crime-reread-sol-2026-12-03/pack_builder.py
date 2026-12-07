"""Read statutory sections and offense text. Write the excerpts and questions for the model."""
import subprocess,sys,glob,json,os,re
from concurrent.futures import ThreadPoolExecutor
def one(f):
    out=f[:-4]+'.answers.jsonl'; ids=json.load(open(f[:-4]+'.ids.json'))
    if os.path.exists(out): return
    p=subprocess.run(['codex','exec','-m','gpt-6.2-sol','-c','model_reasoning_effort=low','--sandbox','read-only','--skip-git-repo-check','--ephemeral','-'],
        input=open(f).read(),capture_output=True,text=True,timeout=1800,cwd=os.path.dirname(f))
    ans={}
    for line in p.stdout.splitlines():
        line=line.strip()
        if line.startswith('{') and '"creates_crime"' in line:
            try: a=json.loads(line); ans[a['id']]=a
            except Exception: pass
    tok=re.findall(r'tokens used\s*\n?\s*([\d,]+)',p.stderr+p.stdout)
    miss=[i for i in ids if i not in ans]
    if ans: open(out,'w').write(''.join(json.dumps(a,ensure_ascii=False)+'\n' for a in ans.values()))
    print(os.path.basename(f),len(ans),len(ids),'missing',miss,'tokens',tok[-1] if tok else None,flush=True)
with ThreadPoolExecutor(int(os.environ.get('THREADS','12'))) as ex: list(ex.map(one,sorted(glob.glob(os.path.abspath(sys.argv[1])+'/*.txt'))))
