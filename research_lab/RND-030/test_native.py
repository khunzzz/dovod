import json
import os
import subprocess as sp
import unittest
from pathlib import Path

import identity as m


class Native(unittest.TestCase):
    def test_proof(self):
        exe = Path(os.environ['TRIPLE_CLI']).resolve(strict=True)
        expected = m.audit()['records']
        packets = []
        for jobs in (1, 2):
            result = sp.run([exe,'proof-triples','--jobs',str(jobs)], capture_output=True, timeout=20)
            self.assertEqual(result.returncode,0,result.stderr[:250])
            self.assertEqual(result.stderr,b'')
            packet = json.loads(result.stdout)
            self.assertEqual(packet['records'],expected)
            self.assertEqual(len(packet['inverse_matches']),len(expected))
            packets.append(result.stdout)
        self.assertEqual(*packets)
