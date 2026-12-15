"""Closed replay for the twelve RND A/B byte strings, not a general ACIR tool."""
import base64, gzip, itertools, re
P=21888242871839275222246405745257275088548364400416034343698204186575808495617

def require(ok):
    if not ok:raise ValueError('outside A/B certificate contract')

def decode(raw):
    # Exact compact-msgpack subset emitted by the pinned Rust serializer for A/B.
    require(1<=len(raw)<=1024 and raw[0]==3)
    pos=1
    def take(n):
        nonlocal pos
        require(pos+n<=len(raw));b=raw[pos:pos+n];pos+=n;return b
    def byte():return take(1)[0]
    def tag(value):require(byte()==value)
    def witness():
        i=byte();require(i<4);return i
    def field():
        tag(196);tag(32);x=int.from_bytes(take(32),'big');require(x<P);return x
    def terms(degree):
        n=byte()-144;require(0<=n<=3);out=[]
        for _ in range(n):
            tag(145+degree);scalar=field();ids=tuple(witness() for _ in range(degree));out.append((scalar,ids))
        return out
    require(take(5)==bytes([146,145,150,160,147]))
    eq=[]
    for _ in range(3):
        tag(129);tag(170);require(take(10)==b'AssertZero');tag(147)
        eq.append(terms(2)+terms(1)+[(field(),())])
    # empty private set, public w0, return w3, no assertion payloads or functions
    require(take(7)==bytes([144,145,0,145,3,144,144]) and pos==len(raw))
    return eq

def factors(rows,proof):
    require(type(proof) is list and 0<len(proof)<=15);seen=set();out=[]
    for e in proof:
        require(type(e) is dict and set(e)=={'opcode','multiplier_witness','coefficient'})
        k=e['opcode'];v=e['multiplier_witness'];c=e['coefficient']
        require(type(k) is int and 0<=k<len(rows))
        require(v is None or type(v) is int and 0<=v<=3 and not any(a and len(z)>1 for a,z in rows[k]))
        require(type(c) is str and re.fullmatch('[1-9][0-9]{0,76}',c) and int(c)<P and (k,v) not in seen)
        seen.add((k,v));out.append((k,v,int(c)))
    return out

def grid():
    return tuple(t for t in itertools.product(range(3),repeat=4) if sum(t)<=2)
NODES=grid()

def coeff(rows,parts,out,scale):
    r={(out,):1,(0,0):-scale}
    for j,v,c in parts:
        for a,m in rows[j]:
            k=tuple(sorted(m+(() if v is None else (v,))))
            r[k]=r.get(k,0)-a*c
    return all(t%P==0 for t in r.values())

def sample(rows,pt):
    values=[]
    for row in rows:
        s=0
        for a,w in row:
            if len(w)==2:s+=a*pt[w[0]]*pt[w[1]]
            elif w:s+=a*pt[w[0]]
            else:s+=a
        values.append(s%P)
    return values

def interp(rows,parts,out,scale,nodes=NODES):
    for pt in nodes:
        vals=sample(rows,pt)
        rhs=sum(vals[j]*c*(1 if v is None else pt[v]) for j,v,c in parts)
        if (pt[out]-scale*pt[0]**2-rhs)%P:return False
    return True

def prepare(doc):
    require(type(doc['out']) is int and doc['out']==3 and type(doc['scale']) is int and 0<doc['scale']<P)
    raw=gzip.decompress(base64.b64decode(doc['bytecode'],validate=True))
    rows=decode(raw);parts=factors(rows,doc['proof']);return rows,parts,doc['out'],doc['scale']

def verify(doc,mode):
    args=prepare(doc)
    return {'coeff':coeff,'grid':interp}[mode](*args)
