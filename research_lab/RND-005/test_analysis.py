import unittest,importlib.util,copy
class Recount(unittest.TestCase):
    def test_pairing(self):
        self.assertIsNotNone(importlib.util.find_spec('analysis005'),'no analysis yet')
        import analysis005 as a
        full,meta=a.read(a.D/'evidence/main');good=a.validate(full,meta)
        self.assertEqual(len(good),483)
        i=next(i for i,r in enumerate(full) if r['mode']=='p8' and not r['warmup'])
        for key,value in [('digest','changed'),('completed',0),('worker_affinity',[[123]]),('status','timeout'),('index',0),('workers',[])]:
            bad=full.copy();bad[i]=dict(bad[i],**{key:value})
            with self.assertRaises((AssertionError,ValueError)):a.validate(bad,meta)
        with self.assertRaises((AssertionError,ValueError)):a.validate(full[:-1],meta)
        self.assertEqual(a.p95(list(range(1,22))),20);self.assertEqual(a.p95(list(range(1,8))),7)
        self.assertEqual(a.interval([0.5]*21),[0.5,0.5])
        self.assertEqual(a.statistics([1,2,100],[2,10,50])['speedup'],0.5)
if __name__=='__main__':unittest.main()
