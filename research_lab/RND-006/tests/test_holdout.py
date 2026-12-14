import importlib.util, unittest, itertools
class Holdout(unittest.TestCase):
    def test_weighted_tree(self):
        self.assertIsNotNone(importlib.util.find_spec('holdout'),'no separate weighted family')
        from holdout import make,oracle
        from systems import valid
        for p,w in [(13,(1,1,2)),(17,(1,2,3))]:
            for sat in (True,False):
                t=make(p,w,111,sat);a=oracle(t)
                self.assertEqual(bool(a['count']),sat)
                self.assertEqual(sum(valid(t,x) for x in itertools.product(range(p),repeat=len(w))),a['count'])
                if sat:self.assertTrue(valid(t,a['witness']))
    def test_inventory(self):
        import holdout
        items=list(holdout.cases());self.assertEqual(len(items),24)
        self.assertEqual(len({str(t['eq']) for t in items}),24)
        self.assertEqual(len({(t['p'],tuple(sorted(t['w'])),t['target']) for t in items}),24)
        self.assertTrue(all(len(t['eq'][-1])==t['n']+1 for t in items))
        self.assertTrue(all(t['shape']=='tree' and t['law']=='weighted' and t['p']>2*sum(t['w']) for t in items))
        self.assertEqual(sum(bool(holdout.oracle(t)['count']) for t in items),12)
