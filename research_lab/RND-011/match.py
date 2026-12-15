"""Compile only the two frozen owned positive samples. Never launch the analyzer."""
import hashlib,base64,csv,sys,subprocess as sp,gzip,json,tempfile,os,re,io
from pathlib import Path
from collections import Counter,defaultdict
D=Path(__file__).resolve().parent;S=D/'diagnostics';A=D.parent/'RND-007';B=D.parent/'RND-009'
NARGO='4cf503b44c53438b64cd64f23e3e2ad77869388bb1047c818c4c916b61827c05'
RUST='e554cf3c7dadeff19af0edcd2754c76a6c29aee04b7431a2fe397ef1429ed57c'
VERSION='1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
CMD=['compile','--force','--print-acir'];TOML='[package]\nname = "controls"\ntype = "bin"\nauthors = []\n[dependencies]\n'
FLAGS=['--fixed','all-params','--targets','all','--no-solve','--no-refine','--format','json']
def need(b):
    if not b:raise ValueError('locked positive data only')
def sha(b):return hashlib.sha256(b).hexdigest()
def pinned(p,h):
    b=p.read_bytes();need(sha(b)==h);return b
def raw(s):return sha(gzip.decompress(base64.b64decode(s,validate=True)))
def warned(out,err):return bool(re.search(r'\bwarning(?:s)?\b',out+'\n'+err,re.I))
def target_data(record):
    need(record['rc']==0 and not record['err']);q=json.loads(record['out']);p,=q['programs'];z=[];need(q['fixed_mode']=='all-params' and q['target_mode']=='all')
    for c in p['circuits']:
        need(sorted(c['private_parameters']+c['public_parameters'])==sorted(c['fixed_witnesses']))
        for t in c['targets']:
            w=t['witness_index'];need((t['category']=='output')==(w in c['return_values']))
            z.append([c['index'],w,t['category'],t['status'],t['decided_by']])
    need(q['summary']['targets']==len(z));return sorted(z)
def validate(r):
    need(r['fixed']=='all-params' and sha(r['source'].encode())==r['source_sha']);ss=r['status'];keys={(i,w,cat) for i,w,cat,st,by in ss}
    need(len(keys)==len(ss)==len(r['roles']) and keys=={tuple(a) for a in r['roles']})
    need(len({(x[0],x[1]) for x in ss})==len(ss) and sum(i==0 and c=='output' for i,w,c,st,by in ss)==1)
    need(all(c in ('output','intermediate') and st in ['verified','unknown'] for i,w,c,st,by in ss))

def sources():
    sel=json.loads(pinned(A/'compiler/series/selection.json','94d0e5f926144a9d777f1b160fdce9db06f8530cc13c078b5d99e3264c195f5f'))['cases']
    setup=json.loads(pinned(A/'compiler/series/run.json','eabdcece3a9c4a961f4add7f2e379e8958ce0fb6b948ff9fad94ada6e40f3cab'));need(setup['sha256']==NARGO and setup['commands']['compile']==CMD+['--deny-warnings'])
    meta=pinned(A/'positive/closed.py','bc2c9746d1e099ce147aa7fba08fc39f4e2c1e5b0121ff3a3d88583fac06e109').decode();need(RUST in meta and str(FLAGS).replace(', ',',') in meta)
    x=json.loads(gzip.decompress(pinned(A/'positive/series/raw.jsonl.gz','94a37781f98f61fd11c7bec4795291c1062b6bf20b2cdbad1f37d10924685e9a')).splitlines()[0]);need(x['job']==[2,-2,1]);prev={r['key']:r for r in x['rows']};need(sel.keys()==prev.keys() and len(sel)==len(x['rows'])==60)
    refs=defaultdict(list);data=[]
    for r in csv.DictReader(pinned(A/'results/coordinates.csv','dfa191a4bc2981727d6e696f072a7242e2914da4791ab9227c6f7a3f3c0b41c9').decode().splitlines()):
        need(r['reference']=='unique_on_domain' and r['acir_sha256']==sel[r['id']]['A']['acir_sha256']);refs[r['id']].append([0,int(r['witness']),r['role']])
    for k,record in sorted(sel.items()):
        a=record['A'];need(raw(a['bytecode'])==a['acir_sha256']);data.append(dict(id='a_'+k,group='A',fixed='all-params',source=a['source'],source_sha=a['nr_sha256'],acir=a['acir_sha256'],roles=sorted(refs[k]),status=target_data(prev[k])))
    pins={l.split()[1]:l.split()[0] for l in pinned(B/'INPUT.sha256','76409d353adf56fd43c97309f4ed2bad94159b74692bbabe4d4109953666d727').decode().splitlines()}
    load=lambda f:json.loads(pinned(B/f,pins[f]));p=load('series/plan.json');proofs=load('proofs.json')['programs'];need(p['pins']['nargo']==NARGO and p['pins']['noir-determinism']==RUST and p['commands'][2][2:]==FLAGS and p['commands'][0]==CMD)
    for k,pf in sorted(proofs.items()):
        old=load('series/'+k+'.json');need(k==old['id'] and old['version']==VERSION and raw(old['bytecode'])==pf['sha']);roles=[[i,j,'output' if j==1 else 'intermediate'] for i,j,op in pf['trace']]
        data.append(dict(id='b_'+k,group=k.split('_')[-1],fixed='all-params',source=old['source'],source_sha=sha(old['source'].encode()),acir=pf['sha'],roles=sorted(roles),status=target_data(old['static'])))
    for r in data:validate(r)
    need(len(data)==len({r['source_sha'] for r in data})==len({r['id'] for r in data})==108);return data

