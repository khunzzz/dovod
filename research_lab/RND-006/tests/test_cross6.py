import unittest,importlib.util
class Review(unittest.TestCase):
    def test_cross(self):
        self.assertIsNotNone(importlib.util.find_spec('cross6'))
        import cross6 as x
        self.assertEqual(x.compare(),(72,12,24,3))
        r=x.get('reviews/R3_check.json');r['H1']['median']+=0.01
        with self.assertRaises(AssertionError):x.compare(r)
