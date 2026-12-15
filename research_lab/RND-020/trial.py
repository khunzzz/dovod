"""Scope-restricted live replay and offline check. No general artifact path."""
import csv,io,json,sys,os,subprocess as sp,tempfile
from collections import Counter,defaultdict
from pathlib import Path
from records import D,items,need,sha,dump,V,archive,KEYS
FLAGS=['--fixed','all-params','--targets','all','--format','json','--no-solve','--no-refine']
EXTRA='--replay-composition'

def expected(key,t):
    g,n,mode=key.split('_');c=int(n);f=t*t+c;child=[t,f];need(mode=='fold')
    if g=='one':return [[t,f+1,f],child]
    if g=='twice':return [[t,f*f+c+1,f,f*f+c],child]
    if g=='parallel':
        v=(t+1)**2+c;return [[t,f+v,f,t+1,v],child]
    need(g=='nested');return [[t,f+3,f+2],[t,f+2,f],child]

def reference():
    b=(D/'reference.csv').read_bytes();need(sha(b)=='c13617f0ea10cb8fa5ead11d68921efefa9d81dd7a3558ae83b4d43119731fc7');ref=defaultdict(dict)
    for r in csv.DictReader(io.StringIO(b.decode())):
        if not r['id'].endswith('_fold'):continue
        k=r['id'][2:];u=(int(r['function']),int(r['witness']));need(k in KEYS and u not in ref[k] and r['proof_family']=='009')
        ref[k][u]=(r['sha256_acir'],r['role'],r['old_status'],r['old_reason'],r['proof_step'])
    need(set(ref)==set(KEYS));return ref

def compare(a,base,new):
    k=a['id'];v=new.copy();proof=v.pop('composition_replay',None);need(isinstance(proof,dict) and proof.get('id')==k and proof.get('sha')==a['sha'] and proof.get('scope')=='rnd009_fold_fixed_local_argument',k)
    need(v.pop('schema_version')==5 and base['schema_version']==3 and dict(v,schema_version=3)==base,k+' changed baseline')
    need(v['fixed_mode']=='all-params'and v['target_mode']=='all'and v['noir_version']==V);p,=v['programs'];refs=reference()[k];seen={}
    for c in p['circuits']:
        for q in c['targets']:
            t=(c['index'],q['witness_index']);need(t not in seen);seen[t]=(a['sha'],q['category'],q['status'],q['decided_by'])
    need({u:q[:4]for u,q in refs.items()}==seen,'static drift');checks=proof['checks'];need(type(checks)is list and len(checks)==len(refs)==len(a['trace']));counts=Counter();ops=Counter();covered=set()
    for j,(check,(i,w,tag))in enumerate(zip(checks,a['trace'],strict=True)):
        t=i,w;need(t in refs and t not in covered and refs[t][-1]==tag);covered.add(t);poly=a['coefficients'][i][w]
        need(check==dict(function=i,witness=w,step=tag,opcode=ops[i],lane=j%2,coefficients=poly));ops[i]+=1
        need(len(poly)<=5 and all(type(q)is int for q in poly))
        for x in range(-2,3):need(sum(z*x**degree for degree,z in enumerate(poly))==expected(k,x)[i][w],k+' value')
        status=seen[t][2];counts['targets']+=1;counts[tag]+=1;counts[status]+=1;counts['lane_'+str(j%2)]+=1
        if i==0 and w==1:counts['main']+=1;counts['main_'+status]+=1
    need(covered==set(refs)and len(covered)==v['summary']['targets']and v['summary']['unknown']==counts['unknown']and v['summary']['verified']==counts['verified']);return counts

def neg():
    data=archive();out=[]
    for g in ['one','twice','parallel','nested']:
        key=g+'_1_inline';s=json.loads(data['series/'+key+'.json']);out.append((key,s['bytecode'],V,FLAGS,'outside the fixed'))
    b=items()[0]['bytecode'];out.extend([('version',b,'other',FLAGS,'version mismatch'),('fixed',b,V,['public'if a=='all-params'else a for a in FLAGS],'requires static'),('subset',b,V,['returns'if a=='all'else a for a in FLAGS],'requires static'),('no_flag',b,V,FLAGS[:-1],'--no-refine'),('two_proofs',b,V,FLAGS+['--quadratic-proof'],'--quadratic-proof')]);return out

