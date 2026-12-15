import unittest
class Branch(unittest.TestCase):
    def test_distinct(self):
        from branch import solve
        for b,c,d,n in [(0,1,0,3),(0,2,0,4),(2,1,0,3),(1,0,0,3),(0,0,1,4)]:
            self.assertEqual(solve(lambda x:(3+b*x+c*x*x+d*x**4)%17,17),((3,b,c,d),n))
    def test_archive(self):
        from branch import study
        d=study();self.assertEqual(d['archive']['132']['queries'],414);self.assertEqual(d['archive']['39']['queries'],129)
