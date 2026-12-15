import unittest


class Evidence(unittest.TestCase):
    def test_missing_is_not_constant(self):
        import evidence as e
        self.assertEqual(e.pair([(1,),(2,)],[(3,),(3,)],0),None)
        self.assertEqual(e.pair([(1,),(2,)],[(3,),(4,)],0),(0,1))
        with self.assertRaises(ValueError):e.pair([(1,),(1,)],[(3,),(4,)],0)

    def test_signed(self):
        import evidence as e
        self.assertEqual(e.degree([13,-1,1]),2)
        self.assertEqual(e.degree([7,-2,0]),1)
        with self.assertRaises(ValueError):e.degree([2,True,0])
        with self.assertRaises(ValueError):e.degree([1,0,e.P])

    def test_paired(self):
        import evidence
        rows=evidence.collect()
        self.assertEqual(len(rows),161)
        self.assertEqual(sum(len(r['mask']) for r in rows),373)
        self.assertEqual(sum(r['verified'].count('1')for r in rows),261)
        self.assertEqual(sum(r['warned']for r in rows),50)
        self.assertEqual(next(r for r in rows if r['id']=='13_sample')['mask'],'0011111')
        self.assertEqual(next(r for r in rows if r['id']=='mask_13_2_quadratic')['mask'],'010')
