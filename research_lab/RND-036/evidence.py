"""Export paired evidence for the fixed five-series archive, without running a compiler."""
import hashlib
import json
from pathlib import Path
import re
import sys

D=Path(__file__).resolve().parent
PIN='224098b543cff98cd5b8b6536eba533f61ecfbc351da5c1ca95f25f35a1b79e3'
P=21888242871839275222246405745257275088548364400416034343698204186575808495617


def need(ok,why='input contract'):
    if not ok:raise ValueError(why)


def sha(b):return hashlib.sha256(b).hexdigest()


def archive():
    raw=(D/'inputs.json').read_bytes();need(sha(raw)==PIN,'input manifest')
    conf=json.loads(raw);need(sha((D/'PLAN.md').read_bytes())==conf['plan'],'plan')
    pins=conf['files']
    for k,h in pins.items():
        p=D.parent/k;need(p.resolve()==p and sha(p.read_bytes())==h,k)
    # Only import the original, byte-pinned archive reader, never a copied aggregate.
    sys.path.insert(0,str(D.parent/'RND-033'))
    try:import join
    finally:sys.path.pop(0)
    need(Path(join.__file__).resolve()==D.parent/'RND-033/join.py','reader')
    a=join.Archive();a.read('RND-033/join.py')
    deps=a.obj('RND-033/inputs.json');records=join.collect(a)
    need({k:h for k,h in a.inputs.items() if not k.startswith('RND-033/')}==deps,'original inventory')
    return join,a,pins,records


def pair(xs,ys,pos):
    need(len(xs)==len(ys)==len(set(xs))>0,'missing or duplicate input')
    return next(((0,j) for j,y in enumerate(ys) if y[pos]!=ys[0][pos]),None)


def outputs(v,width):
    need(v['rc']==0 and not v['err'],'VM status')
    (line,)=re.findall(r'^\[\w+\] Circuit output: (.+)$',v['out'],re.M)
    if width>1:
        need(line.startswith('(') and line.endswith(')'),'tuple')
        line=line[1:-1]
    y=tuple(int(t,0)for t in line.split(', '))
    need(len(y)==width and all(0<=t<P for t in y),'return width')
    return y


def inputs(a,r):
    k=r['local'];tag=r['id'];n=r['series'];vm=[]
    if n==23:
        b=a.obj(f"RND-022/runs/{r['mode']}/{k}.json")
    elif tag.startswith('012_b_'):
        q=a.obj(f'RND-009/series/{k}.json');b=q['compile']
        vm=[((v['x'],),v['run'])for v in q['executions']]
    elif tag.startswith('014_'):
        root=f'RND-014/data/log/{k}/';b=a.obj(root+'build.json')
        vm=[((x,),a.obj(root+f'point{j}.json'))for j,x in enumerate(a.obj('RND-014/data/plan.json')['points'])]
    elif tag.startswith('015_'):
        root=f'RND-015/data/{k}/';b=a.obj(root+'build.json')
        for x,line in zip(a.obj('RND-015/data/plan.json')['points'],a.read(root+'runs.jsonl').splitlines(),strict=True):
            z=json.loads(line);need(z['prover']==f'x = "{x[0]}"\ny = "{x[1]}"\n','point order')
            vm.append((tuple(x),z['process']))
    else:
        m=24 if n==28 else n
        q=a.obj(f'RND-{m:03}/data/{k}.json');b=q['compile']
        for t in q['vm']:
            args=tuple(t[j]for j in ('x','y')if j in t and t[j] is not None)
            vm.append((args,t['process'] if n==32 else t))
    if n==28:report=a.obj(f'RND-028/runs/{k}.json')
    else:
        run=a.obj(f'RND-{n:03}/runs/{k}.json') if n!=32 else a.obj(f'RND-032/data/{k}.json')['scan']
        report=json.loads((run['plain'] if n in (26,27) else run)['out'])
    return report['programs'][0]['circuits'][0],b,vm


def degree(cs):
    need(len(cs)==3 and all(type(z) is int and -(1<<31)<=z<(1<<31) for z in cs),'signed coefficients')
    return max((u for u,z in enumerate(cs) if z%P),default=0)