def roster():return json.loads((D/'roster.json').read_bytes())
def save(path,x):path.open('x').write(json.dumps(x,sort_keys=True,indent=1)+'\n')
def run(binary):
    need(sha(binary.read_bytes())==NARGO);d=sources();need(d==roster());S.mkdir();save(S/'plan.json',dict(nargo=NARGO,rust=RUST,args=CMD,flags=FLAGS,toml=TOML,roster=sha((D/'roster.json').read_bytes()),pins={f:sha((D/f).read_bytes()) for f in ('DIAGNOSTICS_PLAN.md','test_match.py','match.py')}))
    for r in d:
        with tempfile.TemporaryDirectory() as x:
            q=Path(x);(q/'src').mkdir();(q/'Nargo.toml').write_text(TOML);(q/'src/main.nr').write_text(r['source']);env=dict(PATH=os.environ['PATH'],HOME=x,TMPDIR=x,RAYON_NUM_THREADS='1',NO_COLOR='1');row=dict(id=r['id'],source_sha=sha((q/'src/main.nr').read_bytes()))
            try:
                p=sp.run([binary,*CMD],cwd=q,capture_output=True,env=env,stdin=sp.DEVNULL,timeout=20);row.update(rc=p.returncode,out=p.stdout.decode(),err=p.stderr.decode())
                if p.returncode==0:
                    artifact=json.loads((q/'target/controls.json').read_bytes());row.update(bytecode=artifact['bytecode'],version=artifact['noir_version'])
            except sp.TimeoutExpired as e:row.update(rc=None,err=(e.stderr or b'').decode(errors='replace'),out=(e.stdout or b'').decode(errors='replace'),timeout=True)
            except Exception as e:row.update(error=type(e).__name__)
            save(S/(r['id']+'.json'),row)
    need(sha(binary.read_bytes())==NARGO)

def derive():
    p=json.loads((S/'plan.json').read_bytes());need(p['nargo']==NARGO and p['rust']==RUST and p['args']==CMD and p['flags']==FLAGS and p['toml']==TOML and p['roster']==sha((D/'roster.json').read_bytes()) and all(sha((D/f).read_bytes())==v for f,v in p['pins'].items()))
    d=roster();ix={};rows=[];errors=[];need(len(d)==len({r['id'] for r in d})==len({r['source_sha'] for r in d})==108);need({f.stem for f in S.glob('*.json')}=={r['id'] for r in d}|{'plan'})
    for r in d:
        validate(r);a=json.loads((S/(r['id']+'.json')).read_bytes());need(r['id']==a['id'] and r['source_sha']==a['source_sha'])
        if a.get('rc')!=0 or a.get('version')!=VERSION or a.get('error') or raw(a['bytecode'])!=r['acir']:
            errors.append(r['id']);continue
        diag=warned(a['out'],a['err']);first=r['acir'] not in ix;rec=(r['group'],r['status'],diag);need(ix.setdefault(r['acir'],rec)==rec)
        counts=Counter(('main' if not i else 'helper')+'_'+cat+'_'+st for i,w,cat,st,by in r['status'])
        keys=[f'{g}_{c}_{s}' for g in ('main','helper') for c in ('output','intermediate') for s in ('verified','unknown')]
        rows.append(dict(id=r['id'],group=r['group'],representative=int(first),acir=r['acir'],warned=int(diag),stderr=int(bool(a['err'])),**{k:counts[k] for k in keys}))
    totals={}
    for group in ['A','inline','fold','all']:
        for kind in ['source','bytecode']:
            rs=[r for r in rows if group in ['all',r['group']] and (kind=='source' or r['representative'])]
            totals[group+'_'+kind]=dict(n=len(rs),**{k:sum(r[k] for r in rs) for k in ['warned','stderr',*keys]})
    buf=io.StringIO();w=csv.DictWriter(buf,fieldnames=list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows)
    return dict(errors=errors,counts=totals),buf.getvalue().encode()
if __name__=='__main__':
    mode=sys.argv[1];need(mode in ['freeze','source','run','check'])
    if mode=='freeze':save(D/'roster.json',sources())
    if mode in ['freeze','source']:need(roster()==sources());print('source verified',len(roster()));sys.exit(0)
    if mode=='run':run(Path(sys.argv[2]).resolve(strict=True))
    x,b=derive();j=D/'diagnostics.json';c=D/'paired.csv'
    if mode=='run':save(j,x);c.open('xb').write(b)
    need(json.loads(j.read_bytes())==x and c.read_bytes()==b);print(x['errors'][:4]);print(x['counts']['all_source'],x['counts']['all_bytecode']);need(not x['errors'])
