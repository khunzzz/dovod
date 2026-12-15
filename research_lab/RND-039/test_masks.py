import sys
from pathlib import Path
import unittest

D = Path(__file__).resolve().parent
sys.path.insert(0, str(D))


class Masks(unittest.TestCase):
    def test_tie_and_flag(self):
        self.assertTrue((D/'masks.py').exists(), 'missing grouping')
        import masks
        values = [('a', '1', '10'), ('a', '1', '01'), ('a', '0', '00'), ('b', '0', '00')]
        z = masks.bound(values)
        self.assertEqual(z['maximum'], 3)
        self.assertEqual(z['mixed_groups'], 1)
        self.assertEqual(z['groups'], 3)

    def test_three_masks(self):
        import masks
        text = masks.analyze()
        self.assertEqual(text['full']['texts'], 161)
        self.assertEqual(text['unique']['texts'], 159)
        self.assertTrue(any(set(g['counts'])=={'100','010','001'} for g in text['full']['mixed']))

    def test_bad_label(self):
        import masks
        with self.assertRaises(ValueError):
            masks.bound([('same','0','1?0')])


if __name__ == '__main__':
    unittest.main()
