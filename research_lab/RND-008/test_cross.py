import unittest
class Bytes(unittest.TestCase):
    def test_replay(self):
        from cross import recount
        q=recount();self.assertEqual(q['n'],180);self.assertEqual(q['all_hits'],1056);self.assertEqual(q['distinct_hits'],800)
    def test_integrity(self):
        import cross
        with self.assertRaises(ValueError):cross.frozen(b'{}')
    def test_pairs(self):
        import cross
        q=cross.recount();self.assertEqual(q['AC']['matched_diff'],43);self.assertEqual(q['AC']['extra_collapse'],23)
