"""Exact factorization, round-trip and coverage on sealed author proofs only."""
import csv,hashlib,io,json,math,os,subprocess as sp,sys,tempfile,zipfile
from collections import Counter
from functools import reduce
from operator import or_
from pathlib import Path
D=Path(__file__).resolve().parent
ZIP='880a970ead979e24c97ce4866a3fd6142db9d533e65cd6d478988808a32c0302'
GRAPH='59c205bd18d33c18205c2dcf4cdea60fc6c34ba6f2593b6a3748502ccad06413'
BASIS={'nested_3_fold','one_3_fold','parallel_3_fold','twice_3_fold','r24_double_1_17','r24_square_1_17','r24_shift_1_17','c3d8','HK_3_8'}
def need(v,msg='contract'):
    if not v:raise ValueError(msg)
def sha(v):return hashlib.sha256(v).hexdigest()
def enc(v):return (json.dumps(v,separators=(',',':'),ensure_ascii=False)+'\n').encode()
def original():
    b=(D/'RND-028.zip').read_bytes();need(sha(b)==ZIP,'archive')
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        ns=z.namelist();need(len(ns)==len(set(ns))==113 and not z.testzip()and all(k.startswith('RND-028/')and '..'not in Path(k).parts for k in ns),'ZIP paths')
        v=z.read('RND-028/runs/graph.json');need(sha(v)==GRAPH and enc(json.loads(v))==v,'graph bytes');return json.loads(v)

def shape(rule):
    steps=[];coeff=[];children=[]
    for op in rule['steps']:
        if 'rule'in op:
            steps.append(dict(args=op['args'],outs=op['outs']));children.append(op['rule'])
        else:
            steps.append(dict(out=op['out'],linear=[j for a,j in op['linear']],square=op['square']));coeff.extend([op['add'],*(a for a,j in op['linear'])])
    return dict(arity=rule['arity'],steps=steps),coeff,children

def factor(g):
    table=[];values=[]
    for rule in g['rules']:
        key,c,k=shape(rule)
        if key not in table:table.append(key)
        values.append([table.index(key),c,k])
    return dict(version=g['version'],templates=table,instances=values,programs=g['programs'])

def restore(d):
    rules=[];table=d['templates'];used=set()
    need(len(set(map(enc,table)))==len(table),'repeated template')
    for i,(k,c,links) in enumerate(d['instances']):
        need(type(k)is int and 0<=k<len(table)and k<=len(used),'id');used.add(k);t=table[k];n=t['arity'];need(n in (1,2));known=set(range(n));ops=[];a=b=0
        for step in t['steps']:
            if 'args'in step:
                need(b<len(links),'child missing');j=links[b];b+=1;need(type(j)is int and 0<=j<i,'call order');args=step['args'];dest=step['outs'];need(len(args)==len(dest)==rules[j]['arity'],'bad arity');op=dict(rule=j,args=args,outs=dest)
            else:
                src=step['linear'];end=a+len(src)+1;need(end<=len(c),'coefficient missing');args=src+step['square'];dest=[step['out']];need(len(step['square'])<=1 and all(type(v)is int and abs(v)<2**31 for v in c[a:end]) and all(c[a+1:end]),'coefficients');op=dict(out=step['out'],add=c[a],linear=[[v,j]for v,j in zip(c[a+1:end],src,strict=True)],square=step['square']);a=end
            need(set(args)<=known and not known.intersection(dest)and len(dest)==len(set(dest)),'coordinates');known.update(dest);ops.append(op)
        need(set(range(n,2*n))<=known and a==len(c)and b==len(links),'return or surplus');rules.append(dict(arity=n,steps=ops))
    need(len(used)==len(table),'unused shape');return dict(version=d['version'],rules=rules,programs=d['programs'])

def verify(d,g):
    need(enc(restore(d))==enc(g),'reconstruction mismatch');need(enc(factor(g))==enc(d),'noncanonical template data')

def cover(v):
    dp={0:(0,1)}
    for x in v:
        new=dp.copy()
        for mask,(cost,num) in dp.items():
            y=mask|x;prev,count=new.get(y,(len(v)+1,0))
            if cost+1<prev:new[y]=cost+1,num
            elif cost+1==prev:new[y]=prev,count+num
        dp=new
    return dp[reduce(or_,v,0)]

def inclusion(v):
    n=len(v);poly=[0]*(n+1);u=reduce(or_,v,0);k=u
    while True:
        size=sum(not(x&k)for x in v);sign=(-1)**k.bit_count()
        for i in range(size+1):poly[i]+=sign*math.comb(size,i)
        if not k:break
        k=(k-1)&u
    return poly

def packing(v):
    best=[];u=reduce(or_,v,0)
    for k in range(1<<u.bit_length()):
        if k&~u or k.bit_count()<=len(best):continue
        if all((x&k).bit_count()<=1 for x in v):best=[i for i in range(k.bit_length())if k>>i&1]
    return best

