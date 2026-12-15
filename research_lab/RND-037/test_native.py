import unittest


class Native(unittest.TestCase):
    def test_packet(self):
        import native
        data=native.expected()
        self.assertEqual(len(data),2)
        self.assertNotEqual(data['A'],data['B'])
        self.assertEqual(native.verify_bytes(data['B']),data['A'])
        for b in (data['A'],data['B']+b' ',data['B'].replace(b'"expanded":502',b'"expanded":501')):
            with self.assertRaises(ValueError):native.verify_bytes(b)

    def test_process(self):
        import os,native
        if not os.environ.get('CLASS_CLI'):self.skipTest('live only')
        native.live(native.Path(os.environ['CLASS_CLI']))
