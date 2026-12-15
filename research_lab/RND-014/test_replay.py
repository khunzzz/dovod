import json,unittest
from pathlib import Path
D=Path(__file__).resolve().parent
class Check(unittest.TestCase):
    def test_bytes(self):
        import replay
        p=D/'data/wire/c11d8.bin';buf=p.read_bytes()
        self.assertEqual(replay.schema(buf,11,8),(9,16))
        for bad in (buf[:-1],buf+b'0',buf.replace(b'f0',b'f1'),buf[:41]+bytes([buf[41]^1])+buf[42:]):
            with self.assertRaises(ValueError):replay.schema(bad,11,8)
    def test_all(self):
        import replay
        result=replay.observations()
        self.assertEqual(len(result),12)
        self.assertEqual(sum(r['exec'] for r in result),48)
