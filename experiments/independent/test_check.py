"""Small bounded oracles and controls for the independent proof gate."""

import base64
import gc
import gzip
import json
import os
import subprocess
import tempfile
import unittest
from itertools import product
from pathlib import Path
from unittest.mock import patch

import msgpack
from check import audit, claims
from compact import P, load
from kernel import (
    Rules,
    affine_exclusions,
    cancel,
    cap_images,
    derive,
    forced_bit,
    impossible,
    separated,
    tighten,
    zero_factor,
)
from paired import paired


def field(n):
    return (n % P).to_bytes(32, "big")


def row(linear=(), quadratic=(), const=0):
    return {
        "AssertZero": [
            [[field(a), i, j] for a, i, j in quadratic],
            [[field(a), i] for a, i in linear],
            field(const),
        ]
    }


def bound(w, bits):
    return {"BlackBoxFuncCall": {"RANGE": [{"Witness": w}, bits]}}


def example(d=3, c=1, gate=False, mask=False):
    return [
        bound(0, 1),
        bound(2, 2),
        bound(3, 2),
        bound(4, 2),
        row([(d, 2), (1, 3), (-1, 1)]),
        row([(1, 3), (-1, 4), (c if gate else -c, 0)], const=0 if gate else c),
        row([(0 if mask else 1, 2), (-1, 5)], [(1 if mask else -1, 0, 2)]),
    ]


def oracle(d, c, gate, mask):
    seen = {}
    ambiguous = set()
    for b, q, r in product(range(2), range(4), range(4)):
        z = r + c * (b == gate)
        if 0 <= z <= 3:
            values = [q, r, z, q * (b == mask)]
            first = seen.setdefault((b, d * q + r), values)
            ambiguous.update(i for i, (x, y) in enumerate(zip(first, values), 2) if x != y)
    return ambiguous


class IndependentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.artifact = Path(tmp.name) / "main.json"
        self.proof = Path(tmp.name) / "proof.json"

    def circuit(self, ops, inputs=(0, 1), outputs=(5,)):
        circuit = ["main", ops, inputs, [], outputs, []]
        raw = b"\x03" + msgpack.packb([[circuit], []], use_bin_type=True)
        data = {
            "noir_version": "1.0.0-rc.4",
            "bytecode": base64.b64encode(gzip.compress(raw)).decode(),
        }
        self.artifact.write_text(json.dumps(data))
        return load(self.artifact)

    def test_isolated_decode_preserves_gc_state_and_evidence(self):
        self.addCleanup(gc.enable if gc.isenabled() else gc.disable)
        self.circuit(example())
        expected = audit(self.artifact, witness_sets=True)
        for enabled, configure in ((True, gc.enable), (False, gc.disable)):
            configure()
            self.assertEqual(audit(self.artifact, isolated=True, witness_sets=True), expected)
            self.assertEqual(gc.isenabled(), enabled)

            def reject(*_):
                self.assertFalse(gc.isenabled())
                raise ValueError("decode failed")

            with (
                patch("check.load", side_effect=reject),
                self.assertRaisesRegex(ValueError, "decode failed"),
            ):
                audit(self.artifact, isolated=True)
            self.assertEqual(gc.isenabled(), enabled)

    def report(self, ops):
        c = self.circuit(ops)
        s = {
            "schema": "dovod-coverage-bn254-v9",
            "artifact_sha256": c.digest,
            "fixed": "all-params",
            "program": 0,
            "circuit": 0,
            "outputs": 1,
            "intermediates": 3,
        }
        proof = {"statement": s, "steps": [{"branch": 0}], "covered": [5]}
        self.proof.write_text(json.dumps(proof))
        return {
            "status": "verified",
            "statement": s,
            "targets": 4,
            "covered": [5],
            "remaining": [2, 3, 4],
            "complete": False,
        }

    def test_branch_vs_enumeration(self):
        ambiguous_count = ambiguous_returns = gains = 0
        goals = {2, 3, 4, 5}
        for args in product(range(1, 6), range(-3, 4), (False, True), (False, True)):
            c = self.circuit(example(*args))
            ambiguous = oracle(*args)
            proved = cancel(c, derive(c, [0]), goals) & goals
            self.assertFalse(ambiguous & proved, args)
            ambiguous_count += len(ambiguous)
            ambiguous_returns += 5 in ambiguous
            gains += 5 in proved and 5 not in derive(c)
        self.assertEqual((ambiguous_count, ambiguous_returns), (312, 60))
        self.assertGreater(gains, 0)

    def test_conditional_digit_bound(self):
        # At the largest quotient Q, z must be one and v = r + offset.
        # Reducing the offset by one admits the integer P as a second
        # encoding of zero. Check both assignments against the decoded rows.
        for bits, scale, ids in product(
            (4, 8, 16, 32, 63, 100), (1, -3, 11), ((1, 2, 3, 4, 5, 6), (41, 7, 2, 9, 8, 3))
        ):
            q, r, u, z, h, v = ids
            d = 1 << bits
            cap, rem = divmod(P, d)
            for loose in (0, 1):
                offset = d - rem - loose
                ops = [
                    bound(q, cap.bit_length()), bound(u, cap.bit_length()),
                    bound(r, bits), bound(v, bits),
                    row([(scale, q), (scale, u)], const=-scale * cap),
                    row([(scale * d, q), (scale, r), (-scale, 0)]),
                    row([(cap, h), (1, z)], [(-1, q, h)], -1),
                    row([(offset, z), (-1, v)], [(1, z, r)]),
                ]
                if q > r:
                    ops.reverse()
                c = self.circuit(ops, inputs=(0,), outputs=(q, r))
                equal = derive(c)
                self.assertEqual(equal & {q, r}, set() if loose else {q, r})
                self.assertNotIn(h, equal)
                if loose:
                    for values in ((0, 0, cap, 0, pow(cap, -1, P), 0),
                                   (cap, rem, 0, 1, 0, d - 1)):
                        a = {0: 0, **dict(zip(ids, values, strict=True))}
                        for w, limit in c.bounds.items():
                            self.assertTrue(0 <= a[w] <= limit)
                        for poly in c.rows:
                            total = 0
                            for term, k in poly.items():
                                for w in term:
                                    k *= a[w]
                                total += k
                            self.assertEqual(total % P, 0)

    def test_two_digits_against_small_fields(self):
        for p in (5, 7, 11, 13):
            with patch("kernel.P", p):
                rules = Rules([])
                for d, qmax, rmax in product(range(1, p), range(p), range(p)):
                    if rules.two_digits({1: d, 2: 1}, {1: qmax, 2: rmax}):
                        residues = {(d*q+r) % p for q in range(qmax+1) for r in range(rmax+1)}
                        self.assertEqual(len(residues), (qmax+1)*(rmax+1))

    def test_variable_division_vs_all_small_boxes(self):
        # d*q+r=x and d=r+2*s+k. Enumerate the congruences, including
        # d=0 and wrap in either row, without assuming integer division.
        accepted = rejected_ambiguous = 0
        for p in (5, 7, 11):
            with patch("kernel.P", p):
                for k in (0, 1, 2, p - 1):
                    equation = {(1, 2): p - 2, (3,): p - 2, (0,): 2}
                    order = {(1,): 3, (3,): p - 3, (4,): -6 % p}
                    if k:
                        order[()] = -3 * k % p
                    rules = Rules([equation, order])
                    for D, Q, R, S in product(range(p), repeat=4):
                        limits = {1: D, 2: Q, 3: R, 4: S}
                        rules.division_budget = 100
                        proved = set(rules.consequence(0, {0, 1}, limits))
                        seen = {}
                        ambiguous = False
                        for r, s in product(range(R + 1), range(S + 1)):
                            d = (r + 2 * s + k) % p
                            if d > D:
                                continue
                            for q in range(Q + 1):
                                key = (d, (d * q + r) % p)
                                if seen.setdefault(key, (q, r)) != (q, r):
                                    ambiguous = True
                                    break
                            if ambiguous:
                                break
                        if proved:
                            self.assertEqual(proved, {2, 3})
                            self.assertFalse(ambiguous, (p, k, limits))
                            accepted += 1
                        elif ambiguous:
                            rejected_ambiguous += 1
        self.assertGreater(accepted, 100)
        self.assertGreater(rejected_ambiguous, 100)

    def test_signed_gap_requires_the_sum_of_subtractions(self):
        # d = r + C - s - 2t. Each of the two subtractions fits on its own
        # at C=9, but together they permit d=0 and arbitrary q.
        equation = {(1, 2): 1, (3,): 1, (0,): P - 1}
        limits = dict.fromkeys(range(1, 6), 3)
        for offset in (9, 10):
            bound = {(1,): P - 1, (3,): 1, (4,): P - 1, (5,): P - 2, (): offset}
            proved = set(Rules([equation, bound]).consequence(0, {0, 1}, limits))
            self.assertEqual(proved, {2, 3} if offset == 10 else set())

    def test_split_product_requires_both_bounds_and_exact_guard(self):
        # d=2*a+u, q=2*b+v and a*b=0. At d=4, both (q,r)=(0,0)
        # and (3,1) give zero mod 13 if the last equation is dropped.
        with patch("kernel.P", 13):
            rows = [
                {(1, 2): 1, (3,): 1, (0,): 12},
                {(1,): 12, (3,): 1, (4,): 1, (): 1},
                {(1,): 3, (5,): 7, (6,): 10},
                {(2,): 2, (7,): 9, (8,): 11},
                {(5, 7): 4},
            ]
            limits = {1: 4, 2: 3, 3: 2, 4: 3, 6: 1, 8: 1}
            for d, q, r, s, u, v in product(*(range(n + 1) for n in limits.values())):
                # The upper parts have no range constraint. In particular
                # derive them in the field, not by ordinary floor division.
                a, b = 7 * (d - u) % 13, 7 * (q - v) % 13
                if (d - r - s - 1) % 13 == 0 and a * b % 13 == 0:
                    self.assertLess(d * q + r, 13)
            for equal, expected in (({0, 1}, {2, 3}), ({0}, set()), ({1}, set())):
                self.assertEqual(set(Rules(rows).consequence(0, equal, limits)), expected)
            for change in (
                {},
                {(5, 7): 4, (5,): 9},
                {(5, 7): 4, (): 5},
                {(5, 8): 4},
            ):
                rules = Rules([*rows[:-1], change])
                self.assertFalse(rules.consequence(0, {0, 1}, limits))
            for w in (2, 3, 4, 6, 8):
                less = limits.copy()
                del less[w]
                self.assertFalse(Rules(rows).consequence(0, {0, 1}, less), w)
            rules = Rules(rows)
            rules.division_budget = 0
            self.assertFalse(rules.consequence(0, {0, 1}, limits))

    def test_joint_input_masks_vs_enumeration(self):
        # z=b*c, (z-k)*x=0, w=(a*b+e*c+f*z+g)*x. A free x is
        # harmless only if its coefficient vanishes in every such leaf.
        accepted = rejected = 0
        for k, a, e, f, g in product((0, 1), *[range(-1, 2)] * 4):
            ops = [
                bound(0, 1),
                bound(1, 1),
                bound(3, 1),
                row([(-1, 2)], [(1, 0, 1)]),
                row([(-k, 3)], [(1, 2, 3)]),
                row([(g, 3), (-1, 5)], [(a, 0, 3), (e, 1, 3), (f, 2, 3)]),
            ]
            c = self.circuit(ops)
            outputs = [
                {(a * b + e * t + f * b * t + g) * x % P for x in (0, 1) if (b * t - k) * x == 0}
                for b, t in product((0, 1), repeat=2)
            ]
            equal = cancel(c, derive(c), {3, 5})
            self.assertNotIn(3, equal)
            self.assertEqual(5 in equal, all(len(ys) == 1 for ys in outputs), (k, a, e, f, g))
            if 5 in equal:
                accepted += 1
            else:
                rejected += 1
        self.assertGreater(accepted, 0)
        self.assertGreater(rejected, 0)

    def test_joint_inputs_require_full_domain_and_shared_selectors(self):
        # w=b is free if b is a private witness outside the input set.
        c = self.circuit([bound(0, 1), bound(1, 1), row([(1, 1), (-1, 5)])], inputs=(0,))
        self.assertNotIn(5, cancel(c, derive(c), {5}))
        # x can differ at b=2. A two-bit range cannot be split into 0 and 1.
        c = self.circuit([bound(0, 2), row([(-2, 5)], [(1, 0, 5)])], inputs=(0,))
        self.assertNotIn(5, cancel(c, derive(c), {5}))

    def test_conditional_bounds_stay_local(self):
        with patch("kernel.P", 13):
            # 4*q+r, q<=3, r<=3. At q=3 alone the row forces r=0.
            rules = Rules([{(1, 3): 1, (3,): 10, (2,): 1}])
            limits = {1: 3, 2: 3}
            self.assertTrue(rules.two_digits({1: 4, 2: 1}, limits))
            self.assertEqual(limits, {1: 3, 2: 3})
            rules.case_budget = 0
            self.assertFalse(rules.two_digits({1: 4, 2: 1}, limits))
            # 7+7=1 mod 13. Complement bounds cannot be used across wrap.
            limits = {1: 7, 2: 7}
            tighten([{(1,): 1, (2,): 1, (): 12}], limits)
            self.assertEqual(limits, {1: 7, 2: 7})

    def test_false_verification_cannot_override_ambiguity(self):
        for args in [(3, 0, False, False), (3, 1, False, True)]:
            self.assertIn(5, oracle(*args))
            receipt = self.report(example(*args))
            with patch("paired.subprocess.check_output", return_value=json.dumps(receipt)):
                result = paired("stub", self.artifact, self.proof)
            self.assertEqual(result["status"], "inconclusive")
            self.assertEqual(result["proved_by_both"], 0)

    def test_independent_success_requires_matching_receipt(self):
        receipt = self.report(example())
        self.assertEqual(audit(self.artifact, self.proof)["status"], "proved")
        for change in (
            {"status": "unknown"},
            {"complete": True},
            {"remaining": []},
            {"covered": [True]},
            {"statement": {}},
            {"targets": 1},
        ):
            with (
                patch("paired.subprocess.check_output", return_value=json.dumps(receipt | change)),
                self.assertRaises(ValueError),
            ):
                paired("stub", self.artifact, self.proof)

    def test_claim_scope(self):
        self.report(example())
        c = load(self.artifact)
        proof = json.loads(self.proof.read_text())
        for change in (
            {"fixed": "public"},
            {"artifact_sha256": "0" * 64},
            {"program": False},
            {"circuit": 1},
            {"outputs": 0},
            {"intermediates": 0},
            {"schema": "dovod-coverage-bn254-v8"},
        ):
            with self.assertRaises(ValueError):
                claims(c, proof | {"statement": proof["statement"] | change})
        for change in (
            {"covered": []},
            {"covered": [5, 5]},
            {"covered": [1]},
            {"covered": [6]},
            {"dependencies": {}},
            {"steps": [{"branch": 0}] * 9},
        ):
            with self.assertRaises(ValueError):
                claims(c, proof | change)
        self.artifact.write_bytes(self.artifact.read_bytes() + b" ")
        with self.assertRaises(ValueError):
            audit(self.artifact, self.proof)

    def test_selector_must_be_shared_and_binary(self):
        for c in [self.circuit(example()[1:]), self.circuit(example(), inputs=(1,))]:
            with self.assertRaises(ValueError):
                derive(c, [0])

    def test_incremental_branch_keeps_conditions_local(self):
        # b is a shared bit. At b=0 only u is forced and at b=1 only v is.
        # Allowing either leaf to modify the base index would certify u or v.
        ops = [
            bound(0, 1),
            bound(1, 1),
            row([(1, 2)], [(-1, 0, 2)]),
            row(quadratic=[(1, 0, 3)]),
            row([(1, 4), (-1, 2), (-1, 3)]),
        ]
        c = self.circuit(ops, outputs=(4,))
        for bits in ([0], [1, 0], [0, 1, 0]):
            self.assertEqual(derive(c, bits), {0, 1})
        with self.assertRaises(ValueError):
            derive(c, [0, 2])

    def test_branch_cascade_vs_enumeration(self):
        # t=1-b, u=t*t. Each gate is linear in b or u. In a leaf
        # a nonzero first gate fixes x=0, otherwise x is free.
        gains = ambiguous = 0
        for a, b, d, e in product(range(-1, 2), repeat=4):
            ops = [
                bound(0, 1),
                bound(1, 1),
                row([(1, 0), (1, 2)], const=-1),
                row([(-1, 3)], [(1, 2, 2)]),
                row([(b, 1)], [(a, 0, 1)]),
                row([(e, 1), (-1, 4)], [(d, 3, 1)]),
            ]
            c = self.circuit(ops, inputs=(0,), outputs=(4,))
            proved = derive(c, [0])
            if (a, b, d, e) == (-1, 1, 1, 0):
                # At bit=1, x is free. Only t=0 followed by u=0 removes x.
                self.assertIn(4, proved)
                self.assertNotIn(1, proved)
            for bit in (0, 1):
                values = {
                    (d * (1 - bit) ** 2 + e) * x % P for x in (0, 1) if (a * bit + b) * x == 0
                }
                if len(values) > 1:
                    self.assertNotIn(4, proved)
                    ambiguous += 1
            gains += 4 in proved and 4 not in derive(c)
        self.assertGreater(gains, 0)
        self.assertGreater(ambiguous, 0)

    def test_bounded_sum_prefix_and_missing_last_constraint(self):
        # Generate the rule for arbitrary prime widths. Product variables
        # track agreement with the high bits of p-1. Removing the last
        # guard permits both 0 and p, with identical residue.
        for p in (5, 7, 11, 13, 17, 19, 23, 29, 31, P):
            with patch("kernel.P", p):
                n = p.bit_length()
                weights = {i: 1 << i for i in range(n)}
                limits = dict.fromkeys(weights, 1)
                rows = []
                prefix = n - 1
                for i in reversed(range(n - 1)):
                    relation = {(i, prefix): 1}
                    if (p - 1) & (1 << i):
                        prefix = n + i
                        relation[(prefix,)] = p - 1
                    rows.append(relation)
                self.assertTrue(Rules(rows).bounded_sum(weights, limits))
                self.assertFalse(Rules(rows[:-1]).bounded_sum(weights, limits))
                # Reducing the work limit must never complete an invalid proof.
                for budget in (0, 1, 2, 10, 64):
                    rules = Rules(rows[:-1])
                    rules.box_budget = budget
                    self.assertFalse(rules.bounded_sum(weights, limits))

    def test_interval_prefix_vs_all_triples(self):
        # Non-binary, possibly gapped weights. The allowed triples are
        # constrained by x+a<=2, x*y<=1 and optionally x*y*z=0.
        proved = ambiguous = 0
        for p, mid, top, a, guard in product((11, 13, 17, 19), (3, 4), (7, 9, 10), (0, 1), (0, 1)):
            with patch("kernel.P", p):
                limits = {0: 2, 1: 2, 2: 2, 3: 2, 4: 1}
                weights = {0: 1, 1: mid, 2: top}
                rows = [{(2,): 1, (3,): p - 1}, {(1, 2): 1, (4,): p - 1}]
                if a:
                    rows[0][()] = a
                if guard:
                    rows.append({(0, 4): 1})
                values = [
                    (top * x + mid * y + z) % p
                    for x, y, z in product(range(3), repeat=3)
                    if x + a <= 2 and x * y <= 1 and not (guard * x * y * z)
                ]
                ok = Rules(rows).bounded_sum(weights, limits)
                if ok:
                    self.assertEqual(len(values), len(set(values)))
                    proved += 1
                ambiguous += len(values) != len(set(values))
                if (p, mid, top, a) == (13, 3, 9, 1):
                    self.assertEqual(ok, bool(guard))
        self.assertGreater(proved, 0)
        self.assertGreater(ambiguous, 0)

    def test_zero_factor_never_discards_a_modular_root(self):
        hits = 0
        for p in (5, 7, 11):
            with patch("kernel.P", p):
                for a, b in product(range(1, p), repeat=2):
                    # (a*x + b)*z = 0. Keep z unbounded.
                    poly = {(1, 2): a, (2,): b}
                    for lo in range(p):
                        for hi in range(lo, p):
                            forced = zero_factor(poly, {1: hi}, {1: lo})
                            if forced is not None:
                                hits += 1
                                self.assertEqual(forced, (2, 0))
                                self.assertTrue(all((a * x + b) % p for x in range(lo, hi + 1)))
        self.assertGreater(hits, 0)

    def test_prefix_bit_vs_bounded_field_solutions(self):
        hits = ambiguous = 0
        for p in (5, 7, 11):
            with patch("kernel.P", p):
                for a, b, offset in product(range(1, p), range(1, p), range(p)):
                    poly = {(1,): a, (2,): b}
                    if offset:
                        poly[()] = offset
                    for lo, hi in ((0, 2), (1, p - 2), (p - 2, p - 1)):
                        bits = {
                            bit
                            for bit in (0, 1)
                            for x in range(lo, hi + 1)
                            if (a * bit + b * x + offset) % p == 0
                        }
                        forced = forced_bit(poly, {1: 1, 2: hi}, {2: lo})
                        if forced is not None and bits:
                            self.assertEqual(forced[0], 1)
                            self.assertEqual(bits, {forced[1]})
                            hits += 1
                        ambiguous += len(bits) == 2
        self.assertGreater(hits, 0)
        self.assertGreater(ambiguous, 0)

    def test_incremental_branch_pairs_new_and_original_equations(self):
        # x*h + z = 1, x*z = 0 determine z. Mask either equation by
        # b*r and (1-b)*r in two copies. One copy is active in each leaf.
        for mask_guard in (False, True):

            def relation(guard, linear=(), products=()):
                if guard:
                    return row(linear, [(1, 1, 3), *products])
                return row([(1, 3), *linear], [(1, 1, 2), *products], -1)

            ops = [
                bound(0, 1),
                relation(not mask_guard),
                relation(mask_guard, (), [(1, 0, 4)]),
                relation(mask_guard, [(1, 4)], [(-1, 0, 4)]),
                row([(1, 5), (-1, 3)]),
            ]
            c = self.circuit(ops)
            self.assertNotIn(5, derive(c))
            self.assertTrue({3, 5} <= derive(c, [0]))
            self.assertNotIn(2, derive(c, [0]))
            # With only one mask the other branch keeps a free variable.
            self.assertNotIn(5, derive(self.circuit(ops[:3] + ops[4:]), [0]))

    def test_no_silent_fallback(self):
        invalid = row()
        invalid["AssertZero"][2] = P.to_bytes(32, "big")
        for op in [
            invalid,
            {"Unsupported": []},
            bound(True, 1),
            {"MemoryOp": [0, [True, 1, 2]]},
            {"BlackBoxFuncCall": {"Poseidon2Permutation": [[], []]}},
        ]:
            with self.assertRaises(ValueError):
                self.circuit([op])
        self.circuit([], outputs=())
        with self.assertRaises(ValueError):
            audit(self.artifact)
        self.artifact.write_text('{"bytecode":"a","bytecode":"b"}')
        with self.assertRaisesRegex(ValueError, "repeated"):
            load(self.artifact)

    def test_opaque_function_requires_all_arguments(self):
        args = [{"Witness": i} for i in range(4)]
        op = {"BlackBoxFuncCall": {"Poseidon2Permutation": [args, [4, 5, 6, 7]]}}
        for n in range(5):
            c = self.circuit([op], inputs=list(range(n)))
            self.assertEqual(5 in derive(c), n == 4)

    def test_memory_requires_slots_and_index(self):
        ops = [{"MemoryInit": [0, [0, 1], "Memory"]}, {"MemoryOp": [0, [False, 2, 5]]}]
        for inputs in [(0, 1), (0, 2), (1, 2), (0, 1, 2)]:
            c = self.circuit(ops, inputs)
            self.assertEqual(5 in derive(c), len(inputs) == 3)

    def test_writes_bind_only_subsequent_reads_in_the_same_block(self):
        ops = [
            {"MemoryInit": [0, [0, 1], "Memory"]},
            {"MemoryInit": [1, [0, 1], "Memory"]},
            {"MemoryOp": [0, [False, 2, 5]]},
            {"MemoryOp": [0, [True, 3, 4]]},
            {"MemoryOp": [0, [False, 2, 6]]},
            {"MemoryOp": [1, [False, 2, 7]]},
        ]
        for missing in range(6):
            c = self.circuit(ops, [i for i in range(5) if i != missing], [5, 6, 7])
            expected = set() if missing < 3 else {5, 7} if missing < 5 else {5, 6, 7}
            self.assertEqual(derive(c) & c.outputs, expected)
            self.assertEqual(c.wires, set(range(8)))

    def test_compression_needs_the_entire_block_and_state(self):
        args = [{"Witness": i} for i in range(24)]
        dst = list(range(24, 32))
        op = {"BlackBoxFuncCall": {"Sha256Compression": [args[:16], args[16:], dst]}}
        for missing in range(25):
            c = self.circuit([op], [i for i in range(24) if i != missing], dst)
            self.assertEqual(c.outputs & derive(c), set(dst) if missing == 24 else set())
        with self.assertRaises(ValueError):
            self.circuit([{"BlackBoxFuncCall": {"Sha256Compression": [args[:16], [], dst]}}])

    def test_aggregation_only_registers_wires(self):
        a = [{"Witness": i} for i in range(5)]
        args = [[a[0]], [a[1]], [a[2]], a[3], 0, a[4]]
        c = self.circuit([{"BlackBoxFuncCall": {"RecursiveAggregation": args}}], [0], [])
        self.assertEqual(c.wires, set(range(5)))
        self.assertEqual(derive(c), {0})
        with self.assertRaises(ValueError):
            self.circuit([{"BlackBoxFuncCall": {"RecursiveAggregation": args[:-1]}}])

    def test_conditional_relation_cannot_supply_an_output_equality(self):
        x = {"Witness": 0}
        args = [[x] * 32, [x] * 32, [x] * 64, [x] * 32, {"Witness": 1}, 5]
        c = self.circuit([{"BlackBoxFuncCall": {"EcdsaSecp256r1": args}}])
        self.assertEqual(c.wires, {0, 1, 5})
        self.assertNotIn(5, derive(c))

    def test_bitwise_width_bounds_operands_and_result_without_fixing_them(self):
        for op, width in product(("AND", "XOR"), (2, 3)):
            args = [{"Witness": 1}, {"Witness": 2}, width, 3]
            operation = {"BlackBoxFuncCall": {op: args}}
            for prefix in (True, False):
                ops = [bound(1, 2), operation]
                if not prefix:
                    ops.reverse()
                c = self.circuit(ops, inputs=(0,), outputs=(3,))
                cap = (1 << width) - 1
                self.assertEqual(c.bounds, {1: 3, 2: cap, 3: cap})
                self.assertFalse(derive(c) & {1, 2, 3})
                # z = 4*x + y. With three bits, z=4 allows (1,0) or (0,4).
                c = self.circuit(
                    [*ops, row([(4, 1), (1, 2), (-1, 0)])], inputs=(0,), outputs=(3,)
                )
                self.assertEqual(derive(c) & {1, 2, 3}, {1, 2, 3} if width == 2 else set())

    def test_bitwise_receives_both_operands(self):
        for op in ("AND", "XOR"):
            args = [{"Witness": 0}, {"Witness": 1}, 8, 5]
            ops = [{"BlackBoxFuncCall": {op: args}}]
            self.assertIn(5, derive(self.circuit(ops)))
            for i in [0, 1]:
                self.assertNotIn(5, derive(self.circuit(ops, inputs=(i,))))

    @unittest.skipUnless(os.getenv("DOVOD"), "set DOVOD for Rust replay")
    def test_large_is_explicit_and_never_relaxes_the_claim(self):
        self.circuit(example())
        data = self.artifact.read_bytes()
        self.artifact.write_bytes(data.ljust(8 * 1024 * 1024 + 1))
        with self.assertRaises(ValueError):
            load(self.artifact)
        with self.assertRaises(ValueError):
            paired(os.environ["DOVOD"], self.artifact)
        result = paired(os.environ["DOVOD"], self.artifact, large=True)
        self.assertEqual(result["status"], "proved")
        self.assertEqual(result["proved_by_both"], 1)
        self.artifact.write_bytes(data.ljust(16 * 1024 * 1024 + 1))
        with self.assertRaises(ValueError):
            load(self.artifact, large=True)

    def test_cancel_only_after_excluding_zero(self):
        # x*z=0, x*h+z=1. At x=0, z=1 and h is unconstrained.
        ops = [row(quadratic=[(1, 0, 2)]), row([(1, 2)], [(1, 0, 5)], -1)]
        c = self.circuit(ops)
        self.assertIn(2, derive(c))
        self.assertNotIn(5, cancel(c, derive(c), {5}))
        c = self.circuit(ops + [row([(1, 2)])])
        self.assertNotIn(5, derive(c))
        self.assertIn(5, cancel(c, derive(c), {5}))

    def test_shifted_indicators_vs_enumeration(self):
        # (x-g)*z=0 and (x-s)*h+k*z+c=0. The two offsets need not agree.
        # Only x is shared. Products and sums lie in [-15,15].
        digits = range(4)
        proved_count = 0
        ambiguous_count = 0
        for g, s, k, const in product(digits, digits, (-1, 1), range(-3, 4)):
            ops = [
                bound(0, 2),
                bound(2, 2),
                bound(5, 2),
                row([(-g, 2)], [(1, 0, 2)]),
                row([(-s, 5), (k, 2)], [(1, 0, 5)], const),
            ]
            c = self.circuit(ops, inputs=(0,))
            proved = cancel(c, derive(c), {2, 5}) & {2, 5}
            proved_count += len(proved)
            for x in digits:
                pairs = [
                    (z, h)
                    for z, h in product(digits, repeat=2)
                    if (x - g) * z == 0 and (x - s) * h + k * z + const == 0
                ]
                for i, w in enumerate((2, 5)):
                    if len({pair[i] for pair in pairs}) > 1:
                        ambiguous_count += 1
                        self.assertNotIn(w, proved, (g, s, k, const, x))
        self.assertGreater(ambiguous_count, 0)
        self.assertGreater(proved_count, 0)

    def test_zero_pivot_with_conditional_constant(self):
        # x*z=0 and x*h+z=c. For x=0 we get z=c, then v=c+k
        # and v*(h-t)=0. If c+k=0 the extra constraint is vacuous.
        digits = range(4)
        proved = ambiguous = 0
        for c, k, t in product(digits, range(-3, 4), digits):
            ops = [
                bound(0, 2),
                bound(1, 2),
                bound(4, 2),
                row(quadratic=[(1, 0, 1)]),
                row([(1, 1)], [(1, 0, 4)], -c),
                row([(1, 1), (-1, 3)], const=k),
                row([(-t, 3)], [(1, 3, 4)]),
            ]
            circuit = self.circuit(ops, inputs=(0,), outputs=(4,))
            equal = cancel(circuit, derive(circuit), {4})
            for x in digits:
                answers = {
                    h
                    for z, h in product(digits, repeat=2)
                    if x * z == 0 and x * h + z == c and (z + k) * (h - t) == 0
                }
                if len(answers) > 1:
                    self.assertNotIn(4, equal)
                    ambiguous += 1
            self.assertEqual(4 in equal, c + k != 0)
            proved += 4 in equal
        self.assertEqual((proved, ambiguous), (96, 16))

    def test_pivot_gap_vs_possible_bit_values(self):
        # x*h+z=1, x*z=0. Only x=0 leaves h free. At x=0 the
        # residual k=a*b+s may have holes inside its interval hull.
        for a, k in product(range(1, 10), range(-2, 15)):
            c = self.circuit(
                [
                    bound(3, 1),
                    bound(4, 2),
                    row(quadratic=[(1, 0, 2)]),
                    row([(1, 2)], [(1, 0, 5)], -1),
                    row([(1, 0), (a, 3), (1, 4)], const=-k),
                ],
                inputs=(0,),
            )
            possible = {a * b + s for b, s in product((0, 1), range(4))}
            self.assertEqual(5 in cancel(c, derive(c), {5}), k not in possible, (a, k))

    def test_pivot_finite_images_use_the_same_bit_on_both_paths(self):
        for width, t in product((1, 2), range(37)):
            c = self.circuit(
                [
                    bound(0, width),
                    bound(1, 1),
                    row([(-t, 4)], [(1, 3, 4)]),
                    row([(-7, 3)], [(7, 2, 2), (-7, 0, 2)]),
                    row([(2, 0), (3, 1), (-1, 2)], const=1),
                ],
                inputs=(0, 1),
                outputs=(4,),
            )
            values = {
                (1 + 2 * b + 3 * d) * (1 + b + 3 * d)
                for b, d in product(range(1 << width), (0, 1))
            }
            equal = cancel(c, derive(c), {4})
            if width == 1 or t in values:
                self.assertEqual(4 in equal, t not in values, (width, t))

    def test_joint_image_excludes_only_simultaneous_zeros(self):
        for t, u in product((-1, 0, 3, 10, 12, 24), range(7)):
            c = self.circuit(
                [
                    bound(0, 1),
                    bound(1, 1),
                    row([(-t, 4)], [(1, 3, 4), (-1, 2, 4), (1, 0, 2)], -u),
                    row([(-7, 3)], [(7, 2, 2), (-7, 0, 2)]),
                    row([(2, 0), (3, 1), (-1, 2)], const=1),
                ],
                inputs=(0, 1),
                outputs=(4,),
            )
            # Enumerate both input bits. With A=0 and B!=0 there is no solution.
            free = False
            for b, d in product((0, 1), repeat=2):
                x = 1 + 2 * b + 3 * d
                free |= x * (x - b) - x == t and x * b == u
            self.assertEqual(4 in cancel(c, derive(c), {4}), not free, (t, u))

    def test_unshared_multiplier_requires_an_exact_product(self):
        for offset, rhs in product((0, 1), repeat=2):
            c = self.circuit(
                [
                    bound(1, 1),
                    row([(1, 1), (-1, 2)], const=offset),
                    row(quadratic=[(1, 2, 3)], const=-rhs),
                ],
                inputs=(),
                outputs=(3,),
            )
            if not offset and rhs:
                # b=0 is impossible, so the surviving solution may be unique.
                continue
            self.assertEqual(3 in cancel(c, derive(c), {3}), offset == 1 and rhs == 0)

    def test_finite_ratio_matches_two_assignments_at_each_input(self):
        reached = 0
        for bit, s, t, v in product((False, True), (-1, 1, 2), range(-1, 3), range(-1, 3)):
            ops = [
                bound(1, 1),
                row([(1, 2), (-1, 0), (-v, 1)], [(s, 1, 2), (-t, 0, 1)], -1),
            ]
            if bit:
                ops.append(bound(0, 1))
            c = self.circuit(ops, inputs=(0,), outputs=(2,))
            # At u=0, h=x+1. For u=1 try two distinct x and, if allowed,
            # the field root of the numerator for the zero-denominator case.
            inputs = {0, 1}
            if not bit and t != -1:
                inputs.add(-(1 + v) * pow(1 + t, -1, P) % P)
            unique = True
            for x in inputs:
                rhs = ((1 + t) * x + 1 + v) % P
                unique &= rhs != 0 if s == -1 else rhs == (1 + s) * (x + 1) % P
            self.assertEqual(2 in cancel(c, derive(c), {2}), unique, (bit, s, t, v))
            reached += unique
        self.assertEqual(reached, 19)

    def test_affine_exclusions_never_use_a_partial_union(self):
        c = self.circuit([
            bound(3, 1),
            row([(1, 0), (1, 1), (-1, 2)]),
            row([(1, 0), (1, 1), (-1, 3)], const=-1),
            row([(-2, 4)], [(1, 2, 4)]),
        ], inputs=(0, 1), outputs=(4,))
        uses = Rules(c.rows).uses
        checks = [(10, 2, 0), (11, 2, 2), (12, 4, 1)]
        for fuel in range(200):
            proved = affine_exclusions(c, checks, c.bounds, uses, budget=fuel)
            self.assertTrue(proved <= {10}, fuel)
        self.assertEqual(proved, {10})

    def test_affine_branches_include_the_last_assignment(self):
        for width, t, reverse in product((2, 3, 4), (0, 1, 4, 9, 25, 36, 49, 100, 121), (0, 1)):
            ops = [
                bound(0, width), bound(1, 3), bound(2, 1), bound(3, 1),
                row([(1, 0), (1, 1), (-8, 2)], const=-2),
                row([(1, 0), (-1, 1), (-8, 3)], const=-2),
                row([(-1, 4)], [(1, 0, 0)]),
                row([(-t, 5)], [(1, 4, 5)]),
            ]
            c = self.circuit(ops[::-1] if reverse else ops, inputs=(0,), outputs=(5,))
            possible = any(
                x + y in (2, 10) and x - y in (2, 10) and x * x == t
                for x, y in product(range(1 << width), range(8))
            )
            self.assertEqual(5 in cancel(c, derive(c), {5}), not possible, (width, t, reverse))

    def test_zero_branch_checks_all_pairs_before_propagating_a_digit(self):
        coeffs = [(3, 5), (-3, 5), (3, -5), (-6, -2), (2, 1), ((P - 1) // 2, 1)]
        for (a, b), t in product(coeffs, range(-24, 25)):
            k = 0 if a == (P - 1) // 2 else 1
            ops = [
                bound(1, 2), bound(2, 2),
                row([(-k, 3)], [(1, 1, 3)], -1),
                row([(a, 1), (b, 2), (-1, 0)], const=-t),
                row([(1, 4)], [(1, 0, 5)], -1),
                row(quadratic=[(1, 0, 4)]),
            ]
            c = self.circuit(ops, inputs=(0,), outputs=(5,))
            possible = any(
                x != k and (a * x + b * y - t) % P == 0
                for x, y in product(range(4), repeat=2)
            )
            self.assertEqual(5 in cancel(c, derive(c), {5}), not possible, (a, b, t))

    def test_product_at_cap_uses_only_conditional_ranges(self):
        for gate, bounded, offset in product((False, True), (False, True), (-65026, -1, 0)):
            ops = [
                bound(0, 8), bound(2, 2), bound(3, 2),
                row([(pow(3, -1, P), 2), (-1, 3)], [(1, 0, 1)], offset),
                row([(3, 5), (1, 4)], [(-1, 2, 5)], -1),
                row([(3, 4)], [(-1, 2, 4)]),
            ]
            if gate:
                # With z=1 the two-bit value t=z*(r+3) forces r=0.
                ops.extend([bound(6, 2), row([(3, 4), (-1, 6)], [(1, 3, 4)])])
            if bounded:
                ops.append(bound(1, 8))
            c = self.circuit(ops, inputs=(0, 1), outputs=(5,))
            before = c.bounds.copy()
            got = cancel(c, derive(c), c.wires - c.inputs)
            self.assertEqual(5 in got, gate and bounded and offset == 0)
            self.assertEqual(c.bounds, before)

    def test_cap_uses_all_product_values_including_the_last_bit(self):
        reachable = {x * (1 + 2 * b) for x, b in product(range(8), range(2))}
        for t in range(-1, 24):
            c = self.circuit([
                bound(0, 3), bound(1, 1), bound(2, 2),
                row([(-3, 3)], [(1, 0, 4), (1, 2, 3)], -t),
                row([(-3, 5)], [(1, 2, 5)]),
                row([(2, 1), (-1, 4)], const=1),
            ], inputs=(0, 1, 2, 3), outputs=(5,))
            self.assertEqual(5 in cancel(c, derive(c), {5}), t not in reachable, t)
            for budget in (0, 8, 100):
                result = cap_images(
                    c, [(5, 2, 3)], {1}, {4: ({1}, c.rows[-1])},
                    c.bounds, Rules(c.rows), budget,
                )
                self.assertEqual(5 in result, t not in reachable and budget == 100)

    def test_finite_ratio_closes_only_infeasible_zero_branches(self):
        reachable = {3 * x + 5 * y for x, y in product(range(8), repeat=2)}
        for t in range(-1, 58):
            c = self.circuit(
                [
                    bound(0, 3),
                    bound(1, 3),
                    bound(2, 1),
                    row([(-3, 0), (-5, 1), (1, 3)], [(-1, 2, 3)], t),
                ],
                inputs=(0, 1),
                outputs=(3,),
            )
            goals = {2, 3}
            actual = cancel(c, derive(c), goals) & goals
            self.assertEqual(actual, set() if t in reachable else goals, t)

    def test_expanding_scope_preserves_claims_at_budget_limit(self):
        # x=1 forces all h_i=0 via x*h_i=0. Only 128 pivots fit.
        ops = [row([(1, 0)], const=-1)]
        goals = set(range(2, 132))
        ops.extend(row(quadratic=[(1, 0, i)]) for i in sorted(goals))
        c = self.circuit(ops, outputs=(131,))
        claims = {130}
        equal = cancel(c, derive(c), goals, claims)
        self.assertEqual(len(goals & equal), 128)
        self.assertTrue({130, 131} <= equal)

    def test_affine_inverse_requires_a_nonzero_constant_and_every_input(self):
        # h * (2 + x0 - x1 + ... + x34) = c. With c=0 choose the sum
        # to cancel 2. With x34 free it can compensate a change in h.
        terms = [((-1) ** w, w, 35) for w in range(35)]
        for rhs, count, expected in [(7, 35, True), (0, 35, False), (7, 34, False)]:
            ops = [row([(2, 35)], terms, -rhs), row([(1, 35), (-1, 36)])]
            c = self.circuit(ops, inputs=list(range(count)), outputs=(36,))
            self.assertEqual(36 in derive(c), expected)
        # h^2 = 1 has two distinct solutions. h*x + y = 1 can have
        # arbitrary h even when x and y are fixed (x=0, y=1).
        for op in [
            row(quadratic=[(1, 2, 2)], const=-1),
            row([(1, 1)], [(1, 0, 2)], -1),
            row(quadratic=[(1, 0, 2), (1, 2, 2)], const=-1),
        ]:
            self.assertNotIn(2, derive(self.circuit([op], outputs=(2,))))

    def test_affine_inverse_does_not_determine_individual_summands(self):
        # h*(x+y)=1 only fixes the sum for a fixed h.
        op = row(quadratic=[(1, 0, 2), (1, 1, 2)], const=-1)
        self.assertEqual(derive(self.circuit([op], inputs=(2,), outputs=(0, 1))), {2})
        # A nonzero constant product still works in either direction.
        for w in (0, 1):
            op = row(quadratic=[(2, 0, 1)], const=1)
            self.assertIn(1 - w, derive(self.circuit([op], inputs=(w,), outputs=(1 - w,))))

    @unittest.skipUnless(os.getenv("DOVOD"), "set DOVOD for static checks")
    def test_affine_inverse_against_small_pairs(self):
        # A pair inside this small box already refutes uniqueness over BN254.
        # Absence of such a pair does not establish uniqueness.
        circuits = []
        ambiguous, positive, independent = set(), set(), set()
        for i, (k, c, a, b, q) in enumerate(product((-1, 0, 1), repeat=5)):
            linear = [(k, 2), (a, 1)]
            products = [(1, 0, 2), (-1, 1, 2), (b, 0, 1), (q, 2, 2)]
            op = row([t for t in linear if t[0]], [t for t in products if t[0]], c)
            circuits.append([f"f{i}", [op], [0, 1], [], [2], []])
            if 2 in derive(self.circuit([op], outputs=(2,))):
                independent.add(i)
            if c and not (a or b or q):
                positive.add(i)
            for x, y in product(range(3), repeat=2):
                values = [
                    h for h in range(3)
                    if ((x - y + k) * h + c + a * y + b * x * y + q * h * h) % P == 0
                ]
                if len(values) > 1:
                    ambiguous.add(i)
                    break
        raw = b"\x03" + msgpack.packb([circuits, []], use_bin_type=True)
        obj = {"bytecode": base64.b64encode(gzip.compress(raw)).decode()}
        self.artifact.write_text(json.dumps(obj))
        report = json.loads(subprocess.check_output([
            os.environ["DOVOD"], "scan", self.artifact, "--no-solve", "--no-refine",
            "--targets", "returns", "--fixed", "all-params", "--format", "json",
        ]))
        results = report["programs"][0]["circuits"]
        self.assertEqual(len(results), len(circuits))
        static = {r["index"] for r in results if r["targets"][0]["status"] == "verified"}
        self.assertEqual(len(ambiguous), 105)
        self.assertFalse(ambiguous & (static | independent))
        self.assertEqual(len(positive), 6)
        self.assertTrue(positive <= static & independent)

    def test_interval_checks_respect_modular_wrap(self):
        self.assertFalse(separated({0: 1, 1: 2}, {0: 1, 1: P // 2}))
        self.assertFalse(impossible({(0,): 2, (): 1}, {0: P // 2}))
        self.assertTrue(impossible({(0,): 2, (): 1}, {0: P // 2 - 1}))
        self.assertFalse(impossible({(0,): P - 2, (): P - 1}, {0: P // 2}))

    @unittest.skipUnless(os.getenv("DOVOD"), "set DOVOD for Rust replay")
    def test_long_prefix_and_many_indicator_consumers(self):
        prefix = [row([(1, w), (1, w + 1), (1, w + 2)]) for w in range(1000, 1000 + 3 * 8193, 3)]
        indicator = [row([(1, 2)], [(1, 0, 1)], -1), row(quadratic=[(1, 0, 2)])]
        indicator.extend(row(quadratic=[(1, 2, i)]) for i in range(10, 310))
        # x*h+z=1, x*z=0, x*u=c, x=b0+2*b1+4*b2. Full coverage
        # of the two returns h and b0 requires both independent premises.
        for rhs, width, count in [(1, 1, 2), (0, 1, 1), (1, 2, 1), (0, 2, 0)]:
            ops = [
                row(quadratic=[(1, 0, 3)], const=-rhs),
                bound(4, width),
                bound(5, 1),
                bound(6, 1),
                row([(-1, 0), (1, 4), (2, 5), (4, 6)]),
            ]
            self.circuit(prefix + indicator + ops, inputs=(0,), outputs=(1, 4))
            result = paired(os.environ["DOVOD"], self.artifact)
            self.assertEqual(result["outputs_proved_by_both"], count)
            self.assertEqual(result["status"], "proved" if count == 2 else "inconclusive")
            self.assertEqual(result["claims"], result["proved_by_both"])

    @unittest.skipUnless(os.getenv("DOVOD"), "set DOVOD for Rust replay")
    def test_compiled_noir(self):
        examples = Path(__file__).resolve().parents[2] / "examples" / "certificates"
        binary = os.environ["DOVOD"]
        result = paired(binary, examples / "choose.json", full=True)
        self.assertEqual((result["status"], result["proved_by_both"]), ("proved", 4))
        digits = examples / "hex_digits.json"
        result = paired(binary, digits)
        self.assertEqual((result["status"], result["outputs_proved_by_both"]), ("proved", 64))
        self.assertEqual((result["targets"], result["proved_by_both"]), (675, 611))
        self.assertEqual(paired(binary, digits, full=True)["status"], "inconclusive")
        for name, targets in (("div_u8", 5), ("div_u128", 9), ("unit_counts", 19)):
            result = paired(binary, examples / (name + ".json"), full=True)
            self.assertEqual(result["status"], "proved", name)
            self.assertEqual((result["targets"], result["proved_by_both"]), (targets, targets))
        for name in ("nested_u128", "reordered_u128", "nested_signed_div"):
            result = paired(binary, examples / (name + ".json"))
            self.assertEqual(result["status"], "proved", name)
            self.assertEqual(result["outputs_proved_by_both"], 1)
            self.assertLess(result["proved_by_both"], result["targets"])
        # A valid Rust proof may require theory outside this kernel.
        result = paired(binary, examples / "common_value.json")
        self.assertEqual(result["claims"], 5)
        self.assertEqual(result["status"], "inconclusive")

    @unittest.skipUnless(os.getenv("DOVOD"), "set DOVOD for Rust replay")
    def test_live_pair(self):
        self.circuit(example())
        binary = os.environ["DOVOD"]
        result = paired(binary, self.artifact)
        self.assertEqual((result["status"], result["proved_by_both"]), ("proved", 1))
        self.assertEqual(paired(binary, self.artifact, full=True)["status"], "inconclusive")
        self.report(example())
        self.assertEqual(paired(binary, self.artifact, self.proof)["status"], "proved")
