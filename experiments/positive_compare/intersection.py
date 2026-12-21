"""Recompile the same arithmetic controls and replay strong and partial claims."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import tempfile

from local import compile_case
from monic import scan
from strong import measure

DEGREES = (2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64)


def program(family, degree, altered):
    if family == "repeat":
        base = "(t - x)"
        last = "(t - 1)" if altered else "(t - x)"
        checks = f"assert(p * {last} == 0);"
    elif family == "common":
        base = "t"
        last = "1 - x" if altered else "2"
        checks = ("assert((t - x) * (p - 1) == 0);\n"
                  f"    assert((t - x) * (p - {last}) == 0);")
    else:
        raise ValueError(family)
    return f"""unconstrained fn copy(x: Field) -> Field {{
    x
}}

fn main(x: Field) -> pub Field {{
    // Safety: copy returns x. The altered controls deliberately allow a second value.
    let t = unsafe {{ copy(x) }};
    let mut p: Field = 1;
    for _ in 1..{degree} {{
        p = p * {base};
    }}
    {checks}
    t
}}"""


def analyze(binary, verifier, artifact):
    status, schema = scan(binary, verifier, artifact)
    counts = measure(binary, artifact, coverage=True)
    return dict(status=status, local=schema, strong=counts['strong_main_replayed'],
                targets=counts['main_targets'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("dovod", "baseline", "nargo"):
        parser.add_argument("--" + name, type=lambda s: Path(s).resolve(strict=True), required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        for family in ("common", "repeat"):
            for d in DEGREES:
                for altered in (False, True):
                    source = program(family, d, altered)
                    artifact = compile_case(args, Path(work) / f"{family}_{d}_{altered}", source)
                    before = analyze(args.baseline, args.dovod, artifact)
                    after = analyze(args.dovod, args.dovod, artifact)
                    if before["targets"] != after["targets"] or not before["targets"]:
                        raise ValueError("different or empty scopes")
                    acir = base64.b64decode(json.loads(artifact.read_bytes())["bytecode"], validate=True)
                    print(json.dumps(dict(family=family, degree=d, altered=altered, old=before,
                                          new=after, bytecode_sha256=hashlib.sha256(acir).hexdigest())),
                          flush=True)
                    if altered and any(r["status"] != "unknown" or r["local"] or r["strong"]
                                       for r in (before, after)):
                        raise ValueError(f"proved an ambiguous output in {family} {d}")


if __name__ == "__main__":
    main()
