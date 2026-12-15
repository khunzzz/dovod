import unittest


class Independent(unittest.TestCase):
    def test_effect(self):
        import independent as ind
        import timing
        rows=[dict(phase=p,block=b,slot=s,label=l,A=100+(b+s)*3,B=89+2*s) for p,b,s,l in timing.design()]
        self.assertEqual(ind.recount(rows),timing.summarize(rows))
        for q in rows:
            if q['phase']=='warmup':q['A']=999999
        self.assertEqual(ind.recount(rows),timing.summarize(rows))
        rows[10]['slot']=3
        with self.assertRaises(ValueError):ind.recount(rows)

    def test_all_limits(self):
        import independent as ind
        import timing
        for k in [0,8,9,10,11,19,20,21,40]:
            rows=[dict(phase=p,block=b,slot=s,label=l,A=110,B=100)for p,b,s,l in timing.design()]
            for q in rows:
                if q['phase']=='measure' and q['label']=='1BA' and q['block']<k:q['A']=100
            self.assertEqual(ind.recount(rows),timing.summarize(rows))
