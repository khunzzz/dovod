import unittest


class Versions(unittest.TestCase):
    def test_all(self):
        import versions as v
        from journal import Archive
        x,rows=v.rebuild(Archive())
        self.assertEqual(len(rows),108)
        self.assertEqual(x['observed'],2476)
        self.assertEqual(x['triples'],816)
        self.assertEqual(x['separate'],14)
        self.assertEqual(x['by_source']['H'],830)
        self.assertEqual(x['by_source']['R'],816)
        self.assertEqual(x['distinct']['R'],102)

    def test_history(self):
        import versions as v
        from journal import Archive
        self.assertEqual(v.history(Archive()),{'equal':80,'exceptions':{'K086':{'ops':180}}})

    def test_verdict(self):
        import versions as v
        from journal import Archive
        a=Archive();k='RND-012/series/H/a_I_7_mono_16.json'
        q=a.get(k)['points'][0]
        pt={'input':{'x':0},'y':0}
        self.assertEqual(v.output(q,pt),0)
        for wrong in [dict(q,rc=1),dict(q,out=q['out']*2),dict(q,prover=''),dict(q,unchanged=False)]:
            with self.assertRaises(ValueError):v.output(wrong,pt)
