import unittest
class Lineage(unittest.TestCase):
    def test_history(self):
        import lineage
        d=lineage.derive(lineage.frozen());self.assertEqual(d['may_now']['common'],81)
        self.assertEqual(d['may_now']['raw_same'],0);self.assertEqual(d['dec_now']['raw_same'],81)
    def test_missing(self):
        import lineage
        d=lineage.frozen();d['may']['rows'].pop()
        with self.assertRaises(ValueError):lineage.derive(d)
    def test_badkey(self):
        import lineage
        d=lineage.frozen();d['now']['rows'][-1]=d['now']['rows'][0]
        with self.assertRaises(ValueError):lineage.derive(d)
    def test_orphan(self):
        import lineage
        with self.assertRaises(ValueError):lineage.join([{'case':'a'}],[{'case':'b'}])