def measure(g,d):
    verify(d,g);ps=d['programs'];tab=d['templates'];ii=d['instances'];need(BASIS<={p['id']for p in ps});raw={p['id']:set(p['refs'])for p in ps};templates={s:{ii[k][0]for k in refs}for s,refs in raw.items()};train=[p for p in ps if p['id']in BASIS];test=[p for p in ps if p['id']not in BASIS];known=set.union(*(raw[k]for k in BASIS));frozen=set.union(*(templates[k]for k in BASIS));library={enc(shape(g['rules'][j])[0])for j in known}
    # Re-check with a read-only vocabulary built solely from the preselected nine programs.
    for p in test:
        from_train=all(enc(shape(g['rules'][j])[0]) in library for j in p['refs']);need(from_train==(templates[p['id']]<=frozen),'transfer')
    v=[sum(1<<k for k in templates[p['id']])for p in ps];cost,total=cover(v);freq=inclusion(v);proof=packing(v);need(cost==len(proof)and all(not i for i in freq[:cost])and freq[cost]==total>0 and all(i>=0 for i in freq),'minimum')
    # Enumerate all minimum covers using disjoint witness groups, not all subsets of the corpus.
    import itertools
    groups=[[p['id']for p in ps if i in templates[p['id']]]for i in proof];need(sum(map(len,groups))==len(set().union(*groups)),'overlap')
    choices=[tuple(sorted(sel))for sel in itertools.product(*groups)if len(set.union(*(templates[k]for k in sel)))==len(tab)];need(len(choices)==len(set(choices))==total,'cover count')
    def cohort(rows):
        refs=[i for p in rows for i in p['refs']];return dict(programs=len(rows),definitions=len(refs),unique_rules=len(set(refs)),templates=len({ii[k][0]for k in refs}),all_full=sum(raw[p['id']]<=known for p in rows),all_templates=sum(templates[p['id']]<=frozen for p in rows),existing_full=sum(k in known for k in refs),existing_template=sum(ii[k][0]in frozen for k in refs))
    lookup=Counter(k for k,c,l in ii);held=[p['id']for p in test if raw[p['id']]<=known];miss=[p['id']for p in test if not templates[p['id']]<=frozen]
    return dict(seen=cohort(train),rest=cohort(test),baseline=sorted(BASIS),full_matches=held,missing_templates=miss,cover=dict(min=cost,count=total,proof=proof,groups=list(map(len,groups)),example=min(choices),distribution=freq),template_uses=[lookup[j]for j in range(len(tab))],coefficients=sum(len(c)for k,c,l in ii),children=sum(len(l)for k,c,l in ii),bytes=[len(enc(g)),len(enc(d))],component_bytes={k:len(enc(val))-1 for k,val in d.items()})

def run(exe,d):
    exe=exe.resolve(strict=True);digest=sha(exe.read_bytes());d.mkdir();g=original();logs=[];payload=None
    with tempfile.TemporaryDirectory()as td:
        def invoke(options):return sp.run([exe,'proof-dag',*options],cwd=td,capture_output=True,stdin=sp.DEVNULL,env=dict(PATH=os.environ['PATH'],TMPDIR=td,HOME=td,LC_ALL='C.UTF-8'),timeout=45)
        for jobs,mode in [(1,False),(2,True),(1,True),(2,False),(1,True),(2,True)]:
            options=['--jobs',str(jobs)]+(['--templates']if mode else []);q=invoke(options);need(q.returncode==0 and not q.stderr,'CLI');logs.append(dict(args=options,sha=sha(q.stdout),bytes=len(q.stdout)))
            if mode:
                verify(json.loads(q.stdout),g);need(payload is None or payload==q.stdout,'parallel');payload=q.stdout
            else:need(q.stdout==enc(g),'old graph drift')
        for arg in [['--jobs','0'],['--jobs','3'],['unexpected.json']]:
            options=['--templates',*arg];q=invoke(options);need(q.returncode==2 and not q.stdout and q.stderr,'refusal');logs.append(dict(args=options,rc=q.returncode))
    need(sha(exe.read_bytes())==digest and payload is not None);(d/'templates.json').open('xb').write(payload);(d/'streams.json').open('xb').write(enc(logs));return digest

def results():
    g=original();v=(D/'runs/templates.json').read_bytes();d=json.loads(v);need(enc(d)==v,'serialization');m=measure(g,d);r=json.loads((D/'runs/streams.json').read_bytes());need(len(r)==9)
    for q,(j,mode)in zip(r[:6],[(1,False),(2,True),(1,True),(2,False),(1,True),(2,True)],strict=True):
        b=v if mode else enc(g);need(q==dict(args=['--jobs',str(j)]+(['--templates']if mode else []),sha=sha(b),bytes=len(b)))
    need(r[6:]==[dict(args=['--templates',*a],rc=2)for a in [['--jobs','0'],['--jobs','3'],['unexpected.json']]])
    out=io.StringIO();w=csv.writer(out,lineterminator='\n');w.writerow(['id','split','definitions','exact_seen','templates_seen','template_ids']);ii=d['instances'];known=set().union(*(p['refs']for p in d['programs']if p['id']in BASIS));shapes={ii[i][0]for i in known}
    for p in d['programs']:
        refs=p['refs'];w.writerow([p['id'],'basis'if p['id']in BASIS else 'rest',len(refs),sum(j in known for j in refs),sum(ii[j][0]in shapes for j in refs),' '.join(str(ii[j][0]) for j in refs)])
    return {'summary.json':enc(m),'transfer.csv':out.getvalue().encode()}
if __name__=='__main__':
    if len(sys.argv)>1:print(run(Path(sys.argv[1]),D/'runs'))
    for k,b in results().items():
        if len(sys.argv)>1:(D/k).open('xb').write(b)
        need((D/k).read_bytes()==b,k)
    m=json.loads((D/'summary.json').read_bytes());del m['cover']['distribution'];print(m)