def summary(root):
    out=Counter();parts=defaultdict(Counter);need({p.name for p in root.iterdir()}==set(KEYS)|{'rejected.json','binary.sha256'})
    for a in items():
        q=root/a['id'];need({p.name for p in q.iterdir()}=={'plain.json','proof.json','process.json'})
        p=json.loads((q/'plain.json').read_bytes());v=json.loads((q/'proof.json').read_bytes());cnt=compare(a,p,v);out+=cnt;parts[a['id'].split('_')[0]]+=cnt
        run=json.loads((q/'process.json').read_bytes());need(run==[dict(rc=0,args=['scan','control.json',*FLAGS,*opt],err='',stdout_sha=sha((q/f).read_bytes()))for f,opt in [('plain.json',[]),('proof.json',[EXTRA])]])
    rejected=json.loads((root/'rejected.json').read_bytes());need(len(rejected)==len(neg()))
    for t,(k,b,ver,args,mark) in zip(rejected,neg(),strict=True):need(t['case']==k and t['rc']>0 and t['empty']is True and t['expected_message']==mark and t['observed'] is True)
    return dict(totals=dict(out),parts={k:dict(v)for k,v in parts.items()},programs=len(items()),runs=2*len(items()),rejected=len(rejected),integer_checks=out['targets']*5,binary=(root/'binary.sha256').read_text().strip())

def run(exe,root):
    exe=exe.resolve(strict=True);h=sha(exe.read_bytes());root.mkdir();(root/'binary.sha256').write_text(h+'\n');reject=[]
    def call(b,version,flags):
        with tempfile.TemporaryDirectory()as td:
            content=dump(dict(noir_version=version,bytecode=b));path=Path(td)/'control.json';path.write_bytes(content);cmd=['scan','control.json',*flags];q=sp.run([exe,*cmd],stdin=sp.DEVNULL,capture_output=True,cwd=td,timeout=20,env=dict(PATH=os.environ['PATH'],HOME=td,TMPDIR=td,LC_ALL='C.UTF-8',NO_COLOR='1'));need(path.read_bytes()==content);return cmd,q
    for a in items():
        d=root/a['id'];d.mkdir();logs=[]
        for name,ext in [('plain',[]),('proof',[EXTRA])]:
            cmd,q=call(a['bytecode'],V,FLAGS+ext);need(q.returncode==0 and not q.stderr,(a['id'],q.stderr[:220]));(d/(name+'.json')).open('xb').write(q.stdout);logs.append(dict(rc=q.returncode,args=cmd,err=q.stderr.decode(),stdout_sha=sha(q.stdout)))
        (d/'process.json').open('xb').write(dump(logs));compare(a,json.loads((d/'plain.json').read_bytes()),json.loads((d/'proof.json').read_bytes()))
    for k,b,ver,args,mark in neg():
        cmd,q=call(b,ver,args+[EXTRA]);need(q.returncode>0 and not q.stdout and mark in q.stderr.decode(),(k,q.returncode,q.stderr[:200]));reject.append(dict(case=k,rc=q.returncode,empty=not q.stdout,observed=mark in q.stderr.decode(),expected_message=mark))
    (root/'rejected.json').open('xb').write(dump(reject));need(sha(exe.read_bytes())==h);return summary(root)
if __name__=='__main__':
    if sys.argv[1]=='run':print(run(Path(sys.argv[2]),D/'runs'))
    if sys.argv[1]=='freeze':(D/'summary.json').open('xb').write(dump(summary(D/'runs')))
    if sys.argv[1]=='check':need((D/'summary.json').read_bytes()==dump(summary(D/'runs')));print('archived results OK')
