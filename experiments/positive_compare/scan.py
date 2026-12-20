"""Compare static return coverage with and without local ACIR replay."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import chain
import json
from pathlib import Path
import subprocess
import tempfile

from local import cases, compile_case, memory_cases


def scan(binary, artifact, local):
    args = [binary, "scan", artifact, "--no-solve", "--format", "json",
            "--targets", "returns", "--fixed", "all-params"]
    if local:
        args.append("--local-proofs")
    raw = subprocess.check_output(args, timeout=15)
    report = json.loads(raw)
    if report["schema_version"] != (10 if local else 3) or report["fixed_mode"] != "all-params":
        raise ValueError("unexpected scan mode")
    targets = {}
    for p, program in enumerate(report["programs"]):
        for circuit in program["circuits"]:
            for target in circuit["targets"]:
                key = p, circuit["index"], target["witness_index"]
                if key in targets or target["category"] != "output":
                    raise ValueError(f"unexpected target {key}")
                targets[key] = target["status"], target["decided_by"]
    if len(targets) != report["summary"]["targets"]:
        raise ValueError(f"invalid target count for {artifact}")
    proofs = replay_local(binary, artifact, raw, report, targets) if local else set()
    return targets, proofs


def replay_local(binary, artifact, raw, report, targets):
    proofs = set()
    digest = sha256(artifact.read_bytes()).hexdigest()
    for item in report["local_proofs"]["outputs"]:
        key = item["program"], item["circuit"], item["witness"]
        if key in proofs or targets[key][0] != "verified":
            raise ValueError(f"unexpected proof {key}")
        p, c, w = map(str, key)
        cmd = [binary, "proof", "verify", artifact, "-", "--local", "--from-scan",
               "--fixed", "all-params", "--program", p, "--circuit", c, "--witness", w]
        receipt = json.loads(subprocess.check_output(cmd, input=raw, timeout=10))
        expected = dict(artifact_sha256=digest, program=key[0], circuit=key[1],
                        witness=key[2], fixed="all-params", status="verified",
                        schema=item["local_ref"]["schema"])
        if not expected.items() <= receipt.items():
            raise ValueError(f"incorrect receipt for {key}")
        proofs.add(key)
    for key, (_, method) in targets.items():
        if method == "local_proof" and key not in proofs:
            raise ValueError(f"missing proof {key}")
    return proofs


def compare(binary, artifact, main_only=False):
    old, _ = scan(binary, artifact, False)
    new, proofs = scan(binary, artifact, True)
    if old.keys() != new.keys():
        raise ValueError(f"target set changed for {artifact}")
    keys = {key for key in old if not main_only or key[1] == 0}
    before = {key for key in keys if old[key][0] == "verified"}
    after = {key for key in keys if new[key][0] == "verified"}
    if not before <= after:
        raise ValueError(f"regression for {artifact} {before - after}")
    return dict(programs=1, empty=int(not keys), targets=len(keys), before=len(before),
                after=len(after), replayed=len(keys & proofs),
                gained_without_proof=len(after - before - proofs))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("noir", "nargo", "dovod"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    args.nargo = args.nargo.resolve(strict=True)
    totals = defaultdict(Counter)
    with tempfile.TemporaryDirectory() as tmp:
        for group, name, source in chain(cases(), memory_cases()):
            artifact = compile_case(args, Path(tmp) / name, source)
            counts = compare(args.dovod, artifact)
            print(name, counts, flush=True)
            totals[group].update(counts)
    for group, counts in totals.items():
        print(group, dict(counts))
    print("total", dict(sum(totals.values(), Counter())))
    # Keep historical fold examples separate. Here only the main return counts.
    with tempfile.TemporaryDirectory() as tmp:
        artifact = Path(tmp) / "fold.json"
        for name in ("catalog", "controls"):
            entries = json.loads(Path(f"src/positive_replay/{name}.json").read_text())
            total = Counter()
            for item in entries:
                artifact.write_text(json.dumps({"bytecode": item["bytecode"]}))
                counts = compare(args.dovod, artifact, main_only=True)
                if counts["targets"] != 1:
                    raise ValueError(f"expected a single main return for {item['id']}")
                total.update(counts)
            print(name, "main", dict(total))


if __name__ == "__main__":
    main()
