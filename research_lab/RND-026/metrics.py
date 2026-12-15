"""Exact input uncertainty given output, not nondeterminism of the output."""
from fractions import Fraction as F
from pathlib import Path
import tempfile,io,zipfile,json,sys
import words as w,audit as a

def compute(s):
    w.need(s and all(v>0 and k>0 and (k&(k-1))==0 for k,v in s.items()),'dyadic fibers')
    n=sum(k*v for k,v in s.items())
    return F(sum(k*v*(k.bit_length()-1)for k,v in s.items()),n),F(sum(k*k*v for k,v in s.items()),n*n)

def analyze():
    result={}
    for g,m,n in w.cases():
        k=w.name(g,m,n);z=a.load((g,m,n))['word_proof'];s={int(i):int(j) for i,j in z['spectrum'].items()};h,p=compute(s)
        want={'swap':F(1,2**(m+n)),'merge':F(3,8)**m*F(1,2)**(n-m),'select':F(1,2**(n+m//2))}[g]
        w.need(h==(0 if g=='swap'else F(m,2))and p==want,k)
        if n==8:w.need(compute(a.direct(g))==(h,p),k)
        result[k]=dict(conditional_bits=str(h),match_probability=str(p))
    return result

def refusal(exe):
    b=(w.D/'RND-025.zip').read_bytes();w.need(w.sha(b)=='11d4c0d0cede2093834b35280e8015f3f8926438a5ae3e4924b86712db0d8e78')
    with zipfile.ZipFile(io.BytesIO(b))as z:inner=z.read('RND-025/RND-024.zip')
    w.need(w.sha(inner)=='3694ab4a885d60447de6eb9267d0a45e079d3fc36cb0c1c164d08f51187ac40c')
    with zipfile.ZipFile(io.BytesIO(inner))as z:v=json.loads(z.read('RND-024/data/r24_shift_1_17.json'))['artifact']
    with tempfile.TemporaryDirectory()as td:
        p=Path(td);(p/'control.json').write_bytes(w.dump(v));q=w.call(exe.resolve(strict=True),a.ARGS+[a.FLAG],p);w.need(q['rc']>0 and not q['out'] and 'outside fixed RND-026 controls'in q['err'],'unexpected admission');return q
if __name__=='__main__':
    if len(sys.argv)>1:
        (w.D/'outside.json').open('xb').write(w.dump(refusal(Path(sys.argv[1]))));(w.D/'metrics.json').open('xb').write(w.dump(analyze()))
    w.need((w.D/'metrics.json').read_bytes()==w.dump(analyze()));print([(k,v)for k,v in analyze().items()if k.endswith('_8_8')])
