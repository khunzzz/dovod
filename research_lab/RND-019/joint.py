"""Exact joins for the three immutable positive control packages, not an analyzer."""
from pathlib import Path,PurePosixPath
from collections import defaultdict,Counter
import hashlib,zipfile,io,csv,json,base64,gzip,stat
D=Path(__file__).resolve().parent
PINS={9:'8f7844a92916404da8e64a6130568623c8720a508541bde50a3d3af17aff57dc',11:'6ec962351043717ea86b4230ebf5883c27bfe3a60c0c742f85007602f18b500c',18:'360578305250ee1ebd24adaca694846e61a615c40d0fc4c1027af97bfc0937a1',17:'4461653304c35c1c6962a25b935e594d757a26db71bdb5e5a4d32ebd5da2fff8',16:'1365000c792140fe18c7aecca06a8d4f316139af62ac0900f92103947835f9f0'}
OLD={'programs.csv':'279e4fe6b3a33e11efa0c4d4a97b961578e09d920768a91c73214847571d7644','coordinates.csv':'dfa191a4bc2981727d6e696f072a7242e2914da4791ab9227c6f7a3f3c0b41c9'}
V='1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
def need(x,why='invalid evidence'):
    if not x:raise ValueError(why)
def sha(b):return hashlib.sha256(b).hexdigest()
def dump(v):return (json.dumps(v,sort_keys=True,indent=2,ensure_ascii=False)+'\n').encode()
def decode(t):return gzip.decompress(base64.b64decode(t,validate=True))
def bundle(i,b=None):
    prefix=f'RND-{i:03}'
    if b is None:b=(D/(prefix+'.zip')).read_bytes()
    need(sha(b)==PINS[i],prefix)
    with zipfile.ZipFile(io.BytesIO(b))as z:
        names=z.namelist();need(len(names)==len(set(names)) and z.testzip() is None,prefix)
        for q in z.infolist():
            n=q.filename;p=PurePosixPath(n);need(not p.is_absolute() and '..' not in p.parts and n.startswith(prefix+'/') and n==str(p) and '\\' not in n and not stat.S_ISLNK(q.external_attr>>16),n)
        return {k[len(prefix)+1:]:z.read(k)for k in names}

def unique(rows,key):
    m={key(r):r for r in rows};need(len(m)==len(rows) and all(m),'duplicate ID');return m

def inputs():
    u,v,w=(bundle(i)for i in [9,11,18]);orig=bundle(16,bundle(17,w['RND-017.zip'])['RND-016.zip']);base=unique(json.loads(orig['archive.json'])['rows'],lambda r:r['id']);
    plan=json.loads(v['diagnostics/plan.json']);q=json.loads(u['series/plan.json']);need(plan['rust']==q['pins']['noir-determinism'] and plan['nargo']==q['pins']['nargo'] and plan['roster']==sha(v['roster.json']))
    need(plan['args']==['compile','--force','--print-acir'] and plan['flags']==['--fixed','all-params','--targets','all','--no-solve','--no-refine','--format','json'])
    raw={k:(D/k).read_bytes()for k in OLD};need({k:sha(b)for k,b in raw.items()}==OLD)
    rr=lambda k:list(csv.DictReader(io.StringIO(raw[k].decode())))
    aa=unique(rr('programs.csv'),lambda r:'a_'+r['id']);roles=defaultdict(list)
    for x in rr('coordinates.csv'):
        key='a_'+x['id'];need(x['acir_sha256']==aa[key]['acir_sha256'] and x['reference']=='unique_on_domain');roles[key].append([0,int(x['witness']),x['role'],x['status'],x['decided_by']])
    polys=json.loads(u['proofs.json'])['programs'];logs={k:json.loads(u['series/'+k+'.json']) for k in polys};diag={k[12:-5]:json.loads(a)for k,a in v.items()if k.startswith('diagnostics/')and k.endswith('.json') and k!='diagnostics/plan.json'}
    forms=unique(list(csv.reader(w['proof.csv'].decode().splitlines())),lambda r:r[0]);need(set(forms)==set(roles)==set(aa));need(len(forms)==60 and len(polys)==48)
    return dict(plan=plan,roster=json.loads(v['roster.json']),diag=diag,base=base,polys=polys,logs=logs,forms=forms,aa=aa,roles=roles)

