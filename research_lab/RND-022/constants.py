"""Exact re-encoding for the frozen constant-return sample_comptime records only."""
import re,sys,json,base64
from batch22 import need,raw,D,sha,dump
from results import read,csvbytes
P=21888242871839275222246405745257275088548364400416034343698204186575808495617

def array(n):
    need(0<=n<=32);return bytes([144+n]) if n<16 else b'\xdc'+n.to_bytes(2,'big')
def wire(vals):
    need(vals and all(0<=x<P for x in vals),'field');seq=array(len(vals));f=lambda x:b'\xc4\x20'+(x%P).to_bytes(32,'big')
    ops=b''.join(b'\x81\xaaAssertZero\x93\x90\x91\x92'+f(1)+bytes([w])+f(-v)for w,v in enumerate(vals))
    return b'\x03\x92\x91\x96\xa4main'+seq+ops+b'\x90\x90'+seq+bytes(range(len(vals)))+b'\x90\x90'

def limits(t):
    k=t['kind']
    if k=='tuple':return [n for part in t['fields']for n in limits(part)]
    if k=='array':return limits(t['type'])*t['length']
    if k=='string':return [256]*t['length']
    if k=='integer':return [1<<t['width']]
    need(k in ('field','boolean'));return [P if k=='field' else 2]

def prove(r):
    need(r['id'].endswith('_sample_comptime') and r['rc']==0);a=r['artifact'];abi=a['abi'];t=abi['return_type'];need(not abi['parameters']and t['visibility']=='public');widths=limits(t['abi_type']);n=len(widths)
    lines=r['out'].splitlines();header='return values: ['+', '.join('w'+str(i)for i in range(n))+']';need(lines.count(header)==1,r['id']);ix=lines.index(header);need(lines[ix-2:ix]==['private parameters: []','public parameters: []']);eq=[s for s in lines[ix+1:]if s.strip()];need(len(eq)==n);values=[]
    for i,(line,bound)in enumerate(zip(eq,widths,strict=True)):
        m=re.fullmatch('ASSERT w'+str(i)+r' = (-?\d+)',line);need(m is not None,line);v=int(m[1])%P;need(v<bound,'ABI bound');values.append(v)
    need(wire(values)==raw(a),'wire '+r['id']);return values

def outputs():
    data=read();by_key={};ds={};proof=[];allrows=[];freq={};source={};binary=bytearray()
    for (m,k),r in data.items():
        if not k.endswith('_sample_comptime')or r['rc']!=0:continue
        vals=prove(r);h=sha(raw(r['artifact']));need(by_key.setdefault(k,(h,vals))==(h,vals));ds[h]=vals;freq[m]=freq.get(m,0)+1
        if k not in source:
            source[k]=m;z=base64.b64decode(r['artifact']['bytecode'],validate=True);binary.extend(len(z).to_bytes(4,'big')+z)
            for i,v in enumerate(vals):proof.append(dict(id=k,sha=h,position=i,value=str(v)))
        allrows.append(dict(mode=m,id=k,sha=h,slots=len(vals)))
    stat=dict(per_mode=freq,records=len(allrows),total_slots=sum(t['slots']for t in allrows),sources=len(by_key),source_slots=len(proof),distinct=len(ds),unique_slots=sum(map(len,ds.values())),maximum_width=max(map(len,ds.values())))
    return {'constants.csv':csvbytes(proof),'constants.json':dump(dict(summary=stat,checks=allrows)),'closed.bin':bytes(binary)}
if __name__=='__main__':
    for k,b in outputs().items():
        if sys.argv[1:]==['freeze']:(D/k).open('xb').write(b)
        need(b==(D/k).read_bytes(),k)
    print(json.load(open(D/'constants.json'))['summary'])
