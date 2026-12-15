import unittest,copy
class Proof(unittest.TestCase):
    def test_all(self):
        import proof as p
        d=p.check_all();self.assertEqual(len(d['programs']),48)
        self.assertEqual(d['totals']['fold']['main'],24)
        self.assertEqual(d['totals']['fold']['coordinates'],102)
    def test_bad_poly(self):
        import proof as p
        item=p.locked()['twice_3_fold'];doc=p.certificate('twice',3,True)
        doc[0][2][0]+=1
        with self.assertRaises(ValueError):p.check(item,doc)
    def test_missing(self):
        import proof as p
        item=p.locked()['nested_3_fold'];doc=p.certificate('nested',3,True);doc.pop()
        with self.assertRaises(ValueError):p.check(item,doc)
    def test_switch(self):
        import proof as p
        with self.assertRaises(ValueError):p.check(p.locked()['one_3_fold'],p.certificate('one',5,True))
    def test_arg(self):
        import proof as p
        doc=p.certificate('parallel',3,True);doc[0][4]=list(doc[0][2]);doc[0][1]=[6,0,2]
        with self.assertRaises(ValueError):p.check(p.locked()['parallel_3_fold'],doc)
    def test_missing_wire(self):
        import proof as p
        doc=p.certificate('one',3,True);doc[0].pop()
        with self.assertRaises(ValueError):p.check(p.locked()['one_3_fold'],doc)
    def test_existence_not_enough(self):
        import proof as p
        with self.assertRaises(ValueError):p.single([(1,(1,1)),(-1,(0,0))],{0})
    def test_interpolation(self):
        import proof as p
        self.assertEqual(p.interpolate([1,2,5,290,2]),[1,0,1])
        self.assertEqual(len(p.vanishing()),6)
