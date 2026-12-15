import unittest,copy,json,base64,gzip
from pathlib import Path
import identity as q

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs=json.loads((Path(__file__).parent/'inputs/bundle.json').read_bytes())['items']
    def test_grid(self):
        self.assertEqual(len(set(q.grid())),15)
        self.assertTrue(all(len(t)==4 and sum(t)<=2 for t in q.grid()))
    def test_original(self):
        self.assertEqual(len(self.docs),12)
        for d in self.docs:
            self.assertTrue(q.verify(d,'coeff'))
            self.assertTrue(q.verify(d,'grid'))
    def test_strict(self):
        for key,val in [('coefficient','0'),('coefficient','01'),('coefficient','-1'),('coefficient',str(q.P)),('opcode',True),('opcode',-1),('multiplier_witness',False),('multiplier_witness',9),('multiplier_witness',0)]:
            item=copy.deepcopy(self.docs[0]);item['proof'][0][key]=val
            with self.assertRaises(ValueError):q.verify(item,'grid')
    def test_incomplete(self):
        raw=gzip.decompress(base64.b64decode(self.docs[0]['bytecode']))
        for x in [raw[:-1],raw+b'0',bytes([4])+raw[1:]]:
            with self.assertRaises(ValueError):q.decode(x)
    def test_expected_function(self):
        for i in self.docs:
            for mode in ('grid','coeff'):
                self.assertFalse(q.verify(dict(i,scale=i['scale']+1),mode))
    def test_not_from_label(self):
        for i in self.docs:self.assertTrue(q.verify(dict(i,id='unlabelled'),'coeff'))

if __name__=='__main__':unittest.main()
