"""Conservative re-derivation of equality facts using Python integers."""

from collections import ChainMap, defaultdict, deque
from itertools import product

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
        self.division_budget = 200_000

    def nearby(self, w):
        for i in self.uses.get(w, ()):
            if not self.division_budget:
                return
            self.division_budget -= 1
            if i < len(self.rows) and len(self.rows[i]) <= 8:
                yield self.rows[i]

    def zero_caps(self, w, limits):
        # If z=0 and w=a*z+b*u, the canonical value of w is at most
        # b*U(u), even if that upper bound exceeds the field modulus.
        yield w, 0
        for row in self.nearby(w):
            if len(row) != 3 or (w,) not in row or not all(len(m) == 1 for m in row):
                continue
            x, y = (m[0] for m in row if m != (w,))
            scale = -pow(row[(w,)], -1, P)
            for z, low in ((x, y), (y, x)):
                if low in limits:
                    yield z, (scale * row[(low,)] % P) * limits[low]

    def product_fits(self, d, q, d_max, r_max, limits):
        q_max = limits[q]
        if d_max * q_max + r_max < P:
            return True
        # Each solution satisfies at least one of a=0, b=0 if a*b=0.
        # The two solutions need not choose the same case.
        if not self.guards:
            return False
        left = [a for a, cap in self.zero_caps(d, limits) if cap * q_max + r_max < P]
        if not left:
            return False
        for b, cap in self.zero_caps(q, limits):
            if d_max * cap + r_max >= P:
                continue
            for a in left:
                if not self.division_budget:
                    return False
                self.division_budget -= 1
                if (a, 0, b) in self.guards:
                    return True
        return False

    def division(self, row, term, equal, limits):
        # Only d*q and r may differ across copies. All other terms cancel.
        if len(row) > 8 or not self.division_budget:
            return ()
        q, d = term if term[1] in equal else term[::-1]
        if d not in equal or q not in limits:
            return ()
        rest = [m for m in row if m != term and any(w not in equal for w in m)]
        if len(rest) != 1 or len(rest[0]) != 1 or row[rest[0]] != row[term]:
            return ()
        (r,) = rest[0]
        if r == q or r not in limits:
            return ()
        # A second equation d = r + k + sum a_i*s_i proves strict
        # separation only when k>0 and the right hand side cannot wrap.
        for order in self.nearby(r):
            if (
                not order.get(())
                or (d,) not in order
                or (r,) not in order
                or order[(d,)] + order[(r,)] != P
                or any(len(m) > 1 for m in order)
            ):
                continue
            scale = pow(order[(r,)], -1, P)
            lower = upper = offset = order[()] * scale % P
            for m, k in order.items():
                if m and m != (d,):
                    # Lift by the integer displacement from s=0 to s=1.
                    # The coefficient of r must remain +1, even at p-1.
                    delta = 1 if m == (r,) else (offset + k * scale) % P - offset
                    extent = delta * limits.get(m[0], P - 1)
                    lower += min(0, extent)
                    upper += max(0, extent)
            if lower <= 0 or upper >= P:
                continue
            d_max = min(upper, limits.get(d, P - 1))
            if d_max and self.product_fits(d, q, d_max, min(limits[r], d_max - 1), limits):
                return q, r
        return ()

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

    def specialize(self, fixed, budget=100_000):
        # Each substitution must hold for every solution of this leaf.
        # Having equal values in two solutions doesn't supply a constant.
        fixed = dict(fixed)
        changes = {}
        todo = deque(fixed)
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
        fixed, changes = self.specialize({bit: value})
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
                return self.division(self.rows[i], m, equal, limits)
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


def short_pair(row, limits, rules=None):
    """Return one coordinate and up to two feasible values, or None if skipped."""
    if len(row) > 3 or any(len(m) > 1 for m in row):
        return None
    terms = [m[0] for m in row if m]
    if len(terms) != 2:
        return None
    x, y = sorted(terms, key=lambda w: limits.get(w, P))
    if limits.get(x, P) > 255 or y not in limits:
        return None
    cost = limits[x] + 1
    if rules is not None:
        if cost > rules.case_budget:
            return None
        rules.case_budget -= cost
    # Each x determines y in the field, including sums crossing the modulus.
    scale = -pow(row[y,], -1, P)
    feasible = []
    for i in range(cost):
        if (row.get((), 0) + row[x,] * i) * scale % P <= limits[y]:
            feasible.append(i)
            if len(feasible) == 2:
                break
    return x, feasible


