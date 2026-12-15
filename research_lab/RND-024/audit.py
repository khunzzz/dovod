from series import D,need,sha,dump,call,V,catalog,cases,name,poly,value,X,NODES
from pathlib import Path
import sys,os,re,csv,io,json,zipfile,tempfile,subprocess as sp
from collections import Counter
OLD='48afd4a092b8e6dfd2ef117d535da7ac57150cfccc7b26b92186ba70e26d3122'
FLAGS=['scan','control.json','--fixed','all-params','--targets','all','--format','json','--no-solve','--no-refine']
EXTRA='--replay-composition'

def expect(g,a,c):
    p=poly(g,a,c);f=[c,a,1];main=[[0,1],p,f]
    if g=='double':main.append([p[0]-9,*p[1:]])
    if g=='shift':main.extend([[3,1],[c+3*a+9,6+a,1]])
    return [main,[[0,1],f]]

def trial(exe,root):
    exe=exe.resolve(strict=True);digest=sha(exe.read_bytes());root.mkdir()
    for ref in catalog(D/'data'):
        k=ref['id'];payload=dump(dict(noir_version=V,bytecode=ref['bytecode']));z=dict(id=k,sha=ref['sha'],input_sha=sha(payload))
        with tempfile.TemporaryDirectory()as td:
            p=Path(td);f=p/'control.json';f.write_bytes(payload)
            for label,opt in [('plain',[]),('proof',[EXTRA])]:
                z[label]=call(exe,FLAGS+opt,p);need(f.read_bytes()==payload,k)
        (root/(k+'.json')).open('xb').write(dump(z))
    need(sha(exe.read_bytes())==digest);return digest

def validate(t,z,ref):
    k=name(*t);g,a,c=t;tab=expect(*t);need(z['id']==k==ref['id'] and z['sha']==ref['sha']and z['input_sha']==sha(dump(dict(noir_version=V,bytecode=ref['bytecode']))),k)
    for n,opt in [('plain',[]),('proof',[EXTRA])]:need(z[n]['rc']==0 and not z[n]['err']and z[n]['args']==FLAGS+opt,(k,n))
    base=json.loads(z['plain']['out']);other=json.loads(z['proof']['out']);receipt=other.pop('composition_replay',None);need(receipt and other['schema_version']==5 and base['schema_version']==3 and dict(other,schema_version=3)==base,k+' change')
    need((base['noir_version'],base['fixed_mode'],base['target_mode'])==(V,'all-params','all'));need((receipt['scope'],receipt['id'],receipt['sha'])==('rnd024_fold_fixed_local_argument',k,ref['sha']))
    ops={'double':[(2,'apply'),(3,'apply'),(1,'row')],'square':[(2,'apply'),(1,'row')],'shift':[(2,'apply'),(3,'row'),(4,'apply'),(1,'row')]}[g]
    expected: list[dict] = []
    for i,steps in [(1,[(1,'row')]),(0,ops)]:
        for idx,(w,step)in enumerate(steps):expected.append(dict(function=i,witness=w,opcode=idx,coefficients=tab[i][w],lane=len(expected)%2,step=step))
    need(expected==receipt['checks'],k+' coefficients');p,=base['programs'];labels={};need(len(p['circuits'])==2)
    for f in p['circuits']:
        i=f['index'];need(f['return_values']==[1]and f['fixed_witnesses']==[0])
        for target in f['targets']:
            w=target['witness_index'];need((i,w)not in labels and target['category']==('output' if w==1 else 'intermediate'));labels[i,w]=target['status']
    need(set(labels)=={(q['function'],q['witness'])for q in expected},k);summary=base['summary'];counts=Counter(labels.values());need(summary['targets']==len(labels)and all(counts[key]==v for key,v in summary.items() if key!='targets'))
    return dict(id=k,sha=ref['sha'],old_main=labels[0,1],old=dict(counts),calls=sum(x['step']=='apply'for x in expected),coordinates=len(expected),coeffs=tab[0][1],max_coeff=max(max(p)for group in tab for p in group),nodes=sum(len(q['coefficients'])for q in expected))

def unpack(b,pin,n,tag):
    need(sha(b)==pin,tag)
    with zipfile.ZipFile(io.BytesIO(b))as z:
        ns=z.namelist();need(len(ns)==len(set(ns))==n and not z.testzip()and all(k.startswith(tag+'/')and '..'not in Path(k).parts for k in ns));return {k[len(tag)+1:]:z.read(k)for k in ns}
def old():return unpack((D/'RND-021.zip').read_bytes(),OLD,22,'RND-021')
def regression(exe):
    with tempfile.TemporaryDirectory()as td:
        p=Path(td);a=old()
        for k in ('live.py','frozen.py','RND-020.zip','live.json'):(p/k).write_bytes(a[k])
        q=sp.run([sys.executable,'-B','-s','-E','-S','live.py','verify',exe.resolve(strict=True)],cwd=td,capture_output=True,timeout=145,env=dict(PATH=os.environ['PATH'],HOME=td,TMPDIR=td));need(q.returncode==0 and sha(exe.read_bytes())in q.stdout.decode(),q.stderr[-480:]);return q.stdout.decode()

def check(root):
    refs=catalog(D/'data');need(dump(refs)==(D/'controls.json').read_bytes());need({p.name for p in root.iterdir()}=={r['id']+'.json' for r in refs});rows=[];cnt=Counter();nodes={}
    for t,ref in zip(cases(),refs,strict=True):
        k=name(*t);z=json.loads((root/(k+'.json')).read_bytes());r=validate(t,z,ref);rows.append(r);cnt.update(r['old']);nodes[k]=expect(*t)
    old20=unpack(old()['RND-020.zip'],'09fc8d4ccdf0b06a64c5d22f13026b1397eeb63b8de19cc18a70e5475e3317bb',94,'RND-020');prior=json.loads(old20['catalog.json']);nodes.update({r['id']:r['coefficients'] for r in prior});need(len(nodes)==36 and len({x['sha'] for x in refs+prior})==36)
    truth={(k,i,w):len(p)for k,ps in nodes.items()for i,group in enumerate(ps)for w,p in enumerate(group) if w};seen={}
    for k,i,w,n,l in csv.reader((D/'nodes.csv').read_text().splitlines()):
        key=(k,int(i),int(w));need(key not in seen and int(n)==int(l));seen[key]=int(n)
    need(seen==truth,'nodes');new=[v for (k,i,w),v in seen.items()if k.startswith('r24_')];need(sum(new)==sum(r['nodes']for r in rows))
    return dict(programs=len(rows),vm=len(rows)*len(X),coords=len(new),calls=sum(r['calls']for r in rows),distinct_outputs=len({tuple(r['coeffs']) for r in rows}),over_byte=sum(r['max_coeff']>=256 for r in rows),max_coefficient=max(r['max_coeff']for r in rows),static=dict(cnt),main=dict(Counter(r['old_main']for r in rows)),nodes_new=sum(new),nodes_total=sum(seen.values()),distribution=dict(Counter(seen.values())),distribution_new=dict(Counter(new)),slots_all=len(seen),flat_total=5*len(seen),flat_new=5*len(new),rows=rows)
if __name__=='__main__':
    if sys.argv[1:]:
        exe=Path(sys.argv[1]);digest=trial(exe,D/'runs');print(regression(exe));(D/'summary.json').open('xb').write(dump(check(D/'runs')))
    s=check(D/'runs');need(dump(s)==(D/'summary.json').read_bytes());s.pop('rows');print(s)
