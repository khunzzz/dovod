"""Noir call relations. Only the return of main is the target of this experiment."""
import argparse
import hashlib
import json
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

from local import compile_case

# For each expression h(x,t), h(0,0) != h(0,1). Therefore both values
# of the hint give different answers in the '+' control at x=0.
CASES = {
    "direct": ["t", "t*t"],
    "nested": ["t", "t*t"],
    "expressions": [
        "t*t*t", "t*t*t*t", "t*t*t*t*t*t", "(t*t+3*t)*(t-2)",
        "(x+t)*(2*t-x)", "(t*t+x)*(t*t-x)", "(t+1)*(t-1)",
    ],
    "transfer": [
        "(3*t+2)*(t*t+5)+x",
        "(t*t+1)*(t*t+1)*(x+t)",
        "t*t*t+(t*t+x)*(t+x)",
        "((t+x)*(t-x)+7)*((t+x)*(t-x)-4)",
    ],
    "rearranged": [
        ("(t+x)*(t-2)*t", "(t*t+(x-2)*t-2*x)*t"),
        ("(2*t+3)*(t+x+1)*(t+x+1)", "(2*t*t+2*t*x+5*t+3*x+3)*(t+x+1)"),
        ("((t+1)*(t+1)+x)*(t+7)", "(t*t+2*t+1+x)*(t+7)"),
        ("((t+x)*(t+x)*(t+x)+2)*(t+3)", "(t*t*t+3*t*t*x+3*t*x*x+x*x*x+2)*(t+3)"),
    ],
}


def source(expr, sign, nested):
    inner, outer = expr if isinstance(expr, tuple) else (expr, expr)
    wrapper = "#[fold]\nfn wrap(x: Field) -> (Field, Field) { pair(x) }" if nested else ""
    fn = "wrap" if nested else "pair"
    return f"""unconstrained fn pick(x: Field) -> Field {{ x }}
#[fold]
fn pair(x: Field) -> (Field, Field) {{
    // Safety: the assertion restricts t to the two branches of this experiment.
    let t = unsafe {{ pick(x) }};
    assert((t-x)*(t-x-1)==0);
    (x + ({inner}), t)
}}
{wrapper}
fn main(x: Field) -> pub Field {{
    let (u,t) = {fn}(x);
    u {sign} ({outer})
}}"""


def check(binary, verifier, artifact):
    options = ["--local", "--witness", "1"]
    result = subprocess.run([binary, "proof", "create", artifact, *options],
                            timeout=10, capture_output=True)
    if result.returncode == 1 and b"no local certificate" in result.stderr:
        return False
    result.check_returncode()
    cmd = [verifier, "proof", "verify", artifact, "-", *options]
    receipt = json.loads(subprocess.check_output(cmd, input=result.stdout, timeout=10))
    expected = dict(status="verified", program=0, circuit=0, witness=1, fixed="all-params",
                    artifact_sha256=hashlib.sha256(artifact.read_bytes()).hexdigest())
    if not expected.items() <= receipt.items():
        raise ValueError(f"wrong receipt for {artifact}")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("nargo", "base", "new"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    args.nargo = args.nargo.resolve(strict=True)
    with tempfile.TemporaryDirectory() as tmp:
        for group, expressions in CASES.items():
            counts = Counter()
            for index, expr in enumerate(expressions):
                for sign, kind in (("-", "positive"), ("+", "control")):
                    name = f"{group}_{index}_{kind}"
                    artifact = compile_case(args, Path(tmp) / name,
                                            source(expr, sign, group == "nested"))
                    old, new = (check(binary, args.new, artifact)
                                for binary in (args.base, args.new))
                    if sign == "+" and (old or new):
                        raise ValueError(f"unexpected certificate for {name}")
                    if old and not new:
                        raise ValueError(f"regression for {name}")
                    counts["base"] += old
                    counts["new"] += new
                    print(name, old, new, flush=True)
            print(group, len(expressions), "pairs", dict(counts), flush=True)


if __name__ == "__main__":
    main()
