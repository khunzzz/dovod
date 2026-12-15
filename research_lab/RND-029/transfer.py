"""Replay only the pinned RND-028 prints with a read-only template vocabulary."""
import csv,io,math,os,subprocess as sp,sys,tempfile,zipfile,json
from pathlib import Path
import study as s
from study import D,enc,sha,need

def thresholds(dist,n):
    return {str(p):next(i for i,k in enumerate(dist)if 100*k>=math.comb(n,i)*p)for p in (50,90,95,99,100)}

def replay(audit):
    records=audit.records();ids={r['id']for r in records};need(len(ids)==80)
    def frozen(basis):
        train=[r for r in records if r['id']in basis];test=[r for r in records if r['id']not in basis];need(len(train)==len(basis))
        lib=s.factor(audit.graph(train))['templates'];lookup={enc(t):k for k,t in enumerate(lib)};before=sha(enc(lib));hits=total=replays=values=0;miss=[];complete=[]
        for r in test:
            # Reconstruct a graph for this one print alone, without sharing across programs.
            graph=audit.graph([r],False);inst=[];ok=True
            for rule in graph['rules']:
                key,c,links=s.shape(rule);index=lookup.get(enc(key));total+=1
                if index is None:ok=False;continue
                inst.append([index,c,links]);hits+=1
            if not ok:miss.append(r['id']);continue
            # Read from lib only. Project onto used templates in first-occurrence order.
            used=list(dict.fromkeys(i for i,c,l in inst));local=[lib[i]for i in used];vals=[[used.index(i),c,k]for i,c,k in inst]
            d=dict(version=graph['version'],templates=local,instances=vals,programs=graph['programs']);h=s.restore(d);need(h==graph,r['id']);complete.append(r['id'])
            for args,want in r['vm']:
                got=audit.evaluate(h['rules'],h['programs'][0]['refs'][0],args);need(want==got,'replay');replays+=1;values+=len(got)
        after=sha(enc(lib));need(before==after and len(complete)+len(miss)==len(test));return dict(basis=sorted(basis),size=len(lib),before=before,after=after,test=len(test),complete=len(complete),missing=miss,definitions=total,seen=hits,points=replays,values=values)
    g=s.original();m=s.measure(g,s.factor(g));z=frozen(s.BASIS);need(z['complete']==m['rest']['all_templates'] and z['seen']==m['rest']['existing_template']);return dict(fixed=z,smallest=frozen(set(m['cover']['example'])),omit={str(k):frozen({r['id']for r in records if r['origin']!=k})for k in (9,14,15,24)},thresholds=thresholds(m['cover']['distribution'],len(ids)))

def experiment():
    s.original()
    with tempfile.TemporaryDirectory()as td:
        with zipfile.ZipFile(D/'RND-028.zip')as z:z.extractall(td)
        # Isolate the archived checker and import only this pinned experiment.
        env=dict(PATH=os.environ['PATH'],HOME=td,TMPDIR=td,LC_ALL='C.UTF-8');code='import sys,pathlib;sys.path.insert(0,sys.argv[1]);import transfer;sys.path.insert(0,str(pathlib.Path.cwd()));import audit;print(transfer.enc(transfer.replay(audit)).decode(),end="")'
        q=sp.run([sys.executable,'-IB','-c',code,D],cwd=Path(td)/'RND-028',env=env,capture_output=True,timeout=60);need(q.returncode==0,q.stderr.decode()[-540:]);return json.loads(q.stdout)

def files():
    r=experiment();d=s.original();m=s.measure(d,s.factor(d));n=len(d['programs']);f=m['cover']['distribution'];buf=io.StringIO();w=csv.writer(buf,lineterminator='\n');w.writerow(['k','covers','all','ratio']);last=0
    for i,v in enumerate(f):
        a=math.comb(n,i);need(0<=v<=a);need(i==0 or v*math.comb(n,i-1)>=last*a,'monotonicity');w.writerow([i,v,a,f'{v/a:.10f}']);last=v
    return {'robustness.json':enc(r),'probability.csv':buf.getvalue().encode()}
if __name__=='__main__':
    for p,v in files().items():
        if sys.argv[1:]==['freeze']:(D/p).open('xb').write(v)
        need((D/p).read_bytes()==v,p)
    a=json.loads((D/'robustness.json').read_bytes());print(a['thresholds']);print({k:[r[s]for s in ('size','test','complete','definitions','seen','points','values')]for k,r in [('fixed',a['fixed']),('smallest',a['smallest']),*a['omit'].items()]})
