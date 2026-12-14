"""Независимые конечные опыты I13; запуск из корня RND-003."""
import sys
if not __debug__ or sys.version_info < (3, 10):
    raise SystemExit('Требуется Python >= 3.10 без -O')

from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path
import traceback

DESIGN = '7cd6a33709a460790d74257761913dd397ca6edc4e98164614175947704977b8'


def field(q):
    global F, add, mul, neg, inv
    assert q in (4, 5)
    F = range(q)

    def times(i, j):
        if q == 5:
            return i*j % 5
        # i = i₀ + i₁ α; α² = 1 + α.
        a, b, c, e = i % 2, i // 2, j % 2, j // 2
        return (a*c + b*e) % 2 + 2*((a*e + b*c + b*e) % 2)

    add = [[i ^ j if q == 4 else (i+j) % q for j in F] for i in F]
    mul = [[times(i, j) for j in F] for i in F]
    neg = [next(j for j in F if not add[i][j]) for i in F]
    inv = [None] + [next(j for j in F if mul[i][j] == 1) for i in F[1:]]
    for a, b, c in product(F, repeat=3):
        assert add[a][0] == a == mul[a][1]
        assert add[a][b] == add[b][a] and mul[a][b] == mul[b][a]
        for op in (add, mul):
            assert op[op[a][b]][c] == op[a][op[b][c]]
        assert mul[a][add[b][c]] == add[mul[a][b]][mul[a][c]]
    if q == 4:
        assert mul[2][2] == add[2][1] == 3 and add[1][1] == 0


def axpy(row, k, other):
    if k:
        for i, v in other.items():
            t = add[row.get(i, 0)][mul[k][v]]
            if t:
                row[i] = t
            else:
                row.pop(i, None)
    return row


class Span:
    # Строки — разреженные словари; ведущий ключ максимален.
    def __init__(self):
        self.rows = {}

    def reduce(self, v):
        left, rem = v.copy(), {}
        while left:
            i = max(left)
            if i in self.rows:
                axpy(left, neg[left[i]], self.rows[i])
            else:
                rem[i] = left.pop(i)
        return rem

    def insert(self, v):
        rem = self.reduce(v)
        if rem:
            i = max(rem)
            self.rows[i] = axpy({}, inv[rem[i]], rem)
            return True
        return False

    def __len__(self):
        return len(self.rows)


def ideal(p, m, d):
    # Независимый эталон: полные коэффициенты K[x,z], без редукции по полю.
    span = Span()
    for g, is_p in ((m, False), (p, True)):
        for i in range(d - len(g) + 2):
            for j in range(d - len(g) + 2 - i):
                row = {(i, j+t): a for t, a in enumerate(g) if a}
                if is_p:
                    row[i+1, j] = neg[1]
                span.insert(row)
    return span


def trim(v):
    v = list(v)
    while v and not v[-1]:
        v.pop()
    return tuple(v)


def plus(a, b, k=1):
    v = list(a) + [0]*max(0, len(b)-len(a))
    for i, x in enumerate(b):
        v[i] = add[v[i]][mul[k][x]]
    return trim(v)


def times(a, b):
    c = ()
    for i, x in enumerate(a):
        c = plus(c, (0,)*i+b, x)
    return c


def roots(s):
    p = (1,)
    for a in s:
        p = times(p, (neg[a], 1))
    return p


def at(f, z):
    a = 0
    for t in reversed(f):
        a = add[mul[a][z]][t]
    return a


def compose(h, p):
    a = ()
    for t in reversed(h):
        a = plus(times(a, p), (t,))
    return a


def divide(f, m):
    assert m[-1] == 1
    q = [0]*max(0, len(f)-len(m)+1)
    while len(f) >= len(m):
        n = len(f)-len(m)
        q[n] = f[-1]
        f = plus(f, (0,)*n+m, neg[f[-1]])
    return trim(q), f


def weight(f, m, p):
    # Сторона предсказания C: n + τ(f/M); -1 вместо -∞ уже после прибавления n.
    v, rem = divide(f, m)
    assert not rem
    w, t = -1, 0
    while v:
        v, rem = divide(v, p)
        if rem:
            w = max(w, len(m)-1 + t + len(rem)-1)
        t += 1
    return w


def lagrange(values):
    h = ()
    for x, y in values.items():
        b = roots(k for k in values if k != x)
        h = plus(h, b, mul[y][inv[at(b, x)]])
    assert len(h) <= len(values) and all(at(h, x) == y for x, y in values.items())
    return h


