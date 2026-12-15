import unittest
class Account(unittest.TestCase):
    def test_single_absence(self):
        from accounting import complete
        self.assertTrue(complete({('H','a'),('R','b')},[('H','a'),('T','b'),('R','b')],('T','b')))
        with self.assertRaises(ValueError):complete({('R','b')},[('H','a'),('T','b'),('R','b')],('T','b'))
    def test_blank(self):
        from accounting import trim
        self.assertEqual(trim(' a = b \n\n'),trim('a = b\n'))
        self.assertNotEqual(trim('a=b\n'),trim('a = b\n'))
    def test_bad_id(self):
        import accounting as ac
        with self.assertRaises(ValueError):ac.complete({('H','a')},[('H','a')],('H','a'))
