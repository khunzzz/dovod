import unittest,importlib.util
class Tests(unittest.TestCase):
    def test_pair(self):
        self.assertIsNotNone(importlib.util.find_spec('pairs'))
        import pairs as p
        self.assertEqual(p.pair(b'{"a":"0x00","b":"0xff"}'),(0,255))
        for raw in (b'{}',b'{"a":true,"b":false}',b'{"a":"0x00","b":"0x100"}'):
            with self.assertRaises(ValueError):p.pair(raw)
    def test_template(self):
        import pairs as p
        for a,b in ((0,0),(255,255)):
            s,c=[p.source(a,b,x) for x in 'SC']
            self.assertIn(str(a+1)+' * x',s);self.assertIn(str(b+1)+';',s)
            self.assertNotIn(' t ',c);self.assertNotEqual(s,c)
    def test_answer(self):
        import pairs as p
        self.assertEqual(p.answer('Circuit witness successfully solved\nCircuit output: 0x10\n'),16)
        with self.assertRaises(ValueError):p.answer('Circuit output: 0x10\n')
