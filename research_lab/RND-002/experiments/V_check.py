"""Самостоятельный конечный расчёт для groups/V.md. Python 3, без ввода и записи файлов."""
if not __debug__:
    raise RuntimeError('Verification requires assert; run without -O')
from itertools import product


def subsets(rows):
    return [tuple(r for i, r in enumerate(rows) if m >> i & 1)
            for m in range(1 << len(rows))]


def cap(n):
    return min(2, n)


def mul(A, B):
    a, b, c, d = A
    e, f, g, h = B
    return (cap(a*e+b*g), cap(a*f+b*h), cap(c*e+d*g), cap(c*f+d*h))


def assoc():
    matrices = list(product(range(3), repeat=4))
    n = 0
    for A, B, C in product(matrices, repeat=3):
        assert mul(mul(A, B), C) == mul(A, mul(B, C))
        n += 1
    print('associativity triples:', n)


def partition(sets):
    # Метка — наименьший индекс того же одноэлементного множества.
    return tuple(sets.index(s) if len(s) == 1 else None for s in sets)


def summary(B):
    ys = [{y for q, b, y in col} for col in B]
    qs = [{(q, y) for q, b, y in col} for col in B]
    return tuple(cap(len(col)) for col in B), partition(ys), partition(qs)


def predict(A, key):
    count, cy, cq = key
    active = [i for i, col in enumerate(A) if col and count[i]]
    u = all(cy[i] is not None for i in active) and len({cy[i] for i in active}) <= 1
    t = all(cq[i] is not None for i in active) and len({(p, cq[i]) for i in active for p, a in A[i]}) <= 1
    v = sum(cap(len(A[i])) * count[i] for i in active) <= 1
    return int(u) + 2 * int(t) + 4 * int(v)


def explicit(left, right):
    # Внутри одной ветви z: кодируем три проекции точными битовыми множествами.
    yset = tset = trace = 0
    for (p, a), (q, b, y) in product(left, right):
        yset |= 1 << y
        tset |= 1 << (4*p + 2*q + y)
        trace |= 1 << (16*p + 8*a + 4*q + 2*b + y)
    return yset, tset, trace


def small(mask):
    return not (mask & (mask-1))


def check():
    bits = range(2)
    L = subsets(list(product(bits, repeat=2)))     # p,a при данном z
    R = subsets(list(product(bits, repeat=3)))     # q,b,y при данном z
    prefixes = list(product(L, repeat=2))
    blocks = {r: [explicit(l, r) for l in L] for r in R}
    table, reverse = {}, {}
    n = flips = pairs = 0
    for B in product(R, repeat=2):
        n += 1
        key = summary(B)
        if key not in table:
            table[key] = bytes(predict(A, key) for A in prefixes)
        actual = bytearray()
        for y0, t0, f0 in blocks[B[0]]:
            for y1, t1, f1 in blocks[B[1]]:
                u = small(y0 | y1)
                t = small(t0 | t1)
                # Метка ветви z сохранена отдельным диапазоном битов.
                v = small(f0 | (f1 << 32))
                after = small(f0 | f1)
                assert v == (after and not (f0 & f1))
                flips += after and not v
                actual.append(int(u) + 2 * int(t) + 4 * int(v))
        assert actual == table[key]
        assert reverse.setdefault(bytes(actual), key) == key
        pairs += len(actual)
    assert len(reverse) == len(table)
    print('prefixes:', len(prefixes), 'suffixes:', n, 'pairs:', pairs)
    print('summary keys:', len(table), 'distinct U,T,V response vectors:', len(reverse))
    print('V false -> true after projecting only z:', flips)


def visible_pair(i, j, counts):
    z, y = divmod(i, 2)
    w, r = divmod(j, 2)
    return z == w or y == r or not (counts[2*z+r] or counts[2*w+y])


def middle():
    # Ячейка (z,y) содержит множество (q,b). Сравниваем полный
    # перебор прямоугольников с хранением только наблюдаемых пар.
    cells = subsets(list(product(range(2), repeat=2)))
    rectangles = [[2*z+y for z in I for y in J]
                  for I, J in product(subsets(range(2)), repeat=2)]
    forward, back, full = {}, {}, set()
    n = 0
    for M in product(cells, repeat=4):
        counts = tuple(cap(len(c)) for c in M)
        Q = [{q for q, b in c} for c in M]
        sizes = tuple(cap(len(q)) for q in Q)
        edges = {(i, j): Q[i] == Q[j] for i in range(4) for j in range(i)
                 if sizes[i] == sizes[j] == 1 and visible_pair(i, j, counts)}
        key = counts, sizes, tuple(sorted(edges.items()))
        full.add((counts, partition(Q)))
        tests = []
        for rect in rectangles:
            direct = len({q for i in rect for q, b in M[i]}) <= 1
            via = all(sizes[i] < 2 for i in rect) and all(
                same for (i,j), same in edges.items() if i in rect and j in rect)
            assert direct == via
            tests.append(direct)
            n += 1
        signature = counts, tuple(tests)
        assert forward.setdefault(key, signature) == signature
        assert back.setdefault(signature, key) == key
    print('rectangle checks:', n, 'middle keys:', len(forward),
          'rectangle signatures with counts:', len(back), 'full partition keys:', len(full))


if __name__ == '__main__':
    assert __debug__, 'Запускать без -O'
    assoc()
    check()
    middle()
