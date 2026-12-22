"""Inventory ZKPassport packages and measure positive evidence on built artifacts."""

import argparse
import collections
import concurrent.futures
import hashlib
import json
import math
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path

from compare_coverage import checked, distinct, natural, ordered_ids, run

# All packages from families with <=30 members at ca9d356.
# Include both mobile platforms in the two families with platform variants.
REPRESENTATIVES = {
    "address": {"address_aadhaar"},
    "attested_id": {
        "attested_id_android_rk_ecdsa_ik_count_1_ik_ecdsa_p256_sha256",
        "attested_id_ios",
    },
    "facematch": {"facematch_android_rk_ecdsa_ik_count_1_ik_ecdsa_p256_sha256", "facematch_ios"},
    "sig-check": {"sig_check_dsc_tbs_1000_ecdsa_brainpool_192r1_sha256"},
}
CHECKER = Path(__file__).resolve().parents[1] / "independent" / "check.py"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inventory(repo, all_packages=False):
    members = tomllib.loads((repo / "Nargo.toml").read_text())["workspace"]["members"]
    seen = set()
    rows = []
    for member in sorted(members):
        root = repo / member
        spec = tomllib.loads((root / "Nargo.toml").read_text())["package"]
        if spec.get("type", "bin") != "bin":
            continue
        name = spec["name"]
        family = root.relative_to(repo / "src/noir/bin").parts[0]
        if name in seen:
            raise ValueError(f"duplicate package {name}")
        seen.add(name)
        rows.append(
            {
                "name": name,
                "family": family,
                "directory": member,
                "main_sha256": digest((root / "src/main.nr").read_bytes()),
                "selected": all_packages
                or family not in REPRESENTATIVES
                or name in REPRESENTATIVES[family],
            }
        )
    return rows


def valid_report(result, report, code):
    counts = ("targets", "claims", "outputs")
    fields = (
        *counts,
        "requested",
        "proved_by_both",
        "outputs_proved_by_both",
        "independently_proved",
        "program",
        "circuit",
    )
    if type(code) is not int or code not in (0, 1):
        return False
    for data, keys in ((result, counts), (report, fields)):
        if not isinstance(data, dict) or any(
            type(data.get(k)) is not int or data[k] < 0 for k in keys
        ):
            return False
    if report.get("status") != ("proved" if code == 0 else "inconclusive"):
        return False
    if (
        not result.get("artifact_sha256")
        or report.get("artifact_sha256") != result["artifact_sha256"]
    ):
        return False
    if any(result[k] != report[k] for k in counts):
        return False
    if report.get("scope") != ("coverage_and_returns" if result["outputs"] else "all"):
        return False
    requested = report["requested"]
    agreed = report["proved_by_both"]
    outputs = report["outputs_proved_by_both"]
    # With returns, the requested set is exactly claims ∪ outputs.
    # The intersection with the independent proof must fit inside each
    # partition, including the part of the proof outside Rust's claims.
    claims = result["claims"]
    claimed_outputs = claims + result["outputs"] - requested if result["outputs"] else 0
    return (
        report.get("fixed") == "all-params"
        and report["program"] == report["circuit"] == 0
        and 0 < claims <= requested <= result["targets"]
        and outputs <= claimed_outputs <= min(result["outputs"], claims)
        and 0 <= agreed - outputs <= claims - claimed_outputs
        and 0 <= report["independently_proved"] - agreed <= requested - claims
        and (result["outputs"] > 0 or requested == result["targets"])
        and (code != 0 or outputs == result["outputs"])
        and (code == 0) == (agreed == requested)
    )


