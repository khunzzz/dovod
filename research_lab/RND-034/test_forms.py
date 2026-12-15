import unittest


class Forms(unittest.TestCase):
    def test_shift(self):
        import forms as m
        a=m.Algebra(True)
        x=a.var(0)
        q=a.square(x)
        shifted=a.square(a.sum(3,[(1,x)]))
        self.assertEqual(shifted,a.sum(9,[(1,q),(6,x)]))
        self.assertEqual(len(a.atoms),1)
        self.assertEqual(a.square(a.sum(7,[])),a.sum(49,[]))
        self.assertEqual(a.sum(0,[(1,x),(-1,x)]),a.sum(0,[]))
        self.assertEqual(a.sum(m.P+1,[(m.P,x)]),a.sum(1,[]))

    def test_call_context(self):
        import forms as m
        graph: list[dict]=[dict(arity=1,steps=[dict(out=1,linear=[],add=3,square=[0])]),
               dict(arity=1,steps=[dict(rule=0,args=[0],outs=[2]),dict(rule=0,args=[2],outs=[3]),dict(out=1,linear=[[1,3]],add=0,square=[])])]
        a=m.Algebra(True)
        env=m.execute(graph,1,[a.var(0)],a)
        self.assertNotEqual(env[2],env[3])
        self.assertEqual(env[3],env[1])
        self.assertEqual(m.execute(graph,1,[2],m.Numbers()),{0:2,1:52,2:7,3:52})
        graph[1]['steps'][0]['rule']=1
        with self.assertRaises(ValueError):m.execute(graph,1,[2],m.Numbers())

    def test_cancellation(self):
        import forms as m
        a=m.Algebra(True)
        x,y=a.var(0),a.var(1)
        u,v=y,a.sum(3,[(1,a.square(y)),(-1,x)])
        z=a.sum(11,[(1,a.square(u)),(-1,v)])
        self.assertEqual(z,a.sum(8,[(1,x)]))

    def test_partition(self):
        import forms as m
        self.assertEqual(m.partition(['a','b','a','b']),[0,1,0,1])
        self.assertNotEqual(m.partition([0,1,1,0]),m.partition([0,0,1,1]))
        self.assertEqual(m.minimum([(0,0),(0,1),(1,0),(1,1)]),{'size':2,'sets':[[0,1]]})
        self.assertEqual(m.minimum([(0,1),(1,0)]),{'size':1,'sets':[[0],[1]]})
