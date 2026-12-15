import importlib.util,unittest
class Speed(unittest.TestCase):
    def test_schedule(self):
        self.assertIsNotNone(importlib.util.find_spec('speed'))
        import speed as b
        for block in range(12):
            self.assertEqual(set(b.order(block)),set(b.MODES))
        for m in b.MODES:
            for i in range(4):self.assertEqual(sum(b.order(j)[i]==m for j in range(12)),3)
    def test_exact_work(self):
        self.assertIsNotNone(importlib.util.find_spec('speed'))
        import speed as b
        expect=b.expected(1)
        for m in b.MODES:
            result=b.once(m,1)
            self.assertTrue(b.validate(result['reply'],1))
            self.assertEqual(result['reply'],expect)
        self.assertFalse(b.validate(expect[:-1]+expect[:1],1))
        self.assertFalse(b.validate(expect[::-1],1))
        self.assertFalse(b.validate(expect[:-1]+[(expect[-1][0],False)],1))
if __name__=='__main__':unittest.main()
