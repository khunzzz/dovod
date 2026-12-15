import json
import tempfile
import shutil
import unittest
from pathlib import Path
import corpus as c


class Records(unittest.TestCase):
    def test_complete(self):
        import audit
        outputs=audit.tables()
        stats=json.loads(outputs['summary.json'])
        self.assertEqual(stats['attempts'],128)
        self.assertEqual(stats['stable'],64)
        self.assertEqual(stats['texts'],64)
        self.assertEqual(stats['prior_overlap'],0)
        self.assertEqual(stats['index']['artifacts'],257)
        self.assertEqual(stats['index']['texts'],335)

    def test_tampering(self):
        import audit
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)/'run'
            shutil.copytree(c.D/'forward',d)
            path=d/'attempts.jsonl'
            lines=path.read_bytes().splitlines(keepends=True)
            for mutant in [lines[:-1],[lines[1],lines[0]]+lines[2:],lines+[lines[-1]]]:
                path.write_bytes(b''.join(mutant))
                with self.assertRaises(ValueError):
                    audit.read(d,0,audit.PIN)
            path.write_bytes(b''.join(lines))
            for name in ('00_normal.txt','31_comptime.err'):
                f=d/name
                data=f.read_bytes()
                f.write_bytes(data+b'!')
                with self.assertRaisesRegex(ValueError,'record'):
                    audit.read(d,0,audit.PIN)
                f.write_bytes(data)
            self.assertEqual(len(audit.read(d,0,audit.PIN)),64)
