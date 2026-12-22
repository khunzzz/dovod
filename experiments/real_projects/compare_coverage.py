"""Pair positive ACIR coverage certificates on byte-identical Noir artifacts."""

import argparse
import base64
import hashlib
import itertools
import json
import subprocess
from pathlib import Path


def run(binary, artifact, proof=None, *, large=False, stderr=None):
    cmd = [binary, "proof", "coverage", artifact]
    if large:
        cmd.append("--large")
    if proof is not None:
        cmd.extend(["--verify", "-"])
    return subprocess.check_output(cmd, input=proof, timeout=60, stderr=stderr)


def distinct(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def natural(n):
    return type(n) is int and n >= 0


def ordered_ids(values):
    if (
        type(values) is not list
        or not all(map(natural, values))
        or any(a >= b for a, b in itertools.pairwise(values))
    ):
        raise ValueError("invalid or unordered IDs")
    return values


def checked(raw, receipt, digest):
    proof = json.loads(raw, object_pairs_hook=distinct)
    r = json.loads(receipt, object_pairs_hook=distinct)
    s = r["statement"]
    sites = sorted(
        step["functional"]
        for step in proof["steps"]
        if isinstance(step, dict) and "functional" in step
    )
    covered, remaining = ordered_ids(r["covered"]), ordered_ids(r["remaining"])
    if (
        r["status"] != "verified"
        or json.dumps(proof["statement"], sort_keys=True) != json.dumps(s, sort_keys=True)
        or not all(natural(s[k]) for k in ("program", "circuit", "outputs", "intermediates"))
        or not natural(r["targets"])
        or s["fixed"] != "all-params"
        or s["artifact_sha256"] != digest
        or s["program"] != 0
        or s["circuit"] != 0
        or not covered
        or covered != ordered_ids(proof["covered"])
        or set(covered).intersection(remaining)
        or len(covered) + len(remaining) != r["targets"]
        or r["targets"] != s["outputs"] + s["intermediates"]
        or r["complete"] is not (not remaining)
        or ordered_ids(sites) != ordered_ids(r.get("functional_black_boxes", []))
        or set(sites).intersection(ordered_ids(r["omitted_black_boxes"]))
    ):
        raise ValueError("coverage replay mismatch")
    return r


def output_ids(binary, artifact, count):
    if not count:
        return set()
    # Read only the original output inventory. No scan status contributes
    # to the result: the evidence comes from the two replayed certificates.
    cmd = [
        binary,
        "scan",
        artifact,
        "--no-solve",
        "--no-refine",
        "--format",
        "json",
        "--targets",
        "returns",
        "--fixed",
        "all-params",
    ]
    report = json.loads(subprocess.check_output(cmd, timeout=60), object_pairs_hook=distinct)
    (program,) = report["programs"]
    (root,) = (c for c in program["circuits"] if c["index"] == 0)
    outputs = {t["witness_index"] for t in root["targets"] if t["category"] == "output"}
    if (
        not natural(root["index"])
        or not all(map(natural, outputs))
        or len(outputs) != count
        or len(root["targets"]) != count
        or report["target_mode"] != "returns"
        or report["fixed_mode"] != "all-params"
    ):
        raise ValueError("unexpected output inventory")
    return outputs


def compare(baseline, dovod, artifact):
    data = artifact.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    old = run(baseline, artifact)
    new = run(dovod, artifact)
    a = checked(old, run(baseline, artifact, old), digest)
    if a != checked(old, run(dovod, artifact, old), digest):
        raise ValueError("changed legacy receipt")
    b = checked(new, run(dovod, artifact, new), digest)
    if set(a["covered"] + a["remaining"]) != set(b["covered"] + b["remaining"]) or any(
        a["statement"][key] != b["statement"][key] for key in ("outputs", "intermediates")
    ):
        raise ValueError("different scopes")
    outputs = output_ids(dovod, artifact, b["statement"]["outputs"])
    if not outputs.issubset(b["covered"] + b["remaining"]) or artifact.read_bytes() != data:
        raise ValueError("inventory or artifact changed")
    code = base64.b64decode(json.loads(data)["bytecode"], validate=True)
    return {
        "package": artifact.stem,
        "artifact_sha256": digest,
        "bytecode_sha256": hashlib.sha256(code).hexdigest(),
        "outputs": len(outputs),
        "before_outputs": len(outputs.intersection(a["covered"])),
        "after_outputs": len(outputs.intersection(b["covered"])),
        "targets": b["targets"],
        "before": len(a["covered"]),
        "after": len(b["covered"]),
        "gained": len(set(b["covered"]) - set(a["covered"])),
        "lost": len(set(a["covered"]) - set(b["covered"])),
        "complete": b["complete"],
        "functional": len(b.get("functional_black_boxes", [])),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--dovod", type=Path, required=True)
    parser.add_argument("artifacts", type=Path, nargs="+")
    args = parser.parse_args()
    failed = False
    for artifact in args.artifacts:
        try:
            row = compare(args.baseline.resolve(), args.dovod.resolve(), artifact)
            failed |= bool(row["lost"])
        except (OSError, subprocess.SubprocessError, TypeError, ValueError, KeyError) as error:
            row = {"package": artifact.stem, "error": str(error)}
            failed = True
        print(json.dumps(row), flush=True)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
