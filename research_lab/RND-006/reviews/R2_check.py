#!/usr/bin/env python3
"""RND-006 R2: independent finite arithmetic on pinned data only. Python 3.10+."""
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
from io import BytesIO
from itertools import product, permutations
import json
from math import comb, factorial, gcd, isqrt, lcm, prod
from pathlib import Path
from zipfile import ZipFile

if not __debug__:
    raise RuntimeError('Assertions must be enabled')
PIN = 'e69fe2c11e951c0313e6032a25232d91ee3f2dea47ee2d5b2a3caed72fcb40aa'
FIELDS = (101, 65537)
LAWS = ('line', 'square', 'sum')
SHAPES = ('path', 'star', 'blocks')
PROFILES = [(1,1,1,1,2), (1,1,1,2,3), (1,1,2,2,3), (1,1,1,1,1,2),
            (1,1,1,2,2,3), (1,1,2,2,3,4)]


def unique(pairs):
    d = dict(pairs)
    assert len(d) == len(pairs)
    return d


def prime(k):
    return k >= 2 and all(k % i for i in range(2, isqrt(k)+1))


def digest(x):
    return sha256(json.dumps(x, separators=(',', ':')).encode()).hexdigest()


def polynomial(row, n, p):
    assert row and all(1 <= len(term) <= 3 and all(type(x) is int for x in term)
                       and 0 < term[0] < p and all(0 <= i < n for i in term[1:])
                       and term[1:] == sorted(term[1:]) for term in row)
    return unique([(tuple(m), c) for c, *m in row])


def value(f, x):
    return sum(c * prod(x[i] for i in m) for m, c in f.items())


def mul(a, b, p):
    c = Counter()
    for s, x in a.items():
        for t, y in b.items():
            c[tuple(sorted(s+t))] += x*y
    return {k: v % p for k, v in c.items() if v % p}


def clean(a, p):
    return {k:v % p for k,v in a.items() if v % p}


def recover(eq, n, p):
    # Recover affine forms from pivot coefficients, not from the labels.
    assert prime(p) and p > 2*n and len(eq) in (n, n+1)
    fs = [polynomial(row, n, p) for row in eq]
    linear = max(map(len, fs[0])) == 1
    forms, rhs, par = [], [], []
    for i, row in enumerate(fs[:n]):
        if linear:
            u = dict(row)
            u[()] = (row.get((), 0)+1) % p
            d = 1
            expanded = dict(u)
        else:
            u = {m[:-1]: c*pow(2,-1,p) % p for m,c in row.items() if m and m[-1] == i}
            assert row[i,i] == 1
            u[i,] = 1
            expanded = mul(u,u,p)
            d = (expanded.get((),0) - row.get((),0)) % p
        assert u[i,] == 1 and all(len(m) <= 1 for m in u)
        parents = [j for (j,) in (m for m in u if m) if j != i]
        assert len(parents) <= 1 and all(j < i for j in parents)
        par.append(parents[0] if parents else None)
        expanded[()] = expanded.get((),0)-d
        assert clean(expanded,p) == row
        forms.append(u)
        rhs.append(d)
    if len(fs) == n:
        assert not linear and rhs[:-1] == [1]*(n-1) and rhs[-1] != 0
        return fs, forms, par, rhs, None, None, 'square'
    assert rhs == [1]*n
    rest = Counter(fs[-1])
    w = [0]*n
    for i in reversed(range(n)):
        w[i] = rest[i,] % p
        rest.subtract({m:c*w[i] for m,c in forms[i].items()})
    target = -rest[()] % p
    rest[()] += target
    assert not clean(rest,p) and min(w)>0 and 2*sum(w)<p
    law = 'line' if linear else 'sum' if w == [1]*n else 'weighted'
    assert (law != 'line' and target in (0,1)) or (law == 'line' and w == [1]*n and target in (n-1,n))
    return fs, forms, par, rhs, w, target, law


