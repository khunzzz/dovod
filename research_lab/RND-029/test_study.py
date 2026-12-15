import unittest,copy
class Control(unittest.TestCase):
    def test_cover(self):
        import study as s
        self.assertEqual(s.cover([1,2,1,2]),(2,4));self.assertEqual(s.cover([1,2,3,3]),(1,2))
    def test_roundtrip(self):
        import study as s
        g=s.original();d=s.factor(g);self.assertEqual(s.restore(d),g);self.assertEqual(len(d['programs']),80)
    def test_mutate(self):
        import study as s
        g=s.original();d=s.factor(g)
        for k in ['add','child','order','drop','surplus','shape','link']:
            v=copy.deepcopy(d);ii=v['instances']
            if k=='add':ii[0][1][0]+=1
            if k=='child':next(x for x in ii if x[2])[2][0]=999
            if k=='order':next(x for x in ii if len(set(x[2]))==2)[2].reverse()
            if k=='drop':ii.pop()
            if k=='surplus':ii[0][1].append(0)
            if k=='shape':v['templates'][0]['arity']=2
            if k=='link':v['programs'][0]['refs'][0]=0
            with self.assertRaises(ValueError,msg=k):s.verify(v,g)
    def test_io(self):
        import tempfile,hashlib,verify
        from pathlib import Path
        with tempfile.TemporaryDirectory()as td:
            d=Path(td);(d/'x').write_bytes(b'z');l=hashlib.sha256(b'z').hexdigest()+'  x\n';f=d/'SHA256SUMS';f.write_text(l);self.assertEqual(verify.manifest(d),1);f.write_text(l+l)
            with self.assertRaises(ValueError):verify.manifest(d)
