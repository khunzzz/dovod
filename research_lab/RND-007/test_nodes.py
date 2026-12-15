import unittest,importlib.util,json,copy
from pathlib import Path
class Tests(unittest.TestCase):
    def test_matrix(self):
        self.assertIsNotNone(importlib.util.find_spec('nodes'))
        import nodes as n
        for p in [3,5,7,11]:
            for a in range(p):
                for g in 'AB':
                    for m in (7,8):self.assertNotEqual(n.det(n.matrix(p,a,g,m),p),0)
    def test_audit(self):
        self.assertIsNotNone(importlib.util.find_spec('nodes'))
        import nodes as n
        j=json.loads((Path(__file__).parent/'inputs/bundle.json').read_bytes())
        v=n.audit(j);self.assertEqual(v['claims'],208)
        self.assertEqual(v['unique_cases'],12)
        bad=copy.deepcopy(j);bad['claims'][0][-1][0]['coefficient']='9'
        with self.assertRaises(ValueError):n.audit(bad)
        bad=copy.deepcopy(j);bad['claims'][1]=bad['claims'][0]
        with self.assertRaises(ValueError):n.audit(bad)
        bad=copy.deepcopy(j);bad['claims'].pop()
        with self.assertRaises(ValueError):n.audit(bad)
    def test_outside_domain(self):
        self.assertIsNotNone(importlib.util.find_spec('nodes'))
        import nodes as n
        self.assertTrue(all(x*t==0 for x,t,u,y in n.POINTS))
        self.assertFalse(all(x*t==0 for x,t,u,y in n.q.NODES))
if __name__=='__main__':unittest.main()
