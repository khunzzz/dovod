import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


class Controls(unittest.TestCase):
    def test_paired(self):
        self.assertTrue(Path(__file__).with_name('verify.py').is_file(), 'missing paired check')
        import verify as v
        a, b = v.load('forward'), v.load('reverse')
        self.assertEqual(len(v.pair(a, b)), 48)
        for bad in [b[:-1], b[::-1], [b[1]]+b[1:], [dict(b[0], source='')]+b[1:]]:
            with self.assertRaises(ValueError):
                v.pair(a, bad)
        row = a[0]
        for wrong in [dict(row, vm=[]), dict(row, source='x'),
                      dict(row, build=dict(row['build'], out=''))]:
            with self.assertRaises(ValueError):
                v.inspect(wrong)

    def test_grid(self):
        self.assertTrue(Path(__file__).with_name('controls.py').is_file(), 'missing generator')
        import controls as c
        rows = list(c.grid())
        self.assertEqual(len(rows), 48)
        self.assertEqual(len({c.source(*r) for r in rows}), 48)
        for m, k, lit, fold in rows:
            self.assertEqual(c.source(m, k, lit, fold).startswith('#[fold]'), fold)
            self.assertEqual(c.expected(m, k, lit, 0, 0), (0, k))
            self.assertEqual(c.expected(m, k, lit, 0, 255), (m, k if lit else m ^ k))


if __name__ == '__main__':
    unittest.main()
