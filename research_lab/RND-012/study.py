"""Archive comparison for 108 locked, owned positive arithmetic programs only."""
from pathlib import Path
from collections import Counter
import base64,csv,gzip,hashlib,io,json,os,re,subprocess as sp,sys,tempfile
D=Path(__file__).resolve().parent;S=D/'series'
P=21888242871839275222246405745257275088548364400416034343698204186575808495617
FLAGS=['compile','--force','--print-acir'];TOML='[package]\nname = "controls"\ntype = "bin"\nauthors = []\n[dependencies]\n'

def need(v):
    if not v:raise ValueError('fixed comparison contract')
def sha(b):return hashlib.sha256(b).hexdigest()
def read(f,h):
    b=f.read_bytes();need(sha(b)==h);return json.loads(b)
VERS=read(D/'versions.json','5f7665ce476e959e1dfdcdd58ccdd403e73a0a3d554029b8ad3638fb4d574dce')

def save(path,obj):path.open('xb').write((json.dumps(obj,ensure_ascii=False,indent=1,sort_keys=True)+'\n').encode())
def expected(k,inp):
    x=inp['x'];need(0<=x<P)
    if k.startswith('a_'):
        _,g,t,f,n=k.split('_');t=int(t);n=int(n);need(g in ('I','II') and set(inp)==({'x'} if g=='I' else {'x','z'}))
        z=pow(x,t,P) if g=='I' else inp['z'];need(0<=z<P and z*z%P==x and (g=='I' or pow(x,t,P)*z%P==z));need(f in ('mono','sym'))
        return pow(z,2*n,P) if f=='mono' else (pow(z-1,2*n,P)+pow(z+1,2*n,P))%P
    _,kind,c,mode=k.split('_');c=int(c);need(set(inp)=={'x'} and mode in ('inline','fold'));v=x*x+c
    return dict(one=v+1,nested=v+3,twice=v*v+c+1,parallel=v+(x+1)**2+c)[kind]%P

def validate(rows):
    need(len(rows)==len({r['id'] for r in rows})==len({r['src_sha'] for r in rows})==108)
    need(Counter(r['group'] for r in rows)=={'A':60,'fold':24,'inline':24} and sum(len(r['points']) for r in rows)==830)
    for r in rows:
        need(r['src_sha']==sha(r['source'].encode()) and len(r['points'])==len({tuple(sorted(pt['input'].items())) for pt in r['points']})>0)
        for pt in r['points']:need(pt['y']==expected(r['id'],pt['input']))

def inputs():
    d=D.parent;a=read(d/'RND-011/roster.json','4d8e8f3429adadf43b7bccefc89b1cd06fc00fd1ce215738f5414b312e1ff602');obs=read(d/'RND-007/inputs/observed.json','8a5ea6e350acbc3d653ed81794337b977c7c07f0e39a3a34698b0173c5458780');f=d/'RND-009/INPUT.sha256';need(sha(f.read_bytes())=='76409d353adf56fd43c97309f4ed2bad94159b74692bbabe4d4109953666d727');pins={l.split()[1]:l.split()[0] for l in f.read_text().splitlines()};plan=read(d/'RND-011/diagnostics/plan.json','7b80968a512d09e786866894c9e3c56c9474daf59928595057279951544c21e5');need(plan['toml']==TOML and plan['args']==FLAGS);res=[]
    for row in a:
        k=row['id'];ps=[]
        if k.startswith('a_'):
            for v in obs[k[2:]]:
                q={'x':v['x']}
                if k.startswith('a_II_'):q['z']=v['z']
                need(v['A']==v['ref']);ps.append(dict(input=q,y=v['ref']))
        else:
            rel='series/'+k[2:]+'.json';old=read(d/'RND-009'/rel,pins[rel]);need(old['source']==row['source'] and [v['x'] for v in old['executions']]==[0,1,2,17,P-1]);ps=[dict(input={'x':v['x']},y=int(v['run']['out'].split()[-1],0)) for v in old['executions']]
        res.append(dict(id=k,group=row['group'],source=row['source'],src_sha=row['source_sha'],reference=row['acir'],points=ps))
    validate(res);return res

