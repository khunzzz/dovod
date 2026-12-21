"""Small bounded oracles and controls for the independent proof gate."""

import base64
import gzip
import json
import os
import tempfile
import unittest
from itertools import product
from pathlib import Path
from unittest.mock import patch

import msgpack
from check import audit, claims
from compact import P, load
from kernel import cancel, derive, impossible, separated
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
