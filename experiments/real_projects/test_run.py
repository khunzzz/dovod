import json
import pathlib
import subprocess
import tempfile
import unittest

from run import canonical_json, discover, pair_row, previous_builds, reason_kind, summary, totals


class RealProjectsTests(unittest.TestCase):
    def test_discovery_uses_tracked_packages_and_nearest_workspace(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo = pathlib.Path(temporary)
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            (repo / "package/src").mkdir(parents=True)
            (repo / "library/src").mkdir(parents=True)
            (repo / "Nargo.toml").write_text('[workspace]\nmembers = ["package", "library"]\n')
            (repo / "package/Nargo.toml").write_text('[package]\nname = "demo"\ntype = "bin"\n')
            (repo / "package/src/main.nr").write_text("fn main() -> pub Field { 1 }\n")
            (repo / "library/Nargo.toml").write_text('[package]\nname = "dependency"\ntype = "lib"\n')
            (repo / "library/src/lib.nr").write_text("pub fn one() -> Field { 1 }\n")
            (repo / "package/ignored.toml").write_text('[package]\nname = "ignored"\n')
            (repo / "package/target").mkdir()
            (repo / "package/target/demo.json").write_text('{"old": true}\n')
            subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture"], check=True)
            revision, packages, libraries = discover("example/repo", repo)
            self.assertEqual(len(packages), 1)
            self.assertEqual(len(libraries), 1)
            package = packages[0]
            self.assertEqual(package["revision"], revision)
            self.assertEqual(package["artifact"], "target/demo.json")
            self.assertEqual(package["build_dir"], ".")
            self.assertTrue(package["workspace"])
            old_digest = package["package_sha256"]
            (repo / "package/target/demo.json").write_text('{"new": true}\n')
            self.assertEqual(discover("example/repo", repo)[1][0]["package_sha256"], old_digest)
            (repo / "package/src/main.nr").write_text("fn main() -> pub Field { 2 }\n")
            self.assertNotEqual(discover("example/repo", repo)[1][0]["package_sha256"], old_digest)

    def test_report_totals_cover_all_programs_and_groups(self):
        report = {
            "summary": {"targets": 4, "verified": 2, "unsafe": 1, "unknown": 0, "unsupported": 0, "error": 1},
            "programs": [
                {
                    "circuits": [
                        {
                            "classification": "strong_determinism",
                            "variables": {
                                "acir_witnesses": 4,
                                "input_parameters": 1,
                                "outputs": {"total": 1, "checked": 1, "verified": 1, "nondeterministic": 0, "unresolved": 0},
                                "intermediates": {"total": 2, "checked": 2, "verified": 1, "nondeterministic": 1, "unresolved": 0},
                            },
                            "unsupported_reasons": ["Memory::Read"],
                        },
                        {
                            "classification": "indeterminate",
                            "variables": {
                                "acir_witnesses": 3,
                                "input_parameters": 2,
                                "outputs": {"total": 0, "checked": 0, "verified": 0, "nondeterministic": 0, "unresolved": 0},
                                "intermediates": {"total": 1, "checked": 1, "verified": 0, "nondeterministic": 0, "unresolved": 1},
                            },
                            "unsupported_reasons": ["Memory::Read", "Call"],
                            "abstracted": 1,
                        },
                    ]
                }
            ]
        }
        result = totals(report)
        self.assertEqual(result["classifications"], ["strong_determinism", "indeterminate"])
        self.assertEqual(result["acir_witnesses"], 7)
        self.assertEqual(result["input_parameters"], 3)
        self.assertEqual(result["checked"], 4)
        self.assertEqual(result["verified"], 2)
        self.assertEqual(result["nondeterministic"], 1)
        self.assertEqual(result["unresolved"], 1)
        self.assertEqual(result["unsupported_reasons"], ["Call", "Memory::Read"])
        self.assertEqual(result["unsupported_count"], 3)
        self.assertEqual(result["abstracted_count"], 1)
        self.assertEqual(result["target_count"], 4)
        self.assertEqual(result["target_verified"], 2)
        self.assertEqual(result["target_unsafe"], 1)
        self.assertEqual(result["target_error"], 1)

    def test_resume_merges_snapshot_with_incremental_journal(self):
        with tempfile.TemporaryDirectory() as temporary:
            out = pathlib.Path(temporary)
            old = {"repo": "r", "manifest": "old", "revision": "a", "package_sha256": "b"}
            new = {"repo": "r", "manifest": "new", "revision": "c", "package_sha256": "d"}
            (out / "results.json").write_text(json.dumps([old]))
            (out / "builds.jsonl").write_text(json.dumps(new) + "\n")
            rows = previous_builds(out)
            self.assertEqual(set(row["manifest"] for row in rows.values()), {"old", "new"})

    def test_second_build_failure_counts_even_when_first_can_be_scanned(self):
        attempt = {"status": "built", "rc": 0, "acir": "a" * 64, "abi": "b" * 64}
        failed = {"status": "nonzero", "rc": 1, "acir": "", "abi": ""}
        row = {
            "repo": "example/repo",
            "revision": "c" * 40,
            "manifest": "package/Nargo.toml",
            "name": "demo",
            "package_sha256": "d" * 64,
            "first": attempt,
            "second": failed,
            "exact_repeat": "",
            "scan": {"status": "analyzed"},
        }
        result = summary([row], libraries=[])
        self.assertEqual(result["built"], 1)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["repeated"], 0)
        self.assertEqual(result["analyzed"], 1)

    def test_pair_and_summary_distinguish_build_repeat_and_scan(self):
        attempt = {
            "status": "built",
            "rc": 0,
            "acir": "a" * 64,
            "abi": "b" * 64,
            "sanitized_artifact": "artifact.json",
        }
        row = {
            "repo": "example/repo",
            "revision": "c" * 40,
            "manifest": "package/Nargo.toml",
            "name": "demo",
            "id": "demo--1",
            "package_sha256": "d" * 64,
            "compiler_version": ">=1.0.0",
            "first": attempt,
            "second": dict(attempt),
            "exact_repeat": "1",
            "scan": {"status": "analyzed", "classifications": ["strong_determinism"]},
        }
        pair = pair_row(row)
        self.assertEqual(pair["first"], "built")
        self.assertEqual(pair["exact_repeat"], "1")
        result = summary([row], libraries=[{}])
        self.assertEqual(result["selected"], 1)
        self.assertEqual(result["repeated"], 1)
        self.assertEqual(result["analyzed"], 1)
        self.assertEqual(result["libraries_not_circuits"], 1)
        self.assertEqual(result["repositories"]["example/repo"]["unique_acir"], 1)
        self.assertEqual(json.loads(canonical_json({"z": 1, "a": 2}))["a"], 2)
        self.assertEqual(reason_kind("opcode 42: RANGE(32) dropped"), "RANGE(N) dropped")


if __name__ == "__main__":
    unittest.main()
