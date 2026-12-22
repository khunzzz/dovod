"""Check the shape and shared arithmetic of all positive packing comparisons."""
import hashlib
import json
import subprocess
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import packed_compare
import packing
import partition
from test_coupled import decode


class Packing(unittest.TestCase):
    def test_partition_separates_empty_coverage_from_empty_scope(self):
        counts = {"targets": 2, "covered": 0, "outputs": 0, "outputs_covered": 0}
        proof = {"statement": {"circuit": 0}, "covered": [4]}
        check = partition.check_agreement
        with patch("partition.subprocess.run") as run:
            self.assertEqual(check("stub", None, counts, []), Counter(no_claims=1))
            with self.assertRaises(ValueError):
                check("stub", None, counts, [proof])
            with self.assertRaises(ValueError):
                check("stub", None, dict(counts, covered=1), [])
            run.assert_not_called()

    def test_arithmetic_suite_keeps_the_division_baseline(self):
        original = list(partition.programs())
        extra = list(partition.programs("arithmetic"))
        self.assertEqual(len(original), 87)
        self.assertEqual(len(extra), 20)
        self.assertEqual(len({name for _, name, _ in original + extra}), 107)
        self.assertTrue(all(group == "arithmetic" and src is None for group, _, src in extra))

    def test_partition_uses_exact_scan_proof_and_preserves_partial_scope(self):
        artifact = Path(__file__)
        counts = {"targets": 3, "covered": 2, "outputs": 1, "outputs_covered": 1}
        proof = {"statement": {"circuit": 0}, "covered": [4, 9]}
        other = {"statement": {"circuit": 1}, "covered": [4, 10]}
        report = {
            "status": "inconclusive",
            "scope": "all",
            "fixed": "all-params",
            "program": 0,
            "circuit": 0,
            "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
            "targets": 3,
            "requested": 3,
            "outputs": 1,
            "claims": 2,
            "proved_by_both": 2,
            "outputs_proved_by_both": 1,
            "independently_proved": 2,
        }

        def replay(cmd, **kwargs):
            self.assertIn("--all", cmd)
            self.assertEqual(json.loads(cmd[cmd.index("--coverage") + 1].read_bytes()), proof)
            return subprocess.CompletedProcess(cmd, 1, json.dumps(report))

        with patch("partition.subprocess.run", side_effect=replay):
            check = partition.check_agreement
            result = check("stub", artifact, counts, [other, proof])
            self.assertEqual(result, Counter(agreed=2, agreed_outputs=1, agreed_full=0))
            for key, bad in (
                ("status", "proved"),
                ("scope", "returns"),
                ("outputs_proved_by_both", True),
                ("proved_by_both", 1),
                ("requested", 2),
                ("artifact_sha256", "other"),
            ):
                with patch.dict(report, {key: bad}), self.assertRaises(ValueError):
                    check("stub", artifact, counts, [proof])
            self.assertEqual(check("stub", artifact, {"targets": 0}, []), Counter(no_targets=1))

    def test_exact_widths(self):
        cases = list(packing.programs())
        self.assertEqual(len({case[1] for case in cases}), len(cases))
        for kind, stop in [('bits', 254), ('bytes', 32)]:
            widths = Counter(n for g, _, _, n in cases if g == kind)
            self.assertEqual(widths, {n: 2 for n in range(1, stop+1)})

    def test_packed_rows_match_both_noir_copies(self):
        for n in packed_compare.WIDTHS:
            rows = decode(packed_compare.encoded(n), n, n, n+1)
            src = packed_compare.pair(n)
            self.assertIn('verify_assert(a == b)', src)
            for i, row in enumerate(rows[:-1]):
                unit = [0] * (n+2)
                unit[i+1] = 1
                self.assertEqual(row, (unit, unit, unit))
                for name in ('a', 'b'):
                    bit = f'{name}[{i}]'
                    self.assertIn(f'assert({bit} * {bit} == {bit});', src)
            weights, one, rhs = rows[-1]
            self.assertEqual(weights, [0, *(1 << i for i in range(n)), 0])
            self.assertEqual(one, [1] + [0]*(n+1))
            self.assertEqual(rhs, [0]*(n+1) + [1])
            for name in ('a', 'b'):
                parts = ' + '.join(f'{weight} * {name}[{i}]' for i, weight in enumerate(weights[1:-1]))
                self.assertIn(f'assert{parts} == x;', src.replace('(', '').replace(')', ''))
        with self.assertRaises(ValueError):
            packed_compare.encoded(254)
