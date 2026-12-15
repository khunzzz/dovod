import unittest
class Table(unittest.TestCase):
    def test_overlap(self):
        import table
        rows=table.build();self.assertEqual(len(rows),24)
        self.assertEqual([r['name'] for r in rows if r['split']=='overlap'],['one_7'])
        self.assertEqual(sum(r['split']=='unseen' for r in rows),7)
    def test_short(self):
        import table
        rows=table.build();self.assertEqual(sum(r['min_nodes']==5 for r in rows),6)
        self.assertEqual(sum(r['min_nodes']==3 for r in rows),18)
