"""Polynomial identity replay on the 48 frozen teaching examples only."""
import hashlib,io,json,gzip,base64,sys,re
from collections import Counter
from pathlib import Path
D=Path(__file__).resolve().parent
PIN='474c1fc893f27d8dbbf4f692b8a14f0ac450fd35d26c124981e290ece33d34e7'
P=21888242871839275222246405745257275088548364400416034343698204186575808495617
XS=[0,1,2,17,P-1]

def expect(b):
    if not b:raise ValueError('identity outside frozen proof')
def locked():
    paths=sorted(p for p in (D/'series').glob('*.json') if p.stem not in ('plan','summary'))
    h=hashlib.sha256(b''.join(p.name.encode()+b'\0'+hashlib.sha256(p.read_bytes()).digest() for p in paths)).hexdigest()
    expect(len(paths)==48 and h==PIN);return {p.stem:json.loads(p.read_bytes()) for p in paths}

def canonical(a):
    b=[v%P for v in a]
    while len(b)>1 and b[-1]==0:b.pop()
    return b
def add(a,b):
    c=[0]*max(len(a),len(b))
    for t in (a,b):
        for k,v in enumerate(t):c[k]+=v
    return canonical(c)
def mul(a,b):
    c=[0]*(len(a)+len(b)-1)
    for i,v in enumerate(a):
        for j,w in enumerate(b):c[i+j]+=v*w
    return canonical(c)
def compose(a,b):
    c=[0]
    for v in reversed(a):c=add(mul(c,b),[v])
    return c
def interpolate(ys):
    expect(len(ys)==len(XS));a=list(ys);total=[0];basis=[1]
    for k,x in enumerate(XS):
        total=add(total,mul([a[0]],basis));basis=mul(basis,[-x,1])
        a=[(a[i+1]-a[i])*pow(XS[i+k+1]-XS[i],-1,P)%P for i in range(len(a)-1)]
    return total
def vanishing():
    y=[1]
    for x in XS:y=mul(y,[-x,1])
    return y

def certificate(g,c,fold):
    x=[0,1];f=[c,0,1];z={'one':[c+1,0,1],'twice':[c*c+c+1,0,2*c,0,1], 'parallel':[2*c+1,2,2],'nested':[c+3,0,1]}[g]
    if not fold:return [[x,z,f]] if g=='twice' else [[x,z]]
    if g=='one':return [[x,z,f],[x,f]]
    if g=='twice':return [[x,z,f,[c*c+c,0,2*c,0,1]],[x,f]]
    if g=='parallel':return [[x,z,f,[1,1],[1+c,2,1]],[x,f]]
    return [[x,z,[c+2,0,1]],[x,[c+2,0,1],f],[x,f]]

def read_frozen_bytes(item):
    buf=io.BytesIO(gzip.decompress(base64.b64decode(item['bytecode'],validate=True)))
    def read(n):
        b=buf.read(n);expect(len(b)==n);return b
    def byte():return read(1)[0]
    def length():
        n=byte()-144;expect(0<=n<=6);return n
    def field():
        expect(read(2)==b'\xc4\x20');v=int.from_bytes(read(32),'big');expect(v<P);return v
    def expr():
        expect(length()==3);terms=[]
        for arity in [2,1]:
            for _ in range(length()):
                expect(length()==arity+1);a=field();w=tuple(read(arity));expect(max(w)<5 and a!=0);terms.append((a,w))
        return terms+[(field(),())]
    def indices():return list(read(length()))
    expect(read(2)==b'\x03\x92');cs=[]
    for i in range(length()):
        expect(length()==6);size=byte()-160;expect(size in [1,4]);name=read(size).decode();ops=[]
        for _ in range(length()):
            expect(byte()==129);tag=byte()-160;expect(tag in (4,10));op=read(tag)
            if op==b'AssertZero':ops.append(('row',expr()))
            else:
                expect(op==b'Call' and length()==4);j=byte();a,=indices();b,=indices();expect(expr()==[(1,())] and j>i);ops.append(('apply',(j,a,b)))
        expect(indices()==([0] if i else []) and indices()==([] if i else [0]) and indices()==[1] and length()==0)
        cs.append((name,ops))
    expect(length()==0 and not buf.read());return cs

def single(terms,seen):
    new={i for c,m in terms if c for i in m}-seen;expect(len(new)==1);j,=new
    hits=[(c,m) for c,m in terms if j in m];expect(len(hits)==1 and hits[0][1]==(j,) and hits[0][0]%P!=0);return j

