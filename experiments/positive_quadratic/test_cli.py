"""Black-box regression: these commands only check the supplied positive examples."""
import json,os,subprocess,tempfile,unittest
from pathlib import Path

class Proof(unittest.TestCase):
    def test_positive_suite(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'inputs'
            r=subprocess.run(['cargo','run','--offline','--locked','--release','--example','positive_quadratic','--',str(p)],capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stderr[-1500:])
            self.assertEqual({v.stem for v in p.glob('*.json')},{f'{name}_{n}' for name in 'AB' for n in (1,2,3,5,7,11)})
            for f in sorted(p.glob('*.json')):
                data=json.loads(f.read_bytes());self.assertTrue(data['bytecode'])
                self.assertEqual(set(data),{'bytecode'})
            for f in sorted(p.glob('*.json')):
                binary=Path(os.environ.get('CARGO_TARGET_DIR','target'))/'release/noir-determinism'
                r=subprocess.run([binary,'scan',str(f),'--targets','returns','--fixed','all-params','--no-solve','--format','json','--quadratic-proof'],capture_output=True,text=True)
                self.assertEqual(r.returncode,0,r.stderr)
                t,=json.loads(r.stdout)['programs'][0]['circuits'][0]['targets']
                self.assertEqual((t['status'],t['decided_by']),('verified','quadratic_proof'))
                self.assertTrue(t['quadratic_proof'])

if __name__=='__main__':unittest.main()
