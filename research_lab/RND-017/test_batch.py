import unittest
class Batch(unittest.TestCase):
    def test_keys(self):
        import batch as b
        rows=b.inventory()
        self.assertEqual(len(rows),64)
        self.assertEqual([r['id']for r in rows if r['scope']=='selected'],['13_sample','17_sample','32_sample','49_sample'])
    def test_domain(self):
        import batch as b
        self.assertEqual([len(b.points(i))for i in (13,17,32,49)],[10,1,32,4])
        self.assertEqual(len({b.prover(32,v) for v in b.points(32)}),32)
        with self.assertRaises(ValueError):b.points(33)
        self.assertEqual(b.prover(17,()),'')