def check(item,doc):
    cs=read_frozen_bytes(item);expect(len(doc)==len(cs));proved={};tags=Counter();trace=[]
    for i in reversed(range(len(cs))):
        name,ops=cs[i];polys=doc[i];expect(len(polys)==1+len(ops) and polys[0]==[0,1]);seen={0}
        expect(all(1<=len(a)<=5 and a==canonical(a) for a in polys))
        for op,z in ops:
            if op=='row':
                j=single(z,seen);expect(j<len(polys));total=[0]
                for c,w in z:
                    term=[c]
                    for q in w:term=mul(term,polys[q])
                    total=add(total,term)
                expect(total==[0])
            else:
                other,arg,j=z;expect(other in proved and arg in seen and j not in seen and j<len(polys));expect(compose(proved[other],polys[arg])==polys[j])
            seen.add(j);tags[op]+=1;trace.append([i,j,op])
        expect(seen==set(range(len(polys))) and 1 in seen);proved[i]=polys[1]
    expect(len(proved)==len(cs) and 0 in proved);return cs,trace

def check_all():
    records=locked();out={};totals={};shared={};notes=Counter();misses=Counter();unique=set();paired=set();by_form={}
    for k,item in records.items():
        g,a,mode=k.split('_');c=int(a);fold=mode=='fold';doc=certificate(g,c,fold);cs,trace=check(item,doc)
        expect(item['id']==k and [r['x'] for r in item['executions']]==XS)
        ys=[int(e['run']['out'].strip().split()[-1],0) for e in item['executions']];expect(interpolate(ys)==doc[0][1]);expect(all(compose(doc[0][1],[x])==[y] for x,y in zip(XS,ys)))
        program,=json.loads(item['static']['out'])['programs'];reports=program['circuits'];expect(len(cs)==len(reports));statuses={};count=totals.setdefault(mode,Counter());count['main']+=1
        for r in reports:
            i=r['index'];expect(0<=i<len(cs) and r['name']==cs[i][0] and r['fixed_witnesses']==[0] and r['return_values']==[1]);marks={}
            for key in ['abstracted_reasons','unsupported_reasons']:
                for msg in r[key]:
                    m=re.match(r'opcode (\d+): [Cc]all to ACIR function (\d+) ',msg)
                    if not m:raise ValueError(msg)
                    pos,callee=map(int,m.groups());expect(pos not in marks);marks[pos]=(callee,key);notes[key]+=1
            expect({pos:a[0] for pos,(op,a) in enumerate(cs[i][1]) if op=='apply'}=={pos:a for pos,(a,_) in marks.items()})
            for t in r['targets']:
                j=t['witness_index'];expect((i,j) not in statuses and t['category']==('output' if j==1 else 'intermediate'))
                statuses[i,j]=t['status'];count['coordinates']+=1;count['static_'+t['status']]+=1
        expect(set(statuses)=={(i,j) for i,j,_ in trace});count['main_static_'+statuses[0,1]]+=1
        for i,j,op in trace:
            count[op]+=1
            if statuses[i,j]=='unknown':misses[(op,'main' if i==0 and j==1 else 'other')]+=1
        h=hashlib.sha256(gzip.decompress(base64.b64decode(item['bytecode']))).hexdigest();unique.add(h)
        out[k]=dict(sha=h,coefficients=doc,trace=trace,interpolated=interpolate(ys),static_main=statuses[0,1]);shared.setdefault(tuple(doc[0][1]),[]).append(k)
        by_form.setdefault(g,Counter())[mode]+=1
    for k,r in out.items():
        if k.endswith('_fold'):
            twin=out[k[:-4]+'inline'];expect(r['interpolated']==twin['interpolated']);paired.add((twin['sha'],r['sha']))
    v=vanishing();expect(v[-1]==1 and all(compose(v,[x])==[0] for x in XS))
    return dict(programs=out,totals=totals,call_notes=notes,status_unknown_by_step={'/'.join(k):v for k,v in misses.items()},vanishing=v,distinct_functions=len(shared),distinct_pairs=len(paired),distinct_bytecodes=len(unique),group_sizes=by_form)
if __name__=='__main__':
    r=check_all();dest=D/'proofs.json';b=(json.dumps(r,sort_keys=True,indent=1)+'\n').encode()
    if sys.argv[1:]==['--freeze']:dest.open('xb').write(b)
    expect(dest.read_bytes()==b);print({k:v for k,v in r.items() if k!='programs'})
