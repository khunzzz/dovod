"""Check the shape and shared arithmetic of all positive packing comparisons."""
from collections import Counter
import unittest

import packed_compare
import packing
from test_coupled import decode


class Packing(unittest.TestCase):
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
