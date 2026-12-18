import unittest, struct, os
from pathlib import Path
import compare as c

class Tests(unittest.TestCase):
    def test_equations(self):
        data = c.r1cs()
        self.assertEqual(data[:4], b'r1cs')
        self.assertEqual(struct.unpack_from('<IIIIQ',data,60), (3,1,1,0,3))
        pos = 104
        for w, k in [(2,1),(2,1),(0,c.P-10),(1,1)]:
            self.assertEqual(int.from_bytes(data[pos:pos+4],'little'),w)
            self.assertEqual(int.from_bytes(data[pos+4:pos+36],'little'),k)
            pos += 36 + (4 if w == 2 else 0)

    def test_results(self):
        for name in ('dovod','picus','nave'):
            self.assertFalse(c.accept(name,b'{}',b'No assertions to verify','hash'))
        self.assertFalse(c.accept('picus',b'{"result":"safe"}',b'', 'hash'))
        self.assertTrue(c.accept('nave',b'',b'[positive] Checked main\nAll assertions verified\n[positive]', 'hash'))

    def test_absent(self):
        self.assertEqual(c.invoke(None, [], Path.cwd(), 5)['status'], 'unavailable')

    def test_portable(self):
        self.assertFalse(any(c.DEFAULT.values()))
        self.assertFalse(c.accept('nave', b'', b'Checked main2\nAll assertions verified', 'hash'))
        self.assertFalse(c.accept('nave', b'', b'Checked main\nNo assertions to verify\nAll assertions verified', 'hash'))

    def test_live_nave_condition(self):
        if not all(os.environ.get(k) for k in ('NAVE', 'CVC5')):
            self.skipTest('нужны NAVE и CVC5')
        tools = dict(c.DEFAULT, nave=Path(os.environ['NAVE']).resolve(),
                     cvc5=Path(os.environ['CVC5']).resolve())
        row = c.benchmark(tools, 5, 1)['runs'][2]
        self.assertEqual(row['tool'], 'nave')
        self.assertEqual(row['status'], 'verified', row.get('stderr'))
        self.assertNotIn('No assertions', row['stderr'])
        self.assertEqual(row['stderr'].count('All assertions verified'), 1)

    def test_live(self):
        if not all(os.environ.get(k) for k in ('DOVOD','NARGO')):
            self.skipTest('нет исходных бинарников')
        report = c.benchmark(dict(c.DEFAULT, dovod=Path(os.environ['DOVOD']).resolve(), nargo=Path(os.environ['NARGO']).resolve()), 5, 2)
        self.assertEqual([r['status'] for r in report['runs']], ['verified','unavailable','unavailable'] * 2)
        self.assertEqual(report['runs'][2]['property'], 'self-composition')
        self.assertEqual(report['runs'][0]['stdout'], report['runs'][3]['stdout'])