def excludes_difference(c, target, x, value, uses, constants, rules, limits):
    assigned = {x: value}
    todo = deque([*constants, *uses[x]])
    conditional = {}
    for _ in range(4096):
        if not todo:
            break
        row = substitute(c.rows[todo.popleft()], assigned)
        if impossible(row, c.bounds):
            return True
        if rules and value == limits.get(x) and len(row) <= 8:
            # Reconstruct the consequences of x=value in one copy. Only
            # this invocation can use the narrower range of each wire.
            for term in row:
                for v in term:
                    if v in limits and v not in conditional:
                        conditional[v] = rules.upper_in_case(limits, v, x, value)
            if impossible(row, ChainMap(conditional, limits)):
                return True
        forced = singleton(row) or forced_bit(row, c.bounds, {})
        if not forced and rules and (pair := short_pair(row, limits, rules)):
            digit, feasible = pair
            if not feasible:
                return True
            if len(feasible) == 1:
                forced = digit, feasible[0]
        if forced:
            w, n = forced
            # Every substitution is forced by x=value and the original
            # equations alone, so both solutions get the same constant.
            if w == target or n > c.bounds.get(w, P - 1):
                return True
            assigned[w] = n
            todo.extend(uses[w])
    return False


def short_differences(rows, budget=4096):
    # Cancel one common monomial, keeping only consequences no wider than
    # their parents. Do not feed derived equations back into this search.
    by_term = defaultdict(list)
    for row in rows:
        if not 2 <= len(row) <= 8:
            continue
        for m in row:
            if not m:
                continue
            for other in by_term[m]:
                if not budget:
                    return
                budget -= 1
                factor = row[m] * pow(other[m], -1, P) % P
                result = row.copy()
                for term, k in other.items():
                    result[term] = (result.get(term, 0) - factor * k) % P
                result = {term: k for term, k in result.items() if k}
                if 0 < len(result) <= max(len(row), len(other)):
                    yield result
            by_term[m].append(row)


def joint_inputs(c, equal, goals):
    # The leaf index comes from the ACIR itself. Only a shared, range-
    # checked input bit can select the same branch in both solutions.
    if goals <= equal or len(c.rows) + len(c.functions) > 1024 or len(c.wires) > 4096:
        return equal
    bits = sorted(w for w in c.inputs if c.bounds.get(w) == 1)
    if not 1 <= len(bits) <= 3:
        return equal
    size = len(c.wires) + sum(map(len, c.rows))
    size += sum(len(src) + len(dst) for src, dst in c.functions)
    if size > 4096:
        return equal
    base = Rules(c.rows)
    common = set(goals - equal)
    for values in product((0, 1), repeat=len(bits)):
        fixed, _ = base.specialize(dict(zip(bits, values, strict=True)))
        rows = [substitute(row, fixed) for row in c.rows]
        rows.extend(list(short_differences(rows)))
        limits = dict(c.bounds)
        tighten(rows, limits)
        leaf = propagate(equal | fixed.keys(), limits, Rules(rows, c.functions))
        common.intersection_update(leaf)
        if not common:
            break
    return equal | common


def image_cone(needed, bits, definitions):
    cone = set(needed)
    steps = []
    for w, (deps, row) in reversed(definitions.items()):
        if w in cone:
            cone.update(deps)
            steps.append(row)
    return sorted(cone & bits), steps


def image_values(roots, steps):
    for values in product((0, 1), repeat=len(roots)):
        assigned = dict(zip(roots, values, strict=True))
        for row in reversed(steps):
            wire, value = singleton(substitute(row, assigned))
            assigned[wire] = value
        yield assigned


def excluded_residual(linear, limits):
    if impossible(linear, limits):
        return True
    terms = [m for m in linear if m]
    if len(terms) == 1:
        w, value = singleton(linear)
        return value > limits.get(w, P - 1)
    pair = short_pair(linear, limits)
    return pair is not None and not pair[1]


def stable_ratio(row, h, roots, steps, equal, limits):
    # Normalize each affine expression by its own coefficient. Compare only
    # assignments with the same projection on already determined bits.
    by_input = {}
    stable = set(roots) - equal
    for assigned in image_values(roots, steps):
        linear = substitute(row, assigned)
        if any(len(m) > 1 for m in linear):
            return set()
        k = linear.pop((h,), 0)
        if not k:
            if excluded_residual(linear, limits):
                continue
            return set()
        if any(w not in equal for m in linear for w in m):
            return set()
        inverse = -pow(k, -1, P)
        quotient = {m: v * inverse % P for m, v in linear.items()}
        key = tuple(assigned[w] for w in roots if w in equal)
        reference, first = by_input.setdefault(key, (quotient, assigned))
        if reference != quotient:
            return set()
        stable.difference_update(w for w in roots if first[w] != assigned[w])
    return stable | {h} if by_input else set()


