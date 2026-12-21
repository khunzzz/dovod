import json
from pathlib import Path
import unittest
from unittest.mock import patch

from compare_coverage import checked, output_ids


class CoverageComparison(unittest.TestCase):
    def test_exact_receipt(self):
        statement = dict(fixed="all-params", artifact_sha256="digest", program=0, circuit=0,
                         outputs=1, intermediates=1, schema="dovod-coverage-bn254-v8")
        proof = dict(statement=statement, steps=[{"functional": 4}], covered=[3])
        receipt = dict(statement=statement, status="verified", targets=2, complete=False, covered=[3],
                       remaining=[1], functional_black_boxes=[4], omitted_black_boxes=[2])
        raw = json.dumps(proof)
        self.assertEqual(checked(raw, json.dumps(receipt), "digest"), receipt)
        for changes in (dict(remaining=[3]), dict(covered=[2]), dict(complete=True),
                        dict(functional_black_boxes=[]), dict(omitted_black_boxes=[4]),
                        dict(statement=dict(statement, artifact_sha256="different"))):
            with self.assertRaises(ValueError):
                checked(raw, json.dumps(dict(receipt, **changes)), "digest")

    def test_only_output_inventory_matters(self):
        target = dict(witness_index=9, category="output", status="unknown")
        main = dict(index=0, targets=[target])
        report = dict(programs=[dict(circuits=[main])], fixed_mode="all-params", target_mode="returns")
        for status in ("unknown", "verified"):
            target["status"] = status
            with patch("compare_coverage.subprocess.check_output", return_value=json.dumps(report)):
                self.assertEqual(output_ids("dovod", Path("test.json"), 1), {9})
                with self.assertRaises(ValueError):
                    output_ids("dovod", Path("test.json"), 2)