def group_b(s,k,b):
    key=k[2:];old=s['logs'][key];q=s['polys'][key];need(old['id']==key and old['version']==V and decode(old['bytecode'])==b and q['sha']==sha(b) and old['source']==s['base']['012_'+k]['source'],k)
    a=old['static'];need(a['rc']==0 and not a['err'] and a['args']==['scan','positive.json']+s['plan']['flags']);log=json.loads(a['out']);need(log['fixed_mode']=='all-params' and log['target_mode']=='all');program,=log['programs'];status=[]
    for c in program['circuits']:
        for t in c['targets']:status.append([c['index'],t['witness_index'],t['category'],t['status'],t['decided_by']])
    coeff=q['coefficients'];need(q['interpolated']==coeff[0][1] and all(a[0]==[0,1]for a in coeff));need(len(status)==log['summary']['targets'])
    traces={(i,j):tag for i,j,tag in q['trace']};need(len(traces)==len(q['trace']) and set(traces)=={(i,j) for i,r in enumerate(coeff) for j in range(1,len(r))})
    need(all(t in ('apply','row')for t in traces.values()));need(sorted((i,j,'output'if j==1 else'intermediate')for i,j in traces)==sorted(tuple(a[:3])for a in status));need(q['static_main']==next(t[3]for t in status if t[:2]==[0,1]))
    return sorted(status),'total:'+':'.join(map(str,coeff[0][1])),traces

def join(s=None):
    if s is None:s=inputs()
    roster=unique(s['roster'],lambda r:r['id']);need(len(roster)==108 and set(roster)==set(s['diag'])==set(s['aa'])|{'b_'+k for k in s['polys']},'scope');ans=[];seen={}
    for k,r in sorted(roster.items()):
        d=s['diag'][k];a=s['base']['012_'+k];b=decode(d['bytecode']);h=sha(b);src=sha(r['source'].encode());need(d['id']==k and d['rc']==0 and d['version']==V and d['err']=='' and 'warning:' not in d['out'].lower(),k)
        need(r['fixed']=='all-params' and a['origin']=='own' and r['source']==a['source'] and src==d['source_sha']==a['source_sha']==r['source_sha'] and h==r['acir']==a['acir_sha'] and b==decode(a['compressed']),k)
        if k in s['aa']:
            rec=s['aa'][k];f=s['forms'][k];need(rec['acir_sha256']==h and rec['source_sha256']==src and rec['nargo_sha256']==s['plan']['nargo'] and rec['warning_count']=='0' and rec['ops']==f[2] and f[3]=='1' and r['group']=='A',k)
            status=sorted(s['roles'][k]);need(len(status)==int(rec['internal'])+1==int(f[2])-(2 if k.startswith('a_II_')else 1));graph='partial:'+f[1]+':'+f[4];start=2 if k.startswith('a_II_') else 1
            need([a[:3]for a in status]==[[0,j,'output' if j==start else 'intermediate']for j in range(start,int(f[2]))]);traces={(i,j):'parameter'for i,j,*_ in status}
        else:
            need(r['group']==k.split('_')[-1]);status,graph,traces=group_b(s,k,b)
        need(status==sorted(r['status']) and [a[:3]for a in status]==sorted(r['roles']) and len(status)==len(traces),k)
        need(all((v,z) in {('verified','linear_propagation'),('unknown','not_decided')} for _,_,_,v,z in status));result=[(i,j,role,v,z,traces[i,j])for i,j,role,v,z in status];main,=[v for i,j,role,v,z in status if i==0 and role=='output']
        need(seen.setdefault(h,(b,graph,result,r['group']))==(b,graph,result,r['group']),k)
        ans.append(dict(id=k,sha=h,src=src,group=r['group'],graph=graph,main=main,warnings=0,targets=result))
    return ans
