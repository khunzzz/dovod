import unittest


class Input(unittest.TestCase):
    def test_vectors(self):
        import corpus
        for i,prefix in [(0,'5ad82c96c061d697fc19d2d5cda980f7'),(15,'cf49742f6da5fbebfd65123dc72f5c74'),(31,'892c23127c54475475be331600699dca')]:
            v=corpus.material(i)
            self.assertEqual(len(v),1048576)
            self.assertEqual(v[:16].hex(),prefix)
        for i in [32,-1,True,'0']:
            with self.assertRaises(ValueError):
                corpus.material(i)

    def test_order(self):
        import corpus
        a=corpus.sequence(0)
        self.assertEqual(len(set(a)),64)
        self.assertEqual(a[:2],[(0,'normal'),(0,'comptime')])
        self.assertEqual(a[::-1],corpus.sequence(1))
        with self.assertRaises(ValueError):
            corpus.sequence(2)

    def test_status(self):
        import corpus
        self.assertEqual(corpus.status(0,b'valid'),'text')
        self.assertEqual(corpus.status(0,b'   '),'empty')
        self.assertEqual(corpus.status(1,b'text'),'error')
        self.assertEqual(corpus.status(None,b'text'),'timeout')
        self.assertEqual(corpus.status(0,b'\xff'),'encoding')
