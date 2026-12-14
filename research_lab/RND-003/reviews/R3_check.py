"""R3: независимая проверка W над F2 и пересчёт строк снимка. Печатает JSON."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import json
if not __debug__: raise SystemExit('run without -O')
path = Path(__file__).with_name('R3-input.zip')
assert sha256(path.read_bytes()).hexdigest() == 'e35f349686c260c75c2fb7faf6d7df0a6687c834d487ea427a3ca766e385f798'
z = ZipFile(path)
assert sha256(z.read('FINAL_REPORT.md')).hexdigest() == '62510d69813867f1e92f9308845644ec893c564aa3cd7b1c0fba8ba69f5e2da4'
def ev(name): return json.loads(z.read('evidence/'+name+'.json'))
def sums(rows, keys): return {k:sum(row[k] for row in rows) for k in keys.split()}
report = {'construct':sums(ev('construct')['sweeps'],'queries yes no tamper_rejections'),
          'W_stored':sums(ev('weighted'),'cases feasible weight_tests profile_tests naive_worse'),
          'Q_stored':sums(ev('residual'),'Q_matches profile_matches'),
          'orbit':sums([r for r in ev('A_check').values() if 'cases' in r],'cases staircases errors')}
c, ties, planes = Counter(), Counter(), Counter()
for q, field in ev('control')['fields'].items():
    q=int(q); rows=field['C']['rows']; pp=field['P']['rows']
    assert len({(tuple(a['p']),tuple(a['support'])) for a in rows})==len(rows)==(16 if q==4 else 1)*2**q
    assert len({(tuple(a['state']),a['degree']) for a in pp})==len(pp)==78
    for a in rows:
        r=len(a['b'])-1; b=a['counts']; c.update(b)
        assert b['cases']==b['yes']+b['no']==q**3 and b['yes']==sum(a['D0_hist'].values())
        assert b['ties']==sum(v*(q-1)*q**t for d,v in a['D0_hist'].items() for t in range(3) if int(d)>=a['L']+t)
        if b['ties']: ties[r]+=b['ties']
    for a in pp:
        assert a['edges']==a['local']['columns']-a['local']['E']==a['local']['rank']
        planes.update(cases=1,strict=int(a['joint']['rank']<a['edges']))
report.update(C=sums([c],'cases yes no empty ties alt_checks'),alts=sum(c['alt_deg_'+str(t)] for t in range(3)),ties_by_r=ties,P=planes)

# Бит j + stride*i означает x^i z^j. В F2 сложение = XOR.
stride=128
def deg(a): return a.bit_length()-1
def bits(a):
    while a:
        yield deg(a); a ^= 1<<deg(a)
def rem(a,M):
    while deg(a)>=deg(M): a ^= M<<(deg(a)-deg(M))
    return a
def xor(rows):
    a=0
    for v in rows: a ^= v
    return a
def mul(a,b): return xor(a<<i for i in bits(b))
def wt(a,u,v): return max([0]+[u*(k//stride)+v*(k%stride) for k in bits(a)])

def oracle(P,M,u,v,limit,free):
    # Фильтрованное исключение: сдвиги обоих генераторов в порядке цены.
    assert limit//v + deg(P) + deg(M) < stride
    pool=[]; piv={}
    for g,pure in [(P^(1<<stride),False),(M,False)]+([(1,True)] if free else []):
        for i in range((limit-wt(g,u,v))//u+1):
            for j in range(1 if pure else (limit-wt(g,u,v)-u*i)//v+1):
                pool.append((wt(g,u,v)+u*i+v*j,g<<(i*stride+j)))
    for budget,a in sorted(pool):
        while a and deg(a) in piv: a ^= piv[deg(a)][0]
        if a: piv[deg(a)]=(a,budget)
    def first(a):
        ans=0
        while a:
            if deg(a) not in piv:return None
            b,budget=piv[deg(a)]; a ^= b; ans=max(ans,budget)
        return ans
    return first

def check(P,M,fs,W,out):
    m,n=deg(P),deg(M); V=[rem(1,M)]
    for _ in range(n+4): V.append(rem(mul(V[-1],P),M))
    value=lambda h:xor(V[i] for i in bits(h))
    B=next(h for h in range(1,2**(n+1)) if not value(h)); r=deg(B)
    canon={value(h):h for h in range(1<<r)}
    assert len(canon)==1<<r and set(canon)=={value(h) for h in range(1<<n)}
    good={f:canon[rem(f,M)] for f in fs if rem(f,M) in canon}
    out.update(cases=len(fs),yes=len(good),no=len(fs)-len(good))
    cert=[]
    for f,h0 in good.items():
        for ell in range(8):
            h=h0^mul(B,ell); F=f^xor(1<<(i*stride) for i in bits(h))
            Q=xor(V[j]<<((s-1-j)*stride) for s in bits(h) for j in range(s))
            GQ=mul(Q,P^(1<<stride)); MA=F^GQ
            assert all(not rem((MA>>(i*stride))% (1<<stride),M) for i in range(deg(MA)//stride+1))
            cert.append((f,h0,h,F,GQ,MA,ell))
    for u,v in W:
        limit=max([0]+[wt(a,u,v) for row in cert for a in row[4:6]])
        fixed,free=(oracle(P,M,u,v,limit,b) for b in (False,True))
        def J(k):
            if k<=0 or not n:return u*max(k,0)
            return max(u,m*v)+max(u*(k-1-j)+v*deg(V[j]) for j in range(k) if V[j])
        for f,h0,h,F,GQ,MA,ell in cert:
            D=max(0,v*deg(f),J(deg(h)))
            assert fixed(F)==D==max(wt(GQ,u,v),wt(MA,u,v))
            if ell:
                assert D==max(0,v*deg(f),J(deg(h0)),J(r)+u*deg(ell))
                out['alt']+=1
            else:
                assert free(f)==D; out['free']+=1
                if n==5: out[f'D_{u}_{v}']=D
    return r,V[:3],good
small=Counter(); extra=Counter()
for m,n,d in [(2,0,3),(2,1,3),(2,2,3),(2,3,3),(3,2,2)]:
    for P in range(2**m,2**(m+1)):
        for M in range(2**n,2**(n+1)):
            check(P,M,range(2**(d+1)),[(1,2),(1,1),(m,1),(m+1,1),(2*m+1,2)],small)
# M=z^5+z^3+1, P=z^3, f=z^4+z^3+z^2+1. Три активных члена J.
r,V,hs=check(8,41,[29],[(1,2),(1,1),(2,1),(3,1),(4,1)],extra)
assert (r,V,hs)==(5,[1,8,18],{29:8})
report.update(binary_W=small,extra=extra)
print(json.dumps(report,sort_keys=True,indent=2))