def formal(f, h):
    row = {(0, j): v for j, v in enumerate(f) if v}
    return axpy(row, neg[1], {(i, 0): v for i, v in enumerate(h) if v})


def signature(v):
    return tuple(sorted(v.items()))


def canonical(p, s, totals):
    m = roots(s)
    assert tuple(z for z in F if not at(m, z)) == s
    xs = {z: at(p, z) for z in s}
    image = sorted(set(xs.values()))
    b = roots(image)
    r = len(image)
    limit = (len(p)-1)*(r+2)  # Телескопирование h(P)-h(x), не оценка C.
    slope = max(r, weight(compose(b, p), m, p))
    good, bad = [], []
    counts = Counter()
    profile = Counter()
    witness = None
    for coeff in product(F, repeat=3):
        f = trim(coeff)
        ys = {z: at(f, z) for z in s}
        pair = next(((z, t) for z, t in combinations(s, 2)
                     if xs[z] == xs[t] and ys[z] != ys[t]), None)
        if pair:
            # Две оценки уничтожают обе колонки генераторов и любой h в разности.
            z, t = pair
            assert at(m, z) == at(m, t) == 0 and at(p, z) == at(p, t)
            assert at(f, z) != at(f, t)
            bad.append(f)
            if witness is None:
                witness = dict(f=f, pair=pair, x=xs[z], values=(ys[z], ys[t]))
            continue
        h = lagrange({xs[z]: ys[z] for z in s})
        a_num = plus(f, compose(h, p), neg[1])
        d0 = max(0, len(f)-1, len(h)-1, weight(a_num, m, p))
        assert max(d0, slope+2) <= limit
        good.append((f, h, d0))
        profile[d0] += 1
    counts.update(cases=len(good)+len(bad), yes=len(good), no=len(bad),
                  empty=len(good) if not s else 0, supports=1)
    # Каждый ненулевой ℓ степени 0..2. Индексируем остатки Bℓ по степени,
    # сохраняя кратности, в том числе при совпадении остатков.
    alternatives = [(len(l)-1, times(b, l)) for c in product(F, repeat=3) if (l := trim(c))]
    per_degree = Counter(t for t, _ in alternatives)
    for t in range(3):
        assert per_degree[t] == (len(F)-1)*len(F)**t
        counts[f'alt_deg_{t}'] += len(good)*per_degree[t]
        counts['ties'] += sum(d0 >= slope+t for _, _, d0 in good)*per_degree[t]
    for d in range(limit+1):
        space = ideal(p, m, d)
        residues = [Counter() for _ in range(3)]
        for t, alt in alternatives:
            target = {(i, 0): v for i, v in enumerate(alt) if v}
            residues[t][signature(space.reduce(target))] += 1
        for f, h, d0 in good:
            key = signature(space.reduce(formal(f, h)))
            assert (not key) == (d >= d0), ('fixed', p, s, f, h, d, d0, key)
            for t, n in per_degree.items():
                actual = residues[t][key]
                expected = n if d >= max(d0, slope+t) else 0
                if actual != expected:
                    lbad = next(alt for j, alt in alternatives if j == t and
                                (not space.reduce(formal(f, plus(h, alt)))) != bool(expected))
                    raise AssertionError(('alternative', p, s, f, h, lbad, d, t, actual, expected))
        # Свободный h: добавляем все x^i при i<=d, без предположения о h₀.
        for i in range(d+1):
            space.insert({(i, 0): 1})
        for f, _, d0 in good:
            assert (not space.reduce(formal(f, ()))) == (d >= d0), ('free', p, s, f, d, d0)
        for f in bad:
            assert space.reduce(formal(f, ())), ('negative', p, s, f, d)
        counts.update(systems=1, fixed_checks=len(good), free_yes_checks=len(good),
                      free_no_checks=len(bad), alt_checks=len(good)*len(alternatives))
    totals.update(counts)
    return dict(p=p, support=s, m=m, b=b, L=slope, cap=limit, D0_hist=dict(profile),
                negative_example=witness, counts=dict(counts))


