"""Check the rank condition and the generated Noir examples independently."""
import re
import unittest

from compare import P
import rings


class Rings(unittest.TestCase):
    def test_orders_are_single_cycles_with_invertible_closure(self):
        for n in rings.SIZES:
            self.assertNotEqual(pow(2, n, P), 1)
            for order in rings.ORDERS:
                successor = dict(rings.edges(n, order))
                vertex = 0
                visited = set()
                for _ in range(n):
                    visited.add(vertex)
                    vertex = successor[vertex]
                self.assertEqual(vertex, 0)
                self.assertEqual(visited, set(range(n)))

    def test_rows_match_the_two_recurrences(self):
        for n in rings.SIZES:
            for order in rings.ORDERS:
                for control in (False, True):
                    text = rings.source(n, order, control)
                    rows = re.findall(r'assert\((.*)\);', text)
                    self.assertEqual(len(rows), n)
                    for (i, j), row in zip(rings.edges(n, order), rows):
                        if control:
                            self.assertEqual(row, f'a[{i}] + {j} == a[{j}] + {i}')
                        else:
                            self.assertEqual(row, f'2*a[{i}] + {j} == a[{j}] + x + {i + i}')
                    self.assertTrue(text.endswith('    a[0]\n}'))

    def test_competitor_equations(self):
        from test_coupled import decode
        for n in rings.SIZES:
            direct, pair, binary = rings.system(n, P)
            rows = re.findall(r'assert\((.*)\);', direct)
            assumptions = re.findall(r'^    assert\((.*)\);$', pair, re.M)
            self.assertEqual(assumptions, rows + [r.replace('a[', 'b[') for r in rows])
            self.assertEqual(pair.count('verify_assert(a[0] == b[0])'), 1)
            for i, (left, one, right) in enumerate(decode(binary, n)):
                j = (i + 1) % n
                expected = [0] * (n + 2)
                expected[0] = j
                expected[1 if i == 0 else i + 2] = 2
                self.assertEqual(left, expected)
                self.assertEqual(one, [1] + [0] * (n + 1))
                expected = [0] * (n + 2)
                expected[0] = 2 * i
                expected[2] = 1
                expected[1 if j == 0 else j + 2] = 1
                self.assertEqual(right, expected)
