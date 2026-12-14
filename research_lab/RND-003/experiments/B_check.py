"""Самопроверка: прямое соединение конечных множеств и перебор коэффициентов."""
from itertools import product
from collections import Counter


def points(q, n):
    return product(range(q), repeat=n)


def direct(q, left, right):
    # Поля простые. Слева (x,h,a), справа (h,b); независимо проверяем все строки.
    A = {(x,h,a) for x,h,a in points(q,3) if any(
        all((u*x+v*h+w*a-c) % q == 0 for u,v,w,c in part) for part in left)}
    B = {(h,b) for h,b in points(q,2) if any(
        all((u*h+v*b-c) % q == 0 for u,v,c in part) for part in right)}
    return {(x,a,b) for x,h,a in A for k,b in B if h == k}


def check(q, left, right, degree):
    rows = direct(q, left, right)
    features = [(i,j) for i,j in points(q,2) if i+j <= degree]
    truth = set()
    for c in points(q,len(features)):
        seen = {}
        for x,a,b in sorted(rows):
            v = sum(t*a**i*b**j for t,(i,j) in zip(c,features)) % q
            if seen.setdefault(x,v) != v:
                break
        else:
            truth.add(c)
    # Порядок столбцов в возвращаемом базисе — лексикографический.
    basis, support, stats = synth(q, left, right, degree)
    assert support == {x for x,a,b in rows}
    generated = {tuple(sum(z*v[i] for z,v in zip(coeff,basis)) % q
                       for i in range(len(features))) for coeff in points(q,len(basis))}
    assert truth == generated and len(truth) == q**len(basis), (left,right,truth,generated)
    return stats


def gauss(q, rows, width, cols, stats):
    # Полная строка; включая нулевые множители. Последний столбец СЛАУ не ведущий.
    A = [[v % q for v in row] for row in rows]
    assert all(len(row) == width for row in A)
    piv = {}
    for j in range(cols):
        k = len(piv)
        u = next((i for i in range(k,len(A)) if A[i][j]),None)
        if u is None:
            continue
        A[k],A[u] = A[u],A[k]
        f = pow(A[k][j],-1,q)
        A[k] = [f*x % q for x in A[k]]
        stats['обр'] += 1
        stats['умн'] += width
        for i in range(len(A)):
            if i != k:
                t = A[i][j]
                A[i][:] = [(x-t*y) % q for x,y in zip(A[i],A[k])]
                stats['умн'] += width
                stats['выч'] += width
        piv[j] = A[k]
    if width > cols and any(r[-1] for r in A[len(piv):]):
        return None
    return piv


def lower(q, n, d):
    if not n:
        yield ()
    else:
        for a in range(min(q-1,d)+1):
            for v in lower(q,n-1,d-a):
                yield (a,)+v


def synth(q, left, right, degree):
    stats = Counter()
    parts, tests = [], []
    mon = list(lower(q,2,degree))
    def assign(P, indices, free, w):
        for i in indices:
            if i in P:
                w[i] = P[i][-1]
                for j in free:
                    w[i] = (w[i]-P[i][j]*w[j]) % q
                    stats['выч'] += 1
                    stats['умн'] += 1
    def value(part, x, u):
        P,F,T = part
        w = {3:x, **dict(zip(F,u))}
        assign(P,(1,2),F+T,w)
        vals = {(0,0):1}
        for i,j in mon[1:]:
            vals[i,j] = (vals[i-1,j]*w[1] if i else vals[i,j-1]*w[2]) % q
            stats['умн'] += 1
        return [vals[m] for m in mon]
    def add(a,b):
        tests.append([(v-w)%q for v,w in zip(a,b)])
        stats['выч'] += len(mon)
    def domain(part):
        return [] if 3 not in part[0] else [part[0][3][3:]]
    for L,R in product(left,right):
        E = [(v,w,0,u,c) for u,v,w,c in L]+[(u,0,v,0,c) for u,v,c in R]
        P = gauss(q,E,5,4,stats)  # h,a,b,x
        if P is None:
            continue
        F = [j for j in (1,2) if j not in P]
        T = [] if 3 in P else [3]
        part = (P,F,T)
        parts.append(part)
        for s in lower(q,len(T)+len(F),degree):
            u = s[len(T):]
            if any(u):
                w = dict(zip(T,s))
                assign(P,[3],T,w)
                add(value(part,w[3],u),value(part,w[3],[0]*len(F)))
                stats['внутри'] += 1
    for i,A in enumerate(parts):
        for B in parts[:i]:
            P = gauss(q,domain(A)+domain(B),2,1,stats)
            if P is None:
                continue
            T = [] if 0 in P else [0]
            for s in lower(q,len(T),degree):
                w = dict(zip(T,s))
                assign(P,[0],T,w)
                add(value(A,w[0],[0]*len(A[1])),value(B,w[0],[0]*len(B[1])))
                stats['стыки'] += 1
    K = gauss(q,tests,len(mon),len(mon),stats)
    basis = []
    for j in range(len(mon)):
        if j not in K:
            basis.append(tuple((-K[i][j])%q if i in K else int(i==j) for i in range(len(mon))))
            stats['выч'] += len(K)
    # Раскрытие области только для сравнения с оракулом, не в стоимости синтеза.
    support = {x for x in range(q) for P,F,T in parts if T or P[3][-1] == x}
    return basis,support,dict(stats)


