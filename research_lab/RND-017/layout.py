"""Exact byte and return-shape contract for four archived arithmetic texts only."""
import io,re,base64,gzip,json,tomllib,hashlib,collections
from pathlib import Path
import batch as b, control as c
from batch import P,D,need,sha
from typed import answer,flat,width,parsed
DIGEST={13:'c15b0e57d3e7e34d9f801338ab4a875b308f2a3dcad4c7a680ae1014f7cb9c1b',17:'8bb564c4c44ac75b79250770c4b1ad6ba8bb4084be98382041fc4c6a91b0f976',32:'6de56d084f297916ee0a9cc105d25d3fd0e30822b2d61cae288efe5e9b923db9',49:'3a8f9eef643680501578e2bbe958f42451028f299de8124fb03e77177e787eb0'}
EXTRA='5dc72cde9926dba544b1156b54a8bbf5fe516dd7cfbe8ca3dcbba8a2dd9461d5'
START={13:5,17:0,32:8,49:1}

def expected(i):
    if i==13:return [None,None,*b'OLET',0]
    if i==17:return [255]
    if i==32:return list(b'YSNEAR')
    need(i==49);return [*b'RSRG',2908592137,66,318820015,18669600558756424318081027371862772794,1,10321192801556194356,1938724158,89]

def check_bytes(i,raw):
    need(i in DIGEST and sha(raw)==DIGEST[i],'artifact digest');buf=io.BytesIO(raw)
    def take(n):
        data=buf.read(n);need(len(data)==n);return data
    def read(h=0):
        need(h<14);a=take(1)[0]
        if a<128:return a
        if a==204:return take(1)[0]
        if 144<=a<160:return [read(h+1) for _ in range(a-144)]
        if 160<=a<192:return take(a-160).decode('ascii')
        if a==129:
            k=read(h+1);need(type(k)is str);return {k:read(h+1)}
        if a==196:
            need(take(1)==b'\x20');val=int.from_bytes(take(32),'big');need(val<P);return ('F',val)
        raise ValueError('unexpected tag')
    need(take(2)==b'\x03\x92');main,=read();name,ops,priv,pub,ret,extras=main
    need(name=='main' and extras==[]);need((priv,pub)=={13:([],list(range(5))),17:([],[]),32:(list(range(3,8)),[0,1,2]),49:([0],[])}[i])
    vals=expected(i);need(ret==list(range(START[i],START[i]+len(vals))))
    f=lambda n:('F',n%P)
    def eq(m,l,k):return {'AssertZero':[m,l,f(k)]}
    def rng(w,n):return {'BlackBoxFuncCall':{'RANGE':[{'Witness':w},n]}}
    expect=[]
    if i==32:expect.extend(rng(w,1) for w in range(3,8))
    if i==13:
        expect.extend([rng(2,1),rng(3,32),rng(4,128),{'BrilligCall':[0,[{'Single':[[],[[f(1),4]],f(0)]}],[{'Simple':12}],[[],[],f(1)]]},eq([[f(1),4,12]],[],-1),eq([[f(1),2,12]],[[f(1),5]],0),eq([],[[f(-1),2],[f(1),6]],0)])
    expect.extend(eq([],[[f(1),w]],-v) for w,v in zip(ret,vals,strict=True) if v is not None)
    if i==32:expect.append({'MemoryInit':[0,[3],{'CallData':1}]})
    need(ops==expect,('definitions',i));tail=buf.read()
    if i==13:need(sha(tail)=='b2d222b69ca44d4432425754f71a80a0c3d6677d51fa589227acdb1ee60d75a6','opaque trailer')
    else:need(tail==b'\x90')
    return priv,pub,ret

def rows(i):return D/('extra' if i==32 else f'data/{i}')

def actual_args(i,point):
    x=tomllib.loads(point)
    if i==17:need(not x);return ()
    if i==49:need(set(x)=={'a'});return (int(x['a']),)
    if i==13:
        t=x['a'];need(set(x)=={'a'} and len(t)==5 and t[:2]==['0','1'] and type(t[2])is bool and t[3]=='7');return (t[2],int(t[4]))
    need(set(x)=={'a','b','c'} and x['a']==['0','1','2'] and len(x['c'])==4);bits=(x['b'],*x['c']);need(all(type(k)is bool for k in bits));return bits

def read(i):
    root=rows(i);a=json.loads((root/'artifact.json').read_bytes());raw=(root/'raw.bin').read_bytes();need(a['noir_version']==b.V and raw==gzip.decompress(base64.b64decode(a['bytecode'],validate=True)))
    private,public,ret=check_bytes(i,raw);abi=a['abi'];t=abi['return_type']['abi_type'];need(width(t)==len(ret) and abi['return_type']['visibility']=='public');need(sum(width(q['type'])for q in abi['parameters'])==len(private)+len(public))
    build=json.loads((root/'compile.json').read_bytes());need(build['rc']==0 and build['tool']=='nargo' and build['args']==(c.CMD if i==32 else b.CMD))
    for field,v in [('private parameters',private),('public parameters',public),('return values',ret)]:
        need(re.findall('^'+field+': (.*)$',build['out'],re.M)==['['+', '.join('w'+str(k) for k in v)+']'])
    const=expected(i);pairs=[];decoded=[]
    for w,v in zip(ret,const,strict=True):
        if v is not None:need(f'ASSERT w{w} = {v}' in build['out'].splitlines())
    obs=(root/'outputs.jsonl').read_bytes().splitlines();need(len(obs)==len(b.points(i)))
    for j,(s,args) in enumerate(zip(obs,b.points(i),strict=True)):
        q=json.loads(s);vm=q['vm'];need(q['index']==j and q['prover']==b.prover(i,args) and actual_args(i,q['prover'])==args)
        need(vm['rc']==0 and vm['tool']=='noir-execute' and vm['args']==b.VM and not vm['err'])
        value=parsed(vm['out']);out=flat(t,value);need(out==flat(t,answer(i,args)));need(all(a is None or a==z for a,z in zip(const,out,strict=True)))
        if i==13:need((out[0]*args[1]+out[1])%P==0 and out[1]==int(args[0]))
        pairs.append(args);decoded.append(tuple(out))
    need(len(set(pairs))==len(pairs));changing=[len(set(x))>1 for x in zip(*decoded,strict=True)];need(changing==[x is None for x in const])
    return dict(id=i,mode='enums' if i==32 else 'standard',sha=sha(raw),inputs=len(public+private),slots=len(ret),distinct_indices=len(set(ret)),constants=const,distinct_values=len(set(decoded)),runs=len(obs),positions=sum(map(len,decoded)),constant_warning=bool(re.search('^warning: Return variable contains a constant value$',build['err'],re.M)),warnings=len(re.findall('^warning:',build['err'],re.M)))
