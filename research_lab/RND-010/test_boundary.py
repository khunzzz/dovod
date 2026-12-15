import unittest
class Check(unittest.TestCase):
    def test_reviewer_example(self):
        import boundary
        r=boundary.check();self.assertEqual(r['at_20'],39);self.assertEqual(r['size'],39)
    def test_collision(self):
        import boundary
        self.assertFalse(boundary.separates([(0,1),(1,0)],1));self.assertTrue(boundary.separates([(0,1),(1,0)],2))
