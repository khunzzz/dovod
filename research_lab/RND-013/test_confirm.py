import unittest
import json
from pathlib import Path
class Check(unittest.TestCase):
    def test_independent(self):
        import confirm
        r=confirm.rebuild();self.assertEqual(r['distinct_full'],590);self.assertEqual(r['distinct_public'],450);self.assertEqual(r['two_preimages'],140)
    def test_counts(self):
        import confirm
        self.assertEqual(len(confirm.roots(13)),14)
        with self.assertRaises(ValueError):confirm.roots(0)
