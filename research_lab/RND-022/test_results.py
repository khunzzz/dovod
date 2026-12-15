import unittest
class Results(unittest.TestCase):
    def test_states(self):
        from results import state
        self.assertEqual(state(None,None),'timeout');self.assertEqual(state(-9,None),'signal');self.assertEqual(state(1,None),'rejected');self.assertEqual(state(0,None),'missing');self.assertEqual(state(0,{}),'built');self.assertNotEqual(state(1,{}),'built')
    def test_links(self):
        import results as r
        raw=r.read();k=next(iter(raw));r.make(raw)
        with self.assertRaises(ValueError):r.make({j:q for j,q in raw.items() if j!=k})
        raw[k]['source']='wrong'
        with self.assertRaises(ValueError):r.make(raw)
    def test_modes(self):
        import results as r
        raw=r.read();k=next(iter(raw));raw[k]['args']=[]
        with self.assertRaises(ValueError):r.make(raw)
    def test_previous(self):
        import results as r
        raw=r.read();raw['standard','13_sample']['artifact']=None
        with self.assertRaises(ValueError):r.make(raw)
