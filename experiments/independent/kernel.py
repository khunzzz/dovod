"""Conservative re-derivation of equality facts using Python integers."""

from collections import ChainMap, defaultdict, deque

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
    # Use integer shifts and complements only after excluding field wrap.
    for row in rows:
        if len(row) != 3 or () not in row:
            continue
        terms = [(m[0], k) for m, k in row.items() if len(m) == 1]
        if len(terms) != 2:
            continue
        for (x, a), (y, b) in (terms, terms[::-1]):
            if x not in limits or y not in limits:
                continue
            if a == b and limits[x] + limits[y] < P:
                total = -row[()] * pow(a, -1, P) % P
                limits[x] = min(limits[x], total)
                limits[y] = min(limits[y], total)
                break
            if a + b != P:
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
    return guards, set(candidates)


def inverse_dependencies(row):
    # h * (a + sum k_i*x_i) = c, c != 0. Every nonconstant monomial
    # must contain h exactly once. The equation itself excludes a zero
    # coefficient, but does not determine the individual x_i in reverse.
    if not row.get(()) or len(row) < 2:
        return
    first = next(m for m in row if m)
    if len(first) == 1 and len(row) == 2:
        return  # ordinary linear propagation
    for h in sorted(set(first)):
        if all(m.count(h) == 1 for m in row if m):
            yield {w for m in row for w in m if w != h}, {h}