def intersect(receipt, certificate_sha256, independent, code):
    """Intersect one verified Rust receipt with a separate ACIR derivation."""
    statement = receipt["statement"]
    sets = independent["witness_sets"]
    claims = set(receipt["covered"])
    outputs = set(ordered_ids(sets["outputs"]))
    proved = set(ordered_ids(sets["proved"]))
    targets = claims.union(receipt["remaining"])
    goals = claims | outputs if outputs else targets
    agreed = claims & proved
    counts = {
        "program": 0,
        "circuit": 0,
        "targets": len(targets),
        "outputs": len(outputs),
        "claims": len(claims),
        "requested": len(goals),
        "proved": len(proved),
        "proved_claims": len(agreed),
        "proved_outputs": len(proved & outputs),
        "unproved_count": len(goals - proved),
    }
    if (
        independent["artifact_sha256"] != statement["artifact_sha256"]
        or independent["certificate_sha256"] != certificate_sha256
        or independent["fixed"] != "all-params"
        or independent["scope"] != ("coverage_and_returns" if outputs else "all")
        or ordered_ids(sets["remaining"]) != receipt["remaining"]
        or len(outputs) != statement["outputs"]
        or not outputs <= targets
        or not proved <= goals
        or any(not natural(independent[k]) or independent[k] != n for k, n in counts.items())
        or independent["status"] != ("proved" if proved == goals else "inconclusive")
        or type(code) is not int
        or code != int(proved != goals)
    ):
        raise ValueError("inconsistent independent receipt")
    # A successful independent check can include outputs outside the Rust
    # certificate. Only their intersection contributes to the final verdict.
    return {
        **{
            k: independent[k]
            for k in (
                "artifact_sha256",
                "fixed",
                "scope",
                "program",
                "circuit",
                "targets",
                "outputs",
                "claims",
                "requested",
            )
        },
        "status": "proved" if agreed == goals else "inconclusive",
        "proved_by_both": len(agreed),
        "outputs_proved_by_both": len(agreed & outputs),
        "independently_proved": len(proved),
    }


def cache_directory(root, binary, large):
    with Path(binary).open("rb") as stream:
        version = hashlib.file_digest(stream, "sha256").hexdigest()
    return root / version / ("large" if large else "standard")


def load_certificate(path):
    try:
        with path.open("rb") as stream:
            data = stream.read(4 * 1024 * 1024 + 1)
    except FileNotFoundError:
        return None
    if not 0 < len(data) <= 4 * 1024 * 1024:
        raise ValueError("invalid cached certificate size")
    return data


def save_certificate(path, proof):
    path.parent.mkdir(parents=True, exist_ok=True)
    # Concurrent workers and interrupted runs must never expose partial bytes.
    with tempfile.TemporaryDirectory(dir=path.parent) as work:
        pending = Path(work) / "coverage.json"
        pending.write_bytes(proof)
        pending.replace(path)


def stage_starts(stderr):
    # A timeout can truncate the last write. Only use a complete, ordered
    # prefix for diagnostics. Never use progress events as proof evidence.
    stages = ("decode", "claims", "derive", "cancel", "report")
    starts = {}
    previous = 0
    for line in (stderr or b"").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            break
        if not isinstance(event, dict) or len(starts) == len(stages):
            break
        stage = event.get("stage")
        offset = event.get("start_s")
        if (
            stage != stages[len(starts)]
            or type(offset) not in (int, float)
            or not previous <= offset < math.inf
        ):
            break
        starts[stage] = previous = offset
    return starts


