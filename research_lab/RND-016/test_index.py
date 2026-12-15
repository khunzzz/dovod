import unittest
class Index(unittest.TestCase):
    def test_plan(self):
        import census as c
        keys=c.schedule(); self.assertEqual(len(keys),64)
        self.assertEqual(keys[:4],[(1,'sample'),(1,'sample_comptime'),(2,'sample_comptime'),(2,'sample')])
        self.assertEqual(len(set(keys)),64)
    def test_signatures(self):
        from census import shape
        self.assertEqual(shape(b'fn main( \n ) {}'), 'empty')
        self.assertEqual(shape(b'fn main(x: Field) {}'), 'nonempty')
        self.assertEqual(shape(b'fn main() {} fn main() {}'), 'uncertain')
        self.assertEqual(shape(b''), 'uncertain')
    def test_outcomes(self):
        import census as c
        s=b'fn main() {}\n'
        self.assertEqual(c.status(0,s),'text')
        self.assertEqual(c.status(1,s),'error')
        self.assertEqual(c.status(None,s),'timeout')
        self.assertEqual(c.status(0,b''),'empty')
        self.assertEqual(c.status(0,s+b'\xff'),'encoding')
        self.assertEqual(c.status(0,b'fn main2() {}'),'no_main')
    def test_deduplicate(self):
        import census as c
        z=c.partition([('a','x'),('b','y'),('a','x'),('b','x')])
        self.assertEqual((z['total'],z['unique'],z['shared'],z['duplicates']),(4,2,1,2))
