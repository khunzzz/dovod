"""Inventory ZKPassport packages and measure positive evidence on built artifacts."""

import argparse
import collections
import concurrent.futures
import hashlib
import json
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path

from compare_coverage import checked, run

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
CHECKER = Path(__file__).resolve().parents[1] / "independent" / "paired.py"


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


def audit(binary, artifact, large=False, timings=False):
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
        obj = json.loads(data)
        result["bytecode_sha256"] = digest(obj["bytecode"].encode("ascii"))
        result["noir_version"] = obj["noir_version"]
        proof = measure("synthesis", run, binary, artifact, large=large, stderr=subprocess.PIPE)
        raw = measure("replay", run, binary, artifact, proof, large=large, stderr=subprocess.PIPE)
        stage = "receipt"
        receipt = checked(proof, raw, sha)
        result.update(
            targets=receipt["targets"],
            claims=len(receipt["covered"]),
            outputs=receipt["statement"]["outputs"],
        )
        # No return witnesses means only --all is a meaningful positive goal.
        cmd = [sys.executable, "-B", CHECKER, artifact, "--dovod", binary, "--coverage"]
        with tempfile.TemporaryDirectory() as work:
            certificate = Path(work) / "coverage.json"
            certificate.write_bytes(proof)
            cmd.append(certificate)
            if large:
                cmd.append("--large")
            if result["outputs"] == 0:
                cmd.append("--all")
            completed = measure(
                "paired", subprocess.run, cmd, capture_output=True, timeout=120, check=False
            )
        if completed.returncode not in (0, 1):
            result.update(
                status="rejected", reason=completed.stderr.decode(errors="replace")[-300:]
            )
        else:
            report = json.loads(completed.stdout)
            if not valid_report(result, report, completed.returncode):
                raise ValueError("inconsistent paired receipt")
            result.update(report)
        if artifact.read_bytes() != data:
            return {"status": "error", "stage": "integrity", "reason": "artifact changed"}
    except subprocess.TimeoutExpired as error:
        result.update(status="timeout", timeout_seconds=error.timeout)
    except subprocess.CalledProcessError as error:
        message = (error.stderr or b"").decode(errors="replace").strip()
        result.update(status="error", reason=message[-300:] or str(error), exit_code=error.returncode)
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
    parser.add_argument("--dovod", type=Path)
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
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

    def measure(r):
        return r | audit(
            args.dovod.resolve(), artifacts / (r["name"] + ".json"), args.large, args.timings
        )

    failed = False
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        for row in pool.map(measure, selected):
            print(json.dumps(row, sort_keys=True), flush=True)
            failed |= row["status"] != "proved"
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
