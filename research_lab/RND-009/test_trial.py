import unittest
class Contract(unittest.TestCase):
    def test_pairs(self):
        import trial as t
        self.assertEqual(len(t.keys()),48);self.assertEqual(len(set(t.keys())),48)
        for form,c,m in t.keys():
            s=t.source(form,c,m)
            self.assertEqual(s.replace('#[fold]\n',''),t.source(form,c,False))
            self.assertEqual(s.count('#[fold]'),(1+int(form=='nested'))*m)
    def test_values(self):
        import trial as t
        self.assertEqual([t.answer(g,3,2) for g in ('one','twice','parallel','nested')],[8,53,19,10])
        self.assertEqual(t.answer('parallel',3,t.P-1),7)
    def test_parse(self):
        import trial as t
        self.assertEqual(t.result('[positive] Circuit witness successfully solved\n[positive] Circuit output: 0x24\n'),36)
        with self.assertRaises(ValueError):t.result('Circuit output: 0x24\n')
    def test_domain(self):
        import trial as t
        for k in [('other',2,True),('one',19,True),('twice',0,False)]:
            with self.assertRaises(ValueError):t.source(*k)
