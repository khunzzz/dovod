import importlib.util,unittest
class Example(unittest.TestCase):
    def test_formal(self):
        self.assertIsNotNone(importlib.util.find_spec('example_proof'),'missing fixed worked certificate')
        from example_proof import demonstrate
        self.assertTrue(demonstrate()['original_identity'])
        with self.assertRaises(ValueError):demonstrate(59)
if __name__=='__main__':unittest.main()