class Rules:
    """Fixed premises with a bounded search for conditional range proofs."""

    def __init__(self, rows, functions=(), parent=None):
        self.rows = rows
        self.guards, self.candidates = indicators(rows)
        pairs = self.guards & self.candidates
        if parent is not None:
            # Either half of an indicator can be created by substitution.
            pairs |= self.guards & parent.candidates
            pairs |= self.candidates & parent.guards
        self.functions = list(functions)
        self.functions.extend(({x}, {z}) for x, _, z in sorted(pairs))
        self.uses = defaultdict(list)
        self.shifts = {}
        self.units = {}
        for i, row in enumerate(rows):
            if len(row) == 3 and () in row:
                self.shifts[i] = row
            if () in row:
                if forced := singleton(row):
                    w, value = forced
                    self.units[w] = value
                self.functions.extend(inverse_dependencies(row))
            for w in {w for m in row for w in m}:
                self.uses[w].append(i)
        for i, (src, _) in enumerate(self.functions, len(rows)):
            for w in src:
                self.uses[w].append(i)
        self.size = len(rows) + len(self.functions)
        self.case_budget = 250_000
        self.box_budget = 100_000

    def upper_in_case(self, limits, target, fixed, value):
        # Local implications in ONE solution under fixed=value. Nothing
        # learned here is an unconditional bound or a shared assignment.
        upper = limits[target]
        assigned = {fixed: value}
        todo = deque([fixed])
        left = 128
        while todo:
            w = todo.popleft()
            for i in self.uses.get(w, ()):
                if not left or not self.case_budget:
                    return upper
                left -= 1
                self.case_budget -= 1
                if i >= len(self.rows) or len(self.rows[i]) > 8:
                    continue
                row = substitute(self.rows[i], assigned)
                if forced := singleton(row):
                    u, n = forced
                    if u == target:
                        return min(upper, n)
                    assigned[u] = n
                    todo.append(u)
                elif (target,) in row and () in row and len(row) == 3:
                    terms = [m for m in row if m]
                    local = {m[0]: limits[m[0]] for m in terms if len(m) == 1 and m[0] in limits}
                    tighten([row], local)
                    upper = min(upper, local[target])
        return upper

    def two_digits(self, unknown, limits):
        # Normalize the smaller digit's coefficient to one. For q<Q the
        # largest sum is d*(Q-1)+R < d*Q. At q=Q use a conditional bound.
        if len(unknown) != 2 or not unknown.keys() <= limits.keys():
            return False
        x, y = unknown
        for q, r in ((x, y), (y, x)):
            d = unknown[q] * pow(unknown[r], -1, P) % P
            top = d * limits[q]
            if limits[r] >= d or top >= P:
                continue
            if top + limits[r] < P:
                return True
            if top + self.upper_in_case(limits, r, q, limits[q]) < P:
                return True
        return False

    def excluded(self, limits, assigned, w, low, *, exact):
        # One solution. Either test a whole suffix of a digit's range, or
        # extend the prefix by a forced value. Never use pairwise equality
        # as a numeric assignment.
        if w in assigned:
            return assigned[w] != low if exact else assigned[w] < low
        lower = {} if exact else {w: low}
        if exact:
            assigned[w] = low
        todo = deque([w])
        while todo:
            for i in self.uses.get(todo.popleft(), ()):
                if self.box_budget <= 0:
                    return False
                self.box_budget -= 1
                if i >= len(self.rows) or len(self.rows[i]) > 32:
                    continue
                row = substitute(self.rows[i], assigned)
                if impossible(row, limits, lower):
                    return True
                forced = singleton(row)
                if forced is None:
                    forced = zero_factor(row, limits, lower)
                if forced is None:
                    forced = forced_bit(row, limits, lower)
                if forced is None:
                    continue
                u, n = forced
                if n < lower.get(u, 0) or n > limits.get(u, P - 1):
                    return True
                assigned[u] = n
                todo.append(u)
        return False

    def bounded_sum(self, unknown, limits):
        if self.box_budget <= 0 or len(unknown) < 3 or not unknown.keys() <= limits.keys():
            return False
        # Try a common scale. Gaps between weights are allowed. A failed
        # choice loses precision but cannot make an ambiguous sum unique.
        scale = min(unknown.values(), key=lambda k: min(k, P - k))
        inv = pow(scale, -1, P)
        digits = sorted((k * inv % P, w) for w, k in unknown.items())
        width = 0
        for weight, w in digits:
            if weight <= width:
                return False
            width += weight * limits[w]
        if width < P:
            return True

        # Largest differing digit dominates every smaller one combined.
        # Check the first excess over P-1 in descending weight order.
        # Only the exact branch can become the next common prefix.
        prefix = ChainMap({}, self.units)
        remaining = P - 1
        for weight, w in reversed(digits):
            cap, remaining = divmod(remaining, weight)
            if cap > limits[w]:
                return True
            if cap < limits[w] and not self.excluded(
                limits, ChainMap({}, prefix), w, cap + 1, exact=False
            ):
                return False
            if self.excluded(limits, prefix, w, cap, exact=True):
                return True
        return True

    def specialize(self, bit, value, budget=100_000):
        # Each substitution must hold for every solution of this leaf.
        # Having equal values in two solutions doesn't supply a constant.
        fixed = {bit: value}
        changes = {}
        todo = deque([bit])
        while todo:
            w = todo.popleft()
            for i in self.uses.get(w, ()):
                if not budget:
                    return fixed, changes
                budget -= 1
                if i >= len(self.rows):
                    continue
                row = changes.get(i, self.rows[i])
                if len(row) > budget:
                    return fixed, changes
                budget -= len(row)
                row = substitute(row, fixed)
                changes[i] = row
                if forced := singleton(row):
                    u, fixed_value = forced
                    fixed[u] = fixed_value
                    todo.append(u)
        return fixed, changes

    def branch(self, equal, limits, bit, value):
        fixed, changes = self.specialize(bit, value)
        extra = Rules(list(changes.values()), parent=self)
        bounds = dict(limits)
        shifts = self.shifts | changes
        tighten((shifts[i] for i in sorted(shifts)), bounds)
        narrowed = {w for w in bounds if bounds[w] < limits[w]}
        changed = sorted(narrowed | (fixed.keys() - equal))
        return propagate(equal | fixed.keys(), bounds, self, extra, changed)

    def consequence(self, i, equal, limits):
        if i >= len(self.rows):
            src, dst = self.functions[i - len(self.rows)]
            return dst - equal if src <= equal else ()
        unknown = {}
        for m, k in self.rows[i].items():
            if len(m) == 2 and (m[0] not in equal or m[1] not in equal):
                return ()
            if len(m) == 1 and m[0] not in equal:
                unknown[m[0]] = k
        if len(unknown) == 1 or (
            unknown
            and (
                separated(unknown, limits)
                or self.two_digits(unknown, limits)
                or self.bounded_sum(unknown, limits)
            )
        ):
            return unknown.keys()
        return ()


