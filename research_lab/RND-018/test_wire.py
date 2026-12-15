import unittest
class Wire(unittest.TestCase):
    def test_template(self):
        import wire,graph
        data=graph.load();eq=wire.unpack(data[0][1],False)
        self.assertEqual(eq[0],([(1,1,1)],[(-1,0)],0))
        self.assertEqual(sum(len(wire.unpack(b,r['id'].startswith('a_I_'))) for r,b,_ in data),418)
        for raw in [data[0][1][:-1],data[0][1]+b'!',data[0][1].replace(b'main',b'MAIN')]:
            with self.assertRaises(ValueError):wire.unpack(raw,False)
    def test_triangular(self):
        import wire,graph
        data=graph.load();lines=wire.build(data);self.assertEqual(len(lines.splitlines()),60)
        with self.assertRaises(ValueError):wire.build(data[::-1])
        with self.assertRaises(ValueError):wire.build(data[1:])
