import unittest


class Timing(unittest.TestCase):
    def test_design(self):
        import timing
        from collections import Counter
        seq=list(timing.design())
        self.assertEqual(len(seq),88)
        self.assertEqual([r[-1] for r in seq[8:12]],['1AB','2BA','1BA','2AB'])
        self.assertEqual([r[-1] for r in seq[12:16]],['2BA','1BA','2AB','1AB'])
        self.assertEqual(Counter(r[0] for r in seq),dict(warmup=8,measure=80))
        for slot in range(4):
            self.assertEqual(set(Counter(r[-1] for r in seq[8:] if r[2]==slot).values()),{5})

    def test_complete_order(self):
        import timing
        rows=[dict(phase=p,block=b,slot=i,label=l,A=130,B=100) for p,b,i,l in timing.design()]
        self.assertTrue(timing.summarize(rows)['1']['stable'])
        for r in rows:
            if r['phase']=='measure' and r['label']=='1AB' and r['block']<11:r['A']=90
        self.assertFalse(timing.summarize(rows)['1']['stable'])
        with self.assertRaises(ValueError):timing.summarize(rows[:-1])
        rows[0],rows[1]=rows[1],rows[0]
        with self.assertRaisesRegex(ValueError,'order'):timing.summarize(rows)

    def test_boundary(self):
        import timing
        self.assertTrue(timing.stats([(110,100)]*40)['passes'])
        self.assertFalse(timing.stats([(109,100)]*40)['passes'])
        self.assertFalse(timing.stats([(150,100)]*29+[(100,100)]*11)['passes'])
        self.assertTrue(timing.stats([(150,100)]*31+[(100,100)]*9)['passes'])
        with self.assertRaises(ValueError):timing.stats([(0,1)])
