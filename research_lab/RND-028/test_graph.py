import unittest,copy
class Graph(unittest.TestCase):
    def test_rows(self):
        import audit as a
        self.assertEqual(a.row('ASSERT w3 = w1*w1 - w0 + 3'),{'out':3,'add':3,'linear':[[-1,0]],'square':[1]})
        self.assertEqual(a.row('ASSERT w1 = w0*w0 + 3*w0 + 31')['linear'],[[3,0]])
        with self.assertRaises(ValueError):a.row('ASSERT w1 = w0*w1')
    def test_mutations(self):
        import audit as a
        x=a.read();rs=a.records();a.verify(x,rs)
        for mut in ['add','rule','missing','order','arity']:
            y=copy.deepcopy(x);pairs=[r for r in y['rules']if len(r['steps'])>=2 and all('rule'in t for t in r['steps'][:2])]
            if mut=='add':next(s for r in y['rules']for s in r['steps'] if 'add'in s)['add']+=1
            if mut=='rule':pairs[0]['steps'][0]['rule']=999
            if mut=='missing':y['programs'].pop()
            if mut=='order':pairs[0]['steps'][:2]=pairs[0]['steps'][:2][::-1]
            if mut=='arity':y['rules'][0]['arity']=2
            with self.assertRaises(ValueError,msg=mut):a.verify(y,rs)
    def test_manifest(self):
        import verify,tempfile,hashlib
        from pathlib import Path
        with tempfile.TemporaryDirectory()as td:
            d=Path(td);(d/'x').write_bytes(b'a');l=hashlib.sha256(b'a').hexdigest()+'  x\n';f=d/'SHA256SUMS';f.write_text(l);self.assertEqual(verify.manifest(d),1);f.write_text(l+l)
            with self.assertRaises(ValueError):verify.manifest(d)
