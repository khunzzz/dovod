import unittest,importlib.util
class Arithmetic(unittest.TestCase):
    def test_three_paths(self):
        self.assertIsNotNone(importlib.util.find_spec('study'), 'no paired experiment yet')
        import study as s
        self.assertEqual(len(list(s.design())),60)
        self.assertEqual(len(list(s.points('I',2))),4)
        self.assertEqual(len(list(s.points('II',8))),17)
        v=s.prepare('II',2,'mono',4)
        self.assertEqual(v['h'],[0,0,1]);self.assertEqual(v['even'],[0,0,0,0,1]);self.assertEqual(v['cost'],8)
        self.assertEqual(v['h'],v['ordinary']);self.assertEqual(set(v['sources']),set('ABC'))
        for code in v['sources'].values():self.assertEqual(code.count('assert('),2)
        for case in s.design():
            m=s.prepare(*case);self.assertEqual(m['h'],m['ordinary'])
            for x,z in s.points(*case[:2]):self.assertEqual(s.direct(case[2],case[3],z),s.evaluate(m['h'],x))
if __name__=='__main__':unittest.main()
