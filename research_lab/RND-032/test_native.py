import os
import subprocess
import unittest
import json
from pathlib import Path


class Proof(unittest.TestCase):
    def test_masks(self):
        cli=Path(os.environ['MASK_CLI']).resolve(strict=True)
        streams=[]
        for n in (1,2):
            q=subprocess.run([cli,'proof-masks','--jobs',str(n)],capture_output=True,timeout=30)
            self.assertEqual(q.returncode,0,q.stderr[:200])
            self.assertEqual(q.stderr,b'')
            rows=json.loads(q.stdout)['records']
            self.assertEqual(len(rows),30)
            self.assertEqual(sum(r['mask'].bit_count()for r in rows),42)
            self.assertTrue(all(len(r['coordinates'])==3 for r in rows))
            streams.append(q.stdout)
        self.assertEqual(*streams)