def cap_images(c, caps, bits, definitions, limits, rules, budget=200_000):
    """Rebuild the part of each incident equation defined by Boolean inputs."""
    proved = set()
    defined = bits | definitions.keys()
    for h, q, cap in caps:
        if cap != limits.get(q):
            continue
        for i in rules.uses.get(q, ()):
            if i >= len(c.rows):
                continue
            row = c.rows[i]
            budget -= 1 + len(row)
            if budget < 0:
                return proved
            needed = {w for m in row for w in m if w != q}
            available = needed & defined
            if not available:
                continue
            roots, steps = image_cone(available, bits, definitions)
            if len(roots) > 8:
                continue
            cost = (sum(map(len, steps)) + len(row)) << len(roots)
            if cost > budget:
                continue
            budget -= cost
            bounds = {
                w: rules.upper_in_case(limits, w, q, cap)
                for w in needed - available if w in limits
            }
            for assigned in image_values(roots, steps):
                residual = substitute(row, assigned | {q: cap})
                if any(len(m) > 1 for m in residual) or not excluded_residual(residual, bounds):
                    break
            else:
                proved.add(h)
                break
    return proved


def finite_exclusions(c, candidates, equal, caps, limits, rules):
    """Re-evaluate definitions for each joint assignment, from the original rows."""
    if len(c.rows) > 4096 or sum(map(len, c.rows)) > 32768:
        return set()
    bits = {w for w, bound in c.bounds.items() if bound == 1}
    defined = set(bits)
    definitions = {}
    for _ in range(8):
        size = len(defined)
        for row in c.rows:
            deps = {w for m in row for w in m}
            new = deps - defined
            if len(new) != 1:
                continue
            (w,) = new
            if (w,) not in row or any(len(m) > 1 and w in m for m in row):
                continue
            definitions[w] = (deps - new, row)
            defined.add(w)
        if size == len(defined):
            break
    result = cap_images(c, caps, bits, definitions, limits, rules) if caps else set()
    work = 200_000
    for h, factor, remainder in candidates:
        needed = {w for m in factor for w in m}
        if not needed <= defined:
            continue
        extra = {w for m in remainder for w in m}
        for joint in (True, False):
            if joint and not extra <= defined:
                continue
            roots, steps = image_cone(needed | extra if joint else needed, bits, definitions)
            cost = (sum(map(len, steps)) + len(factor) + joint * len(remainder)) << len(roots)
            if len(roots) <= 8 and cost <= work:
                break
        else:
            continue
        work -= cost
        for assigned in image_values(roots, steps):
            if not substitute(factor, assigned) and (
                not joint or not substitute(remainder, assigned)
            ):
                break
        else:
            result.add(h)
    work = 200_000
    for row in c.rows:
        wires = {w for m in row for w in m}
        free = wires - equal - defined
        if len(free) != 1 or not (wires & defined) - equal:
            continue
        (h,) = free
        roots, steps = image_cone(wires & defined, bits, definitions)
        if not 1 <= len(roots) <= 8:
            continue
        cost = (sum(map(len, steps)) + len(row)) << len(roots)
        if cost <= work:
            work -= cost
            result.update(stable_ratio(row, h, roots, steps, equal, c.bounds))
    return result


