import unittest
class Coverage(unittest.TestCase):
    def test_second_method(self):
        import study as s
        for v in [[1,2,1,2],[1,2,3,3],[1,2,4,7],[1,3,5,6],[2,3,4,5,2]]:
            dist=s.inclusion(v);r=next(i for i,x in enumerate(dist)if x);self.assertEqual(s.cover(v),(r,dist[r]));self.assertEqual(dist[-1],1)
    def test_disjoint(self):
        import study as s
        v=[1,1,2,4,4];ix=s.packing(v);self.assertEqual(len(ix),3);self.assertEqual(len(s.packing([3,5,6])),1)
    def test_known(self):
        import study as s
        g=s.original();v=s.factor(g);out=s.measure(g,v);self.assertEqual(out['seen']['programs'],9);self.assertEqual(out['rest']['programs'],71);self.assertEqual(out['cover']['min'],len(out['cover']['proof']))
