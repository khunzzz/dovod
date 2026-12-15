from collections import Counter
from itertools import combinations
import unittest


class Budget(unittest.TestCase):
    def test_repeats(self):
        import budget
        rows=[(True,'a',True),(True,'a',True),(True,'old',False),
              (True,'b',False),(False,'a',True),(False,None,False),(False,'c',True)]
        for hints in (False,True):
            for k in range(len(rows)+1):
                counts=Counter()
                for sub in combinations(rows,k):
                    if hints and sum(x[0] for x in sub)!=min(k,4):continue
                    new={h for _,h,_ in sub if h and h!='old'}
                    counts[sum(h is not None for _,h,_ in sub),len(new),len(new&{'a','c'})]+=1
                self.assertEqual(budget.distribution(rows,{'old'},k,hints),counts)

    def test_inconsistent_parameters(self):
        import budget
        with self.assertRaisesRegex(ValueError,'parameters'):
            budget.distribution([(True,'a',True),(True,'a',False)],set(),2,False)
