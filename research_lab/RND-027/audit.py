import json,io,zipfile,tempfile,csv,base64,gzip,os,sys
from pathlib import Path
from collections import Counter
import independent as math
from study import D,cases,mask,name,need,sha,call,dump,catalog,source,points,VERSION
PIN='4636315814c99784a437db1c2853819e12394035a9091fe82ee58ee41081294b'
ARGS=['scan','case.json','--fixed','all-params','--targets','all','--format','json','--no-solve','--no-refine']
FLAG='--carry-proof'
def expected_layers(n,m):
    # Complete blocks condition on their final carry. An unfinished block has a single exclusive residue.
    for i in range(1,n+1):
        *full,last=math.blocks(i,m%2**i);a,b,e,f=1,0,1,0
        for d in full:
            z=2**d;u=z*(z+1)*(2*z+1)//6;v=u-z*z
            a,b=a*z+b*(z-1),b*z+a*(z-1);e,f=e*u+f*v,f*u+e*v
        z=2**last;u=z*(z+1)*(2*z+1)//6;v=u-z*z;w=(z**3-z)//6
        yield dict(support=list(map(str,[a,b,(z-1)*(a+b)])),paired=list(map(str,[e*u+f*v,(e+f)*w,(e+f)*w,f*u+e*v])))
def artifact(k):return json.loads((D/'data'/(k+'.json')).read_bytes())['artifact']
def prior():
    b=(D/'RND-026.zip').read_bytes();need(sha(b)==PIN)
    with zipfile.ZipFile(io.BytesIO(b))as z:
        ns=z.namelist();need(len(ns)==len(set(ns))==55 and not z.testzip()and all(k.startswith('RND-026/')and '..'not in Path(k).parts for k in ns));return z.read('RND-026/index.csv'),json.loads(z.read('RND-026/data/word_merge_8_8.json'))['artifact']
def run(exe,d):
    exe=exe.resolve(strict=True);h=sha(exe.read_bytes());d.mkdir();refs=catalog(D/'data');need(dump(refs)==(D/'carry_catalog.json').read_bytes());neg=[]
    with tempfile.TemporaryDirectory()as td:
        p=Path(td);f=p/'case.json'
        for ref in refs:
            k=ref['id'];v=artifact(k);f.write_bytes(dump(v));z=dict(id=k,input_sha=sha(dump(v)),acir_sha=ref['sha'])
            for label,args in [('plain',ARGS),('new',ARGS+[FLAG])]:
                r=call(exe,args,p);need(r['rc']==0 and not r['err'] and f.read_bytes()==dump(v),(k,r['err'][:220]));z[label]=r
            (d/(k+'.json')).open('xb').write(dump(z))
        for tag,obj,args,part in [('other',prior()[1],ARGS+[FLAG],'outside fixed RND-027'),('version',dict(v,noir_version='different'),ARGS+[FLAG],'version mismatch'),('partial',v,['returns' if s=='all' else s for s in ARGS]+[FLAG],'requires static'),('conflict',v,ARGS+[FLAG,'--word-proof'],'--word-proof'),('old',v,ARGS+['--word-proof'],'outside fixed RND-026')]:
            f.write_bytes(dump(obj));r=call(exe,args,p);need(r['rc']>0 and not r['out'] and part in r['err'],(tag,r['err'][:100]));neg.append(dict(case=tag,marker=part,rc=r['rc'],args=args,empty=True))
    (d/'negative.json').open('xb').write(dump(neg));need(h==sha(exe.read_bytes()));return h
def load(k):
    r=json.loads((D/'runs'/(k+'.json')).read_bytes());need(r['id']==k and r['input_sha']==sha(dump(artifact(k))))
    for key,args in [('plain',ARGS),('new',ARGS+[FLAG])]:
        v=r[key];need(v['args']==args and v['rc']==0 and not v['err'])
    q=json.loads(r['new']['out']);base=json.loads(r['plain']['out']);c=q.copy();proof=c.pop('carry_proof');need(proof['sha']==r['acir_sha'] and q['schema_version']==7);c['schema_version']=3;need(c==base,k+' drift');return q
