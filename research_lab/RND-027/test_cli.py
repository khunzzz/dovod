import unittest,subprocess as sp,os,json,tempfile
from pathlib import Path
class Native(unittest.TestCase):
    def test_carry(self):
        with tempfile.TemporaryDirectory()as td:
            p=Path(td);q=Path(__file__).parent/'data/sum_even_8.json';(p/'case.json').write_text(json.dumps(json.loads(q.read_bytes())['artifact']))
            z=sp.run([os.environ['CARRY_CLI'],'scan','case.json','--no-solve','--no-refine','--format','json','--carry-proof'],capture_output=True,cwd=p)
            self.assertEqual(z.returncode,0,z.stderr);a=json.loads(z.stdout);self.assertEqual(a['schema_version'],7);self.assertEqual(a['carry_proof']['images'],'2401')
