import unittest
from fractions import Fraction


class Weights(unittest.TestCase):
    def test_covariance(self):
        import pool
        # Pairs are (confirmed, observed), not independent Bernoulli trials.
        a=pool.weigh([(1,1),(1,3)])
        self.assertEqual(a['micro'],'1/2')
        self.assertEqual(a['macro'],'2/3')
        self.assertEqual(a['covariance'],'-1/3')
        self.assertEqual(Fraction(a['micro'])-Fraction(a['macro']),Fraction(a['gap']))
        self.assertEqual(pool.weigh([(0,1),(2,2)])['covariance'],'1/4')

    def test_nonempty(self):
        import pool
        for bad in ([],[(0,0)],[(0,-1)],[(2,1)],[(-1,2)],[(False,2)]):
            with self.assertRaises(ValueError):pool.weigh(bad)

    def test_repeated(self):
        import pool
        a={'id':'a','wire':'x','warned':True,'profile':((0,1,'output','verified'),)}
        b=dict(a,id='b')
        self.assertEqual(pool.distinct([b,a]),[a])
        for bad in (dict(b,warned=False),dict(b,profile=((0,1,'output','unknown'),)),a):
            with self.assertRaises(ValueError):pool.distinct([a,bad])
