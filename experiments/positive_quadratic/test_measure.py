import unittest,importlib.util

class Experiment(unittest.TestCase):
    def test_replay(self):
        self.assertIsNotNone(importlib.util.find_spec('measure'))
        import measure as m
        proof=[dict(opcode=k,multiplier_witness=i,coefficient='1') for k,i in ((0,None),(2,None),(1,0),(1,1),(1,2))]
        self.assertTrue(m.valid('A_1',proof))
        self.assertFalse(m.valid('A_1',proof[1:]))
        self.assertFalse(m.valid('A_2',proof))
        self.assertFalse(m.valid('A_1',proof+[proof[0]]))
        self.assertFalse(m.valid('A_1',[dict(proof[0],multiplier_witness=0)]+proof[1:]))
    def test_schedule(self):
        self.assertIsNotNone(importlib.util.find_spec('measure'))
        import measure as m
        rows=m.plan(['A_1','B_1','I_2_sym_4'])
        self.assertEqual(len(rows),36)
        for key in ['A_1','B_1','I_2_sym_4']:
            subset=[r for r in rows if r['key']==key]
            self.assertEqual(sum(r['first']=='base' for r in subset),6)
            self.assertEqual({r['block'] for r in subset},set(range(12)))
        with self.assertRaises(ValueError):m.plan(['A_1','A_1'])

if __name__=='__main__':unittest.main()
