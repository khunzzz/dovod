import unittest


class Scores(unittest.TestCase):
    def test_different_optima(self):
        import scores
        # Three one-hot masks: the zero mask is the unique Hamming optimum.
        r=scores.cell(['100','010','001'])
        self.assertEqual((r['masks'],r['slots'],r['extra_bits']),(1,6,2))
        self.assertEqual(r['majority'],'000')
        self.assertEqual(scores.cell(['01','01','11','01'])['slots'],7)
        self.assertEqual(scores.cell(['11','11'])['extra_bits'],0)

    def test_weight(self):
        import scores
        from itertools import combinations,combinations_with_replacement
        for width in range(1,5):
            for ones in range(width+1):
                allowed=[''.join('1' if j in pick else '0' for j in range(width)) for pick in combinations(range(width),ones)]
                for rows in combinations_with_replacement(allowed,3):
                    actual=scores.weight(rows,ones)
                    self.assertIn(actual['chosen'],allowed)
                    self.assertEqual(actual['matches'],max(sum(x==y for r in rows for x,y in zip(s,r,strict=True))for s in allowed))
        self.assertEqual(scores.weight(['1'*32],32)['matches'],32)
        with self.assertRaises(ValueError):scores.weight(['01','11'],1)

    def test_bad_mask(self):
        import scores
        for rows in ([],[''],['10','1'],['1?'],['a']):
            with self.assertRaises(ValueError):scores.cell(rows)
