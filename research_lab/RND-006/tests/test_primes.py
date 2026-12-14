import unittest,importlib.util
class Primes(unittest.TestCase):
    def test_exception(self):
        self.assertIsNotNone(importlib.util.find_spec('exceptional'),'no rigidity test')
        from exceptional import profile,study
        a=profile((1,2,3,4,11),0)
        self.assertEqual(a['gcd_by_degree'],[0,32,0,64,0,17012736]);self.assertEqual(a['exceptions'],[[71,4]])
        self.assertEqual(a['degree_Q'],6)
        for d in study()[:6]:self.assertEqual(d['exceptions'],[])
        self.assertRaises(ValueError,profile,(1,2,3),0)
        self.assertEqual(profile((1,1,1),0)['degree_Q'],4)
