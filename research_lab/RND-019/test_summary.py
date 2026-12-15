import unittest
class Summary(unittest.TestCase):
    def test_aggregation(self):
        import joint as j,summary as s
        rows=j.join();r=s.tabulate(rows);self.assertEqual(r['units']['acir']['main']['unknown'],24)
        self.assertEqual(r['units']['acir']['targets'],451);self.assertEqual(r['units']['source']['targets'],460)
        self.assertEqual(r['laws']['acir']['minimum'],51);self.assertEqual(r['laws']['acir']['maximum'],72)
    def test_role(self):
        import joint as j,summary as s
        a=j.join();r=next(t for t in a if t['group']=='fold');r['main']='verified'
        with self.assertRaises(ValueError):s.tabulate(a)
    def test_collision(self):
        import joint as j,summary as s
        a=j.join();a[0]['sha']=a[-1]['sha']
        with self.assertRaises(ValueError):s.tabulate(a)
