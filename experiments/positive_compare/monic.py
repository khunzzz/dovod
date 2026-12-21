"""Measure static proofs and independently replay certificates on identical ACIR."""
import argparse
import base64
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

from local import check, compile_case


def pairs(n, altered=False):
    term = "a * a * a + b * b * b" if not altered else "a * a * a - b * b * b"
    return f"""unconstrained fn pair(x: Field, y: Field) -> (Field, Field) {{
    (x, y)
}}

fn main(x: [Field; {n}], y: [Field; {n}]) -> pub Field {{
    let mut result: Field = 0;
    for i in 0..{n} {{
        // Safety: the sum and the product determine the sum of the cubes.
        let (a, b) = unsafe {{ pair(x[i], y[i]) }};
        assert(a + b == x[i] + y[i]);
        assert(a * b == x[i] * y[i]);
        result = result + {term};
    }}
    result
}}"""


def geometric(d, altered=False):
    shift = 2 if altered else 1
    return f"""unconstrained fn representative(x: Field) -> Field {{
    x
}}

fn main(x: Field) -> pub Field {{
    // Safety: the checked power fixes the geometric product.
    let t = unsafe {{ representative(x) }};
    let mut a: Field = 1;
    let mut b: Field = 1;
    for _ in 0..{d} {{
        a = a * t;
        b = b * x;
    }}
    assert(a == b);
    let mut sum: Field = 1;
    for _ in 1..{d} {{
        sum = 1 + t * sum;
    }}
    (t - {shift}) * sum
}}"""


def cases():
    for n in (1, 2, 4, 8, 16, 32, 64, 128):
        yield "pairs", n, pairs
    for d in (3, 4, 6, 8, 12, 16, 32, 64):
        yield "geometric", d, geometric


def scan(binary, verifier, artifact):
    cmd = [binary, "scan", artifact, "--no-solve", "--no-refine",
           "--fixed", "all-params", "--targets", "returns", "--format", "json"]
    result = []
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    for extra in ([], ["--local-proofs"]):
        data = subprocess.check_output(cmd + extra, timeout=30)
        report = json.loads(data)
        program, = report["programs"]
        circuit, = program["circuits"]
        target, = circuit["targets"]
        if report["summary"]["targets"] != 1 or target["status"] not in ("unknown", "verified"):
            raise ValueError(f"unexpected scan result for {artifact}")
        if not extra:
            result.append(target["status"])
            continue
        proof = report["local_proofs"]
        if proof["artifact_sha256"] != digest or proof["fixed"] != "all-params":
            raise ValueError("unexpected proof scope")
        if not proof["outputs"]:
            result.append(None)
            continue
        output, = proof["outputs"]
        witness = target["witness_index"]
        if output["witness"] != witness or target["status"] != "verified":
            raise ValueError("inconsistent local claim")
        check = [verifier, "proof", "verify", artifact, "-", "--local", "--from-scan",
                 "--fixed", "all-params", "--witness", str(witness)]
        replay = json.loads(subprocess.check_output(check, input=data, timeout=30))
        expected = dict(status="verified", witness=witness, program=0, circuit=0,
                        fixed="all-params", artifact_sha256=digest, schema=output["local_ref"]["schema"])
        if not expected.items() <= replay.items():
            raise ValueError("invalid replay")
        result.append(replay["schema"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("dovod", "baseline", "nargo"):
        parser.add_argument("--" + name, type=lambda s: Path(s).resolve(strict=True), required=True)
    parser.add_argument("--portfolio", action="store_true",
                        help="also check automatic prove on the positive cases")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        for family, n, make in cases():
            for altered in (False, True):
                folder = Path(work) / f"{family}_{n}_{int(altered)}"
                artifact = compile_case(args, folder, make(n, altered))
                old = scan(args.baseline, args.dovod, artifact)
                new = scan(args.dovod, args.dovod, artifact)
                raw = artifact.read_bytes()
                acir = base64.b64decode(json.loads(raw)["bytecode"], validate=True)
                result = dict(family=family, size=n, altered=altered, old=old, new=new,
                              sha256=hashlib.sha256(raw).hexdigest(),
                              bytecode_sha256=hashlib.sha256(acir).hexdigest())
                if args.portfolio and not altered:
                    for key, exe in (("old_auto", args.baseline), ("new_auto", args.dovod)):
                        outputs = check(exe, args.dovod, artifact)
                        if outputs is None:
                            result[key] = "timeout"
                        else:
                            item, = outputs.values()
                            result[key] = item
                print(json.dumps(result), flush=True)
                if altered and (old != ["unknown", None] or new != ["unknown", None]):
                    raise ValueError(f"proved an altered output in {family} {n}")


if __name__ == "__main__":
    main()
