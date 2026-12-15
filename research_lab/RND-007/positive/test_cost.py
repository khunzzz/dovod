import unittest
class Cost(unittest.TestCase):
    def test_disjoint(self):
        from cost import cover
        self.assertEqual(cover(0,12,[(1,5),(6,10)]),(8,8,0,4))
    def test_overlap(self):
        from cost import cover
        self.assertEqual(cover(0,12,[(1,7),(4,10)]),(12,9,3,3))
        with self.assertRaises(ValueError):cover(0,12,[(1,7),(4,10),(4,9)])
    def test_bounds(self):
        from cost import cover
        for a in [[(-1,3)],[(1,14)],[(3,3)],[]]:
            with self.assertRaises(ValueError):cover(0,12,a)