def check(g,n,q):
    k=name(g,n);m=mask(g,n);im,pair=math.counts(n,m);raw=gzip.decompress(base64.b64decode(artifact(k)['bytecode'],validate=True));layers=list(expected_layers(n,m));expect=dict(id=k,sha=sha(raw),width=n,mask=str(m),layers=layers,images=str(im),equal_pairs=str(pair),targets=[4,5,2,3],inputs=str(1<<(2*n)))
    need(dump(q['carry_proof'])==dump(expect),k+' trace');need(q['fixed_mode']=='all-params'and q['target_mode']=='all'and q['noir_version']==VERSION)
    p,=q['programs'];c,=p['circuits'];need(c['index']==0 and c['fixed_witnesses']==[0,1] and c['return_values']==[2,3] and len(c['targets'])==4 and {t['witness_index']:t['category']for t in c['targets']}=={2:'output',3:'output',4:'intermediate',5:'intermediate'},k+' targets');v=sum(t['status']=='verified'for t in c['targets']);need(q['summary']['targets']==4 and q['summary']['verified']==v)
    return dict(id=k,width=n,mask=m,blocks=math.blocks(n,m),images=im,equal_pairs=pair,targets=4,verified=v,vm=len(points(n)))
def csvbytes(rows,keys):
    buf=io.StringIO();w=csv.writer(buf,lineterminator='\n');w.writerow(keys);w.writerows(rows);return buf.getvalue().encode()
def outputs():
    refs=catalog(D/'data');need(dump(refs)==(D/'carry_catalog.json').read_bytes());need({p.name for p in (D/'runs').iterdir()}=={'negative.json'}|{r['id']+'.json'for r in refs});neg=json.loads((D/'runs/negative.json').read_bytes());need([r['case']for r in neg]==['other','version','partial','conflict','old']and all(r['rc']>0 and r['empty']for r in neg))
    rows=[check(g,n,load(name(g,n)))for g,n in cases()];idx=prior()[0];need(sha(idx)=='ec3e4a53201c34f1a8f99806f1d2b6ea33057559c5900e8dab57c47fd0051770');base=list(csv.reader(io.StringIO(idx.decode())));head=base.pop(0);need(len(base)==244)
    for (g,n),r in zip(cases(),refs,strict=True):
        k=name(g,n);src=source(g,n).encode();path='RND-027.zip!RND-027/data/'+k+'.json';base.append([k,'own',sha(src),str(len(src)),path+'#source',r['sha'],str(len(gzip.decompress(base64.b64decode(r['bytecode'])))),'standard','built',path+'#artifact'])
    need(len(base)==len({r[0]for r in base})==len({r[2]for r in base}));idxstat=dict(texts=len(base),artifacts=sum(bool(r[5])for r in base),distinct=len({r[5]for r in base if r[5]}));z=math.census();bad=[]
    for n,m,a,b in z:
        d=math.blocks(n,m);balanced=max(d)-min(d)<=1;peers=[(u,v)for h,l,u,v in z if h==n and len(math.blocks(h,l))==len(d)]
        if (a==max(r[0]for r in peers))!=balanced or (b==min(r[1]for r in peers))!=balanced:bad.append([n,m])
    need(not bad,bad);summary=dict(records=rows,index=idxstat,small=len(z),evaluated=sum(4**n for n,m,a,b in z),**{s:sum(t[s]for t in rows)for s in ['vm','width','targets','verified']})
    return {'summary.json':dump(summary),'index.csv':csvbytes(base,head),'census.csv':csvbytes(z,['n','mask','images','equal_pairs'])}
if __name__=='__main__':
    if len(sys.argv)>1:print(run(Path(sys.argv[1]),D/'runs'))
    for k,b in outputs().items():
        if len(sys.argv)>1 and k!='census.csv':(D/k).open('xb').write(b)
        need((D/k).read_bytes()==b,k)
    s=json.loads((D/'summary.json').read_bytes());print(s.pop('records')[:3],s)
