import unittest
class Recount(unittest.TestCase):
    def test_rows(self):
        import run
        d=run.extract();self.assertEqual(len(d),132);self.assertEqual(len(set(tuple(r[5:]) for r in d)),39)
    def test_degenerate(self):
        import run
        self.assertEqual(run.det([1,2,-1,-2],11),0);self.assertNotEqual(run.det([0,1,2,-1],11),0)
    def test_gate(self):
        import run
        self.assertFalse(run.stats([(90,100,i%2) for i in range(20)])['passed'])
        self.assertTrue(run.stats([(140,100,i%2) for i in range(20)])['passed'])
        with self.assertRaises(ValueError):run.stats([(4,2,0)]*20)
