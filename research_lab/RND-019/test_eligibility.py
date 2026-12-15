import unittest
class Provenance(unittest.TestCase):
    def test_extract(self):
        import eligibility as e
        doc=e.collect();r=e.recount(doc);self.assertEqual(r['matched_names'],6);self.assertIsNone(r['confirmed_projects'])
        self.assertEqual(r['manifest_mode_match'],0)
        self.assertEqual(len(doc['units']),6)
    def test_drop(self):
        import eligibility as e
        doc=e.collect();doc['units'][0]=doc['units'][1]
        with self.assertRaises(ValueError):e.recount(doc)