def propagate(prefix, limits, base, extra=None, narrowed=()):
    equal = set(prefix)
    offset = base.size
    size = offset + (extra.size if extra else 0)
    start = offset if extra else 0
    work = deque(range(start, size))
    queued = bytearray(start) + bytearray([1]) * (size - start)

    def notify(w):
        for j in base.uses.get(w, ()):
            if not queued[j]:
                queued[j] = 1
                work.append(j)
        if extra:
            for j in extra.uses.get(w, ()):
                if not queued[offset + j]:
                    queued[offset + j] = 1
                    work.append(offset + j)

    for w in narrowed:
        notify(w)
    budget = 12_000_000
    while work:
        item = work.popleft()
        queued[item] = 0
        rules, i = (base, item) if item < offset else (extra, item - offset)
        n = len(rules.rows)
        budget -= 1 + (len(rules.rows[i]) if i < n else len(rules.functions[i - n][0]))
        require(budget >= 0, "work limit exceeded")
        for w in rules.consequence(i, equal, limits):
            equal.add(w)
            notify(w)
    return equal


def derive(c, selectors=()):
    base = Rules(c.rows, c.functions)
    limits = dict(c.bounds)
    tighten(base.shifts.values(), limits)
    equal = propagate(c.inputs, limits, base)
    for bit in selectors:
        require(bit in equal and c.bounds.get(bit) == 1, "unproved shared bit")
        zero = base.branch(equal, limits, bit, 0)
        one = base.branch(equal, limits, bit, 1)
        # A conclusion must hold in both leaves. A bounded search can
        # miss implications, so we do not assume a complete closure here.
        equal = zero & one
    return equal


def singleton(row):
    if len(row) not in (1, 2):
        return None
    terms = [m for m in row if m]
    if len(terms) == 1 and len(terms[0]) == 1:
        m = terms[0]
        return m[0], -row.get((), 0) * pow(row[m], -1, P) % P


def forced_bit(row, limits, lower):
    # Check each bit value against the interval of the remaining polynomial.
    # Restrict the search to short residuals so each visit has bounded cost.
    if len(row) > 3:
        return None
    for term in row:
        if len(term) == 1 and limits.get(term[0]) == 1:
            bit = term[0]
            for value in (0, 1):
                if impossible(substitute(row, {bit: value}), limits, lower):
                    return bit, 1 - value


def zero_factor(row, limits, lower):
    # If z*A=0 and the interval for A excludes every multiple of P then z=0.
    if not row or () in row:
        return None
    for z in next(iter(row)):
        if all(m.count(z) == 1 for m in row):
            factor = {tuple(w for w in m if w != z): k for m, k in row.items()}
            if impossible(factor, limits, lower):
                return z, 0


def impossible(row, limits, lower=None):
    # All variable intervals are nonnegative. Bound each signed monomial
    # independently, then check whether the sum can contain a multiple of P.
    low = high = 0
    for m, k in row.items():
        a = b = k if 2 * k < P else k - P
        for w in m:
            if w not in limits:
                return False
            a *= lower.get(w, 0) if lower else 0
            b *= limits[w]
        low += min(a, b)
        high += max(a, b)
    return -((-low) // P) > high // P


def excludes_difference(c, target, x, value, uses, constants):
    assigned = {x: value}
    todo = deque([*constants, *uses[x]])
    for _ in range(4096):
        if not todo:
            break
        row = substitute(c.rows[todo.popleft()], assigned)
        if impossible(row, c.bounds):
            return True
        if forced := singleton(row):
            w, n = forced
            # Every substitution is forced by x=value and the original
            # equations alone, so both solutions get the same constant.
            if w == target or n > c.bounds.get(w, P - 1):
                return True
            assigned[w] = n
            todo.extend(uses[w])
    return False


def cancel(c, equal, goals, claims=()):
    # If two solutions differ in h, a row (a*x+b)*h + C = 0 with
    # shared x,C forces x=-b/a. Either exclude this case entirely
    # or derive a unique constant for h in this case alone.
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
    found = {
        h for h, x, bad in candidates[:128] if excludes_difference(c, h, x, bad, uses, constants)
    }
    if not found:
        return equal
    limits = dict(c.bounds)
    tighten(c.rows, limits)
    return propagate(equal | found, limits, Rules(c.rows, c.functions))
