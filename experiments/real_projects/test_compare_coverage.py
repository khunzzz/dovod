import json
import unittest
from pathlib import Path
from unittest.mock import patch

from compare_coverage import checked, output_ids


class CoverageComparison(unittest.TestCase):
    def test_exact_receipt(self):
        statement = {
            "fixed": "all-params",
            "artifact_sha256": "digest",
            "program": 0,
            "circuit": 0,
            "outputs": 1,
            "intermediates": 1,
            "schema": "dovod-coverage-bn254-v8",
        }
        proof = {"statement": statement, "steps": [{"functional": 4}], "covered": [3]}
        receipt = {
            "statement": statement,
            "status": "verified",
            "targets": 2,
            "complete": False,
            "covered": [3],
            "remaining": [1],
            "functional_black_boxes": [4],
            "omitted_black_boxes": [2],
        }
        raw = json.dumps(proof)
        self.assertEqual(checked(raw, json.dumps(receipt), "digest"), receipt)
        for changes in (
            {"remaining": [3]},
            {"covered": [2]},
            {"complete": True},
            {"remaining": [True]},
            {"complete": 0},
            {"targets": 2.0},
            {"statement": dict(statement, program=False)},
            {"functional_black_boxes": []},
            {"omitted_black_boxes": [4]},
            {"statement": dict(statement, artifact_sha256="different")},
        ):
            with self.assertRaises(ValueError):
                checked(raw, json.dumps(dict(receipt, **changes)), "digest")
        for field in ("covered", "remaining"):
            duplicate = '{"' + field + '": [],' + json.dumps(receipt)[1:]
            with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
                checked(raw, duplicate, "digest")

    def test_only_output_inventory_matters(self):
        target = {"witness_index": 9, "category": "output", "status": "unknown"}
        main = {"index": 0, "targets": [target]}
        report = {
            "programs": [{"circuits": [main]}],
            "fixed_mode": "all-params",
            "target_mode": "returns",
        }
        for status in ("unknown", "verified"):
            target["status"] = status
            with patch("compare_coverage.subprocess.check_output", return_value=json.dumps(report)):
                self.assertEqual(output_ids("dovod", Path("test.json"), 1), {9})
                with self.assertRaises(ValueError):
                    output_ids("dovod", Path("test.json"), 2)
        for invalid in (False, 9.0, -1):
            target["witness_index"] = invalid
            with (
                patch("compare_coverage.subprocess.check_output", return_value=json.dumps(report)),
                self.assertRaises(ValueError),
            ):
                output_ids("dovod", Path("test.json"), 1)
