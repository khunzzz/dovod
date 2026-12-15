"""Offline checks using only abstract finite-field values and archived aggregate data."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
from itertools import combinations, product
import json
from math import comb, prod
from pathlib import Path
from zipfile import ZipFile

PIN = 'facdd25cd4a9ab1cac7a018e917827b71e72cac7a22821d91c4b75b71e1be624'


def main():
    if not __debug__:
        raise RuntimeError('Do not disable assertions')
    assert extension_checks() == [(9, 3, 10), (10, 2, 11), (19, 1, 12)]
    assert proof_checks() == (36, 18)
    assert fixed_H() == [5] * 9
    assert plane_counts() == (1001432, 4)
    print('OK')


# a + b*i is stored as a+3*b, i^2=-1 over F3. No reduction modulo 9.
K = range(9)
plus = [[(a%3+c%3)%3 + 3*((a//3+c//3)%3) for c in K] for a in K]
times = [[(a%3*(c%3)-a//3*(c//3))%3 + 3*((a%3*(c//3)+a//3*(c%3))%3)
          for c in K] for a in K]
inv = {a: times[a].index(1) for a in K if a}


def add(*args):
    v = 0
    for a in args:
        v = plus[v][a]
    return v


def mul(*args):
    v = 1
    for a in args:
        v = times[v][a]
    return v


def sub(a, b):
    return plus[a][times[2][b]]


def rank(matrix):
    # Eliminate by the leftmost nonzero entry, keeping unit pivots.
    piv = {}
    for row in matrix:
        for col in range(len(row)):
            a = row[col]
            if not a:
                continue
            if col not in piv:
                piv[col] = [times[inv[a]][x] for x in row]
                break
            row = [sub(x, times[a][y]) for x, y in zip(row, piv[col])]
    return len(piv)


def general_row(z, u, y, L, H, values):
    S = sub(u, add(*(mul(a,b) for a,b in zip(L,z))))
    return [sub(y,H(z,u)), S, mul(u,S), mul(y,S), *(mul(t,S) for t in z), *values]


def extension_checks():
    assert mul(3,3) == 2 and all(mul(x,inv[x]) == 1 for x in inv)
    pts = list(product(K, repeat=3))
    origin = pts[0]
    axis = [(1,0,0),(0,1,0),(0,0,1)]
    results = []
    for e in (9,10,19):
        R = {}
        for z in pts:
            x,y,w = z
            D = sub(1, mul(*([w]*8)))
            M = mul(D, sub(1, mul(*([y]*8))))
            R[z] = {9: (mul(D,x),mul(D,y),w),
                    10: (mul(D,x),mul(D,y),mul(D,x,x)),
                    19: (mul(M,x),mul(M,x,x),mul(M,x,x,x))}[e]
        support = [z for z in pts if any(R[z])]
        assert rank(R.values()) == 3
        # A matching lower witness and a separate upper bound by the support.
        both = []
        for z in support:
            trial = both + [z]
            if rank(trial) == rank(R[t] for t in trial) == len(trial):
                both = trial
        s = len(both)
        assert s == rank(support)  # greedy is not claimed to work in general
        B = both.copy()
        C = both.copy()
        for z in axis:
            if rank(B+[z]) > len(B):
                B.append(z)
        for z in support:
            if rank(R[v] for v in C+[z]) > len(C):
                C.append(z)
        assert len(B) == len(C) == 3
        nodes = [(origin,0,1),(origin,1,0),(origin,2,0),(origin,1,1)]
        nodes += [(z,u,0) for z in B for u in (0,1)] + [(z,0,0) for z in C[s:]]
        assert len(nodes) == len(set(nodes)) == 13-s
        # Count reduced monomials independently by full exponent enumeration.
        cap = [sum(1 <= sum(a) <= e-8*(3-h) for a in product(K,repeat=h)) for h in range(4)]
        assert min(h+max(0,3-c) for h,c in enumerate(cap)) == s
        checks = 0
        for L in pts:
            def nonlinear(z,u):
                return add(mul(3,u,u),mul(z[1],z[1]),mul(z[0],z[2]),mul(L[2],z[0]),mul(u,z[2]))
            for H in (lambda z,u: 0, nonlinear):
                assert rank(general_row(z,u,y,L,H,R[z]) for z,u,y in nodes) == 10
                checks += 1
        print('F9 d=r=3 e=%d support=%d s=%d capacity=%s m=%d full-rank=%d' %
              (e,len(support),s,cap,len(nodes),checks))
        results.append((e,s,len(nodes)))
    return results


def proof_checks():
    nodes = [(0,0,1,0),(0,0,2,0),(0,0,0,1),(0,0,1,1),
             (0,2,0,0),(0,2,1,0),(1,0,0,0),(1,0,1,0)]
    ranks = caught = 0
    for a, family in product(K,'AB'):
        rows = []
        for x,t,u,y in nodes:
            assert not mul(x,t)
            S = sub(u,add(x,mul(a,t)))
            T = add(y,mul(2,u,u),mul(2,a,x,t),mul(a,a,t) if family == 'A' else 0)
            R = sub(mul(t,t), t if family == 'A' else mul(x,x))
            rows.append((R,T,S,mul(x,S),mul(t,S),mul(u,S),mul(y,S),mul(x,x)))
        for n in (7,8):
            assert rank(v[:n] for v in rows[:n]) == n
            ranks += 1
        assert [add(v[3],v[7]) for v in rows] == [0]*7+[1]
        caught += 1
    print('F9 A/B ranks 7,8:',ranks,'; xS+x^2 missed at 7, caught at 8:',caught)
    return ranks,caught


def fixed_H():
    nodes = [(0,1,0),(0,2,0),(0,1,1),(1,0,1),(1,1,1)]
    found = [rank(general_row((z,),u,y,(a,),lambda z,u: 0,()) for z,u,y in nodes) for a in K]
    print('F9 d=1 r=0 H=0, ranks at 5 points for all L:', found)
    return found


def plane_counts():
    data = (Path(__file__).resolve().parent.parent/'math-input.zip').read_bytes()
    assert sha256(data).hexdigest() == PIN
    print('ZIP SHA-256', PIN)
    with ZipFile(BytesIO(data)) as z:
        deg, uni, nodes, bundle = [json.loads(z.read(k+'.json')) for k in
                                  ('results/degree','results/uniform','results/nodes','inputs/bundle')]
    grid = list(product(range(3),repeat=2))
    lines = {frozenset([v,tuple(2*i%3 for i in v)]) for v in grid if any(v)}
    assert len(lines) == 4
    total = exceptions = 0
    for row in deg['rows']:
        e, r = row['degree'], row['rank']
        mon = [(i,j) for i,j in grid if 0 < i+j <= e]
        table = {(x,y): [pow(x,i,3)*pow(y,j,3)%3 for i,j in mon] for x,y in grid}
        n = rank(table.values())
        assert n == len(mon)
        count = prod(3**n-3**i for i in range(r)) // prod(3**r-3**i for i in range(r))
        bad = 0
        if r == 2:
            for line in lines:
                k = n-rank(table[v] for v in grid if v not in line)
                assert 0 <= k <= 2
                bad += int(k == 2)
        hist = Counter({str(r):count-bad})
        if bad:
            hist['1'] += bad
        assert row['spaces'] == count and row['profile'] == dict(hist)
        total += count
        exceptions += bad
        print('F3 e=%d r=%d n=%d subspaces=%d exceptions=%d' % (e,r,n,count,bad))
    assert total == deg['total'] and exceptions == deg['exceptions']
    print('F3 budgeted total:',total,'exceptions:',exceptions)
    runs = uni['experiments']
    for a in runs:
        assert a['N'] == 4+a['d']+a['r'] and a['m'] == len(a['points']) == a['N']+a['d']-a['s']
        assert a['pairs'] == a['p']**(2*a['d'])
    pairs = sum(a['pairs'] for a in runs)
    assert pairs == uni['combinations'] and comb(27,5) == uni['small']['subsets']
    print('uniform: rows, pairs, small subsets:',len(runs),pairs,comb(27,5))
    scales = {a['id']: a['scale'] for a in bundle['items']}
    assert len(scales) == len(bundle['items']) == nodes['unique_cases'] == len(nodes['cases'])
    assert scales == {a['id']: a['scale'] for a in nodes['cases']}
    for key,scale in scales.items():
        f,i = key.split('_')
        assert f in ('A','B') and scale == (1 if f=='A' else 1+int(i)**2)
    claims = bundle['claims']
    assert {row[4] for row in claims} == set(scales)
    assert Counter(row[0] for row in claims) == nodes['by_source'] and len(claims) == nodes['claims']
    P = max(int(row[0]) for row in nodes['math']['residues'])
    assert P%2 == 1
    print('metadata only: cases, claims, sources:',len(scales),len(claims),sorted(nodes['by_source'].items()))
    print('largest recorded modulus (odd, primality not tested):',P)
    return total,exceptions


if __name__ == '__main__':
    main()
