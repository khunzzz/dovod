import importlib.util, unittest
from collections import Counter

class Ablation(unittest.TestCase):
    def test_pairing(self):
        self.assertIsNotNone(importlib.util.find_spec('ablation'))
        from ablation import paired
        keys=['A_1','B_1','II_8_sym_1']
        seq=paired(keys)
        self.assertEqual(len(seq),24)
        self.assertTrue(all(seq[i][:2]==seq[i+1][:2] and seq[i][2]!=seq[i+1][2] for i in range(0,len(seq),2)))
        self.assertEqual(Counter((k,mode) for _,k,mode in seq[::2]),{(k,mode):2 for k in keys for mode in ['off','proof']})

if __name__=='__main__':unittest.main()
