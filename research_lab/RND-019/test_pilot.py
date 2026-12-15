import unittest
class Pilot(unittest.TestCase):
    def test_classes(self):
        import pilot
        r=pilot.count(pilot.read())
        self.assertEqual(r['programs'],9);self.assertIsNone(r['paired_accuracy'])
        self.assertEqual(r['outputs']['applicable_satisfiable'],6)
        self.assertEqual(r['intermediates']['applicable_satisfiable'],5)
    def test_label_drop(self):
        import pilot
        r=pilot.read();r['rows'].pop()
        with self.assertRaises(ValueError):pilot.count(r)
