import unittest
from collections import Counter
class Inputs(unittest.TestCase):
    def test_archive(self):
        import batch22 as b
        rows,texts=b.inputs(); self.assertEqual(len(rows),220)
        self.assertEqual(len(texts),64);self.assertEqual(len(set(texts.values())),64)
        self.assertEqual(Counter(r['origin'] for r in rows if r['id'] in texts),{'sample':32,'sample_comptime':32})
        self.assertEqual({r['id']for r in rows if r['id'] in texts and r['acir_sha']},{'13_sample','17_sample','32_sample','49_sample'})
        self.assertEqual(b.MODES['standard'],['compile','--force','--print-acir']);self.assertEqual(b.MODES['enums'],b.MODES['standard']+['-Zenums'])
    def test_mutation(self):
        import batch22 as b
        rows,texts=b.inputs();texts['17_sample']+=b' '
        with self.assertRaises(ValueError):b.validate(rows,texts)
