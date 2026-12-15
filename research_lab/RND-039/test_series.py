from pathlib import Path
import unittest
import sys

D = Path(__file__).resolve().parent
sys.path.insert(0, str(D))


class Inputs(unittest.TestCase):
    def test_frozen_roster(self):
        self.assertTrue((D/'series.py').exists(), 'missing frozen roster')
        import series
        rows, slots = series.roster()
        self.assertEqual(len(rows), 161)
        self.assertEqual(len({r['wire'] for r in rows}), 159)
        self.assertEqual(len(slots), 1626)
        self.assertEqual(len({r['binary'] for r in rows}), 5)
        for row in rows:
            obj = series.payload(row)
            self.assertEqual(set(obj), {'bytecode', 'noir_version'})

    def test_wrong_input(self):
        import series
        rows, _ = series.roster()
        with self.assertRaisesRegex(ValueError, 'wire'):
            series.payload(dict(rows[0], wire='0' * 64))

    def test_wrong_binary(self):
        import series
        with self.assertRaisesRegex(ValueError, 'binary'):
            series.binary(Path(__file__))


if __name__ == '__main__':
    unittest.main()
