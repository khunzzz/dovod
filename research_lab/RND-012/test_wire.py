import unittest
class Wire(unittest.TestCase):
    def test_projection(self):
        import wire
        a=wire.example('H','a_II_2_mono_1');b=wire.example('R','a_II_2_mono_1')
        self.assertEqual(a['retained'],b['retained']);self.assertEqual(a['index'],[0]);self.assertEqual(b['index'],[])
    def test_no_trailing(self):
        import wire
        with self.assertRaises(ValueError):wire.parse(b'\x03\x92\x90\x90\x00','H')
    def test_mismatch(self):
        import wire
        b=wire.bytes_for('R','a_II_2_mono_1')
        with self.assertRaises(ValueError):wire.parse(b,'T')
        with self.assertRaises(ValueError):wire.parse(b[:-1],'R')