def audit(binary, artifact, large=False, timings=False, *, cache=None):
    if not artifact.is_file():
        return {"status": "missing"}
    result = {"large": large}
    stage = "artifact"
    elapsed = {}

    def measure(name, action, *args, **kwargs):
        nonlocal stage
        stage = name
        start = time.monotonic()
        try:
            return action(*args, **kwargs)
        finally:
            elapsed[name] = round(time.monotonic() - start, 6)

    try:
        data = artifact.read_bytes()
        sha = digest(data)
        result["artifact_sha256"] = sha
        obj = json.loads(data, object_pairs_hook=distinct)
        if not isinstance(obj["bytecode"], str):
            raise TypeError("invalid bytecode")
        result["bytecode_sha256"] = digest(obj["bytecode"].encode("ascii"))
        result["noir_version"] = obj["noir_version"]
        proof = None
        if cache is not None:
            stage = "cache"
            path = cache / (sha + ".json")
            proof = load_certificate(path)
            result["cache_hit"] = proof is not None
        if proof is None:
            proof = measure("synthesis", run, binary, artifact, large=large, stderr=subprocess.PIPE)
        proof_sha = digest(proof)
        if cache is not None:
            result["certificate_sha256"] = proof_sha
        raw = measure("replay", run, binary, artifact, proof, large=large, stderr=subprocess.PIPE)
        stage = "receipt"
        receipt = checked(proof, raw, sha)
        if cache is not None and not result["cache_hit"]:
            stage = "cache"
            save_certificate(path, proof)
        stage = "paired"
        result.update(
            targets=receipt["targets"],
            claims=len(receipt["covered"]),
            outputs=receipt["statement"]["outputs"],
        )
        # No return witnesses means only --all is a meaningful positive goal.
        cmd = [sys.executable, "-B", CHECKER, artifact, "--witness-sets", "--coverage"]
        with tempfile.TemporaryDirectory() as work:
            certificate = Path(work) / "coverage.json"
            certificate.write_bytes(proof)
            cmd.append(certificate)
            if large:
                cmd.append("--large")
            if timings:
                cmd.append("--progress")
            if result["outputs"] == 0:
                cmd.append("--all")
            completed = measure(
                "paired", subprocess.run, cmd, capture_output=True, timeout=120, check=False
            )
            if timings:
                result["independent_starts"] = stage_starts(completed.stderr)
        if completed.returncode not in (0, 1):
            diagnostics = completed.stderr.splitlines(keepends=True)
            skipped = len(result.get("independent_starts", {}))
            reason = b"".join(diagnostics[skipped:]).decode(errors="replace")
            result.update(status="rejected", reason=reason[-300:] or f"exit {completed.returncode}")
        else:
            independent = json.loads(completed.stdout, object_pairs_hook=distinct)
            report = intersect(receipt, proof_sha, independent, completed.returncode)
            expected = int(completed.returncode != 0 or report["requested"] != report["claims"])
            if not valid_report(result, report, expected):
                raise ValueError("inconsistent paired receipt")
            result.update(report)
        if artifact.read_bytes() != data:
            return {"status": "error", "stage": "integrity", "reason": "artifact changed"}
    except subprocess.TimeoutExpired as error:
        result.update(status="timeout", timeout_seconds=error.timeout)
        if timings and stage == "paired":
            result["independent_starts"] = stage_starts(error.stderr)
    except subprocess.CalledProcessError as error:
        message = (error.stderr or b"").decode(errors="replace").strip()
        result.update(
            status="error", reason=message[-300:] or str(error), exit_code=error.returncode
        )
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as error:
        result.update(status="error", reason=str(error))
    if result["status"] in ("timeout", "error", "rejected"):
        result["stage"] = stage
    if timings:
        result["seconds"] = elapsed
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("--list", action="store_true", help="print package names for compilation")
    parser.add_argument("--all-packages", action="store_true")
    parser.add_argument("--large", action="store_true", help="double input and opcode limits")
    parser.add_argument("--timings", action="store_true", help="record wall seconds per subprocess")
    parser.add_argument("--artifacts", type=Path)
    parser.add_argument(
        "--certificate-cache", type=Path, help="reuse certificate bytes, always replay and recheck"
    )
    parser.add_argument("--dovod", type=Path)
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    if args.certificate_cache and (not args.dovod or args.list):
        parser.error("--certificate-cache requires an audit with --dovod")
    rows = inventory(args.repo, args.all_packages)
    selected = [r for r in rows if r["selected"]]
    if not selected or args.jobs < 1:
        parser.error("empty selection or invalid job count")
    if args.list:
        for r in selected:
            print(r["name"])
        return
    print(
        json.dumps(
            {
                "packages": len(rows),
                "distinct_mains": len({r["main_sha256"] for r in rows}),
                "families": collections.Counter(r["family"] for r in rows),
                "selected": len(selected),
            },
            sort_keys=True,
        ),
        file=sys.stderr,
    )
    if not args.dovod:
        for row in rows:
            print(json.dumps(row, sort_keys=True))
        return
    artifacts = args.artifacts or args.repo / "target"
    binary = args.dovod.resolve()
    cache = (
        cache_directory(args.certificate_cache, binary, args.large)
        if args.certificate_cache
        else None
    )

    def measure(r):
        return r | audit(
            binary, artifacts / (r["name"] + ".json"), args.large, args.timings, cache=cache
        )

    failed = False
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        for row in pool.map(measure, selected):
            print(json.dumps(row, sort_keys=True), flush=True)
            failed |= row["status"] != "proved"
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
