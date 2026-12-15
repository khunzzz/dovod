import itertools
import unittest


class Balance(unittest.TestCase):
    def test_all_small(self):
        import balance as b
        for d in [(3,-2,1,1), (0,0,0,0), (4,4,2,2,3), (-3,5,6)]:
            for k in range(len(d)+1):
                brute=[sum(d[i] for i in subset) for subset in itertools.combinations(range(len(d)), k)]
                result=b.count(d,k)
                self.assertEqual(result,(len(brute),sum(brute),min(brute),brute.count(min(brute)),max(brute),brute.count(max(brute))))
                for high in (False,True):
                    costs,ways,ids=b.choose(d,k,high)
                    self.assertEqual(costs,max(brute) if high else min(brute))
                    self.assertEqual(ways,brute.count(costs))
                    self.assertEqual(len(set(ids)),k)
                    self.assertEqual(sum(d[i] for i in ids),costs)

    def test_invalid(self):
        import balance as b
        for k in (-1, 3):
            with self.assertRaises(ValueError):
                b.count([1,2],k)
