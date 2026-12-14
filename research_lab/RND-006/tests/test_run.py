import unittest,importlib.util,os,json,tempfile
from pathlib import Path
class Run(unittest.TestCase):
    def test_driver(self):
        self.assertIsNotNone(importlib.util.find_spec('run6'),'missing series driver')
        import run6 as b
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'run';before=os.sched_getaffinity(0)
            b.mini(out);self.assertEqual(before,os.sched_getaffinity(0))
            data=list(map(json.loads,(out/'rows.jsonl').read_text().splitlines()))
            self.assertEqual(len(data),12)
            self.assertTrue(all(r['complete'] and len(r['jobs'])==4 and r['cpus']==len(r['affinity']) for r in data))
            self.assertEqual({(r['phase'],r['mode'],r['cpus']) for r in data},{(p,m,n) for p in ['cold','warm'] for m in ['direct','one','two'] for n in [1,2]})
            with self.assertRaises(FileExistsError):b.mini(out)
    def test_full_standalone_driver(self):
        import run6 as b
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'sample'
            self.assertTrue(hasattr(b,'standalone_test'),'no isolated watchdog test path')
            b.standalone_test(out)
            self.assertTrue(json.loads((out/'run.json').read_text())['completed'])
            for rep in range(3):
                self.assertEqual(len((out/f'series-{rep}'/'rows.jsonl').read_text().splitlines()),12)
                self.assertEqual(len((out/f'struct-{rep}.jsonl').read_text().splitlines()),4)
            self.assertEqual(len((out/'algorithm.jsonl').read_text().splitlines()),8)
    def test_iso(self):
        import run6 as b
        for engine in ['gb','split']:
            r=b.isolated(b.m.probe(4),'sat',engine)
            self.assertEqual(r['code'],'ok');self.assertEqual(r['answer']['status'],'sat')
            self.assertIn('stats',r['answer']);self.assertGreater(r['wall_ns'],r['answer']['check_ns'])
        r=b.isolated(b.m.probe(2),'unsat','gb',deadline=0.00001)
        self.assertEqual(r['code'],'wall_timeout')
