import unittest,json
from pathlib import Path
D=Path(__file__).resolve().parent
class Layout(unittest.TestCase):
    def test_signed(self):
        import layout as l
        self.assertEqual(l.flat({'kind':'integer','sign':'signed','width':8},-1),[255])
        with self.assertRaises(ValueError):l.flat({'kind':'integer','sign':'signed','width':8},255)
        with self.assertRaises(ValueError):l.flat({'kind':'boolean'},1)
        with self.assertRaises(ValueError):l.flat({'kind':'field'},True)
        with self.assertRaises(ValueError):l.flat({'kind':'string','length':3},'abcd')
    def test_tuple(self):
        import layout as l
        t={'kind':'tuple','fields':[{'kind':'string','length':2},{'kind':'boolean'}]}
        self.assertEqual(l.flat(t,('AB',False)),[65,66,0])
        with self.assertRaises(ValueError):l.flat(t,('AB',))
    def test_formula(self):
        import layout as l
        for n in [1,2,17,2**128-1]:
            self.assertEqual((n*l.answer(13,(True,n))[0]+1)%l.P,0)
        with self.assertRaises(ValueError):l.answer(13,(False,0))
    def test_wire(self):
        import layout as l
        for i in (13,17,49):
            raw=(D/'data'/str(i)/'raw.bin').read_bytes();l.check_bytes(i,raw)
            for data in [raw[:-1],raw+b'X',raw.replace(b'main',b'MAIN')]:
                with self.assertRaises(ValueError):l.check_bytes(i,data)
