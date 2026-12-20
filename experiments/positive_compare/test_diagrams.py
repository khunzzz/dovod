"""Independent coefficient and source checks for the positive diagram corpus."""
from collections import Counter
import os
from pathlib import Path
import unittest

import compare
import diagrams
import mask_compare
import source
from test_coupled import decode


class Diagrams(unittest.TestCase):
    def test_inventory_and_checked_in_noir(self):
        cases = list(diagrams.cases())
        self.assertEqual(len({(g, n) for g, n, _, _ in cases}), 27)
        self.assertEqual(Counter(g for g, _, _, _ in cases), dict(reverse=9, squares=9, choose=9))
        folder = Path(__file__).resolve().parents[2]/'examples/certificates'
        for name, pair in [('zero_mask', diagrams.zero_mask(8)), ('gram2', source.lagrange(2))]:
            for path, text in zip(('src/main.nr', 'reference.nr'), pair):
                self.assertEqual((folder/name/path).read_text(), text + '\n')

    @unittest.skipUnless(os.getenv('DOVOD'), 'requires DOVOD')
    def test_checked_in_artifacts(self):
        folder = Path(__file__).resolve().parents[2]/'examples/certificates'
        for name, expected in [('gram2', source.layout('lagrange_2')),
                               ('zero_mask', diagrams.layout('choose', 8))]:
            result = source.check(os.environ['DOVOD'], folder/f'{name}.json',
                                  folder/name/'reference.nr', expected)
            self.assertEqual(result['diagrams'], int(name == 'zero_mask'))

    def test_zero_mask_r1cs(self):
        def unit(i):
            return {i: 1}

        def diff(i, j):
            return {i: 1, j: compare.P-1}

        for n in mask_compare.WIDTHS:
            rows = decode(mask_compare.encoded(n, True), 3*n+6, 1, 3*n+5, inputs=n+2)
            actual = [tuple({i: k for i, k in enumerate(v) if k} for v in row) for row in rows]
            expected = [(unit(i),)*3 for i in range(4, n+4)]
            for start, step, dest in [(4, 1, n+4), (n+3, -1, 2*n+3)]:
                for j in range(n-1):
                    prev = diff(0, start) if j == 0 else unit(dest+j-1)
                    expected.append((prev, diff(0, start+(j+1)*step), unit(dest+j)))
            m, p = 2*n+2, 3*n+1
            expected.extend([(unit(m), diff(2, 3), diff(p+1, 3)),
                             (unit(p+1), unit(p+1), unit(p+2)),
                             (unit(2), unit(2), unit(p+3)),
                             (unit(3), unit(3), unit(p+4)),
                             (unit(p), diff(p+3, p+4), diff(p+5, p+4)),
                             (unit(p+6),)*3,
                             (unit(p+6), diff(p+5, p+2), diff(1, p+2))])
            self.assertEqual(actual, expected)
            text = mask_compare.nave(n, True)
            self.assertIn(f'p = p * (1 - bits[{n-1}-i]);', text)
            self.assertIn('assert(bits[i] * bits[i] == bits[i]);', text)
            self.assertIn('verify_assert(t*t == r)', text)
