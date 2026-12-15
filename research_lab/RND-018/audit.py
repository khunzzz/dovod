"""A second verifier: finite points + direct substitution, not Rust polynomial expansion."""
from graph import D,P,load,need,attrs,sha,combinations
from design import design,order
from wire import unpack,build
from math import comb,prod
from collections import Counter
import csv,json,io,sys

def proof():return list(csv.reader((D/'proof.csv').read_text().splitlines()))

def eval_point(eq,x,z,I):
    w={0:x} if I else {1:z};check=0
    for mul,lin,k in eq:
        unknown=[(c,i)for c,i in lin if i not in w]
        need(all(a in w and b in w for c,a,b in mul) and len(unknown)<=1)
        val=k+sum(w[a]*w[b]*c for c,a,b in mul)+sum(c*w[i] for c,i in lin if i in w)
        if unknown:
            c,i=unknown[0];need(abs(c)==1);w[i]=-val*c%P
        else:check+=1
        need((k+sum(c*w[a]*w[b]for c,a,b in mul)+sum(c*w[i]for c,i in lin))%P==0,'constraint')
    need(check==1 and w[0]==x and set(w)==set(range(len(eq))),'triangular coverage');return w[1 if I else 2]

def lower(d):
    tables={r['id']:t for r,b,t in load()};xs=set().union(*tables.values());used=set();n=1
    for row in d['essential']:
        a,b=map(tables.get,row['pair']);diff={x for x in xs if a.get(x)!=b.get(x)}
        need(diff and not used&diff and len(diff)==row['members'] and all(order(x)==row['order']for x in diff),'lower bound');used|=diff;n*=len(diff)
    need(n==d['minimum_count'] and len(d['essential'])==d['minimum']==len(d['witness']))
    return n

def replay(rows):
    data=load();need(build(data)==(D/'input.csv').read_bytes(),'input.csv');need(len(rows)==len(data));keys=[];ops=0;tests=0;roots=0;sep=0;families={};max_coeff=0
    for (r,b,t),row in zip(data,rows,strict=True):
        k=r['id'];g,n,h,j=attrs(k);I=g=='I';m=2*n-1 if I else n;eq=unpack(b,I);ops+=len(eq);need(row[:4]==[k,str(m),str(len(eq)),'1'] and len(row)==5,k)
        co=tuple(map(int,row[4].split(':')));need(len(co)==len(t) and all(0<=a<P for a in co));keys.append((m,co));max_coeff=max(max_coeff,max(co))
        for pt in r['items']:
            x,z=pt['x'],pt['z'];y=eval_point(eq,x,z,I);v=0
            for c in reversed(co):v=(v*x+c)%P
            need(y==t[x]==v==pt['ref'],k);tests+=len(eq);roots+=1;sep+=int('separate'in pt)
        family=g+'_'+str(n);families.setdefault(family,[]).append((b,(m,co),len(t),len(eq)))
    d=design(data);lower(d);classes=d['class_id'];pairs=Counter();no_common=0;witness=d['witness'];ts=[t for _,_,t in data]
    for i,j in combinations(range(len(data)),2):
        a,b=ts[i],ts[j];s={x for x in set(a)|set(b)if a.get(x)!=b.get(x)}
        need((not s)==(a==b)==(keys[i]==keys[j])==(classes[data[i][0]['id']]==classes[data[j][0]['id']])==(not s.intersection(witness)),'pair')
        if s:
            pairs[len(s)]+=1;no_common+=int(not s.intersection(set(a)&set(b)))
    # Check the complete histogram by an independent product over mandatory orders.
    poly=[1]
    for e in d['essential']:
        n=e['members'];next_=[0]*(len(poly)+n)
        for j in range(1,n+1):
            for i,v in enumerate(poly):next_[i+j]+=v*comb(n,j)
        poly=next_
    for _ in range(len(set().union(*ts))-sum(r['members']for r in d['essential'])):poly=[x+y for x,y in zip([0]+poly,poly+[0])]
    need({i:x for i,x in enumerate(poly) if x}==d['counts'])
    family_counts={g:[len(v),len({b for b,k,n,l in v}),len({k for b,k,n,l in v}),sum(n for b,k,n,l in v),sum(l for b,k,n,l in v)] for g,v in sorted(families.items())}
    return dict(equations=ops,roots=roots,raw=len({b for r,b,t in data}),separate=sep,primary=roots-sep,substitutions=tests,by_family=family_counts,design=d,distance=dict(sorted(pairs.items())),domain_only=no_common,unique_graph_rows=sum(len(t)for t in {frozenset(t.items())for t in ts}),max_coeff=max_coeff,public_defined_by_order=[sum(x in t for t in ts)for x in witness],all_covers=sum(poly),minimum_fraction=[d['minimum_count'],comb(len(set().union(*ts)),len(witness))])

def outputs():
    r=replay(proof());d=r['design'];buf=io.StringIO();w=csv.writer(buf,lineterminator='\n');w.writerow(['id','sha256','class']+['order_'+str(order(x)) for x in d['witness']]);data=load()
    for a,b,t in data:w.writerow([a['id'],sha(b),d['class_id'][a['id']]]+[t.get(x,'outside') for x in d['witness']])
    return {'summary.json':(json.dumps(r,sort_keys=True,indent=2)+'\n').encode(),'signatures.csv':buf.getvalue().encode()}
if __name__=='__main__':
    for k,b in outputs().items():
        if sys.argv[1:]==['freeze']:(D/k).open('xb').write(b)
        need((D/k).read_bytes()==b,k);print(k,len(b),sha(b))
