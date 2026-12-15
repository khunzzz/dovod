from pathlib import Path
import gzip
import json
import sys
import tempfile
import unittest

D = Path(__file__).resolve().parent
sys.path.insert(0, str(D))


class Integrity(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        for src in (D/'logs').iterdir():
            (self.folder/src.name).write_bytes(src.read_bytes())

    def change(self, name, mutate, why):
        from compare import summarize
        path = self.folder / (name + '.jsonl.gz')
        a = list(map(json.loads, gzip.decompress(path.read_bytes()).splitlines()))
        mutate(a)
        path.write_bytes(gzip.compress(b''.join((json.dumps(r)+'\n').encode() for r in a)))
        with self.assertRaisesRegex(ValueError, why):
            summarize(self.folder)

    def test_missing(self):
        self.change('full', lambda r:r.pop(), 'run count')

    def test_swap(self):
        self.change('full', lambda r:r.reverse(), 'binding')

    def test_wrong_wire(self):
        self.change('unique', lambda r:r[0].update(wire='0'*64), 'binding')

    def test_process(self):
        self.change('full', lambda r:r[0].update(rc=1), 'process')

    def test_drift(self):
        self.change('unique', lambda r:r[0].update(out=r[0]['out']+' '), 'repeat')

    def test_equal_but_wrong_graph(self):
        from compare import summarize
        for j in (1,2):
            path = self.folder / f'graph{j}.json'
            r = json.loads(path.read_bytes())
            graph = json.loads(r['out'])
            graph['rules'][0]['steps'][0]['add'] += 1
            r['out'] = json.dumps(graph)
            path.write_text(json.dumps(r))
        with self.assertRaisesRegex(ValueError, 'graph'):
            summarize(self.folder)

    def test_archive(self):
        self.assertTrue((D/'verify.py').is_file(), 'missing verifier')
        import verify
        (self.folder/'SHA256SUMS').write_text('')
        with self.assertRaisesRegex(ValueError, 'inventory'):
            verify.inventory(self.folder)


if __name__ == '__main__':
    unittest.main()
