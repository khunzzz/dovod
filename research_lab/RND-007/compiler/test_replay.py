import unittest
import replay as r

class TestReplay(unittest.TestCase):
    def test_population(self):
        self.assertEqual((60,20),(len(r.IDS),sum(r.IDS.values())))
        self.assertTrue(r.IDS['II_8_sym_16'])
        self.assertFalse(r.IDS['I_5_mono_4'])

    def test_diagnostics(self):
        self.assertEqual(r.warnings(b'warning: a\n  = note: warning\n',b'\x1b[33mwarning[E1]: b\x1b[0m\n'),2)
        self.assertEqual(r.warnings(b'Compiled ACIR for main:\n',b''),0)

    def test_count(self):
        line=b'| algebra | main | 12 | 0 |\n'
        self.assertEqual(r.count(line),12)
        for bad in [line*2,b'',line.replace(b' 0 ',b' 3 ')]:
            with self.assertRaises(ValueError): r.count(bad)

    def test_paired_proof(self):
        import json
        from selection import HERE, evidence, validate
        folder = HERE/'series'
        raw = (folder/'static.jsonl').read_bytes()
        meta = json.loads((folder/'selection.json').read_bytes())
        self.assertEqual(len(validate(meta,raw)),60)
        with self.assertRaises(ValueError): validate(meta,raw.split(b'\n',1)[1])
        with self.assertRaises(ValueError): evidence(next(iter(r.IDS)),'proof',raw.splitlines()[0])
        meta['cases'][next(iter(r.IDS))]['holdout']=True
        with self.assertRaises(ValueError): validate(meta,raw)

    def test_incomplete(self):
        self.assertFalse(r.success({'rc':0,'error':'timeout'}))
        self.assertFalse(r.success({'rc':1,'error':None}))
        self.assertTrue(r.success({'rc':0,'error':None}))

    def test_groups(self):
        import verify
        rows = [dict(ref='a',warning_count=0,matched=True,off='verified',proof='verified'),
                dict(ref='a',warning_count=1,matched=True,off='verified',proof='verified')]
        counts=verify.metrics(rows,True)
        self.assertEqual((counts['n'],counts['warned'],counts['silent_both']),(1,1,0))
        rows[1].update(warning_count=None,matched=False)
        self.assertEqual(verify.metrics(rows,True)['silent_both'],0)

if __name__=='__main__': unittest.main()
