import unittest,csv
from pathlib import Path
class Paired(unittest.TestCase):
    def setUp(self):self.rows=list(csv.DictReader(Path(__file__).with_name('counts.csv').read_text().splitlines()))
    def test_real(self):
        import pairs
        r=pairs.contrast([q for q in self.rows if q['holdout']=='1'],'A','C')
        self.assertEqual((r['matched_delta'],r['unique_delta'],r['extra_right'],r['extra_left']),(5,-4,9,0));self.assertTrue(r['reversal'])
    def test_swap(self):
        import pairs
        x=pairs.contrast(self.rows,'A','C');y=pairs.contrast(self.rows,'C','A')
        self.assertEqual(x['matched_delta'],-y['matched_delta']);self.assertEqual(x['extra_right'],y['extra_left'])
    def test_bad(self):
        import pairs
        with self.assertRaises(ValueError):pairs.contrast(self.rows[1:],'A','C')
        with self.assertRaises(ValueError):pairs.contrast(self.rows+self.rows,'A','C')
        with self.assertRaises(ValueError):pairs.contrast([],'A','C')
    def test_not_a_function(self):
        import pairs
        row=dict(self.rows[0],id='copy',new='99');more=[dict(r,id='copy') for r in self.rows[1:3]]
        with self.assertRaises(ValueError):pairs.contrast(self.rows+[row]+more,'A','C')
