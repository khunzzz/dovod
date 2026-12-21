"""Re-derive equality claims directly from an ACIR artifact. Never use a scan verdict."""

import argparse
import json
import sys
import zlib

from compact import MIB, load, number, read, require, seq
from kernel import cancel, derive


def claims(c, proof):
    s = proof["statement"]
    version = s["schema"]
    require(
        version in {f"dovod-coverage-bn254-v{n}" for n in range(1, 10)}, "unknown coverage schema"
    )
    require(proof.get("dependencies", []) == [], "nested proofs unsupported")
    require(
        s["artifact_sha256"] == c.digest
        and s["fixed"] == "all-params"
        and number(s["program"]) == number(s["circuit"]) == 0,
        "wrong artifact or scope",
    )
    require(
        number(s["outputs"]) == len(c.outputs)
        and number(s["intermediates"]) == len(c.wires - c.inputs - c.outputs),
        "different inventory",
    )
    ids = [number(w) for w in seq(proof["covered"])]
    require(
        ids and ids == sorted(set(ids)) and set(ids) <= (c.wires - c.inputs) | c.outputs,
        "invalid coverage list",
    )
    # These are untrusted split suggestions. No other proof step supplies
    # a premise. This checks the claim, not the format of a derivation.
    bits = [number(s["branch"]) for s in seq(proof["steps"]) if type(s) is dict and "branch" in s]
    require(
        len(bits) <= 8 and (not bits or version == "dovod-coverage-bn254-v9"),
        "unsupported branch hints",
    )
    return set(ids), bits


def audit(artifact, coverage=None, full=False, large=False):
    c = load(artifact, large)
    requested, bits = claims(c, read(coverage, 4 * MIB)[0]) if coverage else (set(), [])
    targets = (c.wires - c.inputs) | c.outputs
    goals = targets if full else c.outputs | requested
    require(goals, "empty scope")
    equal = cancel(c, derive(c, bits), goals, requested)
    return {
        "status": "inconclusive" if goals - equal else "proved",
        "artifact_sha256": c.digest,
        "fixed": "all-params",
        "program": 0,
        "circuit": 0,
        "scope": "all" if full else "coverage_and_returns" if coverage else "returns",
        "targets": len(targets),
        "requested": len(goals),
        "proved": len(goals & equal),
        "outputs": len(c.outputs),
        "proved_outputs": len(c.outputs & equal),
        "claims": len(requested),
        "proved_claims": len(requested & equal),
        "unproved_count": len(goals - equal),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact")
    parser.add_argument(
        "--coverage", help="add every claim in this standalone coverage certificate"
    )
    parser.add_argument(
        "--all", action="store_true", help="require equality on all original targets"
    )
    parser.add_argument("--large", action="store_true", help="double input and opcode limits")
    args = parser.parse_args()
    try:
        result = audit(args.artifact, args.coverage, args.all, args.large)
    except (
        OSError,
        EOFError,
        ValueError,
        TypeError,
        KeyError,
        OverflowError,
        RecursionError,
        zlib.error,
    ) as e:
        print(json.dumps({"status": "rejected", "reason": str(e)}), file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return int(result["status"] != "proved")


if __name__ == "__main__":
    raise SystemExit(main())