def certified(a):
    fixed={}
    def put(i,h,j,w,flag):
        need((i,j)not in fixed,'duplicate certificate');fixed[i,j]=(h,w,int(flag))
    for item in a.obj('RND-017/results.json')['cases']:
        for j,value in enumerate(item['constants']):
            put(str(item['id'])+'_sample',item['sha'],j,item['inputs']+j,value is not None)
    for t in a.csv('RND-022/constants.csv'):
        j=int(t['position']);put(t['id'],t['sha'],j,j,True)
    cross={}
    for x in a.csv('RND-023/answers.csv'):
        if x['role']!='output':continue
        key=x['id'],int(x['position']);need(key not in cross)
        cross[key]=(x['sha'],int(x['witness']),int(x['constant']))
    need(fixed==cross,'typed records')
    wire={x['wire']:x['id']for x in a.csv('RND-032/programs.csv')}
    proof=a.obj('RND-032/proof.json');degrees={};need(len(wire)==len(proof['records'])==30)
    for t in proof['records']:
        i=wire.pop(t['wire']);mask=0
        for j,c in enumerate(t['coordinates']):
            deg=degree(c['coefficients'])
            need(c['degree']==deg,'degree');degrees[i,j]=deg
            put(i,t['wire'],j,c['witness'],deg==0);mask|=(deg==0)<<j
        need(mask==t['mask'],'coefficient mask')
    for c in a.csv('RND-032/coordinates.csv'):
        key=c['id'],int(c['position']);need(degrees.pop(key)==int(c['degree']) and
               fixed[key][1:]==(int(c['witness']),int(c['constant'])),'coordinate')
    need(not degrees,'unused degree')
    return fixed


def collect():
    mod,a,pins,records=archive();fixed=certified(a);out=[]
    index=mod.keyed(a.csv('RND-033/programs.csv'));targets={}
    for t in a.csv('RND-033/targets.csv'):
        if t['function']=='0' and t['role']=='output':
            key=t['id'],int(t['witness']);need(key not in targets,'duplicate main output')
            targets[key]=(t['wire'],t['status'])
    for r in records:
        i=r['id'];n=r['series'];meta=index.pop(i)
        for key in ('wire','source','mode','binary','local','series'):need(meta[key]==str(r[key]),key)
        c,b,vm=inputs(a,r);ret=c['return_values'];w=len(ret);count=len(c['fixed_witnesses'])
        messages=b['err'].splitlines().count(mod.WARNING)
        need(messages<=1 and int(meta['warned'])==int(r['warned'])==messages,'diagnostic')
        need(c['index']==0 and w==int(meta['main_total']),'main')
        actual={t['witness_index']:t for t in c['targets']if t['category']=='output'}
        need(set(actual)==set(ret),'return set')
        xs=[x for x,_ in vm];ys=[outputs(v,w)for _,v in vm]
        need(all(len(x)==count for x in xs),'input width')
        mask='';flags='';cases=[]
        for j,wire in enumerate(ret):
            t=actual[wire];st=t['status'];need(t['origins']==[dict(kind='return_value',return_index=j)] and
                targets.pop((i,wire))==(r['wire'],st),'return binding')
            flags+=str(int(st=='verified'))
            sep=pair(xs,ys,j) if vm else None
            if n in (23,32):
                h,u,flag=fixed.pop((i,j));need((h,u)==(r['wire'],wire),'proof binding')
                if n==32:need((sep is None)==bool(flag),'independent difference')
                bit=str(flag)
            else:bit='0' if sep is not None else '?'
            mask+=bit;cases.append(dict(position=j,witness=wire,constant=bit,status=st,pair=sep))
        need(flags.count('1')==int(meta['main_verified']),'static total')
        out.append(dict(id=i,series=n,mode=r['mode'],wire=r['wire'],width=w,inputs=count,warned=messages,
            constant_wires=c['constant_wires'],verified=flags,mask=mask,cases=cases,vm=len(vm)))
    need(not index and not targets and not fixed and a.inputs==pins,'coverage')
    return out
