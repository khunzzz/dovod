import unittest
import run
class Order(unittest.TestCase):
    def test_contract(self):
        import order
        for m in (1,2):
            q=order.plan(m);self.assertEqual(len(q),84);order.validate(q,m)
            bad=q.copy();bad[7],bad[6]=bad[6],bad[7]
            with self.assertRaises(ValueError):order.validate(bad,m)
            with self.assertRaises(ValueError):order.validate(list(run.threaded_schedule()),m)
    def test_ratio(self):
        import order
        r=order.stats([(220,200,i%2) for i in range(20)])
        self.assertTrue(r['passed']);self.assertEqual(r['wins'],20)
        with self.assertRaises(ValueError):order.stats([(220,200,i//2%2) for i in range(20)])
