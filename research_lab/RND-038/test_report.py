from pathlib import Path
import copy
import json
import unittest
import sys

D = Path(__file__).resolve().parent
sys.path.insert(0, str(D))


class Report(unittest.TestCase):
    def setUp(self):
        self.x, self.y = [list(map(json.loads, (D / 'logs' / (s + '.jsonl')).read_bytes().splitlines()))
                          for s in ('forward', 'reverse')]

    def test_recount(self):
        self.assertTrue((D / 'report.py').is_file(), 'missing report')
        import report
        index, pairs, totals = report.build(self.x, self.y)
        self.assertEqual(len(pairs), 32)
        self.assertEqual(len(index), 365)
        self.assertFalse(any(r['acir_state'] == 'not_attempted' for r in index))
        self.assertEqual(totals['standard']['built'], 18)
        self.assertEqual(totals['enums']['built'], 53)
        self.assertEqual(totals['registry']['distinct'],len({r['acir_sha'] for r in index} - {''}))

    def test_missing(self):
        import report
        with self.assertRaises(ValueError):
            report.build(self.x[:-1], self.y)

    def test_duplicate(self):
        import report
        self.x[0] = self.x[1]
        with self.assertRaises(ValueError):
            report.build(self.x, self.x[::-1])

    def test_reversed_record_changed(self):
        import report
        self.y[-1]['out'] += 'extra'
        with self.assertRaises(ValueError):
            report.build(self.x, self.y)

    def test_binding(self):
        import report
        for field, value in [('source', '0'*64), ('args', []), ('rc', None), ('mode','other')]:
            x = copy.deepcopy(self.x)
            x[0][field] = value
            with self.assertRaises(ValueError):
                report.build(x, x[::-1])

    def test_version(self):
        import report
        next(q['artifact'] for q in self.x if not q['rc'])['noir_version'] = 'changed'
        with self.assertRaises(ValueError):
            report.build(self.x, self.x[::-1])

    def test_pair_rule(self):
        import report
        x = {'r31_00_normal': 'a', 'r31_00_comptime': 'b', 'r31_01_normal': 'b',
             'r31_02_comptime': 'c', 'r31_03_normal': 'a', 'r31_03_comptime': 'a'}
        s = report.count(x, {'a'})
        self.assertEqual((s['built'], s['both_numbers'], s['distinct'], s['new'],
                          s['paired_new'], s['overlap'], s['duplicates']), (6, 2, 3, 2, 1, 1, 3))


if __name__ == '__main__':
    unittest.main()
