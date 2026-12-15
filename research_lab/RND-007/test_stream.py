import unittest,importlib.util
class Stream(unittest.TestCase):
    def test_position(self):
        self.assertIsNotNone(importlib.util.find_spec('stream'))
        import stream as s
        self.assertEqual(len(set(s.orders())),6)
        for k in ('C','one','two'):
            for i in range(3):self.assertEqual(sum(r[i]==k for r in s.orders()),4)
    def test_whole_job(self):
        import stream as s
        replies=[s.once(m,2,12) for m in ('C','one','two')]
        self.assertEqual(len({v['fingerprint'] for v in replies}),1)
        for j,v in enumerate(replies):self.assertEqual(len(v['work']),2*max(1,j))
    def test_invalid(self):
        import stream as s
        for a in [[(0,True),(0,True)],[(0,True)],[(0,True),(1,False)],[(0,True),(1,1)],[(1,True),(0,True)]]:
            with self.assertRaises(ValueError):s.check_chunk(a,0,2)
    def test_exception(self):
        import stream as s
        with self.assertRaises((EOFError,ValueError,BrokenPipeError,ConnectionError)):s.once('two',2,12,fail=True)
