import unittest
class Wire(unittest.TestCase):
 def test_shape(self):
    import wire as w
    b=(w.D/'data/HH_3_8/wire.bin').read_bytes()
    rows=w.extract('HH',3,8,b);self.assertEqual(len(rows),10)
    self.assertEqual(rows[-1],('P',0,0,1,0,0,11,-1,0,0,1))
    for bad in [b+b'x',b[:-1],b.replace(b'main',b'MAIN'),b.replace(b'Call',b'call')]:
        with self.assertRaises(ValueError):w.extract('HH',3,8,bad)
    with self.assertRaises(ValueError):w.extract('HK',3,8,b)
    with self.assertRaises(ValueError):w.extract('HH',11,8,b)
 def test_load(self):
    import wire as w
    rows=w.bundle();self.assertEqual(len(rows.splitlines()),208)
