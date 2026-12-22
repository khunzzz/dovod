import json
import os
import subprocess
import sys
import tempfile
import unittest
from itertools import product
from pathlib import Path
from unittest.mock import patch

from zkpassport import (
    audit,
    cache_directory,
    intersect,
    inventory,
    stage_starts,
    valid_report,
)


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
            derived = goals & independent
            receipt = {
                "statement": {"artifact_sha256": "a", "outputs": len(outputs)},
                "covered": sorted(claims),
                "remaining": sorted(targets - claims),
            }
            data = {
                "artifact_sha256": "a",
                "certificate_sha256": "c",
                "program": 0,
                "circuit": 0,
                "fixed": "all-params",
                "scope": "coverage_and_returns" if outputs else "all",
                "status": "proved" if goals == derived else "inconclusive",
                "targets": len(targets),
                "requested": len(goals),
                "outputs": len(outputs),
                "claims": len(claims),
                "proved": len(derived),
                "proved_claims": len(agreed),
                "proved_outputs": len(outputs & independent),
                "unproved_count": len(goals - derived),
                "witness_sets": {
                    "remaining": sorted(targets - claims),
                    "outputs": sorted(outputs),
                    "proved": sorted(derived),
                },
            }
            report = intersect(receipt, "c", data, int(goals != derived))
            self.assertEqual(report["status"] == "proved", goals <= claims and goals <= independent)
            self.assertEqual(report["outputs_proved_by_both"], len(outputs & agreed))
            self.assertEqual(report["proved_by_both"], len(agreed))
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

    def test_intersection_rejects_mismatched_evidence(self):
        receipt = {
            "statement": {"artifact_sha256": "a", "outputs": 1},
            "covered": [0, 1],
            "remaining": [2],
        }
        ids = {"remaining": [2], "outputs": [1], "proved": [0, 1]}
        valid = {
            "artifact_sha256": "a",
            "certificate_sha256": "c",
            "program": 0,
            "circuit": 0,
            "fixed": "all-params",
            "scope": "coverage_and_returns",
            "status": "proved",
            "targets": 3,
            "claims": 2,
            "requested": 2,
            "outputs": 1,
            "proved": 2,
            "proved_claims": 2,
            "proved_outputs": 1,
            "unproved_count": 0,
            "witness_sets": ids,
        }
        self.assertEqual(intersect(receipt, "c", valid, 0)["status"], "proved")
        for field in valid:
            broken = valid.copy()
            del broken[field]
            with self.assertRaises((KeyError, ValueError), msg=field):
                intersect(receipt, "c", broken, 0)
        for field, value in (
            ("remaining", [3]),
            ("outputs", [3]),
            ("proved", [0, 2]),
            ("proved", [0, True]),
            ("proved", [1, 0]),
            ("proved", [1, 1]),
        ):
            with self.assertRaises(ValueError):
                intersect(receipt, "c", valid | {"witness_sets": ids | {field: value}}, 0)
        for change in (
            {"certificate_sha256": "other"},
            {"artifact_sha256": "other"},
            {"fixed": "public"},
            {"proved_outputs": True},
            {"proved": 2.0},
            {"program": False},
            {"scope": "all"},
        ):
            with self.assertRaises(ValueError):
                intersect(receipt, "c", valid | change, 0)
        with self.assertRaises(ValueError):
            intersect(receipt, "c", valid, 1)

    @unittest.skipUnless(os.environ.get("DOVOD"), "requires DOVOD")
    def test_one_replay_matches_standalone_paired(self):
        binary = os.environ["DOVOD"]
        root = Path(__file__).resolve().parents[2]
        standalone = root / "experiments/independent/paired.py"
        for name in ("choose", "common_value", "hex_digits"):
            artifact = root / "examples/certificates" / (name + ".json")
            reference = subprocess.run(
                [sys.executable, "-B", standalone, artifact, "--dovod", binary],
                capture_output=True,
                check=False,
                timeout=120,
            )
            self.assertIn(reference.returncode, (0, 1))
            with patch("zkpassport.subprocess.run", wraps=subprocess.run) as called:
                report = audit(binary, artifact, timings=True)
            for key, value in json.loads(reference.stdout).items():
                self.assertEqual(report[key], value, (name, key))
            commands = [call.args[0] for call in called.call_args_list]
            self.assertEqual(len(commands), 3)
            self.assertEqual(sum("--verify" in cmd for cmd in commands), 1)
            self.assertNotIn("--dovod", commands[-1])
            self.assertEqual(
                list(report["independent_starts"]),
                ["decode", "claims", "derive", "cancel", "report"],
            )

    def test_missing_and_failed_runs_are_counted(self):
        artifact = self.root / "a.json"
        self.assertEqual(audit("stub", artifact)["status"], "missing")
        for invalid in ('{"bytecode":0}', '{"bytecode":"a","bytecode":"b"}'):
            artifact.write_text(invalid)
            self.assertEqual(audit("stub", artifact)["stage"], "artifact")
        artifact.write_text('{"bytecode":"data","noir_version":"test"}')
        with patch("zkpassport.run", side_effect=ValueError("invalid proof")):
            self.assertEqual(audit("stub", artifact)["status"], "error")

    def test_cache_separates_binary_and_mode(self):
        stub = self.root / "binary"
        stub.write_bytes(b"one")
        first = cache_directory(self.root, stub, False)
        self.assertNotEqual(first, cache_directory(self.root, stub, True))
        stub.write_bytes(b"two")
        self.assertNotEqual(first, cache_directory(self.root, stub, False))

    @unittest.skipUnless(os.environ.get("DOVOD"), "requires DOVOD")
    def test_resume_replays_and_rechecks_after_timeout(self):
        binary = os.environ["DOVOD"]
        cache = cache_directory(self.root, binary, False)
        examples = Path(__file__).resolve().parents[2] / "examples/certificates"
        artifact = self.root / "input.json"
        artifact.write_bytes((examples / "choose.json").read_bytes())
        run = subprocess.run

        def interrupt(cmd, *args, **kwargs):
            if "--witness-sets" in cmd:
                partial = b'{"stage":"decode","start_s":0.001}\n{"stage":"claims","start'
                raise subprocess.TimeoutExpired(cmd, 120, stderr=partial)
            return run(cmd, *args, **kwargs)

        with patch("zkpassport.subprocess.run", side_effect=interrupt):
            first = audit(binary, artifact, timings=True, cache=cache)
        self.assertEqual((first["status"], first["stage"]), ("timeout", "paired"))
        self.assertEqual(first["independent_starts"], {"decode": 0.001})
        self.assertFalse(first["cache_hit"])
        second = audit(binary, artifact, timings=True, cache=cache)
        self.assertTrue(second["cache_hit"])
        self.assertEqual(second["status"], "proved")
        self.assertEqual(first["certificate_sha256"], second["certificate_sha256"])
        self.assertEqual(list(second["seconds"]), ["replay", "paired"])
        # A stale certificate for a different artifact must fail Rust replay,
        # even if the package name and the JSON filename have not changed.
        original = cache / (first["artifact_sha256"] + ".json")
        artifact.write_bytes((examples / "common_value.json").read_bytes())
        third = audit(binary, artifact, cache=cache)
        self.assertFalse(third["cache_hit"])
        self.assertEqual(third["status"], "inconclusive")
        corrupted = cache / (third["artifact_sha256"] + ".json")
        corrupted.write_bytes(original.read_bytes())
        report = audit(binary, artifact, cache=cache)
        self.assertTrue(report["cache_hit"])
        self.assertEqual((report["status"], report["stage"]), ("error", "replay"))
        corrupted.write_bytes(b"")
        report = audit(binary, artifact, cache=cache)
        self.assertEqual((report["status"], report["stage"]), ("error", "cache"))

    def test_partial_progress_is_diagnostic_only(self):
        prefix = b'{"stage":"decode","start_s":0.1}\n'
        for line in (
            b'{"stage":"derive","start_s":0.2}',
            b'{"stage":"claims","start_s":0}',
            b'{"stage":"claims","start_s":true}',
            b'{"stage":"claims","start_s":1e999}',
            b'{"status":"proved"}',
            b"[]",
        ):
            self.assertEqual(stage_starts(prefix + line), {"decode": 0.1})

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
