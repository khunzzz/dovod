"""Closed comparison of 24 pairs of total polynomial functions. No external programs as inputs."""
import base64,gzip,hashlib,json,os,re,sys,subprocess as sp,tempfile
from pathlib import Path
from collections import Counter
D=Path(__file__).resolve().parent
P=21888242871839275222246405745257275088548364400416034343698204186575808495617
CS=(1,2,3,5,7,11);XS=(0,1,2,17,P-1);FORMS=('one','twice','parallel','nested')
VERSION='1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
PINS={'nargo':'4cf503b44c53438b64cd64f23e3e2ad77869388bb1047c818c4c916b61827c05','noir-execute':'45b6c0447acd4456bfe8e18b3cf4a2412e63a91084b6159c9a8c01a5e333f4b2','noir-determinism':'e554cf3c7dadeff19af0edcd2754c76a6c29aee04b7431a2fe397ef1429ed57c'}
TOML='[package]\nname = "positive"\ntype = "bin"\nauthors = []\n[dependencies]\n'
COMPILE=['compile','--force','--print-acir'];EXEC=['-a','target/positive.json','-p','Prover.toml'];STATIC=['scan','positive.json','--fixed','all-params','--targets','all','--no-solve','--no-refine','--format','json']

def need(b):
    if not b:raise ValueError('closed trial contract')
def sha(b):return hashlib.sha256(b).hexdigest()
def keys():return [(g,c,m) for g in FORMS for c in CS for m in (False,True)]
def label(g,c,m):return f'{g}_{c}_'+('fold' if m else 'inline')
def source(g,c,m):
    need(type(m)is bool and type(c)is int and (g,c,m) in keys());mark='#[fold]\n' if m else ''
    s=mark+f'fn f(x: Field) -> Field {{ x * x + {c} }}\n'
    if g=='nested':s+=mark+'fn g(x: Field) -> Field { f(x) + 2 }\n'
    return s+'fn main(x: pub Field) -> pub Field { '+dict(one='f(x) + 1',twice='f(f(x)) + 1',parallel='f(x) + f(x + 1)',nested='g(x) + 1')[g]+' }\n'
def answer(g,c,x):
    return dict(one=x*x+c+1,twice=x**4+2*c*x*x+c*c+c+1,parallel=2*x*x+2*x+1+2*c,nested=x*x+c+3)[g]%P
def result(txt):
    m=re.fullmatch(r'\[positive\] Circuit witness successfully solved\s+\[positive\] Circuit output: (0x[0-9A-Fa-f]+|[0-9]+)\s*',txt)
    if not m:raise ValueError('missing VM answer')
    return int(m[1],0)
def dump(p,v):p.write_text(json.dumps(v,indent=1,ensure_ascii=False)+'\n')
def execute(exe,flags,wd):
    env=dict(PATH=os.environ['PATH'],HOME=str(wd),TMPDIR=str(wd),RAYON_NUM_THREADS='1',NO_COLOR='1')
    try:
        r=sp.run([exe,*flags],stdin=sp.DEVNULL,cwd=wd,env=env,capture_output=True,timeout=20)
        return dict(rc=r.returncode,out=r.stdout.decode(),err=r.stderr.decode(),args=flags)
    except sp.TimeoutExpired as e:return dict(rc=None,out=(e.stdout or b'').decode(errors='replace'),err=(e.stderr or b'').decode(errors='replace'),args=flags,timeout=True)

def plan():return dict(pins=PINS,commands=[COMPILE,EXEC,STATIC],version=VERSION,toml=TOML,x=list(XS),tasks=[label(*k) for k in keys()],inputs={f:sha((D/f).read_bytes()) for f in ('PLAN.md','trial.py','test_trial.py')})

