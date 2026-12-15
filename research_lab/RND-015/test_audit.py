import unittest
class Audit(unittest.TestCase):
    def test_inverse(self):
        import audit as a
        self.assertEqual(a.inverse(('HH',3,1)),('KK',11,1))
        self.assertEqual(a.inverse(('KH',11,8)),('KH',3,8))
        for k in a.cases(): self.assertEqual(a.inverse(a.inverse(k)),k)
    def test_order(self):
        import audit as a
        r=a.receipts();self.assertEqual(len(r),32)
        text=(a.D/'proof.csv').read_text().splitlines()
        for field in [3,4]:
            tmp=text.copy();s=tmp[0].split(',');s[field]='0';tmp[0]=','.join(s)
            with self.assertRaises(ValueError):a.receipts(tmp)
        for rows in [text[:-1],text[1:]+text[:1]]:
            with self.assertRaises(ValueError):a.receipts(rows)