def all_c(q):
    totals = Counter()
    ps = [(a, b, 1) for a, b in product(F, repeat=2)] if q == 4 else [(0, 2, 0, 1)]
    cases = [canonical(p, s, totals) for p in ps for n in range(q+1) for s in combinations(F, n)]
    assert totals['supports'] == len(ps)*2**q
    assert totals['cases'] == totals['supports']*q**3 == totals['yes'] + totals['no']
    assert totals['no'] and totals['empty'] == len(ps)*q**3
    assert totals['alt_checks'] == totals['fixed_checks']*(q**3-1)
    return dict(totals=dict(totals), rows=cases)


def powers(n, d):
    return [v for v in product(F, repeat=n) if sum(v) <= d]


def evaluate(point, basis, tag):
    v = {}
    for a in basis:
        t = 1
        for x, k in zip(point, a, strict=True):
            for _ in range(k):
                t = mul[t][x]
        if t:
            v[tag, a] = t
    return v


def difference(a, b):
    return axpy(a.copy(), neg[1], b)


def planes(state, d):
    # -1: нет плоскости; 0: нет u (подставляется 0); 1: собственный u.
    active = [i for i in range(3) if state[i] >= 0]
    q = len(F)
    basis = powers(3, d)
    ext = [a for a in basis if any(a[i] == 0 for i in active)]
    blocks = {i: powers(2+state[i], d) for i in active}
    L = sum(map(len, blocks.values()))
    by_input = defaultdict(list)
    rows = {}
    ev_all, ev_local, ev_joint, ev_input = (Span() for _ in range(4))
    # Оракул: весь куб, без узлов и списков сравнений. Различаем метки
    # ветвей даже при совпавших наблюдениях. Сохраняем и входные колонки E.
    for x in product(F, repeat=3):
        for i in active:
            if x[i] != 0:
                continue
            for u in (F if state[i] else (0,)):
                obs = (add[x[0]][u], add[x[1]][u], u)
                assert (add[obs[0]][neg[obs[2]]], add[obs[1]][neg[obs[2]]]) == x[:2]
                key = i, x, u
                by_input[x].append(key)
                point = x[:i]+x[i+1:]+((u,) if state[i] else ())
                local = evaluate(point, blocks[i], i)
                joint = evaluate(obs, basis, 3)
                inp = evaluate(x, ext, 4)
                rows[key] = local, joint
                ev_local.insert(local)
                ev_joint.insert(joint)
                ev_input.insert(inp)
                ev_all.insert(local | joint | inp)
    # Все столбцы E и Φ выражаются через полные локальные, а E независимы.
    assert len(ev_all) == len(ev_local) == L and len(ev_input) == len(ext)
    direct = Span(), Span()
    pairs = Counter()
    intersections = Counter()
    for x, labels in by_input.items():
        branches = sorted({k[0] for k in labels})
        for i, j in combinations(branches, 2):
            intersections[i, j] += 1
        for a, b in combinations(labels, 2):
            pairs['within' if a[0] == b[0] else 'between'] += 1
            for k in (0, 1):
                direct[k].insert(difference(rows[a][k], rows[b][k]))
    for i, j in combinations(active, 2):
        assert intersections[i, j] == q
    assert len(by_input[(0, 0, 0)]) == sum(q**state[i] for i in active)
    assert len(rows) == sum(q**(2+state[i]) for i in active)
    assert pairs['between'] == sum(q**(1+state[i]+state[j]) for i, j in combinations(active, 2))
    assert pairs['within'] == sum(q*q*(q*(q-1)//2) for i in active if state[i])
    # Сравниваемая конструкция: λ_k — элемент с кодом k; для каждого узла
    # строим цепь, а не все пары. Оракул выше этот план не использует.
    tree = defaultdict(list)
    edges = []
    node_eval = Span(), Span()
    for i in active:
        for point in blocks[i]:
            x = point[:i]+(0,)+point[i:2]
            u = point[2] if state[i] else 0
            a = i, x, u
            for k in (0, 1):
                node_eval[k].insert(rows[a][k])
            if u:
                edges.append((a, (i, x, 0)))
            else:
                tree[x].append(a)
    for chain in tree.values():
        edges.extend(zip(chain, chain[1:]))
    assert set(tree) == set(ext)
    assert len(edges) == L-len(ext) == len(direct[0])
    assert len(node_eval[0]) == L and len(node_eval[1]) == len(ev_joint)
    plan = Span(), Span()
    selected = []
    for a, b in edges:
        assert a[1] == b[1] and a != b
        for k in (0, 1):
            v = difference(rows[a][k], rows[b][k])
            if plan[k].insert(v) and k == 1:
                selected.append((a, b))
    for k in (0, 1):
        assert len(direct[k]) == len(plan[k])
        for first, other in ((direct[k], plan[k]), (plan[k], direct[k])):
            assert all(not other.reduce(v) for v in first.rows.values())
    # Повторная проверка выбранного базиса совместного словаря.
    short = Span()
    for a, b in selected:
        assert short.insert(difference(rows[a][1], rows[b][1]))
    assert all(not short.reduce(v) for v in direct[1].rows.values())
    # Для данной Y совместимые функции на опоре равны f(x₁,x₂,0):
    # u=0 доступно всюду, обратно любой такой полином поднимается через y_j-y₃.
    projected = Span()
    for x in by_input:
        projected.insert(evaluate(x[:2], powers(2, d), 5))
    useful = len(ev_joint)-len(direct[1])
    assert useful == len(projected)
    assert bool(len(direct[1])) == (d > 0 and 1 in state)
    return dict(state=state, degree=d, values=len(rows), inputs=len(by_input),
                within=pairs['within'], between=pairs['between'],
                pair_intersection_points=sum(intersections.values()),
                triple_points=int(len(active) == 3), edges=len(edges),
                local=dict(columns=L, rank=len(direct[0]), E=len(ext)),
                joint=dict(columns=len(basis), rank=len(direct[1]), eval_rank=len(ev_joint),
                           kernel=len(basis)-len(short), useful=useful, selected=selected))


def all_p(q):
    cases, totals = [], Counter()
    for state in product((-1, 0, 1), repeat=3):
        if max(state) < 0:
            continue
        for d in range(3):
            try:
                row = planes(state, d)
            except AssertionError as exc:
                raise AssertionError((q, state, d)) from exc
            cases.append(row)
            totals.update({k: v for k, v in row.items() if isinstance(v, int) and k != 'degree'})
            totals.update(cases=1, joint_basis=row['joint']['rank'],
                          all_free=int(0 not in state),
                          strict_saving=int(row['joint']['rank'] < row['local']['rank']),
                          joint_nonzero=int(row['joint']['rank'] > 0),
                          local_nonzero=int(row['local']['rank'] > 0))
    assert len(cases) == (3**3-1)*3 and totals['all_free'] == (2**3-1)*3
    # Потеря корреляции в произведении проекций при x=0.
    actual = {(u, u, u) for u in F}
    cartesian = set(product(*({y[j] for y in actual} for j in range(3))))
    assert {add[a][neg[c]] for a, _, c in actual} == {0}
    assert {add[a][neg[c]] for a, _, c in cartesian} == set(F)
    return dict(totals=dict(totals), rows=cases, origin_joint=len(actual), origin_product=len(cartesian))


def smoke():
    for q in (4, 5):
        field(q)
        # В K[x,z] тождество z²-x требует именно степени 2 даже на всей опоре.
        for d in (1, 2):
            space = ideal((0, 0, 1), roots(range(q)), d)
            assert (not space.reduce({(0, 2): 1, (1, 0): neg[1]})) == (d == 2)
        # На полной тройке плоскостей при d=1 локально 3*4 параметра,
        # совместимы константа и три входные координаты. В общем словаре
        # коэффициент u даёт единственное ограничение.
        row = planes((1, 1, 1), 1)
        assert (row['local']['rank'], row['joint']['rank']) == (8, 1)


def main():
    texts = ('CONTROL_DESIGN.md', '04_CANONICAL.md', '02_PATCH_THEOREM.md')
    hashes = {name: sha256(Path(name).read_bytes()).hexdigest() for name in texts}
    assert hashes['CONTROL_DESIGN.md'] == DESIGN
    report = dict(texts=hashes, source=sha256(Path(__file__).read_bytes()).hexdigest(), fields={})
    try:
        smoke()
        for q in (4, 5):
            field(q)
            results = report['fields'][str(q)] = {}
            for name, check in [('C', all_c), ('P', all_p)]:
                results[name] = check(q)
                print(q, name, results[name]['totals'], flush=True)
    except Exception:
        report['failure'] = traceback.format_exc()
        out = Path('evidence/controlfailure.json')
        if not out.exists():
            out.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        raise
    out = Path('evidence/control.json')
    out.write_text(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2)+'\n', encoding='utf-8')


if __name__ == '__main__':
    main()