def topology(shape,n):
    return [None]+[{'path':i-1,'tree':(i-1)//2,'star':0,'blocks':i-1 if i%2 else None}[shape]
                   for i in range(1,n)]


def systems(data):
    tasks = data('data/tasks.json')
    hold, struct = tasks['hold'], tasks['structure']
    assert len(hold)==24 and len(struct)==216
    squares = {p: {i*i%p for i in range(p)} for p in FIELDS}
    results, witnesses, paired, semantics, weighted = {}, {}, defaultdict(dict), Counter(), {}
    raw = []
    for t in hold+struct:
        p,n,eq = t['p'],t['n'],t['eq']
        raw.append({k:t[k] for k in ('p','n','eq')})
        fs,u,par,rhs,w,T,law = recover(eq,n,p)
        assert p in FIELDS and n in (5,6)
        if law == 'square':
            assert rhs[-1]==1 or rhs[-1] not in squares[p]
        # Exhaust all admissible pivot choices; substitute EVERY surviving x in the input.
        solutions = []
        choices = [(1,) if law=='line' else (1,-1) if d==1 else () for d in rhs]
        for signs in product(*choices):
            x = [0]*n
            for i, f in enumerate(u):
                x[i] = (signs[i]-value(f,x)) % p
            assert all(not value(f,x)%p for f in fs[:n])
            ok = all(not value(f,x)%p for f in fs)
            assert ok == (T is None or sum(a*b for a,b in zip(w,signs)) == T)
            if ok:
                solutions.append(tuple(x))
        count = len(solutions)
        assert len(set(solutions)) == count
        shape, seed, key = t['shape'],t['seed'],t['id']
        assert par == topology(shape,n) == t['par'] and law == t['law']
        assert rhs == t['rhs'] and T == t['target'] and w == t.get('w',None if T is None else [1]*n)
        assert all(f.get((),0)==t['b'][i] and (j is None or f[j,]==t['a'][i])
                   for i,(j,f) in enumerate(zip(par,u)))
        assert all(0<a<p for a in t['a'])
        sizes = [len(f) for f in fs]
        assert sizes == [((2 if j is None else 3) if law=='line' else (3 if j is None else 6))
                         for j in par] + ([] if T is None else [n+1])
        assert key not in results
        results[key] = dict(count=count,status='sat' if count else 'unsat',
                            witness=list(min(solutions)) if count else None,terms=sum(sizes))
        witnesses[key] = set(solutions)
        if law=='weighted':
            assert shape=='tree' and t in hold and tuple(w) in PROFILES
            assert seed==63101+1000*PROFILES.index(tuple(w))
            assert key==f"W.{p}.{'-'.join(map(str,w))}.{seed}.{int(bool(count))}"
            assert bool(count) == (sum(w)%2 == T)
            if not count:
                weighted[key] = (w,T,p)
        else:
            assert shape in SHAPES and t in struct and seed in (12341,22343,32347)
            assert key==f'{p}.{n}.{shape}.{law}.{seed}.{int(bool(count))}'
            semantics[p,n,law,tuple(rhs),T] += 1
            paired[p,n,law,seed,bool(count)][shape] = (count,sizes,[sorted(map(len,f)) for f in fs])
    assert len({digest(b) for b in raw}) == len(results) == 240
    assert len(semantics)==24 and set(semantics.values())=={9}
    assert len(paired)==72 and all(set(v)==set(SHAPES) and v['path']==v['star'] for v in paired.values())
    assert len(weighted)==12
    # First join with stored labels, only after determination from coefficient rows.
    truth = data('data/truth.json')
    assert truth.keys()==results.keys()
    for key, r in results.items():
        a = truth[key]
        assert type(a['count']) is int and (a['count'],a['status'])==(r['count'],r['status']),key
        x = a['witness']
        if r['count']:
            assert all(type(y) is int for y in x) and tuple(x) in witnesses[key],key
        else:
            assert x is None
    return results, weighted, raw[:len(hold)]


def small(data):
    groups, rows = defaultdict(list), {}
    grid = {(f'{p}.{n}.{shape}.{law}.0.{s}') for (p,n),shape,law,s in
            product([(5,2),(7,3),(11,4)],SHAPES+('tree',),LAWS,(0,1))}
    for a in data('evidence/brute-preliminary.json'):
        key = a['id']
        assert key in grid and key not in rows
        pp,nn,shape,law,_,flag = key.split('.')
        p,n = int(pp),int(nn)
        eq = json.loads(a['key'])
        # No pruning by expected signs, status, other instances or partial assignments.
        count = seen = 0
        for x in product(range(p),repeat=n):
            seen += 1
            if all(sum(term[0] * (1 if len(term)==1 else x[term[1]] if len(term)==2
                       else x[term[1]]*x[term[2]]) for term in row)%p==0 for row in eq):
                count += 1
        fs,_,par,rhs,w,T,derived = recover(eq,n,p)
        assert law==derived and par==topology(shape,n)
        assert law!='square' or rhs[-1]==1 or rhs[-1] not in {i*i%p for i in range(p)}
        predicted = {'line':1,'square':2**n,'sum':comb(n,n//2)}[law]*int(flag)
        assert seen==p**n==a['tuples'] and count==predicted==a['count']==a['expected'],key
        rows[key] = dict(count=count,tuples=seen)
        groups[p,n,digest(eq)].append(key)
    assert grid==rows.keys()
    return rows, [g for g in groups.values() if len(g)>1],len(groups)


def ordinary(data):
    rows = []
    for p in (5,7,11,13,17)+FIELDS:
        assert prime(p)
        for n in range(2,min(13,(p+1)//2)):
            T = 1-n%2
            r = (n-T)*pow(2,-1,p)%p
            ds = [(i-r)%p for i in range(n+1)]
            vals = [pow(i,-1,p) for i in ds]
            for _ in range(n):
                vals = [(y-x)%p for x,y in zip(vals,vals[1:])]
            v = vals[0]
            assert v and (v*prod(ds)-(-1)**n*factorial(n))%p==0
            rows.append(dict(n=n,p=p,T=T,r=r,inclusion=v,difference=v))
    assert rows==data('evidence/degree.json')
    return rows


def interpolate(w,T,p):
    # Expand point indicators in z. Keep repeated indices in formal products.
    A = Counter()
    n = len(w)
    L = {():sum(w)-T, **{(i,):-2*v for i,v in enumerate(w)}}
    for z in product((0,1),repeat=n):
        point = {():pow(value(L,z),-1,p)}
        for i,b in enumerate(z):
            point = mul(point,{(i,):1} if b else {():1,(i,):-1},p)
        A.update(point)
    A = clean(A,p)
    d = max(map(len,A))
    assert all((value(A,z)*value(L,z)-1)%p==0 for z in product((0,1),repeat=n))
    # If A_m z_m times l_i z_i contains z_i^2, cancel by -A_m l_i z_{m-i} (z_i^2-z_i).
    total = Counter(mul(A,L,p))
    for i in range(n):
        B = {tuple(j for j in m if j!=i):-a*L[i,] for m,a in A.items() if i in m}
        term = mul(B,{(i,i):1,(i,):-1},p)
        assert all(len(m)<=d+1 for m in term)
        total.update(term)
    assert clean(total,p)=={():1}
    return dict(degree=d+1,top=A.get(tuple(range(n)),0),coeffs=[[list(m),a] for m,a in sorted(A.items())])


def weighted_checks(data, targets):
    rows = {k:interpolate(*t) for k,t in targets.items()}
    ref = unique([(r['id'],r) for r in data('evidence/weighted-degree.json')])
    assert ref.keys()==rows.keys()
    for k,r in rows.items():
        assert dict(r,id=k)==ref[k],k
    return rows


def rational(w,c):
    # Recursively glue the two restrictions at u_last=+1 and -1.
    if not w:
        return [Fraction(1,c)]
    a,b = (rational(w[:-1],c+s*w[-1]) for s in (1,-1))
    return [(x+y)/2 for x,y in zip(a,b)]+[(x-y)/2 for x,y in zip(a,b)]


def factors(x):
    assert x>0
    out = []
    j = 2
    while j*j<=x:
        while x%j==0:
            out.append(j)
            x //= j
        j += 1
    if x>1:
        out.append(x)
    assert all(prime(j) for j in out)
    return out


def profiles(data):
    rows, extra = [], []
    for w in PROFILES+[(1,2,3,4,11)]:
        T = 1-sum(w)%2
        n = len(w)
        vals = [abs(sum(x*y for x,y in zip(w,u))-T) for u in product((-1,1),repeat=n)]
        assert min(vals)>0
        M,H = max(2,max(vals)),lcm(*vals)
        C = rational(w,-T)
        G = [0]*(n+1)
        for m,c in enumerate(C):
            assert -T*c+sum(v*C[m^(1<<i)] for i,v in enumerate(w)) == int(m==0)
            b = c*H*2**n
            assert b.denominator==1
            k = m.bit_count()
            G[k] = gcd(G[k],b.numerator)
        d = max(i for i,g in enumerate(G) if g)
        fac = factors(G[d])
        assert prod(fac)==G[d]
        exceptions, below = [], {}
        for p in sorted(set(fac)|{p for p in range(3,M+1) if prime(p)}|set(FIELDS)):
            if p==2:
                continue
            if any(v%p==0 for v in vals):
                assert p<=M
                below[str(p)] = 'sat'
                continue
            Dp = 1+max(i for i,g in enumerate(G) if g%p)
            assert interpolate(w,T,p)['degree']==Dp
            if p<=M:
                below[str(p)]=Dp
            elif Dp!=d+1:
                exceptions.append([p,Dp])
        rows.append(dict(weights=list(w),T=T,floor=M,lcm=H,gcd_by_degree=G,degree_Q=d+1,
                         top_primes=sorted(set(fac)),exceptions=exceptions,coefficients=list(map(str,C))))
        extra.append(dict(top_factors=fac,odd_primes_at_most_M=below))
    assert rows==data('evidence/exceptional.json')
    assert C[-1].numerator%71==0 and C[-1].denominator%71==34
    assert C[7].numerator*pow(C[7].denominator,-1,71)%71==62
    return [dict(a,**b) for a,b in zip(rows,extra)]


def work(data,packet):
    rows = data('data/schedule.json')
    assert [r['index'] for r in rows]==list(range(216))
    cells = defaultdict(list)
    orders = defaultdict(set)
    modes = ('direct','one','two')
    for r in rows:
        s,f,c,b = (r[k] for k in ('series','phase','cpus','block'))
        assert sorted(r['order'])==list(range(len(packet)))
        orders[s,b].add(tuple(r['order']))
        cells[s,f,c].append((b,r['position'],r['mode']))
    assert set(cells)==set(product(range(3),('warm','cold'),(1,2)))
    assert len(orders)==18 and all(len(v)==1 for v in orders.values())
    for v in cells.values():
        assert [(b,i) for b,i,_ in v]==list(product(range(6),range(3)))
        assert {tuple(z[2] for z in v[j:j+3]) for j in range(0,len(v),3)}==set(permutations(modes))
    a = data('data/struct_order.json')
    assert len(a)==3 and all(sorted(v)==list(range(216)) for v in a)
    b = data('data/algorithm_order.json')
    assert Counter(map(tuple,b))==Counter(product(range(216),('gb','split')))
    assert all(b[j][0]==b[j+1][0] and b[j][1]==('gb','split')[j//2%2] for j in range(0,len(b),2))
    return dict(packet_sha256=digest(packet),batches=len(rows),common_orders=len(orders),
                H1_H3_jobs=sum(len(r['order']) for r in rows),H4_jobs=sum(map(len,a)),H5_jobs=len(b))


def acceptance(r):
    assert len(r['systems']) == 240 and len(r['brute']) == 72
    assert len(r['profiles']) == 7 and r['profiles'][-1]['exceptions'] == [[71, 4]]
    assert len(r['weighted']) == 12 and len(r['ordinary']) == 41
    assert r['work']['H1_H3_jobs'] == 5184 and r['work']['H4_jobs'] == 648
    assert r['work']['H5_jobs'] == 432 and len(r['work']['packet_sha256']) == 64


def challenges(data, targets, packet):
    # Counterexamples to stronger statements, separate from the study grid.
    def direct(p,w,T):
        return sum(all((x*x-1)%p==0 for x in u) and
                   (sum(x*a for x,a in zip(u,w))-T)%p==0
                   for u in product(range(p),repeat=len(w)))
    tiny = [dict(p=p,w=w,T=T,count=direct(p,w,T),tuples=p**len(w))
            for p,w in [(13,[1,1,2]),(17,[1,2,3])] for T in (0,1)]
    assert [a['count'] for a in tiny]==[2,0,2,0]
    parity = direct(11,[1,3],0)
    wrap = direct(5,[1]*5,0)
    assert (parity,wrap)==(0,2)
    # Deliberately alter decoded copies, never archive data or members on disk.
    rejected = []
    def test(name, fn, change):
        def modified(k):
            value = data(k)
            if k==name:
                change(value)
            return value
        try:
            fn(modified)
        except AssertionError:
            rejected.append(name)
        else:
            raise AssertionError('missed change: '+name)
    test('data/tasks.json',systems,lambda d:d['hold'][0]['eq'][0][0].__setitem__(0,1))
    test('data/truth.json',systems,lambda d:next(iter(d.values())).update(count=999))
    test('evidence/brute-preliminary.json',small,lambda d:d.__setitem__(1,d[0]))
    test('evidence/exceptional.json',profiles,lambda d:d[-1].update(exceptions=[]))
    test('evidence/weighted-degree.json',lambda f:weighted_checks(f,targets),lambda d:d[0].update(degree=0))
    test('data/schedule.json',lambda f:work(f,packet),lambda d:d[0]['order'].reverse())
    return dict(weighted_small_u=tiny,matching_parity_11_1_3_T0=parity,
                wrap_5_n5_T0=wrap,rejected_in_memory_changes=rejected)


def main():
    buf = Path(__file__).resolve().with_name('R2-input.zip').read_bytes()
    assert sha256(buf).hexdigest()==PIN
    with ZipFile(BytesIO(buf)) as archive:
        assert len(archive.namelist())==len(set(archive.namelist()))==52
        archive.read('MISSION.md').decode('utf-8')
        assert archive.testzip() is None
        def data(name):
            return json.loads(archive.read(name),object_pairs_hook=unique)
        results, targets, packet = systems(data)
        rows, repeats, distinct = small(data)
        r = dict(sha256=PIN,members=len(archive.namelist()),systems=results,
                 status=Counter(v['status'] for v in results.values()),
                 brute=rows,duplicates=repeats,distinct_small=distinct,
                 brute_points=sum(v['tuples'] for v in rows.values()),
                 ordinary=ordinary(data),weighted=weighted_checks(data,targets),
                 profiles=profiles(data),work=work(data,packet),
                 challenges=challenges(data,targets,packet))
        acceptance(r)
        print(json.dumps(r,sort_keys=True,indent=2))


if __name__=='__main__':
    main()
