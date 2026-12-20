"""Check the generated systems against their closed-form affine equations."""
import re
import struct
import unittest

import compare
import coupled


def decode(data, n, outputs=1, constraints=None, inputs=1):
    constraints = n if constraints is None else constraints
    def u32():
        nonlocal pos
        value, = struct.unpack_from('<I', data, pos)
        pos += 4
        return value

    def lc():
        nonlocal pos
        coeffs = [0] * (n + 2)
        for _ in range(u32()):
            wire = u32()
            coeffs[wire] += int.from_bytes(data[pos:pos + 32], 'little')
            pos += 32
        return coeffs

    assert data[:12] == struct.pack('<4sII', b'r1cs', 1, 3)
    assert struct.unpack_from('<IQI', data, 12) == (1, 64, 32)
    assert int.from_bytes(data[28:60], 'little') == compare.P
    assert struct.unpack_from('<IIIIQII', data, 60) == (n + 2, outputs, inputs, 0, n + 2, constraints, 2)
    length, = struct.unpack_from('<Q', data, 92)
    pos = 100
    rows = [(lc(), lc(), lc()) for _ in range(constraints)]
    assert pos == 100 + length
    assert struct.unpack_from('<IQ', data, pos) == (3, 8 * (n + 2))
    assert struct.unpack(f'<{n + 2}Q', data[pos+12:]) == tuple(range(n + 2))
    return rows


class Coupled(unittest.TestCase):
    def test_exact_r1cs_coefficients(self):
        for n in coupled.SIZES:
            rows = decode(coupled.r1cs(n, compare.P), n)
            for i, (left, one, right) in enumerate(rows):
                self.assertEqual(one, [1] + [0] * (n + 1))
                self.assertEqual([left[0], left[2]], [0, 0])
                self.assertEqual([left[1], *left[3:]], [1 + (j == i) for j in range(n)])
                self.assertEqual(right, [sum(range(n)) + i, 0, n + 1] + [0] * (n - 1))

    def test_both_copies_have_the_same_rows(self):
        for n in coupled.SIZES:
            direct, pair = coupled.sources(n)
            self.assertIn('verify_assert(a[0] == b[0])', pair)
            self.assertIn('    a[0]\n}', direct)
            for src, names in [(direct, 'a'), (pair, 'ab')]:
                rows = re.findall(r'^    assert\((.*)\);$', src, re.M)
                self.assertEqual(len(rows), len(names) * n)
                for pos, row in enumerate(rows):
                    k, i = divmod(pos, n)
                    left, right = row.split(' == ')
                    terms = [f'{names[k]}[{j}]' for j in range(n)]
                    self.assertCountEqual(left.split(' + '), terms + [terms[i]])
                    self.assertEqual(right, f'{n + 1} * x + {sum(range(n)) + i}')

    def test_wrong_report_dimensions_are_rejected(self):
        raw = b'{"result":"safe","circuit":{"wires":5,"constraints":3,"pub_out":1,"pub_in":1,"prv_in":0}}'
        self.assertTrue(compare.accept('picus', raw, b'', '', 3))
        self.assertFalse(compare.accept('picus', raw, b'', '', 4))
        self.assertFalse(compare.accept('picus', raw, b'', ''))

    def test_partial_runs_have_no_median(self):
        import series
        ok = dict(status='verified', ns=3000000)
        self.assertIn('3.00 ms', series.summary([ok]))
        for status in ('timeout', 'unavailable', 'unconfirmed', 'error'):
            self.assertEqual(series.summary([ok, dict(status=status)]), {'verified': 1, status: 1})

    def test_live_coupled_replay(self):
        import os
        from pathlib import Path
        import series
        if not all(os.environ.get(k) for k in ('DOVOD', 'NARGO')):
            self.skipTest('нужны DOVOD и NARGO')
        tools = dict(compare.DEFAULT, dovod=Path(os.environ['DOVOD']).resolve(),
                     nargo=Path(os.environ['NARGO']).resolve())
        report = compare.benchmark(tools, 5, 3, 3, rotate=True)
        self.assertEqual([r['tool'] for r in report['runs'][::3]], ['dovod', 'picus', 'nave'])
        self.assertEqual(series.replay(report, tools['dovod'], 5), 3)
