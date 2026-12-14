import unittest,importlib.util
class Field(unittest.TestCase):
    def test_equations(self):
        self.assertIsNotNone(importlib.util.find_spec('native'),'native solver interface absent')
        from native import solve
        for p in [5,7,101]:
            for a in [2,4]:
                for engine in ['gb','split']:
                    t=dict(p=p,n=1,eq=[[[1,0,0],[-a]]]);r=solve(t,engine)
                    roots=[x for x in range(p) if x*x%p==a]
                    self.assertEqual(r['status'],'sat' if roots else 'unsat')
                    if roots:self.assertIn(r['model'][0],roots)
                    self.assertTrue(r['check_ns']>0)
                    self.assertTrue(r['build_ns']>0)
