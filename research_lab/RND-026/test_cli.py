import unittest,os,json,subprocess as sp,tempfile
from pathlib import Path
class Native(unittest.TestCase):
    def test_scan(self):
        import words as w
        with tempfile.TemporaryDirectory()as td:
            p=Path(td);a=json.loads((w.D/'data/word_merge_8_8.json').read_bytes())['artifact'];(p/'control.json').write_bytes(w.dump(a));r=sp.run([os.environ['WORD_CLI'],'scan','control.json','--no-solve','--no-refine','--format','json','--word-proof'],cwd=p,capture_output=True);self.assertEqual(r.returncode,0,r.stderr);z=json.loads(r.stdout);self.assertEqual(z['schema_version'],6);self.assertEqual(z['word_proof']['images'],'6561')