def affine_exclusions(c, candidates, limits, uses, budget=200_000):
    """Reconstruct affine consequences and check every surviving assignment."""
    if not candidates or len(c.rows) > 4096 or sum(map(len, c.rows)) > 32768:
        return set()

    class Exhausted(Exception):
        pass

    def charge(n):
        nonlocal budget
        budget -= n
        if budget < 0:
            raise Exhausted

    def close(fixed, queue):
        while queue:
            original = c.rows[queue.popleft()]
            charge(1 + len(original))
            r = substitute(original, fixed)
            if impossible(r, limits):
                return None
            forced = singleton(r)
            if not forced and len(r) <= 3:
                terms = [m for m in r if m]
                if len(terms) == 2 and all(len(m) == 1 for m in terms):
                    cap = min(limits.get(m[0], P) for m in terms)
                    if cap <= 255:
                        charge(cap + 1)
                        if pair := short_pair(r, limits):
                            x, domain = pair
                            if not domain:
                                return None
                            if len(domain) == 1:
                                forced = x, domain[0]
            if forced:
                w, value = forced
                if value > limits.get(w, P - 1):
                    return None
                fixed[w] = value
                queue.extend(uses[w])
        return fixed

    def check(row, fixed):
        possible = set(candidates)
        seen = False
        bits = sorted(m[0] for m in row if m and limits.get(m[0]) == 1)
        for values in product((0, 1), repeat=len(bits)):
            charge(len(row) + len(fixed) + len(candidates))
            local = dict(zip(bits, values, strict=True))
            w, value = singleton(substitute(row, local))
            if value > limits.get(w, P - 1):
                continue
            local[w] = value
            queue = deque(i for v in local for i in uses[v])
            result = close(fixed | local, queue)
            if result is not None:
                seen = True
                # Missing values cannot exclude any root.
                possible = {p for p in possible if result.get(p[1], p[2]) != p[2]}
                if not possible:
                    return set()
        return {h for h, _, _ in possible} if seen else set()

    proved = set()
    basis = {}
    try:
        fixed = close({}, deque(range(len(c.rows))))
        if fixed is None:
            return set()
        for original in c.rows:
            charge(len(original) + 1)
            r = substitute(original, fixed)
            if any(len(m) > 1 for m in r):
                continue
            combined = False
            while len(r) <= 13:
                wide = [m for m in r if m and limits.get(m[0]) != 1]
                if not wide:
                    break
                if combined and len(wide) == 1 and len(r) - int(() in r) <= 5:
                    proved.update(check(r, fixed))
                lead = min(wide)
                charge(1 + len(r))
                if lead not in basis:
                    inv = pow(r[lead], -1, P)
                    basis[lead] = {m: k * inv % P for m, k in r.items()}
                    break
                pivot = basis[lead]
                charge(len(pivot))
                scale = r[lead]
                r = {m: v for m in r.keys() | pivot.keys()
                     if (v := (r.get(m, 0) - scale * pivot.get(m, 0)) % P)}
                combined = True
    except Exhausted:
        # Only completed checks have reached proved.
        pass
    return proved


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
    images = []
    for i, row in enumerate(c.rows):
        wires = {w for m in row for w in m}
        for w in wires:
            uses[w].append(i)
        if len(wires) == 1:
            constants.append(i)
        unknown = wires - equal
        if not wires.intersection(missing):
            continue
        if len(c.rows) <= 4096 and 1 <= len(row) <= 64:
            # The direct zero test requires an exact product for unshared operands.
            eligible = unknown if len(unknown) == 1 else unknown.intersection(*row)
            for h in sorted(eligible & missing):
                if (h, h) in row:
                    continue
                factor = {
                    tuple(w for w in m if w != h): k for m, k in row.items() if h in m
                }
                if any(factor):
                    images.append((h, factor, {m: k for m, k in row.items() if h not in m}))
        if len(unknown) != 1:
            continue
        (h,) = unknown
        terms = [m for m in row if len(m) == 2 and h in m]
        if len(terms) != 1 or terms[0] == (h, h):
            continue
        (x,) = set(terms[0]) - {h}
        bad = -row.get((h,), 0) * pow(row[terms[0]], -1, P) % P
        candidates.append((h, x, bad))
    # Expanding the scope must not displace earlier goals from the budget.
    # Use a stable order within each priority, independent of the proof order.
    def priority(t):
        return 0 if t[0] in c.outputs else 1 if t[0] in claims else 2

    candidates.sort(key=priority)
    images.sort(key=priority)
    limits = dict(c.bounds)
    tighten(c.rows, limits)
    rules = Rules(c.rows) if candidates and len(c.rows) <= 4096 else None
    found = {
        h for h, x, bad in candidates[:128]
        if excludes_difference(c, h, x, bad, uses, constants, rules, limits)
    }
    found.update(finite_exclusions(
        c, [p for p in images[:128] if p[0] not in found], equal,
        [p for p in candidates[:128] if p[0] not in found], limits, rules,
    ))
    found.update(affine_exclusions(c, [p for p in candidates[:128] if p[0] not in found], limits, uses))
    if found:
        equal = propagate(equal | found, limits, Rules(c.rows, c.functions))
    return joint_inputs(c, equal, goals)
