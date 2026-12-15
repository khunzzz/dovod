import unittest,json
from pathlib import Path
class Recheck(unittest.TestCase):
    def test_recount(self):
        import cross
        data=cross.recount();self.assertEqual(data['coordinates'],132)
        self.assertEqual(data['definitions'],78)
        self.assertEqual(data['applications'],42)
        self.assertEqual(data['examples'],48)
    def test_missing(self):
        import cross
        r=json.loads(Path(__file__).with_name('proofs.json').read_bytes())['programs']['twice_3_fold']
        r['trace'].pop()
        with self.assertRaises(ValueError):cross.one('twice_3_fold',r)
    def test_shift(self):
        import cross
        r=json.loads(Path(__file__).with_name('proofs.json').read_bytes())['programs']['parallel_3_fold']
        r['coefficients'][0][4][1]+=1
        with self.assertRaises(ValueError):cross.one('parallel_3_fold',r)
