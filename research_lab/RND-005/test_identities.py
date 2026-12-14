import unittest,importlib.util,copy
class Identities(unittest.TestCase):
    def test_all_given(self):
        self.assertIsNotNone(importlib.util.find_spec('identities'),'missing identity kernel')
        import identities as m
        data=m.corpus(); self.assertEqual(len(data),60)
        for item in data:
            self.assertTrue(m.check(item));self.assertTrue(m.reference(item))
            self.assertTrue(m.join(item,m.first(item),m.second(item)))
            for key in ('h','f'):
                t=copy.deepcopy(item);t[key][0]=(t[key][0]+1)%m.P
                self.assertFalse(m.reference(t));self.assertFalse(m.check(t))
    def test_order_and_multiplicity(self):
        self.assertIsNotNone(importlib.util.find_spec('identities'),'missing identity kernel')
        import identities as m
        keys=[(i,t['id']) for i in range(2) for t in m.corpus()];responses=[(k,True) for k in keys]
        self.assertEqual(m.confirm(keys,responses),m.confirm(keys,responses[::-1]))
        for bad in (responses[:-1],responses[:-1]+responses[:1],responses[:-1]+[(keys[-1],False)],responses+responses[:1],responses[:-1]+[((99,'foreign'),True)]):
            with self.assertRaises(ValueError):m.confirm(keys,bad)
if __name__=='__main__':unittest.main()