def extract(txt):
    hits=re.findall(r'^\[controls\] Circuit output: (0x[0-9a-fA-F]+|[0-9]+)\s*$',txt,re.M);need(len(hits)==1);return int(hits[0],0)
def assess(row,answer):
    if row.get('timeout'):return 'timeout'
    if row.get('rc')!=0:return 'error'
    if not row.get('unchanged'):return 'artifact_unconfirmed'
    try:value=extract(row['out'])
    except ValueError:return 'unparsed'
    return 'match' if value==answer else 'different'

def check_tools(root):
    tools={}
    for key,t in VERS.items():
        base=root/t['tag'];exe=base/'nargo';binmeta=t['binaries']['nargo'];pack=base/t['asset'].split('/')[-1]
        need('sha256:'+sha(pack.read_bytes())==t['digest'] and sha(exe.read_bytes())==binmeta['sha256']);v=sp.check_output([str(exe),'--version'],env={'PATH':os.environ['PATH'],'HOME':str(root)},timeout=20).decode();need(v==binmeta['version'] and t['ref'] in v and 'is dirty: false' in v);tools[key]=exe
    return tools

def call(exe,wd,args):
    env=dict(PATH=os.environ['PATH'],HOME=str(wd),TMPDIR=str(wd),NO_COLOR='1',RAYON_NUM_THREADS='1')
    try:
        r=sp.run([str(exe),*args],cwd=wd,capture_output=True,stdin=sp.DEVNULL,env=env,timeout=20);return dict(rc=r.returncode,out=r.stdout.decode(),err=r.stderr.decode())
    except sp.TimeoutExpired as e:return dict(rc=None,timeout=True,out=(e.stdout or b'').decode(errors='replace'),err=(e.stderr or b'').decode(errors='replace'))

def capture(r,mode,exe):
    rec=dict(id=r['id'],mode=mode,points=[])
    with tempfile.TemporaryDirectory() as tmp:
        w=Path(tmp);(w/'src').mkdir();(w/'src/main.nr').write_text(r['source']);(w/'Nargo.toml').write_text(TOML);rec['src_sha']=sha((w/'src/main.nr').read_bytes());need(rec['src_sha']==r['src_sha'])
        cp=call(exe,w,FLAGS);rec['compile']=cp;obj=w/'target/controls.json'
        if cp['rc']==0:
            art=json.loads(obj.read_bytes());rec['artifact']={k:art[k] for k in ('bytecode','noir_version','abi')};need('+'+VERS[mode]['ref'] in art['noir_version'])
            for ix,pt in enumerate(r['points']):
                prover=''.join(f'{k} = "{v}"\n' for k,v in pt['input'].items());(w/'Prover.toml').write_text(prover);wit=w/'target/controls.gz'
                if wit.exists():wit.unlink()
                item=call(exe,w,['execute']);now=json.loads(obj.read_bytes()) if obj.is_file() else {};item.update(index=ix,prover=sha(prover.encode()),unchanged=all(now.get(k)==v for k,v in rec['artifact'].items()));rec['points'].append(item)
        save(S/mode/(r['id']+'.json'),rec)

def plan():return dict(flags=FLAGS,execute=['execute'],toml=TOML,timeout=20,pins={x:sha((D/x).read_bytes()) for x in ['PLAN.md','locks.json','versions.json','inputs.json','test_study.py','study.py']})
def run(root):
    data=inputs();need(data==json.loads((D/'inputs.json').read_bytes()));tools=check_tools(root);S.mkdir();save(S/'plan.json',plan())
    for m in VERS:(S/m).mkdir()
    for r in data:
        for m in 'HTR':capture(r,m,tools[m])
    need(check_tools(root)==tools)

