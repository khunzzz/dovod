"""Only the stored family A. Compact serialization of exact decoded equations."""
import io
from graph import need,P,D,attrs,sha,load

def unpack(b,I):
    f=io.BytesIO(b)
    def take(n):
        s=f.read(n);need(len(s)==n,'short record');return s
    def byte():return take(1)[0]
    def array():
        n=byte()-144;need(0<=n<16,'array');return range(n)
    def witness():
        i=byte();need(i<16,'index');return i
    def field():
        need(take(2)==b'\xc4\x20','scalar');k=int.from_bytes(take(32),'big');need(k in (0,1,2,P-1,P-2),'coefficient');return k if k<=2 else k-P
    need(take(9)==b'\x03\x92\x91\x96\xa4main','header');eq=[]
    for _ in array():
        need(take(13)==b'\x81\xaaAssertZero\x93','eq');m=[];l=[]
        for _ in array():
            need(byte()==147);m.append((field(),witness(),witness()))
        for _ in array():
            need(byte()==146);l.append((field(),witness()))
        eq.append((m,l,field()))
    need(f.read()==(bytes([144,145,0,145,1,144,144]) if I else bytes([145,1,145,0,145,2,144,144])),'interface');return eq

def code(terms):return '+'.join(':'.join(map(str,q))for q in terms)
def build(data):
    keys=sorted(f'a_{g}_{t}_{h}_{j}'for g,ts in [('I',[2,5,7]),('II',[2,4,8])]for t in ts for h in ('mono','sym')for j in (1,2,4,8,16));need(keys==[r['id']for r,b,d in data],'keys');lines=[]
    for r,raw,_ in data:
        k=r['id'];I=attrs(k)[0]=='I';ops=unpack(raw,I)
        text=';'.join(f'{code(m)}/{code(l)}/{v}'for m,l,v in ops)
        lines.append(f'{k},{sha(raw)},{text}\n')
    return ''.join(lines).encode()
if __name__=='__main__':
    s=build(load());print(sha(s));(D/'input.csv').open('xb').write(s)
