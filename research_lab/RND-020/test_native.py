"""Manual integration tests for the locally built CLI only."""
import os,unittest,tempfile,json,subprocess as sp
from pathlib import Path
from records import items,V,dump
class Native(unittest.TestCase):
    def run_cli(self,extra):
        exe=os.environ['POSITIVE_CLI'];sample=next(r for r in items()if r['id']=='twice_3_fold')
        with tempfile.TemporaryDirectory()as tmp:
            (Path(tmp)/'control.json').write_bytes(dump(dict(noir_version=V,bytecode=sample['bytecode'])))
            return sp.run([exe,'scan','control.json','--fixed','all-params','--targets','all','--format','json','--no-solve','--no-refine']+extra,cwd=tmp,capture_output=True,timeout=20)
    def test_new(self):
        p=self.run_cli(['--replay-composition']);self.assertEqual(p.returncode,0,p.stderr[:300]);z=json.loads(p.stdout);proof=z.pop('composition_replay');self.assertEqual(z['schema_version'],5);self.assertEqual(proof['id'],'twice_3_fold');self.assertEqual(len(proof['checks']),4);self.assertEqual(z['summary']['unknown'],3)
    def test_default(self):
        p=self.run_cli([]);self.assertEqual(p.returncode,0);z=json.loads(p.stdout);self.assertEqual(z['schema_version'],3);self.assertNotIn('composition_replay',z)
