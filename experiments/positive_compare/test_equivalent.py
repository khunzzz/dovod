"""Positive arithmetic equivalence fixtures and domain binding."""
from collections import Counter
import os
from pathlib import Path
import unittest

import equivalent


class Equivalent(unittest.TestCase):
    def test_program_inventory(self):
        cases = list(equivalent.programs())
        self.assertEqual(len({name for name, _, _ in cases}), len(cases))
        self.assertEqual(Counter(name.split('_')[0] for name, _, _ in cases),
                         dict(linear=6, horner=9, boolean=8, mask=6, iterate=8))
        for name, a, b in cases:
            self.assertNotEqual(a, b)
            if name.startswith('horner_'):
                n = int(name.split('_')[1])
                for x in (-5, -1, 0, 1, 6):
                    acc = n+1
                    for i in reversed(range(n)):
                        acc = x*acc + i+1
                    self.assertEqual(acc, sum((i+1)*x**i for i in range(n+1)))

    @unittest.skipUnless(os.environ.get('DOVOD'), 'set DOVOD for live equivalence replay')
    def test_stored_programs(self):
        folder = Path(__file__).resolve().parents[2] / 'examples/certificates'
        for a, b, rows in [('cubic', 'cubic_expanded', 4), ('coupled', 'identity', 5),
                           ('choose', 'select_square', 8)]:
            result = equivalent.check(os.environ['DOVOD'], folder/f'{a}.json', folder/f'{b}.json')
            self.assertEqual(result['outputs'], 1)
            self.assertEqual(result['constraints'], rows)

    def test_mask_selection_equations(self):
        import compare
        import mask_compare
        from test_coupled import decode

        for n in mask_compare.WIDTHS:
            rows = decode(mask_compare.encoded(n), 2*n+7, 1, 2*n+6, inputs=n+2)

            def sparse(v):
                return {i: k for i, k in enumerate(v) if k}

            def unit(i):
                return {i: 1}

            def diff(a, b):
                return {a: 1, b: compare.P-1}

            actual = [tuple(sparse(v) for v in row) for row in rows]
            expected = [(unit(i),)*3 for i in range(4, n+4)]
            for j in range(n-1):
                prev = 4 if j == 0 else n+3+j
                expected.append((unit(prev), unit(5+j), unit(n+4+j)))
            m = 2*n+2
            expected.extend([(unit(m), diff(2, 3), diff(m+1, 3)),
                             (unit(m+1), unit(m+1), unit(m+2)),
                             (unit(2), unit(2), unit(m+3)),
                             (unit(3), unit(3), unit(m+4)),
                             (unit(m), diff(m+3, m+4), diff(m+5, m+4)),
                             (unit(m+6),)*3,
                             (unit(m+6), diff(m+5, m+2), diff(1, m+2))])
            self.assertEqual(actual, expected)
            self.assertIn('verify_assert(t*t == r)', mask_compare.nave(n))
            self.assertIn('assert(bits[i] * bits[i] == bits[i]);', mask_compare.nave(n))