def separations():
    # Две прямые как графики и всё произведение: одинаковые маргиналы.
    for p in (2,3,5):
        lines = [{(a,(a+b)%p) for a in range(p)} for b in range(p)]
        full = set(points(p,2))
        assert all({z[i] for z in S} == set(range(p)) for S in lines+[full] for i in (0,1))
        assert all(len({(a-b)%p for a,b in S})==1 for S in lines)
        assert len({(a-b)%p for a,b in full})==p
    # F4 = F2[w]/(w²+w+1); младший бит — константа.
    def square(z):
        a,b = z&1,z>>1
        return (a^b) | (b<<1)
    trace = [square(z)^z for z in range(4)]
    assert all(trace[z^1] == trace[z] for z in range(4)) and trace[2] != trace[0]
    S = {0,2}
    assert not {(x,(x+1)%5) for x in S if (x+1)%5 in S} and len(S)>1
    # Для всех A,B на битах (h,a), (h,b) сравнение точного и забытого соединений.
    pairs = list(points(2,2))
    rel = [{v for i,v in enumerate(pairs) if k>>i&1} for k in range(16)]
    dif = Counter()
    for A in rel:
        saturated = all((1-h,a) in A for h,a in A)
        equal = True
        for B in rel:
            E = {(a,b) for h,a in A for k,b in B if k == h}
            C = {(a,b) for h,a in A for k,b in B}
            assert E <= C
            equal &= E == C
            dif['пар'] += 1
            dif['различие поддержки пар'] += int(E != C)
            dif['различие D'] += int(bool(E)!=bool(C))
            dif['различие U суммы'] += int((len({a^b for a,b in E})<=1) != (len({a^b for a,b in C})<=1))
        assert equal == saturated
    print('След на F4:',trace,'; забывание h:',dict(dif))


if __name__ == '__main__':
    separations()
    # Связь a=h+x, b=h: обе проекции полны, a-b однозначно.
    print('Диагональный сдвиг:', check(3,[[(1,1,-1,0)]],[[(1,-1,0)]],2))
    totals = Counter()
    for a in points(2,4):
        for b in points(2,3):
            for d in range(3):
                check(2,[[a]],[[b]],d)
                totals['одна пара частей'] += 1
    for i,j,k,l in points(3,4):
        # Разные носители по x, возможны совпадения и пустые части.
        left = [[(1,0,0,i),(0,1,-1,j)],[(k,1,0,l),(0,0,1,i)]]
        right = [[(1,1,j)],[(1,0,k),(0,1,l)]]
        check(3,left,right,2)
        totals['четыре пары частей'] += 1
    print('Проверки пространств и достижимости:', dict(totals))
    # Независимый подсчёт по размерам и рангам для одного семейства.
    for q in (3,5,101):
        K,_,C = synth(q,[[(1,1,-1,0)]],[[(1,-1,0)]],2)
        m,r,n = 6,3,3
        assert len(K)==m-r
        assert C == {'обр':2+r,'умн':2*2*5+n*(2*2+2*(m-1))+r*n*m,
                     'выч':2*5+n*(2*2+m)+r*(n-1)*m+r*(m-r),'внутри':n}
        print(f'Поле {q}: совместных точек {q**2}, сравнений {n}, базис {K}, операции {C}')
