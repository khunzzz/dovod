import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from intersection import DEGREES
from local import compile_case
from monic import scan
from strong import measure, tower_version


class IntersectionTest(unittest.TestCase):
    def test_controls_at_zero(self):
        for d in DEGREES:
            for t in (0, 1):
                self.assertEqual(t * (t**(d - 1) - 1), 0)
                self.assertEqual(t**(d - 1) * (t - 1), 0)

    def test_versions_in_dependencies(self):
        proof = dict(steps=[{"quadratic_tower": []}], dependencies=[])
        self.assertEqual(tower_version(proof), 6)
        block = {}
        proof["dependencies"].append([1, [{"monic_tower": [block]}]])
        self.assertEqual(tower_version(proof), 7)
        block["reduce"] = []
        self.assertEqual(tower_version(proof), 8)

    @unittest.skipUnless(os.getenv("NARGO") and os.getenv("DOVOD"), "requires NARGO and DOVOD")
    def test_all_three_equations_are_needed(self):
        binary = os.environ["DOVOD"]
        args = SimpleNamespace(nargo=os.environ["NARGO"])
        # At x=0 each pair admits one of 1, 2, 3 as well as 0.
        equations = [f"assert((t-x)*(t-{i})*(t-{j}) == 0);"
                     for i, j in [(1, 2), (2, 3), (3, 1)]]
        with tempfile.TemporaryDirectory() as work:
            for omit in range(4):
                checks = "\n".join(eq for i, eq in enumerate(equations) if i != omit)
                source = f"""unconstrained fn copy(x: Field) -> Field {{ x }}
fn main(x: Field) -> pub Field {{
    // Safety: copy returns x. Pairs deliberately leave another choice.
    let t = unsafe {{ copy(x) }};
    {checks}
    t
}}"""
                artifact = compile_case(args, Path(work) / f"case_{omit}", source)
                expected = ["verified", "dovod-local-bn254-v12"] if omit == 3 else ["unknown", None]
                self.assertEqual(scan(binary, binary, artifact), expected)
                counts = measure(binary, artifact, coverage=True)
                self.assertEqual(counts["strong_main_replayed"], int(omit == 3))


if __name__ == "__main__":
    unittest.main()
