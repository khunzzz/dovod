import unittest
class Bridge(unittest.TestCase):
    def test_groups(self):
        import bridge
        r=bridge.measure(bridge.archive());self.assertEqual(r['rows'],40);self.assertEqual(r['cases'],20);self.assertEqual(r['total'],17356)
    def test_missing(self):
        import bridge
        with self.assertRaises(ValueError):bridge.measure(bridge.archive()[:-1])
    def test_altered(self):
        import bridge
        rows=bridge.archive();rows[0]['now']+=1
        with self.assertRaises(ValueError):bridge.measure(rows)
