import unittest
class Replay(unittest.TestCase):
    def test_join(self):
        import audit as a
        rows=a.proof();self.assertEqual(len(rows),60)
        for f in [rows[::-1],rows[1:],rows+rows[:1]]:
            with self.assertRaises(ValueError):a.replay(f)
        for idx,v in [(0,'x'),(1,'7'),(2,'5'),(3,'0'),(4,'0:0:0')]:
            temp=[r[:]for r in rows];temp[0][idx]=v
            with self.assertRaises(ValueError):a.replay(temp)
    def test_summary(self):
        import audit as a
        s=a.replay(a.proof());self.assertEqual(s['equations'],418);self.assertEqual(s['roots'],590);self.assertEqual(s['raw'],57);self.assertEqual(s['separate'],14)
    def test_lower(self):
        import audit as a
        d=a.replay(a.proof())['design'];self.assertEqual(d['minimum'],6);self.assertEqual(d['minimum_count'],1152)
        d['essential'][0]['order']=1
        with self.assertRaises(ValueError):a.lower(d)
