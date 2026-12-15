import unittest


class Matched(unittest.TestCase):
    def test_cases(self):
        import design as d
        cs=d.cases()
        self.assertEqual(len(cs),30)
        self.assertEqual(len(set(d.source(c)for c in cs)),30)
        self.assertEqual(sorted(set(m for _,m,_ in cs)),list(range(8)))
        self.assertEqual(sum(len(d.points(c))for c in cs),142)
        self.assertEqual(sum(m.bit_count()for _,m,_ in cs),42)

    def test_two_points(self):
        import design as d
        for case in d.cases():
            c,m,f=case
            if m==7:
                self.assertEqual(d.value(case,None),(c,c+1,c+2))
                continue
            left=d.value(case,0)
            right=d.value(case,1)
            self.assertEqual(left==right,f=='quadratic')
            self.assertEqual(tuple(x==z for x,z in zip(left,d.value(case,2))),tuple(bool(m>>i&1)for i in range(3)))
        self.assertEqual(d.value((13,2,'quadratic'),2),(15,14,21))

    def test_reject(self):
        import design as d
        for case in [(13,7,'quadratic'),(13,0,'constant'),(13,8,'linear'),(15,2,'quadratic')]:
            with self.assertRaises(ValueError):
                d.source(case)
