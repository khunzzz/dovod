import unittest,importlib.util
class Offline(unittest.TestCase):
    def test_replay(self):
        self.assertIsNotNone(importlib.util.find_spec('check_math'),'no offline replay')
        import check_math as c
        self.assertEqual(c.run(),dict(descriptions=72,distinct=48,tuples=360216,finite_difference=41,weighted=12,all_profiles=7,pilot=64))
    def test_corruption(self):
        import check_math as c
        case=c.get('evidence/weighted-degree.json')[0]
        result=c.recover(case['id']);self.assertEqual(result,case)
        case['coeffs'][0][1]+=1;self.assertNotEqual(result,case)
