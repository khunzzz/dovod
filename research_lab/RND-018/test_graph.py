import unittest
class Graph(unittest.TestCase):
    def test_design(self):
        import graph as g
        from design import design,distinguish
        data=g.load(); d=design(data)
        self.assertEqual(d['classes'],51)
        self.assertEqual(d['pairs'],1770)
        self.assertEqual(d['sum_sets'],2**29)
        self.assertEqual(d['equal_pairs'],sum(a[2]==b[2] for a,b in g.combinations(data,2)))
        for x in d['witness']:
            with self.assertRaises(ValueError):distinguish(data,[v for v in d['witness'] if v!=x])
    def test_shape(self):
        import graph as g,copy
        row=g.load()[0][0]
        for key in ('R','ref','x','z'):
            r=copy.deepcopy(row);r['items'][0][key]+=1
            with self.assertRaises(ValueError):g.table(r)
        r=copy.deepcopy(row);r['items'].pop()
        with self.assertRaises(ValueError):g.table(r)
    def test_data(self):
        import graph as g
        items=g.load()
        self.assertEqual((len(items),len({b for _,b,_ in items})),(60,57))
        self.assertEqual(sum(len(x['items']) for x,b,d in items),590)
        self.assertEqual(sum(len(d) for x,b,d in items),450)
    def test_partition(self):
        import graph as g
        self.assertEqual(g.partition([{0:1},{0:1,1:0},{0:1}], [0]),[0,0,0])
        self.assertEqual(g.partition([{0:1},{0:1,1:0},{0:1}], [0,1]),[0,1,0])
