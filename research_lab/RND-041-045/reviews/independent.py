"""RND-044: full-grid interpolation over prime fields, stdlib only."""
import json
from pathlib import Path

PRIMES = (2, 3, 5, 7, 11, 13)


def test_report(report):
    rows = report['pairs']
    assert [(r['p'], r['k']) for r in rows] == [(p, k) for p in PRIMES for k in range(1, p)]
    assert len(rows) == 35 and sum(len(r['ranks']) for r in rows) == 637
    for r in rows:
        p, k = r['p'], r['k']
        assert r['degrees'] == r['D'] and len(r['D']) == p
        assert all(x < y for x, y in zip(r['degrees'], r['degrees'][1:]))
        assert all((x == k*j) == (k*j < p) for j, x in enumerate(r['degrees']))
        assert len(r['ranks']) == 2*p-1
        for d, ranks in enumerate(r['ranks']):
            assert ranks == [d] + [sum(x <= d for x in r['D'])]*3, (p, k, d, ranks)
    assert next(r for r in rows if (r['p'], r['k']) == (3, 2))['degrees'] == [0, 2, 3]


def cardinal(p, t):
    # Coefficients in ascending order of the Lagrange cardinal at t.
    c = [1]
    for s in range(p):
        if s != t:
            inv = pow(t-s, -1, p)
            c = [(a-s*b)*inv % p for a, b in zip([0]+c, c+[0])]
    assert all(sum(a*pow(x, i, p) for i, a in enumerate(c)) % p == int(x == t)
               for x in range(p))
    return c


def eliminate(rows, p):
    # Row rank and basis of the right kernel (p columns).
    a = [r[:] for r in rows if any(r)]
    pivots = []
    for j in range(p):
        n = len(pivots)
        h = next((i for i in range(n, len(a)) if a[i][j]), None)
        if h is None:
            continue
        a[n], a[h] = a[h], a[n]
        inv = pow(a[n][j], -1, p)
        a[n] = [x*inv % p for x in a[n]]
        for i, r in enumerate(a):
            if i != n and r[j]:
                a[i] = [(x-r[j]*y) % p for x, y in zip(r, a[n])]
        pivots.append(j)
    basis = []
    for j in range(p):
        if j not in pivots:
            v = [0]*p
            v[j] = 1
            for i, h in enumerate(pivots):
                v[h] = -a[i][j] % p
            basis.append(v)
    return len(pivots), basis


def check(p, k):
    F = range(p)
    L = [cardinal(p, t) for t in F]
    # Each column is the interpolant of a fibre indicator, not a power.
    coeff = {(a, b): [0]*p for a in F for b in F}
    for u in F:
        for v in F:
            x = (u-pow(v, k, p)) % p
            for (a, b), r in coeff.items():
                r[x] = (r[x]+L[u][a]*L[v][b]) % p
    powers = [[pow(x, j, p) for x in F] for j in F]
    degrees = [max(a+b for (a, b), r in coeff.items()
                   if sum(y*z for y, z in zip(r, w)) % p) for w in powers]
    D = [max(j-i+(1+(k*i-1) % (p-1) if i else 0) for i in range(j+1)) for j in F]
    ranks = []
    for d in range(2*p-1):
        high = [r for (a, b), r in coeff.items() if a+b > d]
        _, kernel = eliminate(high, p)
        chosen = [w for j, w in enumerate(powers) if D[j] <= d]
        ranks.append([d, len(kernel), eliminate(chosen, p)[0], eliminate(kernel+chosen, p)[0]])
    return dict(p=p, k=k, degrees=degrees, D=D, ranks=ranks)


if __name__ == '__main__':
    pairs = [check(p, k) for p in PRIMES for k in range(1, p)]
    report = dict(task='RND-044', method='full-grid Lagrange interpolation of fibre indicators',
                  columns=['d', 'kernel_dim', 'candidate_rank', 'union_rank'], pairs=pairs)
    path = Path(__file__).resolve().with_name('independent.json')
    path.write_text(json.dumps(report, ensure_ascii=False, separators=(',', ':'))+'\n', encoding='utf-8')
    test_report(json.loads(path.read_text(encoding='utf-8')))
    print('OK: pairs', len(pairs), 'budgets', sum(len(r['ranks']) for r in pairs),
          'degrees', sum(len(r['degrees']) for r in pairs))
