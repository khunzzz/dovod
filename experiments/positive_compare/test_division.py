"""Decode the independent comparison representation before using tool results."""
import unittest

from compare import P
import division
import partition
from test_coupled import decode


class Division(unittest.TestCase):
    def test_domain(self):
        programs = list(partition.programs())
        self.assertEqual(len(programs), len({name for _, name, _ in programs}))
        self.assertEqual(sum(src is not None for _, _, src in programs), 63)
        self.assertEqual(len(partition.UPSTREAM), 24)

    def test_integer_equations(self):
        for n in division.WIDTHS:
            rows = decode(division.encoded(n), 5*n+4, 2, 5*n+7, inputs=2)

            def sparse(v):
                return {i: k for i, k in enumerate(v) if k}

            for w in range(1, 6):
                offset = (w-1)*(n+1)
                start = 6+(w-1)*n
                for i in range(n):
                    self.assertEqual([sparse(v) for v in rows[offset+i]], [{start+i: 1}]*3)
                weights = {start+i: 1 << i for i in range(n)}
                self.assertEqual([sparse(v) for v in rows[offset+n]], [weights, {0: 1}, {w: 1}])
            self.assertEqual([sparse(v) for v in rows[-2]], [{1: 1}, {4: 1}, {3: 1, 2: P-1}])
            self.assertEqual([sparse(v) for v in rows[-1]], [{2: 1, 5: 1, 0: 1}, {0: 1}, {4: 1}])
            source = division.pair(n)
            self.assertEqual(source.count(f'u{n}'), 8)
            self.assertEqual(source.count('assert((d as Field) *'), 2)
            self.assertEqual(source.count('+ 1 == (d as Field)'), 2)
            self.assertIn('verify_assert((q == v) & (r == t))', source)
