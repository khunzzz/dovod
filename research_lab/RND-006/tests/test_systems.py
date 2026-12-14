import unittest,importlib.util,itertools
class Systems(unittest.TestCase):
    def test_shapes(self):
        self.assertIsNotNone(importlib.util.find_spec('systems'),'missing family construction')
        from systems import generate,valid,proof,weights
        for p,n in [(11,4),(7,3)]:
            for shape,law in itertools.product(['path','star','blocks','tree'],['line','square']):
                for sat in (False,True):
                    t=generate(p,n,shape,law,7,sat,unit=True)
                    brute=[x for x in itertools.product(range(p),repeat=n) if valid(t,x)]
                    cert=proof(t)
                    self.assertEqual(bool(brute),sat);self.assertEqual(cert['count'],len(brute))
                    if sat:self.assertIn(tuple(cert['witness']),brute)
                    self.assertEqual(len(weights(t)),n)
                    self.assertEqual(t['p'],p)
    def test_global_obstruction(self):
        from systems import generate,valid,proof
        for p,n in [(5,2),(7,3),(11,4)]:
            for sat in [True, False]:
                t=generate(p,n,'path','sum',0,sat)
                self.assertEqual(sum(valid(t,x) for x in itertools.product(range(p),repeat=n)),proof(t)['count'])
                self.assertEqual(proof(t)['status'],'sat' if sat else 'unsat')
                self.assertEqual(len(t['eq'][-1]),n+1)

    def test_matching(self):
        from systems import generate,proof
        for d in [5,8,11]:
            ts=[generate(101,d,h,'square',991,True) for h in ['path','star','tree']]
            self.assertEqual(len({proof(t)['count'] for t in ts}),1)
            self.assertEqual(len({sum(map(len,t['eq'])) for t in ts}),1)
            self.assertEqual(len({str(t['eq']) for t in ts}),3)
            for t in ts:
                a=proof(t);self.assertGreater(a['count'],0)
                b=generate(101,d,t['shape'],'square',991,False);self.assertEqual(proof(b)['count'],0)
                self.assertEqual(len(t['eq']),len(b['eq']))
