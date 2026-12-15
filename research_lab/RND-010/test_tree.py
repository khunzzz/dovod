import unittest
class Tree(unittest.TestCase):
    def test_all(self):
        from tree import enumerate_choices
        for p in (5,7):
            d=enumerate_choices(p)
            self.assertEqual(d['early_max'],p**2*(p-1));self.assertEqual(d['early_max'],d['early_min_by_first'])
            self.assertEqual(d['max_cost_optimal'],4)
