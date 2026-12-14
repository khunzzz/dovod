import unittest,importlib.util,collections
class Grid(unittest.TestCase):
    def test_plan(self):
        self.assertIsNotNone(importlib.util.find_spec('design'),'no design')
        import design as d
        reg=d.registry();self.assertEqual(len(reg['hold']),24);self.assertEqual(len(reg['structure']),216)
        self.assertTrue(all(t['shape']!='tree' for t in reg['structure']))
        self.assertEqual(len({t['id'] for key in ('hold','structure') for t in reg[key]}),240)
        items=d.schedule();self.assertEqual(items,d.schedule())
        cold=[t for t in items if t['phase']=='cold' and t['cpus']==2]
        self.assertEqual(len(cold),54)
        for mode in ['direct','one','two']:
            self.assertEqual(sum(r['mode']==mode for r in cold),18)
        for j in range(3):
            blocks=[r for r in cold if r['series']==j];self.assertEqual(len(blocks),18)
            self.assertEqual(len({tuple(r['order']) for r in blocks}),6)
            self.assertEqual(len({tuple(x['mode'] for x in blocks if x['block']==i) for i in range(6)}),6)
            self.assertTrue(all(sorted(t['order'])==list(range(24)) for t in blocks))
        for r in items:
            if r['phase']=='warm':self.assertTrue(r['mode'] in ('direct','one','two'))
