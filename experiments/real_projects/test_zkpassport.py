import json
import tempfile
import unittest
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

    def test_missing_and_failed_runs_are_counted(self):
        artifact = self.root / "a.json"
        self.assertEqual(audit("stub", artifact)["status"], "missing")
        artifact.write_text('{"bytecode":"data","noir_version":"test"}')
        with patch("zkpassport.run", side_effect=ValueError("invalid proof")):
            self.assertEqual(audit("stub", artifact)["status"], "error")
