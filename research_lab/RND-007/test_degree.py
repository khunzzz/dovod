import importlib.util,unittest
class Degree(unittest.TestCase):
    def test_dimension(self):
        self.assertIsNotNone(importlib.util.find_spec('degree'))
        import degree as d
        for i in range(1,6):self.assertEqual(d.capacity(3,i,2*i),3**i-1)
    def test_rref(self):
        self.assertIsNotNone(importlib.util.find_spec('degree'))
        import degree as d
        for k in [2,3,4]:
            for r in [1,2]:
                ws=list(d.rref(k,r))
                self.assertEqual(len(set(ws)),d.grassmann(3,k,r))
    def test_extrema(self):
        self.assertIsNotNone(importlib.util.find_spec('degree'))
        import degree as d
        self.assertEqual(d.extreme(3,2,2,3),2)
        self.assertEqual(d.extreme(3,2,2,4),1)
