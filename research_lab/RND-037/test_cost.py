import unittest


class Cost(unittest.TestCase):
    def test_actual_arguments(self):
        import cost
        self.assertTrue(cost.can_reuse(2,2,[0,1],True))
        for arg in ([1,0],[0,0],[4,5],[0],[]):
            self.assertFalse(cost.can_reuse(2,2,arg,True))
        self.assertFalse(cost.can_reuse(2,1,[0,1],True))
        self.assertFalse(cost.can_reuse(1,1,[0],False))

    def test_counts(self):
        import cost
        out=cost.audit()
        self.assertEqual(sum(x['calls'] for x in out),4946)
        self.assertEqual(sum(x['roots'] for x in out),76)
        for x in out:
            self.assertGreater(x['saved'],x['hits'])
            self.assertEqual(x['calls'],x['expanded']+x['saved'])
            self.assertEqual(x['hits'],len(x['edges']))
