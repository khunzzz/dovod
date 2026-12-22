"""Re-derive equality claims directly from an ACIR artifact. Never use a scan verdict."""

import argparse
import gc
import json
import sys
import time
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


def load_once(artifact, large):
    # The CLI decodes a bounded acyclic Msgpack tree in its own process.
    # Avoid repeated cycle scans of this tree while it is still live.
    enabled = gc.isenabled()
    try:
        if enabled:
            gc.disable()
        return load(artifact, large)
    finally:
        if enabled:
            gc.enable()


def audit(
    artifact,
    coverage=None,
    full=False,
    large=False,
    *,
    witness_sets=False,
    progress=False,
    isolated=False,
):
    start = time.monotonic()

    def mark(stage):
        if progress:
            event = {"stage": stage, "start_s": round(time.monotonic() - start, 6)}
            print(json.dumps(event), file=sys.stderr, flush=True)

    mark("decode")
    c = load_once(artifact, large) if isolated else load(artifact, large)
    mark("claims")
    requested, bits = set(), []
    if coverage:
        proof, digest = read(coverage, 4 * MIB)
        requested, bits = claims(c, proof)
    targets = (c.wires - c.inputs) | c.outputs
    goals = targets if full else c.outputs | requested
    require(goals, "empty scope")
    mark("derive")
    known = derive(c, bits)
    mark("cancel")
    equal = cancel(c, known, goals, requested)
    mark("report")
    result = {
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
    if witness_sets:
        # Evidence from this checker only. The caller must replay the
        # certificate separately before taking the intersection.
        result["witness_sets"] = {
            "remaining": sorted(targets - requested),
            "outputs": sorted(c.outputs),
            "proved": sorted(goals & equal),
        }
        if coverage:
            result["certificate_sha256"] = digest
    return result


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
    parser.add_argument("--witness-sets", action="store_true", help="include exact witness IDs")
    parser.add_argument("--progress", action="store_true", help="stream stage starts to stderr")
    args = parser.parse_args()
    try:
        result = audit(
            args.artifact,
            args.coverage,
            args.all,
            args.large,
            witness_sets=args.witness_sets,
            progress=args.progress,
            isolated=True,
        )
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
