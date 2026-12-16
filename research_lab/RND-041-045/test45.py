import unittest
from checker import check, roster
from producer import produce, mutations
class Certificates(unittest.TestCase):
    def test_bound(self):
        self.assertEqual(check(5,4,produce(5,4)[0]), [0,4,5,6,7])
    def test_wrong(self):
        for bad in mutations(produce(7,3)[0]).values():
            with self.assertRaises(ValueError): check(7,3,bad)
    def test_decimal(self):
        doc=produce(5,4)[0];doc[2][0][0]=False
        with self.assertRaises(ValueError): check(5,4,doc)
    def test_unspecified(self):
        with self.assertRaises(ValueError): check(4,2,[4,2,[]])
