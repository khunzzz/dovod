"""Conservative re-derivation of equality facts using Python integers."""

from collections import defaultdict, deque

from compact import P, require


def substitute(row, fixed):
    result = defaultdict(int)
    for term, k in row.items():
        remaining = []
        for w in term:
            if w in fixed:
                k = k * fixed[w] % P
            else:
                remaining.append(w)
        result[tuple(remaining)] += k
    return {m: k % P for m, k in result.items() if k % P}


def separated(unknown, limits):
    # The integer difference cannot wrap and the largest differing
    # position must outweigh the sum of all less significant positions.
    if not unknown.keys() <= limits.keys():
        return False
    width = 0
    for weight, w in sorted((min(k, P - k), w) for w, k in unknown.items()):
        if weight <= width:
            return False
        width += weight * limits[w]
    return width < P


def tighten(rows, limits):
    # y=x+t bounded on both sides, with no possible integer carry.
    for row in rows:
        if len(row) != 3 or () not in row:
            continue
        terms = [(m[0], k) for m, k in row.items() if len(m) == 1]
        if len(terms) != 2:
            continue
        for (x, a), (y, b) in (terms, terms[::-1]):
            if a + b != P or x not in limits or y not in limits:
                continue
            t = row[()] * pow(a, -1, P) % P
            if limits[x] + t < P and t <= limits[y]:
                limits[x] = min(limits[x], limits[y] - t)


def indicators(rows):
    # A*z = 0 and A*h + k*z + c = 0 imply z=0 when A != 0,
    # and z=-c/k when A=0. Only the inputs of A have to agree.
    guards = set()
    candidates = []
    for row in rows:
        products = [m for m in row if len(m) == 2]
        if len(products) != 1:
            continue
        (term,) = products
        a, b = term
        if a == b:
            continue
        for h, x in [(a, b), (b, a)]:
            extra = [m for m in row if m not in ((), term, (h,))]
            if len(extra) > 1:
                continue
            offset = row.get((h,), 0)
            if offset:
                offset = offset * pow(row[term], -1, P) % P
            if not extra and () not in row:
                guards.add((x, offset, h))
            if len(extra) == 1 and len(extra[0]) == 1:
                candidates.append((x, offset, extra[0][0]))
    return [({x}, {z}) for x, off, z in candidates if (x, off, z) in guards]


def close(c, prefix, fixed):
    rows = [substitute(r, fixed) for r in c.rows] if fixed else c.rows
    limits = dict(c.bounds)
    tighten(rows, limits)
    equal = set(prefix)
    functions = c.functions + indicators(rows)
    # A nonzero constant product determines either factor given the other.
    for row in rows:
        if len(row) == 2 and () in row:
            (m,) = (m for m in row if m)
            if len(m) == 2:
                x, y = m
                functions.extend([({x}, {y}), ({y}, {x})])
    dependents = defaultdict(list)
    for i, row in enumerate(rows):
        for w in {w for m in row for w in m}:
            dependents[w].append(i)
    for i, (src, _) in enumerate(functions, len(rows)):
        for w in src:
            dependents[w].append(i)

    def consequence(i):
        if i >= len(rows):
            src, dst = functions[i - len(rows)]
            return dst - equal if src <= equal else ()
        unknown = {}
        for m, k in rows[i].items():
            if len(m) == 2 and (m[0] not in equal or m[1] not in equal):
                return ()
            if len(m) == 1 and m[0] not in equal:
                unknown[m[0]] = k
        if len(unknown) == 1 or (unknown and separated(unknown, limits)):
            return unknown.keys()
        return ()

    size = len(rows) + len(functions)
    work = deque(range(size))
    queued = bytearray([1]) * size
    budget = 12_000_000
    while work:
        i = work.popleft()
        queued[i] = 0
        budget -= len(rows[i]) + 1 if i < len(rows) else len(functions[i - len(rows)][0]) + 1
        require(budget >= 0, "work limit exceeded")
        for w in consequence(i):
            equal.add(w)
            for j in dependents[w]:
                if not queued[j]:
                    queued[j] = 1
                    work.append(j)
    return equal


def derive(c, selectors=()):
    equal = close(c, c.inputs, {})
    for bit in selectors:
        require(bit in equal and c.bounds.get(bit) == 1, "unproved shared bit")
        zero = close(c, equal, {bit: 0})
        one = close(c, equal, {bit: 1})
        equal = close(c, zero & one, {})
    return equal


def impossible(row, limits):
    # Bound a single integer polynomial on the box of allowed values.
    # A field zero requires at least one multiple of P inside the interval.
    low = high = 0
    for m, k in row.items():
        term = k if 2 * k < P else k - P
        if not m:
            low += term
            high += term
            continue
        for w in m:
            if w not in limits:
                return False
            term *= limits[w]
        low += min(0, term)
        high += max(0, term)
    return -((-low) // P) > high // P


def contradict(c, x, value, uses, constants):
    assigned = {x: value}
    todo = deque([*constants, *uses[x]])
    for _ in range(4096):
        if not todo:
            break
        row = substitute(c.rows[todo.popleft()], assigned)
        if impossible(row, c.bounds):
            return True
        terms = [m for m in row if m]
        if len(terms) == 1 and len(terms[0]) == 1:
            (w,) = terms[0]
            n = -row.get((), 0) * pow(row[terms[0]], -1, P) % P
            if n > c.bounds.get(w, P - 1):
                return True
            assigned[w] = n
            todo.extend(uses[w])
    return False


def cancel(c, equal, goals, claims=()):
    # If two solutions differ in h, a row (a*x+b)*h + C = 0 with
    # shared x,C forces x=-b/a. Only a contradiction rules this out.
    missing = goals - equal
    if not missing:
        return equal
    uses = defaultdict(list)
    constants = []
    candidates = []
    for i, row in enumerate(c.rows):
        wires = {w for m in row for w in m}
        for w in wires:
            uses[w].append(i)
        if len(wires) == 1:
            constants.append(i)
        if len(wires - equal) != 1 or not wires.intersection(missing):
            continue
        (h,) = wires - equal
        terms = [m for m in row if len(m) == 2 and h in m]
        if len(terms) != 1 or terms[0] == (h, h):
            continue
        (x,) = set(terms[0]) - {h}
        bad = -row.get((h,), 0) * pow(row[terms[0]], -1, P) % P
        candidates.append((h, x, bad))
    # Expanding the scope must not displace earlier goals from the budget.
    # Use a stable order within each priority, independent of the proof order.
    candidates.sort(key=lambda t: 0 if t[0] in c.outputs else 1 if t[0] in claims else 2)
    found = {h for h, x, bad in candidates[:128] if contradict(c, x, bad, uses, constants)}
    return close(c, equal | found, {}) if found else equal
