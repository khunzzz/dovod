import unittest
class Series(unittest.TestCase):
    def test_scope(self):
        import series as s
        self.assertEqual(len(s.cases()),12);self.assertEqual(len(set(s.source(*x) for x in s.cases())),12)
        with self.assertRaises(ValueError):s.source('double',9,2)
    def test_answers(self):
        import series as s
        self.assertEqual(s.poly('double',1,17),[332,35,36,2,1]);self.assertEqual(s.poly('shift',1,17),[55,8,2]);self.assertEqual(s.poly('square',1,17),[315,35,36,2,1])
        for g,a,c in s.cases():
            for t in s.X:
                f=lambda u:u*u+a*u+c;y=f(t);expected={'double':f(y)+9,'square':y*y+y+9,'shift':y+f(t+3)+9}[g];self.assertEqual(s.value(s.poly(g,a,c),t),expected%s.P)
