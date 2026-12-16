"""Offline regression tests for the experimental protocol and receipt checker."""

import unittest
from collections import Counter
from itertools import groupby

import runs


class ProtocolTests(unittest.TestCase):
    def test_balanced_complete_blocks(self):
        plan = list(runs.plan())
        self.assertEqual([r["index"] for r in plan], list(range(len(plan))))
        groups = [
            (key, list(rows)) for key, rows in groupby(plan, lambda r: (r["round"], r["case"]))
        ]
        self.assertEqual(len(groups), 13 * 4)
        for _, rows in groups:
            self.assertEqual(sorted(r["engine"] for r in rows), sorted(runs.ENGINES))
        slots = Counter((r["case"], r["slot"], r["engine"]) for r in plan if r["round"])
        self.assertEqual(len(slots), 4 * 3 * 3)
        self.assertEqual(set(slots.values()), {4})

    def test_mismatched_assignment_rejected(self):
        with self.assertRaises(ValueError):
            runs.verify_answer("square_vs_zero", "sat", ["1", "1"])

    def test_wrong_status_rejected(self):
        with self.assertRaises(ValueError):
            runs.verify_answer("wrap", "unknown", [])

    def test_missing_and_reordered_records_rejected(self):
        with self.assertRaises(ValueError):
            runs.validate([], [0])
        schedule = list(runs.plan())
        with self.assertRaises(ValueError):
            runs.validate([schedule[1]], [0])

    def test_receipt_with_changed_build_rejected(self):
        with self.assertRaises(ValueError):
            runs.check_build(
                {
                    "sources": "bad",
                    "original": [0],
                    "selected": [0],
                    "protocol": 1,
                    "timeout_ms": 5000,
                }
            )


if __name__ == "__main__":
    unittest.main()
