import os
import unittest
from pathlib import Path

from compare import P
import monic


class MonicTest(unittest.TestCase):
    def test_pair_controls(self):
        for x in range(5):
            for y in range(5):
                self.assertEqual(x**3 + y**3, (x + y)**3 - 3*x*y*(x + y))
                self.assertEqual((x + y, x*y), (y + x, y*x))
                if x != y:
                    self.assertNotEqual((x**3 - y**3) % P, (y**3 - x**3) % P)

    def test_geometric_controls(self):
        # x=1. Each degree in this family has a second solution. The
        # product with shift 1 is zero at both. Shift 2 distinguishes them.
        for family, d, _ in monic.cases():
            if family != "geometric":
                continue
            t = P - 1 if d % 2 == 0 else pow(5, (P - 1) // 3, P)
            self.assertNotEqual(t, 1)
            self.assertEqual(pow(t, d, P), 1)
            values = []
            for root in (1, t):
                total = 1
                for _ in range(1, d):
                    total = (1 + root*total) % P
                self.assertEqual((root - 1)*total % P, 0)
                values.append((root - 2)*total % P)
            self.assertNotEqual(*values)

    @unittest.skipUnless(os.getenv("DOVOD"), "requires DOVOD")
    def test_scan_and_replay_pair(self):
        binary = os.environ["DOVOD"]
        artifact = Path(__file__).resolve().parents[2] / "examples/certificates/symmetric_cubes.json"
        self.assertEqual(monic.scan(binary, binary, artifact),
                         ["verified", "dovod-local-bn254-v11"])


if __name__ == "__main__":
    unittest.main()
