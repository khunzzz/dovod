"""Require DOVOD replay and an independent derivation on the same bytes."""

import argparse
import json
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

from check import claims
from compact import MIB, distinct, load, number, read, require, seq
from kernel import cancel, derive


def paired(binary, artifact, proof=None, full=False, large=False):
    with tempfile.TemporaryDirectory() as work:
        snapshot = Path(work) / "artifact.json"
        limit = (16 if large else 8) * MIB
        with Path(artifact).open("rb") as source:
            data = source.read(limit + 1)
        require(len(data) <= limit, "input too large")
        snapshot.write_bytes(data)
        c = load(snapshot, large)
        cmd = [binary, "proof", "coverage", snapshot]
        if large:
            cmd.append("--large")
        if proof is None:
            raw = subprocess.check_output(cmd, timeout=60)
        else:
            with Path(proof).open("rb") as source:
                raw = source.read(4 * MIB + 1)
        require(len(raw) <= 4 * MIB, "proof too large")
        certificate = Path(work) / "coverage.json"
        certificate.write_bytes(raw)
        obj = read(certificate, 4 * MIB)[0]
        requested, bits = claims(c, obj)
        receipt = json.loads(
            subprocess.check_output([*cmd, "--verify", "-"], input=raw, timeout=60),
            object_pairs_hook=distinct,
        )

    targets = (c.wires - c.inputs) | c.outputs
    require(
        receipt["status"] == "verified"
        and json.dumps(receipt["statement"], sort_keys=True)
        == json.dumps(obj["statement"], sort_keys=True)
        and [number(w) for w in seq(receipt["covered"])] == sorted(requested)
        and number(receipt["targets"]) == len(targets)
        and [number(w) for w in seq(receipt["remaining"])] == sorted(targets - requested)
        and receipt["complete"] is (requested == targets),
        "mismatched DOVOD receipt",
    )
    require(full or c.outputs, "no returns, use --all")
    # Require both methods for the entire claimed subset AND the requested
    # goals. Never fill gaps in one analysis using the other's conclusions.
    goals = targets if full else c.outputs | requested
    independent = cancel(c, derive(c, bits), goals, requested)
    agreed = goals & independent & requested
    return {
        "status": "proved" if agreed == goals else "inconclusive",
        "scope": "all" if full else "coverage_and_returns",
        "artifact_sha256": c.digest,
        "program": 0,
        "circuit": 0,
        "fixed": "all-params",
        "targets": len(targets),
        "requested": len(goals),
        "claims": len(requested),
        "independently_proved": len(goals & independent),
        "proved_by_both": len(agreed),
        "outputs": len(c.outputs),
        "outputs_proved_by_both": len(agreed & c.outputs),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact")
    parser.add_argument("--dovod", required=True, help="trusted DOVOD executable")
    parser.add_argument("--coverage", help="existing standalone certificate, otherwise create one")
    parser.add_argument(
        "--all", action="store_true", help="require equality on all original targets"
    )
    parser.add_argument("--large", action="store_true", help="double input and opcode limits")
    args = parser.parse_args()
    try:
        result = paired(args.dovod, args.artifact, args.coverage, args.all, args.large)
    except (
        OSError,
        EOFError,
        ValueError,
        TypeError,
        KeyError,
        OverflowError,
        RecursionError,
        zlib.error,
        subprocess.SubprocessError,
    ) as e:
        print(json.dumps({"status": "rejected", "reason": str(e)}), file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return int(result["status"] != "proved")


if __name__ == "__main__":
    raise SystemExit(main())
