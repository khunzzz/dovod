import importlib.util,unittest
class Evidence(unittest.TestCase):
    def test_overlap(self):
        self.assertIsNotNone(importlib.util.find_spec('summary6'))
        import summary6 as s
        self.assertEqual(s.cover([(1,4),(2,3),(5,7),(7,11)]),(9,1))
        self.assertEqual(s.cover([(1,11),(1,11)]),(10,10))
    def test_raw(self):
        self.assertIsNotNone(importlib.util.find_spec('summary6'))
        import summary6 as s
        data=s.summarize();self.assertEqual(data['admission']['status'],'invalid');self.assertEqual(data['admission']['primary']['verdict'],'incomplete')
        self.assertEqual(len(data['batches']),216);self.assertEqual(len(data['cells']),12);self.assertEqual(len(data['pairs']),72)
        self.assertEqual(len(data['matches']),72);self.assertEqual(len(data['slices']),24);self.assertEqual(len(data['structural']),216)
        self.assertEqual(len(data['disagreements']),3);self.assertEqual(sum(r['n'] for r in data['algorithm']),216)
        for v in data['disagreements']:
            self.assertEqual(sum(v['witness_residues']),0);self.assertEqual(sum(v['gb_residues']),0)
        self.assertNotIn('verdict',data['descriptive']);self.assertEqual(len(data['descriptive']['ratios']),18)
