"""Archive gate: two named elementary maps and ordered pairs in the locked series only."""
from run import D,sha,need,source,cases,key,P,plan,encode,VERSION,PTS,output
import json,gzip,hashlib,base64,io
PIN='74e05dc64d139812302d31041758838e24dae47b1ae5439f1292fe50159e3784'
DATA=D/'data'

def unpack(b):
    buf=io.BytesIO(b)
    def read(n):
        t=buf.read(n);need(len(t)==n);return t
    def obj(depth=0):
        need(depth<14);v=read(1)[0]
        if v<128:return v
        if 144<=v<160:return [obj(depth+1) for _ in range(v-144)]
        if 160<=v<192:return read(v-160).decode('ascii')
        if v==129:
            tag=obj(depth+1);need(tag in ('AssertZero','Call'));return (tag,obj(depth+1))
        if v==196:
            need(read(1)==b'\x20');k=int.from_bytes(read(32),'big');need(k<P);return ('fr',k if k<P//2 else k-P)
        raise ValueError('format')
    need(read(1)==b'\x03');fs,end=obj();need(end==[] and not buf.read());return fs

def f(t):return ('fr',t)
def equality(j,k):return ('AssertZero',[[],[[f(1),j],[f(-1),k]],f(0)])
def leaf(op,n):
    a,b=(1,0) if op=='H' else (0,1);j=2+a
    row=('AssertZero',[[[f(-1),a,a]],[[f(1),b],[f(1),j]],f(-n)])
    cp=('AssertZero',[[],[[f(-1),a],[f(1),2+b]],f(0)])
    return [cp,row] if op=='H' else [row,cp]

def extract(w,a,d,raw):
    need((w,a,d)in cases());fs=unpack(raw);need(len(fs)==d+2);res=[]
    for i,(label,ops,pri,pub,ret,err) in enumerate(fs):
        need((pri,pub)==(([0,1],[]) if i else ([],[0,1])))
        need(ret==[2,3] and err==[])
        if i<d:
            need(label==('main' if not i else f'f{d-i}'))
            j=i+1;k=j+int(j==d)
            need(ops==[('Call',[j,[0,1],[4,5],[[],[],f(1)]]),('Call',[k,[4,5],[6,7],[[],[],f(1)]]),equality(2,6),equality(3,7)])
            res.append(('C',ops[0][1][0],ops[1][1][0]))
        else:
            z=i-d;need(label=='ab'[z]);need(ops==leaf(w[z],(a,14-a)[z]),'leaf')
            coeff=[]
            for o,(_, (mul,linear,const)) in enumerate(ops):
                lin={v:c for (_,c),v in linear};need(lin.pop(o+2)==1)
                sq={v:c for (_,c),v,t in mul if t==v}
                coeff.extend([-const[1],-lin.get(0,0),-lin.get(1,0),-sq.get(0,0),-sq.get(1,0)])
            res.append(('P',*coeff))
    return res

def printed(w,a,d):
    lines=['Compiled ACIR for main:']
    for i in range(d+2):
        lines.extend([f'func {i}','private parameters: '+('[w0, w1]' if i else '[]'),'public parameters: '+('[]' if i else '[w0, w1]'),'return values: [w2, w3]'])
        if i<d:
            lines+=[f'CALL func: {i+1}, predicate: 1, inputs: [w0, w1], outputs: [w4, w5]',f'CALL func: {i+1+(i+1==d)}, predicate: 1, inputs: [w4, w5], outputs: [w6, w7]','ASSERT w2 = w6','ASSERT w3 = w7']
        else:
            k=(a,14-a)[i-d]
            lines+=['ASSERT w2 = w1',f'ASSERT w3 = w1*w1 - w0 + {k}'] if w[i-d]=='H' else [f'ASSERT w2 = w0*w0 - w1 + {k}','ASSERT w3 = w0']
        lines.append('')
    return '\n'.join(lines)+'\n\n'

def bundle():
    need(sha(b''.join(f.relative_to(DATA).as_posix().encode()+b'\0'+hashlib.sha256(f.read_bytes()).digest()for f in sorted(DATA.rglob('*')) if f.is_file()))==PIN,'series digest')
    need((DATA/'plan.json').read_bytes()==encode(plan()));out=[]
    for w,a,d in cases():
        k=key(w,a,d);p=DATA/k;b=(p/'wire.bin').read_bytes();o=json.loads((p/'object.json').read_bytes());need(o['noir_version']==VERSION)
        need(b==gzip.decompress(base64.b64decode(o['bytecode'],validate=True)))
        need((p/'main.nr').read_text()==source(w,a,d));need(json.loads((p/'build.json').read_bytes())==dict(name='nargo',args=['compile','--force','--print-acir'],rc=0,err='',out=printed(w,a,d)),k)
        fld={'kind':'field'};need(o['abi']==dict(abi_version=1,error_types={},parameters=[dict(name=t,type=fld,visibility='public')for t in 'xy'],return_type=dict(abi_type=dict(fields=[fld,fld],kind='tuple'),visibility='public')))
        for i,row in enumerate(extract(w,a,d,b)):out.append(','.join(map(str,(k,i,*row))))
    return ('\n'.join(out)+'\n').encode()
if __name__=='__main__':
    frozen=bundle();(D/'input.csv').open('xb').write(frozen);print(sha(frozen))
