"""R2: replay only in disposable copy; alternative degree and node checks. Stdlib 3.10+."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from itertools import combinations, permutations, product
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json, os, subprocess, sys
if not __debug__: raise RuntimeError('assertions required')
PIN='fe464ab99465972d8074213be9c1095c7a3fcdd4beabbc276dac8f15161ae243'

def field(q):
    global F,add,mul,neg
    F=range(q)
    if q==4:
        # nonzero elements 1, alpha, alpha^2 have consecutive codes
        plus=lambda a,b:a^b
        times=lambda a,b:1+(a+b-2)%3 if a*b else 0
    elif q==9:
        plus=lambda a,b:(a%3+b%3)%3+3*((a//3+b//3)%3)
        times=lambda a,b:(a%3*(b%3)-a//3*(b//3))%3+3*((a%3*(b//3)+a//3*(b%3))%3)
    else:
        plus=lambda a,b:(a+b)%q
        times=lambda a,b:a*b%q
    add=[[plus(a,b) for b in F] for a in F];mul=[[times(a,b) for b in F] for a in F]
    neg=[next(k for k in F if not add[k][a]) for a in F]
    for a,b,c in product(F,repeat=3):
        assert mul[a][add[b][c]]==add[mul[a][b]][mul[a][c]]
        assert mul[a][mul[b][c]]==mul[mul[a][b]][c] and mul[a][b]==mul[b][a]

def trim(a):
    a=list(a)
    while a and not a[-1]: a.pop()
    return tuple(a)

def deg(a):return len(trim(a))-1

def ev(a,z):
    y=0
    for c in a[::-1]: y=add[mul[y][z]][c]
    return y

def ax(a,b,s=1):
    c=list(a)+[0]*max(0,len(b)-len(a))
    for i,v in enumerate(b):c[i]=add[c[i]][mul[s][v]]
    return trim(c)

def prod(a,b):
    c=()
    for v in a[::-1]:c=ax((0,)+c,b,v)
    return trim(c)

def rem(a,M):
    a=trim(a)
    while len(a)>=len(M): a=ax(a,(0,)*(len(a)-len(M))+M,neg[a[-1]])
    return a

def composemod(h,P,M):
    v=()
    for c in h[::-1]:v=rem(ax(prod(v,P),(c,)),M)
    return v

def roots(S):
    a=(1,)
    for s in S:a=prod(a,(neg[s],1))
    return a

def heights(P,M,kmax):
    # Cost from remainders of P^j (not from the multiplier of M).
    vals=[0]; v=rem((1,),M);peak=0
    for k in range(1,kmax+1):
        peak=max(peak,deg(v)-(k-1))
        vals.append(k if len(M)==1 else deg(P)+k-1+peak)
        v=rem(prod(v,P),M)
    return vals

def c_check(q,section):
    polys=[(i,j,1) for i,j in product(F,repeat=2)] if q==4 else [(0,2,0,1)]
    expected={(P,S) for P in polys for k in range(q+1) for S in combinations(F,k)}
    rows={(tuple(a['p']),tuple(a['support'])):a for a in section['rows']}
    assert len(rows)==len(section['rows']) and set(rows)==expected
    total=Counter(); ties=Counter(); extra=Counter(); allhist=Counter(); diffs=Counter()
    for (P,S),a in rows.items():
        X=tuple(sorted({ev(P,z) for z in S}));r=len(X);M=roots(S);B=roots(X);n=len(S)
        assert tuple(a['m'])==M and tuple(a['b'])==B
        H=heights(P,M,r+2); cap=deg(P)*(r+2)
        assert H[r]==a['L'] and a['cap']==cap
        # All degree < r input polynomials, no interpolation or linear solver.
        table={tuple(ev(h,ev(P,z)) for z in S):trim(h) for h in product(F,repeat=r)}
        assert len(table)==q**r
        hist=Counter();bad=0;c=Counter(supports=1,systems=cap+1)
        for f in product(F,repeat=3):
            y=tuple(ev(f,z) for z in S);h=table.get(y)
            if h is None:
                bad+=1
                assert any(ev(P,z)==ev(P,t) and ev(f,z)!=ev(f,t) for z,t in combinations(S,2))
                continue
            D=max(0,deg(f),H[max(0,deg(h))]);hist[str(D)]+=1;allhist[D]+=1
            if D>max(0,deg(f)):extra[f'{n},{r}']+=1
            if n>r and r>1:diffs['nontrivial_yes']+=1;diffs['nonconstant_image']+=int(deg(h)>0)
            for t in range(3):
                count=(q-1)*q**t
                c[f'alt_deg_{t}']+=count
                assert H[r+t]==H[r]+t and max(D,H[r+t])<=cap
                if H[r+t]<=D:
                    c['ties']+=count;ties[f'{n},{r}']+=count
        yes=sum(hist.values()); assert yes+bad==q**3 and hist==a['D0_hist']
        w=a['negative_example'];assert bool(w)==bool(bad)
        if bad:
            z,t=w['pair'];assert z<t and {z,t}<=set(S) and ev(P,z)==ev(P,t)==w['x']
            assert [ev(w['f'],j) for j in (z,t)]==w['values'] and len(set(w['values']))==2
        c.update(cases=q**3,yes=yes,no=bad,empty=yes if not S else 0,fixed_checks=yes*(cap+1),
                 free_yes_checks=yes*(cap+1),free_no_checks=bad*(cap+1),alt_checks=yes*(cap+1)*(q**3-1))
        assert c==Counter(a['counts']); total.update(c)
    assert total==Counter(section['totals'])
    return dict(totals=total,ties_by_n_r=ties,D_above_d_by_n_r=extra,hist=allhist,other=diffs,
                alternatives=sum(total[f'alt_deg_{t}'] for t in range(3)),max_cap=max(a['cap'] for a in rows.values()))

def determinant(A):
    s=0
    for pi in permutations(range(len(A))):
        t=neg[1] if sum(i>j for i,j in combinations(pi,2))%2 else 1
        for row,j in zip(A,pi):t=mul[t][row[j]]
        s=add[s][t]
    return s

def mono(x,e):
    t=1
    for v,k in zip(x,e):
        for _ in range(k):t=mul[t][v]
    return t

def p_check(q,section):
    total=Counter();rows={(tuple(a['state']),a['degree']):a for a in section['rows']}
    assert len(rows)==len(section['rows']) and set(rows)=={(s,d) for s in product((-1,0,1),repeat=3) if max(s)>=0 for d in range(3)}
    assert (section['origin_joint'],section['origin_product'])==(q,q**3)
    for (s,d),a in rows.items():
        active=[i for i,v in enumerate(s) if v>=0]; k=len(active);pairs=k*(k-1)//2;triple=int(k==3)
        # In coordinates x1=y1-y3,x2=y2-y3,u=y3, supports are coordinate spaces.
        ids=[e for e in product(range(d+1),repeat=3) if sum(e)<=d]
        E=sum(any(e[i]==0 for i in active) for e in ids)
        L=sum(1 for i in active for e in ids if s[i] or not e[2])
        joint=[e for e in ids if any((i==2 or e[i]==0) and (s[i] or not e[2]) for i in active)]
        hidden=[e for e in joint if e[2]]; rank=len(hidden); N=L-E
        assert a['local']==dict(columns=L,rank=N,E=E)
        A=[]
        for b,c in a['joint']['selected']:
            assert b[1]==c[1] and b!=c
            for i,x,u in (b,c):assert i in active and not x[i] and u in F and (s[i] or not u) and all(t in F for t in x)
            A.append([add[mono(b[1][:2]+[b[2]],e)][neg[mono(c[1][:2]+[c[2]],e)]] for e in hidden])
        assert len(A)==rank and determinant(A)
        assert a['joint']==dict(rank=rank,eval_rank=len(joint),kernel=len(ids)-rank,columns=len(ids),useful=len(joint)-rank,selected=a['joint']['selected'])
        nums=dict(values=sum(q**(2+s[i]) for i in active),inputs=k*q*q-pairs*q+triple,
                  within=s.count(1)*q**3*(q-1)//2,between=sum(q**(1+s[i]+s[j]) for i,j in combinations(active,2)),
                  pair_intersection_points=pairs*q,triple_points=triple,edges=N)
        assert all(a[t]==v for t,v in nums.items());total.update(nums)
        total.update(cases=1,joint_basis=rank,all_free=int(0 not in s),strict_saving=int(rank<N),joint_nonzero=int(rank>0),local_nonzero=int(N>0))
    assert total==Counter(section['totals']);return dict(totals=total,pairs=total['within']+total['between'])

def validate_identity(P,M,f,h,A,Q,p):
    # separate integer coefficient convolution, reduction only at end
    c=Counter();
    for j,y in enumerate(f):c[0,j]+=y
    for i,y in enumerate(h):c[i,0]-=y
    for (i,j),v in A.items():
        for t,a in enumerate(M):c[i,j+t]-=v*a
    for (i,j),v in Q.items():
        c[i+1,j]+=v
        for t,a in enumerate(P):c[i,j+t]-=v*a
    assert all(v%p==0 for v in c.values())
    return max([0]+[sum(k)+deg(P) for k in Q]+[sum(k)+deg(M) for k in A])

def constructors(ex):
    from importlib import import_module
    sys.path.insert(0,str(ex));C=import_module('construct');CM=import_module('cert_min')
    assert all(Path(mod.__file__).resolve().parent==ex for mod in (C,CM))
    stats=defaultdict(Counter)
    for p,m,d in [(2,2,3),(2,3,3),(3,2,3),(3,3,2),(3,4,1),(2,2,4),(2,3,4)]:
        field(p);other=d==4; a=stats['formal_extra' if other else 'development']
        Ms=([co+(1,) for n in range(5) for co in product(F,repeat=n)] if other else
            [roots(S) for n in range(p+1) for S in combinations(F,n)])
        for t,M in product(product(F,repeat=m),Ms):
            P=t+(1,);engine=C.Engine(list(P),list(M),p);a['producers']+=1
            r=deg(engine.B);assert not composemod(engine.B,P,M)
            table={composemod(h,P,M):trim(h) for h in product(F,repeat=r)}
            assert len(table)==p**r
            H=heights(P,M,r);S=[z for z in F if not ev(M,z)];split=len(S)==deg(M)
            for f in product(F,repeat=d+1):
                h=table.get(rem(f,M)); res=engine.prove(list(trim(f)));a['queries']+=1
                assert (res is None)==(h is None)
                U=all(ev(P,z)!=ev(P,t) or ev(f,z)==ev(f,t) for z,t in combinations(S,2))
                if split:assert U==(h is not None)
                if res is None:
                    a['no']+=1;a['no_but_U']+=int(U);continue
                a['yes']+=1;assert U
                h1,A,Q,cost=res;assert tuple(h1)==h
                assert cost==validate_identity(P,M,f,h,A,Q,p)==max(0,deg(f),H[max(0,deg(h))])
    field(5); P=(0,0,0,1);M=(0,2,2,1);f=(0,0,1);h,A,Q,D=C.Engine(list(P),list(M),5).prove(list(f))
    assert D==validate_identity(P,M,f,h,A,Q,5)==heights(P,M,2)[2]==5 and h==[0,0,1]
    example=D
    # Actual padded plus-loop lengths in divide, not elapsed time.
    counts={};old=CM.plus
    for k in (8,16,32,64,128):
        sizes=[]
        def traced(a,b,p,c=1):sizes.append(len(b));return old(a,b,p,c)
        CM.plus=traced
        try:
            e=C.Engine([0,0,1],[4,1],5);sizes.clear();assert e.lookup([0]*k+[1])==[1]
            counts[k]=sum(sizes[:k]);assert counts[k]==k*(k+3)//2
        finally:CM.plus=old
    e=C.Engine([0,0,1],[0,1],5)
    try:e.prove([0,-1])
    except ValueError as exc:encoding=str(exc)
    else:raise AssertionError('unexpected acceptance')
    assert e.prove([0,4])[3]==1
    # Compare the degree-by-k argument against the bundled coefficient oracle
    # for selected formal M, including a repeated root and an irreducible factor.
    probes=[]
    for p,P,M,f in [(2,(0,0,1),(0,0,1),(0,0,1)),(2,(1,1,0,1),(1,1,1),(0,1)),
                     (2,(0,0,1),(1,),()),(5,(0,0,1),(0,4,0,1),(0,0,0,0,1))]:
        field(p);e=C.Engine(list(P),list(M),p); h,A,Q,D=e.prove(list(f));r=deg(e.B)
        H=heights(P,M,r+3);tests=ties=0;cache={}
        def contains(d,free,h1):
            if (d,free) not in cache:cache[d,free]=CM.coefficient_basis(P,M,p,d,free)
            return cache[d,free](f,h1)
        assert D==max(0,deg(f),H[max(0,deg(h))]) and contains(D,True,()) and (not D or not contains(D-1,True,()))
        for ell in product(F,repeat=4):
            h1=ax(h,prod(e.B,ell));cost=max(0,deg(f),H[max(0,deg(h1))])
            assert contains(cost,False,h1) and (not cost or not contains(cost-1,False,h1))
            if any(ell):
                assert cost==max(D,H[r]+deg(ell));tests+=1;ties+=int(cost==D)
        probes.append(dict(p=p,P=P,M=M,f=f,h=h,B=e.B,D0=D,L=H[r],nonzero=tests,ties=ties))
    assert C.Engine([0,0,1],[0,0,1],2).prove([0,1]) is None
    assert validate_identity((0,0,1),(0,4,0,1),(0,0,0,0,1),(0,1),{(0,1):1},{(0,0):1},5)==4
    assert validate_identity((0,0,1),(0,4,0,1),(0,0,0,0,1),(0,0,1),{},{(0,2):1,(1,0):1},5)==4
    return dict(cases=dict(stats),loop_counts=counts,negative_encoding=encoding,example=example,probes=probes)

def nine():
    field(9);P=(0,2,0,1);S=[3*a+b for a in range(3) for b in (0,1)]
    M=roots(S);f=(0,2,0,0,1);h=(0,2,2);assert ax(f,ax(prod(P,P),P))==M
    assert all(ev(P,z)==z-z%3 and ev(f,z)==ev(h,ev(P,z)) for z in S)
    # image cardinality of differences by adding each next monomial column
    span={(0,0,0)};degrees=[]; ranks=[]
    for j in range(9):
        u=(0,)*j+(1,); col=[add[ev(u,z+1)][neg[ev(u,z)]] for z in (0,3,6)]
        new={tuple(add[x][mul[t][y]] for x,y in zip(v,col)) for v in span for t in F}
        if len(new)==len(span):degrees.append(j)
        span=new;ranks.append(next(i for i in range(4) if 9**i==len(span)))
    delta=[min(j for j in degrees if j%3==i) for i in range(3)]
    return dict(delta=delta,ranks=ranks,D=heights(P,M,2)[2])

def main():
    folder=Path(__file__).resolve().parent; arc=folder/'R2-input.zip';assert sha256(arc.read_bytes()).hexdigest()==PIN
    out: dict = dict(pin=PIN,python=sys.version.split()[0]);sys.dont_write_bytecode=True
    with TemporaryDirectory(dir=folder,prefix='R2_tmp_') as temp, ZipFile(arc) as z:
        path=Path(temp);names=z.namelist();assert len(names)==len(set(names))==33
        assert all(not Path(n).is_absolute() and '..' not in Path(n).parts for n in names)
        z.extractall(path);assert all((path/n).read_bytes()==z.read(n) for n in names)
        env={k:v for k,v in os.environ.items() if k not in ('PYTHONPATH','PYTHONOPTIMIZE')}
        def rerun(name):
            dest='evidence/'+name+'.json';ref=z.read(dest);program='experiments/'+name+'.py'
            if name=='control':
                (path/dest).unlink()
                ro=subprocess.run([sys.executable,'-B','-O',program],env=env,cwd=path,capture_output=True)
                assert ro.returncode==1 and not (path/dest).exists()
            res=subprocess.run([sys.executable,'-B',program],env=env,cwd=path,capture_output=True,check=True)
            got=(path/dest).read_bytes() if name=='control' else res.stdout
            assert json.loads(got)==json.loads(ref)
            return name,dict(sha256=sha256(got).hexdigest(),identical_bytes=ref==got)
        with ThreadPoolExecutor(4) as pool:out['replay']=dict(pool.map(rerun,['control','construct','cert_min','patches']))
        ctrl=json.loads(z.read('evidence/control.json'))
        assert all(sha256(z.read(k)).hexdigest()==v for k,v in ctrl['texts'].items())
        assert sha256(z.read('experiments/control.py')).hexdigest()==ctrl['source']
        for q in (4,5):
            field(q);sections=ctrl['fields'][str(q)];out[str(q)]={'C':c_check(q,sections['C']),'P':p_check(q,sections['P'])}
        out['F9']=nine();out['constructor']=constructors(path/'experiments')
    assert not path.exists();print(json.dumps(out,sort_keys=True,indent=2))
if __name__=='__main__':main()