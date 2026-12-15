"""Independent decoding and a stack-based evaluation of the owned family."""
from pathlib import Path
import hashlib,json,base64,gzip,io,re
from series import D,XS,P,PINS,VERSION,TOML,keys,name,source,need,digest
DATA=D/'data'

def schema(buf,c,d):
    need((c,d) in keys());stream=io.BytesIO(buf)
    def take(n):
        t=stream.read(n);need(len(t)==n);return t
    def read(depth=0):
        need(depth<12);a=take(1)[0]
        if a<128:return a
        if 144<=a<160:return [read(depth+1) for _ in range(a-144)]
        if 160<=a<192:return take(a-160).decode('ascii')
        if a==129:
            k=read(depth+1);need(isinstance(k,str));return {k:read(depth+1)}
        if a==196:
            need(take(1)==b'\x20');x=int.from_bytes(take(32),'big');need(x<P);return ('field',x)
        raise ValueError(a)
    def f(n):return ('field',n%P)
    need(take(1)==b'\x03');fs,tail=read();need(not stream.read() and tail==[] and len(fs)==d+1)
    ncall=0
    for j,(label,body,priv,pub,ret,err) in enumerate(fs):
        i=d-j
        need(label==('main' if not j else f'f{i}') and ret==[1] and err==[])
        need((priv,pub)==(([0],[]) if j else ([],[0])))
        if i==0:
            need(body==[{'AssertZero':[[[f(-1),0,0]],[[f(1),1]],f(-c)]}])
        else:
            for h,(u,v) in enumerate(((0,2),(2,3))):
                need(body[h]=={'Call':[j+1,[u],[v],[[],[],f(1)]]});ncall+=1
            need(body[2:]==[{'AssertZero':[[],[[f(1),1],[f(-1),3]],f(-c-i)]}])
    return len(fs),ncall

def printed(c,d):
    lines=['Compiled ACIR for main:']
    for j in range(d+1):
        lines.extend([f'func {j}','private parameters: '+('[w0]' if j else '[]'),'public parameters: '+('[]' if j else '[w0]'),'return values: [w1]'])
        if j==d:lines.append(f'ASSERT w1 = w0*w0 + {c}')
        else:
            lines.extend(f'CALL func: {j+1}, predicate: 1, inputs: [w{u}], outputs: [w{v}]' for u,v in [(0,2),(2,3)])
            lines.append(f'ASSERT w1 = w3 + {c+d-j}')
        lines.append('')
    return '\n'.join(lines)+'\n\n'

def iterative(c,d,x):
    for k in range(1,(1<<d)+1):
        x=(x*x+c)%P
        # One completed internal level for each trailing zero in k.
        h=(k&-k).bit_length()-1
        x=(x+h*c+h*(h+1)//2)%P
    return x

def observations():
    load=lambda p:json.loads(p.read_bytes())
    plan=load(DATA/'plan.json');need(plan==dict(tools=PINS,version=VERSION,toml=TOML,points=list(XS),programs=[list(t)for t in keys()],pins={f:digest(D/f)for f in ['PLAN.md','series.py','test_series.py']}))
    results=[]
    for c,d in keys():
        key=name(c,d);log=DATA/'log'/key;wire=DATA/'wire'/(key+'.bin')
        need((log/'main.nr').read_text()==source(c,d));a=load(log/'object.json');build=load(log/'build.json')
        need(a['noir_version']==VERSION and a['abi']=={'abi_version':1,'parameters':[{'name':'x','type':{'kind':'field'},'visibility':'public'}],'return_type':{'abi_type':{'kind':'field'},'visibility':'public'},'error_types':{}})
        need(build==dict(tool='nargo',args=['compile','--force','--print-acir'],rc=0,err='',out=printed(c,d)),key)
        b=wire.read_bytes();need(b==gzip.decompress(base64.b64decode(a['bytecode'],validate=True)));n,calls=schema(b,c,d)
        answers=[]
        for j,x in enumerate(XS):
            point=load(log/f'point{j}.json');text=point.pop('out')
            need(point==dict(tool='noir-execute',args=['-a','target/positive.json','-p','Prover.toml'],rc=0,err=''))
            r=re.fullmatch(r'\[positive\] Circuit witness successfully solved\n\[positive\] Circuit output: (0x[0-9a-fA-F]+|[0-9]+)\n',text)
            if r is None:raise ValueError('missing VM output')
            y=int(r[1],0);need(y==iterative(c,d,x));answers.append(y)
        results.append(dict(id=key,sha=digest(wire),source=digest(log/'main.nr'),bytes=len(b),rules=n,calls=calls,exec=len(answers),squares=1<<d,formal_degree=1<<(1<<d),outputs=answers))
    need(len(set(r['sha'] for r in results))==len(keys()));return results