def compute():
    need(json.loads((S/'plan.json').read_bytes())==plan());rows=json.loads((D/'inputs.json').read_bytes());validate(rows);agg={};pairs:list[dict]=[];individual=[]
    for m in 'HTR':
        need({p.stem for p in (S/m).glob('*.json')}=={r['id'] for r in rows});agg[m]=Counter()
    for r in rows:
        values:dict[str,dict]={};n=len(r['points']);k=r['id']
        for m in 'HTR':
            ob=json.loads((S/m/(k+'.json')).read_bytes());need(ob['id']==k and ob['mode']==m and ob['src_sha']==r['src_sha']);c=ob['compile'];a=agg[m];a['planned']+=n;a['programs']+=1
            if c['rc']!=0:
                need(not ob['points']);a['unavailable']+=n;a['compile_timeout' if c.get('timeout') else 'compile_error']+=1;continue
            art=ob['artifact'];need(art['noir_version'].endswith('+'+VERS[m]['ref']));compressed=base64.b64decode(art['bytecode'],validate=True);raw=gzip.decompress(compressed);a['built']+=1;need(len(ob['points'])==n);outs=[]
            for ix,(p,q) in enumerate(zip(r['points'],ob['points'],strict=True)):
                text=''.join(f'{key} = "{val}"\n' for key,val in p['input'].items());need(q['index']==ix and q['prover']==sha(text.encode()));status=assess(q,p['y']);a[status]+=1;outs.append(extract(q['out']) if status in ('match','different') else None)
            printed=c['out'];warn=bool(re.search(r'\bwarnings?\b',printed+'\n'+c['err'],re.I));a['warned']+=warn;a['stderr']+=bool(c['err']);a['same_as_RND011']+=sha(raw)==r['reference'];a['all_points_match']+=outs==[v['y'] for v in r['points']]
            record=dict(id=k,group=r['group'],mode=m,compressed=sha(compressed),raw=sha(raw),size=len(raw),printed=sha(printed.encode()),abi=sha(json.dumps(art['abi'],sort_keys=True).encode()),asserts=len(re.findall('^ASSERT ',printed,re.M)),calls=len(re.findall('^CALL ',printed,re.M)),points=n,matched=sum(v==p['y'] for v,p in zip(outs,r['points'])))
            individual.append(record);values[m]=dict(**record,outputs=outs)
        for x,y in ('HR','HT','TR'):
            if x not in values or y not in values:continue
            l,h=values[x],values[y];pair=dict(id=k,group=r['group'],contrast=x+y,**{field:int(l[field]==h[field]) for field in ['compressed','raw','printed','abi','asserts','calls']},complete=int(None not in l['outputs']+h['outputs']),point_equal=sum(a==b and a is not None for a,b in zip(l['outputs'],h['outputs'])),n=n);pairs.append(pair)
    def csvout(z):
        stream=io.StringIO();w=csv.DictWriter(stream,fieldnames=list(z[0]),lineterminator='\n');w.writeheader();w.writerows(z);return stream.getvalue().encode()
    totals={}
    for key in ['HR','HT','TR']:
        for group in ['all','A','inline','fold']:
            z=[r for r in pairs if r['contrast']==key and group in ('all',r['group'])];totals[key+'_'+group]=dict(count=len(z),**{field:sum(v[field] for v in z) for field in ['compressed','raw','printed','abi','asserts','calls','complete','point_equal','n']})
    result=dict(versions=agg,pairs=totals);return {'summary.json':(json.dumps(result,indent=2,sort_keys=True)+'\n').encode(),'pairs.csv':csvout(pairs),'compiled.csv':csvout(individual)}
if __name__=='__main__':
    mode=sys.argv[1];need(mode in ('freeze','source','run','check'))
    if mode=='freeze':save(D/'inputs.json',inputs())
    if mode in ['freeze','source']:
        data=inputs();need(data==json.loads((D/'inputs.json').read_bytes()));print('fixed inputs',len(data),sum(len(r['points']) for r in data));sys.exit(0)
    if mode=='run':run(Path(sys.argv[2]).resolve(strict=True))
    for f,b in compute().items():
        if mode=='run':(D/f).open('xb').write(b)
        need((D/f).read_bytes()==b)
    x=json.loads((D/'summary.json').read_bytes());print(x['versions']);print({k:v for k,v in x['pairs'].items() if k.endswith('_all')})
