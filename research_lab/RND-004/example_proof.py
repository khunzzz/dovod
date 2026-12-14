"""Fixed proof for I_2_sym_4 only. No circuit parser. Expand in Z[x,y,z,a,b,c,d]."""
import json,hashlib,base64,gzip
from pathlib import Path
if not __debug__:raise RuntimeError('Run without -O')
class F(dict):
    def __add__(a,b):
        u=F(a)
        for e,k in poly(b).items():
            u[e]=u.get(e,0)+k
            if not u[e]:del u[e]
        return u
    __radd__=__add__
    def __neg__(a):return F({e:-k for e,k in a.items()})
    def __sub__(a,b):return a+(-poly(b))
    def __mul__(a,b):
        return sum((F({tuple(i+j for i,j in zip(t,s)):k*l}) for t,k in a.items() for s,l in poly(b).items()),F())
    __rmul__=__mul__
    def __pow__(a,n):
        r=poly(1)
        for _ in range(n):r=r*a
        return r

def poly(x):return x if isinstance(x,F) else F({(0,)*7:x} if x else {})

def demonstrate(linear=58):
    t=json.loads((Path(__file__).resolve().parent/'evidence/native/I_2_sym_4.json').read_bytes());v=t['variants']['A']
    assert hashlib.sha256(gzip.decompress(base64.b64decode(v['bytecode']))).hexdigest()=='e90822757ea87d5cd4047281439e13acf4bfeb0b0866da04dc7c5ab1a0a659e7'
    assert v['acir'].strip().splitlines()==['Compiled ACIR for main:','func 0','private parameters: []','public parameters: [w0]','return values: [w1]','ASSERT w2 = w0*w0','ASSERT w0 = w2*w2','ASSERT w3 = w2*w2 + 2*w2 + 1','ASSERT w4 = w3*w3','ASSERT w5 = w2*w2 - 2*w2 + 1','ASSERT w6 = w5*w5','ASSERT w1 = w4*w4 + w6*w6']
    x,y,z,a,b,c,d=[F({tuple(int(i==j) for i in range(7)):1}) for j in range(7)]
    U=(z+1)**2;V=(z-1)**2
    E1,E2,E3,E4,E5,E6,E7=z-x*x,z*z-x,a-U,b-a*a,c-V,d-c*c,y-b*b-d*d
    h=2+linear*x+140*x*x+56*x**3;f=U**4+V**4
    M=z**4-z;A=2*z+56*z*z+2*z**4-56*x;Q=58+56*z+140*z*z+140*x+56*x*z*z+56*x*x
    assert M==(z*z+x)*E2-E1
    lift=E7+(b+U**2)*(E4+(a+U)*E3)+(d+V**2)*(E6+(c+V)*E5)
    assert y-f==lift
    rhs=lift-A*E1+(Q+(z*z+x)*A)*E2
    if y-h!=rhs:raise ValueError('polynomial identity failed')
    assert f-h==A*M+Q*E2
    return dict(example=t['id'],original_identity=True,reduced_identity=True,formal_ring='Z[x,y,z,a,b,c,d]',output='2+58*x+140*x^2+56*x^3',constraints=7,nonzero_residual_terms=len(y-h-rhs))
if __name__=='__main__':print(json.dumps(demonstrate(),indent=2))
