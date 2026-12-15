"""Byte comparison confined to archived scalar controls. Never writes a transformed program."""
import json,sys,io,csv,gzip,base64,hashlib
from pathlib import Path
from collections import Counter
D=Path(__file__).resolve().parent
GAP=('R','a_I_7_mono_16')
HASH='4aac5843d33b414fb7681de16b3c5e4bb8d1d0e272e415933880391eef1e4eb1'
def sha(b):return hashlib.sha256(b).hexdigest()
def need(v):
    if not v:raise ValueError('outside pinned wire study')
inputs=(D/'inputs.json').read_bytes();need(sha(inputs)==HASH);ids={r['id'] for r in json.loads(inputs)}
def item(m,k):
    need(m in ('H','T','R') and k in ids);p=D/'interrupted.json' if (m,k)==GAP else D/'series'/m/(k+'.json');r=json.loads(p.read_bytes());need((m,k)==(r['mode'],r['id']));return r['artifact']
def bytes_for(m,k):return gzip.decompress(base64.b64decode(item(m,k)['bytecode'],validate=True))

def parse(b,m):
    need(4<len(b)<16384 and m in ('H','T','R'));stream=io.BytesIO(b)
    def take(n):
        z=stream.read(n);need(len(z)==n);return z
    def byte():return take(1)[0]
    def skip(depth=0):
        need(depth<18);v=byte()
        if v<128:return
        if 160<=v<192:take(v-160);return
        if v==196:take(byte());return
        if 144<=v<160:n=v-144
        elif 128<=v<144:n=(v-128)*2
        elif v==220:n=int.from_bytes(take(2),'big')
        else:raise ValueError('unexpected token: '+str(v))
        need(n<=64)
        for _ in range(n):skip(depth+1)
    need(take(2)==b'\x03\x92');n=byte()-144;need(1<=n<=3);idx=[];parts=[]
    for i in range(n):
        need(byte()==(150 if m=='R' else 151));start=stream.tell();skip();name=b[start:stream.tell()];need(name==b'\xa4main' if i==0 else name in (b'\xa1f',b'\xa1g'))
        if m!='R':
            old=byte();need(old<128 and (m!='H' or old==0));idx.append(old)
        fields=[name]
        for _ in range(5):
            start=stream.tell();skip();fields.append(b[start:stream.tell()])
        parts.append(tuple(fields))
    need(take(1)==b'\x90' and stream.read()==b'');return dict(index=idx,retained=tuple(parts))
def example(m,k):return parse(bytes_for(m,k),m)
def compare():
    ds={};out=[];agg={};indexes={m:Counter() for m in 'HTR'};abiver={m:Counter() for m in 'HTR'}
    for k in sorted(ids):
        for m in 'HTR':
            a=item(m,k);z=example(m,k);indexes[m].update(z['index']);abi=dict(a['abi']);abiver[m][str(abi.pop('abi_version','missing'))]+=1
            ds[m,k]=z['retained'],abi;framed=json.dumps([[x.hex() for x in cols] for cols in z['retained']],separators=(',',':')).encode();out.append(dict(id=k,mode=m,gap=int((m,k)==GAP),functions=len(z['retained']),indices=';'.join(map(str,z['index'])),fingerprint=sha(framed)))
    for pair in ['HR','HT','TR']:
        c=Counter();x,y=pair
        for k in sorted(ids):
            (u,abi),(v,abi2)=ds[x,k],ds[y,k];c['n']+=1;c['all_retained']+=u==v;c['remaining_abi']+=abi==abi2;c['same_count']+=len(u)==len(v)
            if (x,k)!=GAP and (y,k)!=GAP:c['primary_n']+=1;c['primary_retained']+=u==v
            for i,title in enumerate(['name','opcodes','private','public','return','messages']):c[title]+=len(u)==len(v) and all(a[i]==b[i] for a,b in zip(u,v))
        agg[pair]=dict(c)
    b=io.StringIO();w=csv.DictWriter(b,fieldnames=list(out[0]),lineterminator='\n');w.writeheader();w.writerows(out)
    z=dict(contrasts=agg,indices=indexes,abi_version=abiver);return {'wire.csv':b.getvalue().encode(),'wire.json':(json.dumps(z,sort_keys=True,indent=2)+'\n').encode()}
if __name__=='__main__':
    for k,b in compare().items():
        p=D/k
        if sys.argv[1:]==['--freeze']:p.open('xb').write(b)
        need(p.read_bytes()==b)
    print(json.loads((D/'wire.json').read_bytes()))