def run(d):
    n=Path(os.environ['NARGO']).resolve(strict=True);b=Path(os.environ['POSITIVE_EXE']).resolve(strict=True);vm=n.with_name('noir-execute');tools=[n,vm,b]
    def check():need({x.name:sha(x.read_bytes()) for x in tools}==PINS)
    check();d.mkdir();dump(d/'plan.json',plan())
    for g,c,m in keys():
        k=label(g,c,m);log:dict=dict(id=k,source=source(g,c,m),executions=[]);p=d/(k+'.json')
        with tempfile.TemporaryDirectory() as temp:
            wd=Path(temp);(wd/'src').mkdir();(wd/'src/main.nr').write_text(log['source']);(wd/'Nargo.toml').write_text(TOML)
            try:
                log['compile']=execute(n,COMPILE,wd);dump(p,log);need(log['compile']['rc']==0)
                art=json.loads((wd/'target/positive.json').read_bytes());need(art['noir_version']==VERSION)
                log.update(bytecode=art['bytecode'],version=art['noir_version'],abi=art['abi']);dump(p,log)
                for x in XS:
                    (wd/'Prover.toml').write_text(f'x = "{x}"\n');r=execute(vm,EXEC,wd);log['executions'].append(dict(x=x,run=r));dump(p,log)
                need(all(r['run']['rc']==0 and result(r['run']['out'])==answer(g,c,r['x']) for r in log['executions']))
                (wd/'positive.json').write_text(json.dumps({'bytecode':log['bytecode']}));log['static']=execute(b,STATIC,wd)
            except Exception as exc:log['failure']=repr(exc)
            finally:dump(p,log)
    check()

def derive(d):
    need(json.loads((d/'plan.json').read_bytes())==plan());records=[];errors=[]
    for g,c,m in keys():
        k=label(g,c,m);t=json.loads((d/(k+'.json')).read_bytes());need(k==t['id'] and t['source']==source(g,c,m))
        try:
            need('failure' not in t and t['compile']['args']==COMPILE and t['compile']['rc']==0 and t['version']==VERSION)
            raw=gzip.decompress(base64.b64decode(t['bytecode'],validate=True));execs=t['executions'];need([e['x'] for e in execs]==list(XS))
            for e in execs:need(e['run']['args']==EXEC and e['run']['rc']==0 and result(e['run']['out'])==answer(g,c,e['x']))
            s=t['static'];need(s['rc']==0 and s['args']==STATIC);report=json.loads(s['out']);need(report['fixed_mode']=='all-params' and report['target_mode']=='all' and report['artifact']=='positive.json')
            prog,=report['programs'];cs=prog['circuits'];main,=[z for z in cs if z['index']==0];need(len(set(z['index'] for z in cs))==len(cs));target,=[q for q in main['targets'] if q['category']=='output'];need(main['return_values']==[target['witness_index']] and main['fixed_witnesses']==[0]);cs=sorted(cs,key=lambda z:z['index'])
            targets=[q for z in cs for q in z['targets']];need(len(targets)==report['summary']['targets']);counts=Counter(q['status'] for q in targets)
            need(all(counts[name]==report['summary'][name] for name in ['verified','unknown','unsafe','unsupported','error']))
            acir=t['compile']['out'];calls=len(re.findall(r'^CALL func:',acir,re.M));need(calls==raw.count(b'\xa4Call') and len(cs)==len(re.findall(r'^func \d+',acir,re.M)))
            records.append(dict(id=k,form=g,c=c,fold=m,sha=sha(raw),circuits=len(cs),calls=calls,vm=len(execs),status=target['status'],by=target['decided_by'],targets=len(targets),counts=dict(counts),warnings=len(re.findall(r'(?im)^\s*warning',t['compile']['out']+'\n'+t['compile']['err'])),diagnostic=bool(t['compile']['err']),notes=[z['abstracted_reasons'] for z in cs],untranslated=[z['unsupported_reasons'] for z in cs],outputs=[[q['status'] for q in z['targets'] if q['category']=='output'] for z in cs]))
        except Exception as e:errors.append([k,t.get('failure',repr(e))])
    def group(rows):
        return dict(n=len(rows),distinct=len({a['sha'] for a in rows}),main=dict(Counter(a['status'] for a in rows)),methods=dict(Counter(a['by'] for a in rows)),all=dict(sum((Counter(a['counts']) for a in rows),Counter())),**{f:sum(r[f] for r in rows) for f in ['calls','circuits','targets','warnings','diagnostic','vm']})
    return dict(errors=errors,groups={g+'_'+str(int(m)):group([r for r in records if r['fold']==m and (r['form']==g or g=='all' or (g=='held' and r['c'] in [7,11]))]) for g in ['all','held',*FORMS] for m in (False,True)},rows=records)
if __name__=='__main__':
    action,folder=sys.argv[1:];d=Path(folder);need(action in ['run','check'])
    if action=='run':run(d)
    v=derive(d);f=d/'summary.json'
    if action=='run':dump(f,v)
    else:need(json.loads(f.read_bytes())==v)
    print(v['errors'][:3]);print(v['groups']['all_0'],v['groups']['all_1']);need(not v['errors'])
