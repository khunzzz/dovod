"""Check the reference recurrence and its translation to Noir."""
from itertools import permutations
from math import prod
import re
import unittest

import bands
from compare import P


class Bands(unittest.TestCase):
    def test_reference_agrees_with_direct_determinant(self):
        for n in range(3, 7):
            for width in range(2, n + 1):
                for diagonal in {-2, -1, 1, width - 1, width}:
                    matrix = [[diagonal if i == j else -int((i - j) % n < width)
                               for j in range(n)] for i in range(n)]
                    det = 0
                    for perm in permutations(range(n)):
                        inversions = sum(a > b for j, b in enumerate(perm) for a in perm[:j])
                        det += (-1)**inversions * prod(matrix[i][j] for i, j in enumerate(perm))
                    self.assertEqual(bands.unique(n, width, diagonal), det % P != 0,
                                     (n, width, diagonal))

    def test_source_has_one_cycle_with_the_requested_offsets(self):
        for n in bands.SIZES:
            for width in bands.WIDTHS:
                for control in (False, True):
                    coeff = width - int(control)
                    self.assertEqual(bands.unique(n, width, coeff), not control)
                    for shuffled in (False, True):
                        text = bands.source(n, width, shuffled, control)
                        rows = re.findall(r'assert\((.*)\);', text)
                        order = [int(re.search(r'a\[(\d+)\]', row)[1]) for row in rows]
                        self.assertEqual(sorted(order), list(range(n)))
                        self.assertEqual(order == list(range(n)), not shuffled)
                        for i, j in enumerate(order):
                            previous = (order + order)[n+i-width+1:n+i][::-1]
                            right = ''.join(f'a[{k}] + ' for k in previous)
                            if not control:
                                right += 'x + '
                            self.assertEqual(rows[i], f'{coeff}*a[{j}] + {sum(previous)} == '
                                                      f'{right}{coeff*j}')
                        self.assertTrue(text.endswith('    a[0]\n}'))

    def test_external_encodings_match_direct_order(self):
        from test_coupled import decode
        for n in bands.SIZES:
            direct, pair, binary = bands.system(n, P)
            self.assertEqual(direct, bands.source(n, 9, False, False))
            rows = re.findall(r'assert\((.*)\);', direct)
            assumptions = re.findall(r'^    assert\((.*)\);$', pair, re.M)
            self.assertEqual(assumptions, rows + [r.replace('a[', 'b[') for r in rows])
            self.assertEqual(pair.count('verify_assert(a[0] == b[0])'), 1)
            for i, (left, one, right) in enumerate(decode(binary, n)):
                prev = {j for j in range(n) if 1 <= (i-j) % n <= 8}
                self.assertEqual(one, [1] + [0] * (n + 1))
                self.assertEqual(left, [sum(prev), 9 * (i == 0), 0,
                                        *(9 * (i == j) for j in range(1, n))])
                self.assertEqual(right, [9 * i, int(0 in prev), 1,
                                         *(int(j in prev) for j in range(1, n))])
