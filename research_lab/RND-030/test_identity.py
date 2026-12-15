import json
import unittest
import series as s


class Identity(unittest.TestCase):
    def test_group_law(self):
        import identity as m
        for c in s.cases():
            f = m.from_print(m.record(c)['build']['out'])
            self.assertEqual(max(sum(e) for p in f for e in p),3 if c[0] in ('TT','UU') else 1)
            self.assertEqual(m.compose(m.inverse(c), f),m.X)
            self.assertEqual(m.compose(f,m.inverse(c)),m.X)
            self.assertEqual(f, m.formula(c))

    def test_substitution_is_formal(self):
        import identity as m
        x,y,z=m.X
        self.assertEqual(m.mul(m.mul(x,x),y),{(2,1,0):1})
        self.assertEqual(m.add(m.constant(s.P-1),m.constant(1)),{})
        self.assertEqual(m.compose((z,x,y),(y,z,x)),m.X)

    def test_false_link(self):
        import identity as m
        c=('TU',3,11)
        raw=m.record(c)['build']['out']
        for a,b in [('predicate: 1','predicate: 0'),('w1*w2','w2*w2'),('func: 2','func: 1'),('w3 = w9','w3 = w8')]:
            self.assertIn(a,raw)
            with self.assertRaises(ValueError):
                m.from_print(raw.replace(a,b,1))
        altered=m.from_print(raw.replace('+ 3\n','+ 11\n',1))
        self.assertNotEqual(altered,m.formula(c))

    def test_exact_classes(self):
        import identity as m
        result=m.audit()
        self.assertEqual(result['same'],[['triple_TU_3_3','triple_UT_3_3']])
        self.assertEqual(result['count'],11)
        self.assertEqual(result['coordinates'],36)
        self.assertEqual(result['vm'],120)
