"""Независимая малая проверка по рангам матриц значений. Запуск: python3 -B experiments/A_check.py"""
import json
from itertools import combinations


class Field:
    # F9: a+bi <-> a+3b, i²=-1; F7: обычные вычеты.
    def __init__(self, q):
        self.K = range(q)
        self.p = 3 if q == 9 else 7
        if q == 9:
            def add(x, y):
                return (x % 3 + y % 3) % 3 + 3 * ((x // 3 + y // 3) % 3)

            def mul(x, y):
                a, b, c, d = x % 3, x // 3, y % 3, y // 3
                return (a*c - b*d) % 3 + 3 * ((a*d + b*c) % 3)
        else:
            def add(x, y):
                return (x+y) % q

            def mul(x, y):
                return (x*y) % q
        self.add = add
        self.mul = mul
        self.sub = lambda x, y: add(x, mul(self.p-1, y))
        self.inv = {x: next(y for y in self.K if mul(x, y) == 1) for x in self.K if x}
        self.pow = []
        for z in self.K:
            row = [1]
            for _ in self.K:
                row.append(mul(row[-1], z))
            self.pow.append(row)

    def pivots(self, rows):
        # Первые ненулевые позиции после прямого хода дают ранги всех префиксов.
        basis = {}
        for row in rows:
            for j, c in enumerate(row):
                if not c:
                    continue
                if j not in basis:
                    basis[j] = [self.mul(t, self.inv[c]) for t in row]
                    break
                for k in range(j, len(row)):
                    row[k] = self.sub(row[k], self.mul(c, basis[j][k]))
        return set(basis)

    def oracle(self, layers):
        pairs = (uv for layer in layers for uv in combinations(layer, 2))
        return self.pivots([[self.sub(u, v) for u, v in zip(self.pow[a], self.pow[b])]
                            for a, b in pairs])


def staircase(F, S, poly):
    def trim(a):
        while a and not a[-1]:
            a.pop()
        return a

    def mul(a, b):
        if not a or not b:
            return []
        out = [0]*(len(a)+len(b)-1)
        for i, x in enumerate(a):
            for j, y in enumerate(b):
                out[i+j] = F.add(out[i+j], F.mul(x, y))
        return trim(out)

    def sub(a, b):
        out = a[:] + [0]*max(0, len(b)-len(a))
        for j, y in enumerate(b):
            out[j] = F.sub(out[j], y)
        return trim(out)

    def value(a, z):
        v = 0
        for c in reversed(a):
            v = F.add(F.mul(v, z), c)
        return v

    # Только для генерации входа; после построения M алгоритм не использует S.
    M = [1]
    for z in sorted(S):
        M = mul(M, [F.sub(0, z), 1])
    m, n = len(poly)-1, len(M)-1
    G = [[1]] + [[0]*j+M for j in range(m)]
    H = [[1]] + [[] for _ in range(m)]
    A = [[]] + [[0]*j+[1] for j in range(m)]
    drops = 0
    while all(G):
        a, b = next((i, j) for i, j in combinations(range(m+1), 2) if (len(G[i])-len(G[j])) % m == 0)
        if len(G[a]) > len(G[b]):
            a, b = b, a
        old = len(G[b])
        t = (old-len(G[a]))//m
        c = F.mul(G[b][-1], F.inv[G[a][-1]])
        u = [c]
        for _ in range(t):
            u = mul(u, poly)
        G[b] = sub(G[b], mul(u, G[a]))
        H[b] = sub(H[b], [0]*t + mul([c], H[a]))
        A[b] = sub(A[b], mul(u, A[a]))
        assert len(G[b]) < old
        drops += old-len(G[b])
        assert max(m*(len(H[b])-1), n+len(A[b])-1 if A[b] else -1) <= len(G[b])-1+drops
    # Независимая проверка поднятых тождеств, включая нулевой столбец.
    for g, h, a in zip(G, H, A):
        hp = []
        for c in reversed(h):
            hp = sub(mul(hp, poly), [F.sub(0, c)])
        assert sub(g, hp) == mul(M, a)
    B = H[G.index([])]
    assert B and all(value(B, value(poly, z)) == 0 for z in S)
    delta = sorted((len(g)-1 for g in G if g), key=lambda d: d % m)
    return delta, len(B)-1, drops


def sweep(F, P, m, generators, poly):
    K, q = F.K, len(F.K)
    stats = dict(staircases=1 << q, cases=0, profile=0, full_or_single=0, group=0,
                 group_not_profile=0, profile_not_group=0, undecided=0, errors=0)
    for bits in range(1 << q):
        S = {z for z in K if (bits >> z) & 1}
        layers = [[z for z in S if P[z] == x] for x in K]
        piv = F.oracle(layers)
        delta, r, drops = staircase(F, S, poly)
        assert r == sum(bool(L) for L in layers) and drops == m*r+1 and len(delta) == m
        assert sum(t//m for t in delta) == len(S)-r
        for d in range(len(S)+m):
            dim = d+1 - sum(j <= d for j in piv)
            assert dim == sum(max(0, (d-t)//m+1) for t in delta)
        n = [sum(len(L) > j for L in layers) for j in range(m)]
        prof_limit = min(j + m*n[j] for j in range(1, m))
        simple = all(len(L) in (0, 1, m) for L in layers)
        # Точные степени разностей мономов: сопоставляем старшие коэффициенты
        # (масштаб) или ищем первый ненулевой биномиальный коэффициент (сдвиг).
        from math import comb
        limits = []
        for a, b in generators:
            overlap = sum(F.add(F.mul(a, z), b) in S for z in S)
            bound = -1
            for d in range(q+1):
                if F.pow[a][d] != 1:
                    bound = d
                elif b:
                    bound = max(bound, max((j for j in range(d) if comb(d, j) % F.p), default=-1))
                if bound >= overlap:
                    limits.append(d)
                    break
            else:
                limits.append(q+1)
        for d in range(q+1):
            stats['cases'] += 1
            dim = d + 1 - sum(j <= d for j in piv)
            base = 1 + d//m
            profile, group = d < prof_limit, d < min(limits)
            stats['profile'] += profile
            stats['group'] += group
            stats['group_not_profile'] += group and not profile
            stats['profile_not_group'] += profile and not group
            stats['full_or_single'] += simple
            stats['undecided'] += not (profile or group or simple)
            if (profile or group) and dim != base:
                stats['errors'] += 1
            if simple:
                exact = base + sum(max(0, (d-j)//m + 1 - n[m-1]) for j in range(1, m))
                if dim != exact:
                    stats['errors'] += 1
    return stats


def calculate():
    A, B = Field(7), Field(9)
    cube = [A.pow[z][3] for z in A.K]
    W = [B.sub(B.pow[z][3], z) for z in B.K]
    square = [B.mul(t, t) for t in W]
    out = {'F7_C3': sweep(A, cube, 3, [(2, 0)], [0, 0, 0, 1]),
           'F9_C3': sweep(B, W, 3, [(1, 1)], [0, 2, 0, 1]),
           'F9_C3sdC2': sweep(B, square, 6, [(1, 1), (2, 0)], [0, 0, 1, 0, 1, 0, 1])}
    S = [z for z in B.K if z % 3 != 2]
    partial = [[z for z in S if W[z] == x] for x in sorted(set(W))]
    f = [B.sub(B.pow[z][4], z) for z in B.K]
    h = [B.sub(0, B.add(B.pow[x][2], x)) for x in B.K]
    assert all(f[z] == h[W[z]] for z in S)
    assert any(f[z] != h[W[z]] for z in B.K)
    xy = [(W[L[0]], f[L[0]]) for L in partial]
    h_min = next(d for d in range(3) if len(B.pivots([B.pow[x][:d+1] + [y] for x, y in xy])) == d+1)
    # z^4-z = z*(z^3-z-x) + z² + (x-1)z; сравнение коэффициентов при (z,x).
    terms = [(1, 0, 4), (2, 0, 1), (2, 0, 4), (1, 0, 2), (1, 1, 1)]
    rem = {}
    for c, i, j in terms:
        rem[i, j] = B.add(rem.get((i, j), 0), c)
    out['partial'] = dict(staircase=staircase(B, S, [0, 2, 0, 1]), overlap=sum(B.add(z, 1) in S for z in S), layers=partial,
                          degrees=sorted(set(range(5))-B.oracle(partial)), xy=xy, h_min=h_min,
                          formal_remainder={t: c for t, c in rem.items() if c} == {(0, 1): 2, (0, 2): 1, (1, 1): 1})
    cut = [[0], [z for z in A.K if cube[z] == 1], [3]]
    g = [A.sub(A.pow[z][4], z) for z in A.K]
    assert all(len({g[z] for z in L}) == 1 for L in cut)
    free = sorted(set(range(8)) - A.oracle(cut))
    out['cut'] = dict(staircase=staircase(A, set(sum(cut, [])), [0, 0, 0, 1]), first_extra=next(j for j in free if j % 3), layers=cut,
                      bad_pair=cube[3] == cube[5] and g[3] != g[5], values=[g[3], g[5]])
    return out


def main():
    result = calculate()
    assert set(result) == {'F7_C3', 'F9_C3', 'F9_C3sdC2', 'partial', 'cut'}
    for name, q in [('F7_C3', 7), ('F9_C3', 9), ('F9_C3sdC2', 9)]:
        row = result[name]
        assert row['cases'] == (1 << q) * (q + 1)
        assert row['profile'] > 0 and row['full_or_single'] > 0
        assert row['group'] > 0 and row['errors'] == 0
    assert result['F9_C3']['group_not_profile'] > 0
    assert result['partial']['overlap'] == 3
    assert result['partial']['degrees'] == [0, 3, 4]
    assert result['partial']['h_min'] == 2
    assert result['partial']['formal_remainder'] is True
    assert result['cut']['first_extra'] == 4
    assert result['cut']['bad_pair'] is True
    print(json.dumps(result, sort_keys=True, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
