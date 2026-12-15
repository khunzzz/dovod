import unittest
class Test(unittest.TestCase):
    def test_header(self):
        import pairs
        a=bytes.fromhex('03929197a46d61696e00909090909090');b=bytes.fromhex('03929196a46d61696e909090909090')
        self.assertEqual(pairs.fields(a,'may'),pairs.fields(b,'now'))
        with self.assertRaises(ValueError):pairs.fields(a,'now')
        with self.assertRaises(ValueError):pairs.fields(a[:9]+b'\x01'+a[10:],'may')
        with self.assertRaises(ValueError):pairs.fields(b+b'\x00','now')
    def test_change_last(self):
        import pairs
        a=bytes.fromhex('03929196a46d61696e909090909090');b=a[:-1]+b'\x91\x00'
        x,y=pairs.fields(a,'now'),pairs.fields(b,'now');self.assertNotEqual(x,y);self.assertEqual(x[:-1],y[:-1])
    def test_duplicate(self):
        import pairs
        with self.assertRaises(ValueError):pairs.derive([])
