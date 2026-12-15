from pathlib import Path
import sys
import unittest

D = Path(__file__).resolve().parent
sys.path.insert(0, str(D))


class Compare(unittest.TestCase):
    def test_overlap(self):
        self.assertTrue((D/'compare.py').is_file(), 'no comparison')
        from compare import metrics
        result = metrics([('verified', True), ('unknown', True),
                          ('verified', False), ('unknown', False)])
        self.assertEqual(result, dict(total=4, static=2, overlap=1, extra=1,
                                      uncovered=1, union=3, fraction='1/2'))
        self.assertIsNone(metrics([('verified', True)])['fraction'])
        self.assertIsNone(metrics([])['fraction'])

    def test_bad_status(self):
        from compare import metrics
        for pair in [('error', True), ('verified', 'False'), ('', False)]:
            with self.assertRaises(ValueError):
                metrics([pair])

    def test_slots(self):
        from compare import summarize
        result, detail = summarize()
        self.assertEqual(len(detail), 1626)
        self.assertEqual(result['full']['roles']['main_output']['total'], 373)
        self.assertEqual(result['unique']['roles']['main_output']['total'], 371)
        self.assertEqual(result['full']['roles']['helper_intermediate']['total'], 526)


if __name__ == '__main__':
    unittest.main()
