import unittest
class Basis(unittest.TestCase):
    def test_profiles(self):
        import joint as j,profiles as p
        rows=j.join();a=p.reduce_profiles(rows);b=p.reduce_profiles(rows[::-1]);self.assertEqual(a,b)
        self.assertEqual([a[k]['n']for k in ('function','answer','profile','wire')],[72,93,99,102]);self.assertEqual(a['wire']['min_targets'],451)
        self.assertEqual(a['answer']['min_targets'],416);self.assertEqual(a['answer']['max_targets'],425)
    def test_roles_not_just_width(self):
        import profiles as p
        x=[(0,1,'output','verified','','row'),(0,2,'intermediate','unknown','','apply')];y=[(0,1,'output','verified','','row'),(1,2,'intermediate','unknown','','apply')];self.assertNotEqual(p.profile(x),p.profile(y));self.assertEqual(p.profile(x),p.profile(x[::-1]))
    def test_reweight(self):
        import joint as j,profiles as p
        rows=j.join();groups=p.weighted(rows)
        self.assertEqual(sum(w for k,w in groups),102)
        p.verify_weight(rows,groups)
        with self.assertRaises(ValueError):p.verify_weight(rows,groups[1:])
        bad=list(groups);bad[0]=(bad[0][0],bad[0][1]+1)
        with self.assertRaises(ValueError):p.verify_weight(rows,bad)
    def test_repetition(self):
        import joint as j,profiles as p
        rows=j.join();a=p.reduce_profiles(rows)
        with self.assertRaises(ValueError):p.reduce_profiles(rows+rows[:1])
        for z in a.values():self.assertEqual(len(set(z['ids'])),z['n'])
