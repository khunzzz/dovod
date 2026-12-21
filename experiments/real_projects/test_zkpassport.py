import json
import subprocess
import tempfile
import unittest
from itertools import product
from pathlib import Path
from unittest.mock import patch

from zkpassport import audit, inventory, valid_report


class InventoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_inventory_preserves_repeated_entrypoints_and_tracks_libraries(self):
        members = []
        for family, name in [
            ("address", "address_aadhaar"),
            ("address", "other"),
            ("data-check", "integrity"),
            ("main", "outer"),
            ("lib", "helper"),
        ]:
            path = f"src/noir/bin/{family}/{name}"
            members.append(path)
            directory = self.root / path
            (directory / "src").mkdir(parents=True)
            kind = "lib" if name == "helper" else "bin"
            (directory / "Nargo.toml").write_text(f'[package]\nname="{name}"\ntype="{kind}"')
            if kind == "bin":
                (directory / "src/main.nr").write_text("fn main() {}")
        spec = self.root / "Nargo.toml"
        spec.write_text("[workspace]\nmembers=" + json.dumps(members))
        rows = inventory(self.root)
        self.assertEqual(len(rows), 4)
        self.assertEqual(len({r["main_sha256"] for r in rows}), 1)
        self.assertEqual([r["name"] for r in rows if not r["selected"]], ["other"])
        self.assertTrue(all(r["selected"] for r in inventory(self.root, True)))
        spec.write_text("[workspace]\nmembers=" + json.dumps(members + [members[0]]))
        with self.assertRaisesRegex(ValueError, "duplicate package"):
            inventory(self.root)

    def test_never_promote_no_returns_to_full_proof(self):
        result = {"artifact_sha256": "a", "claims": 2, "outputs": 0, "targets": 3}
        report = result | {
            "fixed": "all-params",
            "program": 0,
            "circuit": 0,
            "scope": "all",
            "requested": 3,
            "proved_by_both": 2,
            "outputs_proved_by_both": 0,
            "independently_proved": 3,
            "status": "inconclusive",
        }
        self.assertTrue(valid_report(result, report, 1))
        self.assertFalse(valid_report(result, report | {"status": "proved", "requested": 2}, 0))
        for bad in [
            {"artifact_sha256": "b"},
            {"scope": "returns"},
            {"program": 1},
            {"outputs_proved_by_both": 1},
        ]:
            self.assertFalse(valid_report(result, report | bad, 1))

    def test_receipt_must_include_every_output(self):
        result = {"artifact_sha256": "a", "claims": 2, "outputs": 1, "targets": 3}
        report = result | {
            "fixed": "all-params",
            "program": 0,
            "circuit": 0,
            "scope": "coverage_and_returns",
            "requested": 2,
            "proved_by_both": 2,
            "outputs_proved_by_both": 1,
            "independently_proved": 2,
            "status": "proved",
        }
        self.assertTrue(valid_report(result, report, 0))
        self.assertFalse(valid_report(result, report | {"outputs_proved_by_both": 0}, 0))
        self.assertFalse(valid_report(result, report | {"status": "inconclusive"}, 1))
        for field in ("program", "circuit", "outputs", "outputs_proved_by_both"):
            self.assertFalse(valid_report(result, report | {field: bool(report[field])}, 0))
        self.assertFalse(valid_report(result, report | {"requested": 2.0}, 0))
        for field in report:
            missing = report.copy()
            del missing[field]
            self.assertFalse(valid_report(result, missing, 0), field)

    def test_receipt_counts_match_exhaustive_set_oracle(self):
        targets = {0, 1, 2}
        subsets = [{i for i in targets if mask & (1 << i)} for mask in range(8)]
        possible = set()
        for claims, outputs, independent in product(subsets, repeat=3):
            if not claims:
                continue
            goals = claims | outputs if outputs else targets
            agreed = claims & independent
            possible.add(
                (
                    len(claims),
                    len(outputs),
                    len(goals),
                    len(agreed),
                    len(agreed & outputs),
                    len(goals & independent),
                )
            )
        for counts in product(range(4), repeat=6):
            claimed, outputs, requested, both, returns, independent = counts
            base = {"artifact_sha256": "a", "targets": 3, "claims": claimed, "outputs": outputs}
            for code in (0, 1):
                report = base | {
                    "program": 0,
                    "circuit": 0,
                    "fixed": "all-params",
                    "scope": "coverage_and_returns" if outputs else "all",
                    "status": "proved" if code == 0 else "inconclusive",
                    "requested": requested,
                    "proved_by_both": both,
                    "outputs_proved_by_both": returns,
                    "independently_proved": independent,
                }
                expected = counts in possible and code == int(both != requested)
                self.assertEqual(valid_report(base, report, code), expected, counts)

    def test_missing_and_failed_runs_are_counted(self):
        artifact = self.root / "a.json"
        self.assertEqual(audit("stub", artifact)["status"], "missing")
        artifact.write_text('{"bytecode":"data","noir_version":"test"}')
        with patch("zkpassport.run", side_effect=ValueError("invalid proof")):
            self.assertEqual(audit("stub", artifact)["status"], "error")

    def test_limit_is_not_a_timeout(self):
        artifact = self.root / "a.json"
        artifact.write_text('{"bytecode":"data","noir_version":"test"}')
        error = subprocess.CalledProcessError(1, ["proof"], stderr=b"local row too wide\n")
        with patch("zkpassport.run", side_effect=error):
            report = audit("stub", artifact)
        self.assertEqual(report["status"], "error")
        self.assertEqual(report["reason"], "local row too wide")
        self.assertEqual(report["stage"], "synthesis")
        self.assertNotIn("seconds", report)

    def test_deadlines_retain_the_failing_stage(self):
        artifact = self.root / "a.json"
        artifact.write_text('{"bytecode":"data","noir_version":"test"}')
        stages = ["synthesis", "replay", "paired"]
        receipt = {"targets": 3, "covered": [1], "statement": {"outputs": 1}}
        for i, stage in enumerate(stages):
            timeout = 120 if stage == "paired" else 60
            error = subprocess.TimeoutExpired(["stub"], timeout)
            with (
                patch("zkpassport.run", side_effect=[b"{}"] * i + [error]),
                patch("zkpassport.checked", return_value=receipt),
                patch("zkpassport.subprocess.run", side_effect=error),
            ):
                report = audit("stub", artifact, timings=True)
            self.assertEqual(report["status"], "timeout")
            self.assertEqual(report["stage"], stage)
            self.assertEqual(report["timeout_seconds"], timeout)
            self.assertEqual(list(report["seconds"]), stages[: i + 1])
            self.assertTrue(all(t >= 0 for t in report["seconds"].values()))
