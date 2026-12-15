import json,sys,os,io,csv,subprocess as sp,tempfile,math,gzip,base64
from pathlib import Path
from collections import Counter
from words import D,catalog,name,dump,sha,need,answer,cases,mask,call,points

def spectrum(g,m,n):
    need((g,m,n)in cases())
    if g=='swap':return {1:2**(m+n)}
    if g=='select':return {2**(m//2):2**(n+m//2)}
    return {2**j:math.comb(m,j)*2**(n-j)for j in range(m+1)}

def direct(g):
    counts=Counter(answer(g,8,8,x,y)for x in range(256) for y in range(256));return dict(Counter(counts.values()))

ARGS=['scan','control.json','--fixed','all-params','--targets','all','--format','json','--no-solve','--no-refine']
FLAG='--word-proof'
def rows(g,m,n):
    need((g,m,n)in cases());result={}
    for i in range(n):
        a=(mask(n)>>i)&1
        for j in range(4 if i<m else 2):
            x,y=divmod(j,2);delta=(x+y)%2
            if g=='merge':v=[x,y,(delta+a)%2,x*y,delta,(delta+a)%2,x*y]
            elif g=='select':v=[x,y,delta,x*a,delta,x*a]
            else:
                u,w=(y,x) if a else (x,y);v=[x,y,u,w,delta,delta*a,u,w]
            for pos,val in enumerate(v):result.setdefault(pos,[0]*n)[i]+=val<<j
    return result

def links(g,m,n):
    ops=[('range',0)] if m<n else []
    kinds=dict(swap=['xor','and','xor','xor'],merge=['xor','xor','and'],select=['xor','and'])[g];ops.extend((s,i+4)for i,s in enumerate(kinds));ops.extend([('copy',2),('copy',3)])
    return [dict(opcode=i,kind=s,witness=w)for i,(s,w)in enumerate(ops)]

def check(t,q):
    g,m,n=t;k=name(*t);ref=next(x for x in catalog(D/'data') if x['id']==k);spec=spectrum(*t);tab=rows(*t);out={str(w):v for w,v in tab.items()}
    need(q['schema_version']==6 and q['fixed_mode']=='all-params'and q['target_mode']=='all',k)
    want=dict(id=k,scope='rnd026_unsigned_words',sha=ref['sha'],m=m,n=n,links=links(*t),tables=out,inputs=str(2**(m+n)),images=str(sum(spec.values())),spectrum={str(i):str(j) for i,j in spec.items()});need(dump(q['word_proof'])==dump(want),k+' certificate')
    need(sum(i*j for i,j in spec.items())==2**(m+n),k)
    p,=q['programs'];c,=p['circuits'];need(c['index']==0 and c['fixed_witnesses']==[0,1] and c['return_values']==[2,3],k);targets=c['targets'];need(len(targets)==len(tab)-2 and {z['witness_index']:z['category']for z in targets}=={i:'output' if i<4 else 'intermediate' for i in tab if i>1},k)
    for x,y in points(m,n):
        value=tuple(sum(((tab[w][i]>>(((x>>i)&1)*2+((y>>i)&1)))&1)<<i for i in range(n))for w in (2,3));need(value==answer(g,m,n,x,y),k)
    need(q['summary']['targets']==len(targets) and q['summary']['verified']==sum(z['status']=='verified' for z in targets),k)
    return dict(id=k,width=[m,n],images=sum(spec.values()),inputs=2**(m+n),largest=max(spec),bins=len(spec),targets=len(targets),verified=q['summary']['verified'],local=4*m+2*(n-m),vm=len(points(m,n)),opcodes=dict(Counter(r['kind'] for r in links(*t))))

def artifact(k):return json.loads((D/'data'/(k+'.json')).read_bytes())['artifact']
def run(exe,folder):
    exe=exe.resolve(strict=True);folder.mkdir();h=sha(exe.read_bytes());refs=catalog(D/'data');need(dump(refs)==(D/'word_catalog.json').read_bytes())
    with tempfile.TemporaryDirectory()as td:
        p=Path(td);f=p/'control.json'
        for ref in refs:
            k=ref['id'];payload=dump(artifact(k));f.write_bytes(payload);z=dict(id=k,sha=ref['sha'],input_sha=sha(payload))
            for label,opts in [('plain',[]),('proof',[FLAG])]:
                z[label]=call(exe,ARGS+opts,p);need(f.read_bytes()==payload,k)
            (folder/(k+'.json')).open('xb').write(dump(z))
        neg=[];obj=artifact(refs[0]['id']);other=artifact(refs[-1]['id']);bad=dict(other,noir_version='not-the-pinned-version')
        for label,v,cmd,mark in [('version',bad,ARGS+[FLAG],'version mismatch'),('subset',obj,[s if s!='all'else 'returns'for s in ARGS]+[FLAG],'requires static'),('conflict',obj,ARGS+[FLAG,'--quadratic-proof'],'--quadratic-proof'),('prior',obj,ARGS+['--replay-composition'],'outside the fixed')]:
            f.write_bytes(dump(v));q=call(exe,cmd,p);need(q['rc']>0 and q['out']=='' and mark in q['err'],label);neg.append(dict(case=label,rc=q['rc'],expected=mark,empty=True,args=cmd))
        (folder/'refused.json').open('xb').write(dump(neg))
    need(h==sha(exe.read_bytes()));return h

def load(t,folder=D/'runs'):
    k=name(*t);rec=json.loads((folder/(k+'.json')).read_bytes());need(rec['id']==k and rec['input_sha']==sha(dump(artifact(k))),k)
    for label,args in [('plain',ARGS),('proof',ARGS+[FLAG])]:
        r=rec[label];need(r['args']==args and r['rc']==0 and not r['err'],k)
    q=json.loads(rec['proof']['out']);base=json.loads(rec['plain']['out']);need(q['word_proof']['sha']==rec['sha'] and base['schema_version']==3);v=q.copy();del v['word_proof'];v['schema_version']=3;need(v==base,k+' static drift');return q

def outputs():
    refs=catalog(D/'data');need(dump(refs)==(D/'word_catalog.json').read_bytes());folder=D/'runs';need({p.name for p in folder.iterdir()}=={r['id']+'.json'for r in refs}|{'refused.json'});neg=json.loads((folder/'refused.json').read_bytes());need([q['case']for q in neg]==['version','subset','conflict','prior']and all(q['empty'] and q['rc']>0 for q in neg));records=[];ops=Counter();enumerated=0
    for t in cases():
        v=check(t,load(t));records.append(v);ops.update(v['opcodes'])
        if t[2]==8:need(direct(t[0])==spectrum(*t));enumerated+=2**16
    s=dict(records=records,ops=dict(ops),exhaustive=enumerated,**{key:sum(r[key]for r in records) for key in ('targets','verified','local','vm')});idx=(D/'Noir-index-024.csv').read_bytes();need(sha(idx)=='e32efa5b50f4a0f95043b519e7b2c3b5eb263e17795144cda9eeb2e1a39385d2');data=list(csv.DictReader(idx.decode().splitlines()));need(len(data)==232)
    for ref in refs:
        k=ref['id'];src=json.loads((D/'data'/(k+'.json')).read_bytes())['source'].encode();path='RND-026.zip!RND-026/data/'+k+'.json';data.append(dict(id=k,origin='own',source_sha=sha(src),source_bytes=str(len(src)),path=path+'#source',acir_sha=ref['sha'],acir_bytes=str(len(gzip.decompress(base64.b64decode(ref['bytecode'])))),acir_state='standard',standard_outcome='built',artifact_path=path+'#artifact'))
    need(len(data)==len({q['id'] for q in data})==len({q['source_sha']for q in data}));s['index']=dict(texts=len(data),artifacts=sum(bool(r['acir_sha'])for r in data),different=len({r['acir_sha'] for r in data if r['acir_sha']}));buf=io.StringIO();w=csv.DictWriter(buf,fieldnames=list(data[0]),lineterminator='\n');w.writeheader();w.writerows(data);return {'index.csv':buf.getvalue().encode(),'summary.json':dump(s)}
if __name__=='__main__':
    if len(sys.argv)>1:print(run(Path(sys.argv[1]),D/'runs'))
    for k,b in outputs().items():
        if len(sys.argv)>1:(D/k).open('xb').write(b)
        need((D/k).read_bytes()==b,k)
    z=json.loads(b);del z['records'];print(z)
