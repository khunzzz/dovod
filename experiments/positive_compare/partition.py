"""Paired positive proof replay on compiled integer division and control flow."""
import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from local import compile_case
from packing import compare

PAIRED = Path(__file__).resolve().parents[1] / "independent" / "paired.py"

UPSTREAM = [
    "a_2_div",
    "arithmetic_binary_operations",
    "bit_shifts_comptime",
    "bit_shifts_runtime",
    "bit_shifts_u128",
    "division_by_max",
    "inactive_signed_bitshift",
    "regression_field_div_truncate",
    "shift_left_rhs_value_casted_from_smaller_type",
    "shift_right_overflow",
    "shl_signed_regression_9661",
    "signed_arithmetic",
    "signed_bitshift",
    "signed_cmp",
    "signed_comparison",
    "signed_div",
    "signed_division",
    "signed_inactive_division_by_zero",
    "signed_integer_or_max",
    "signed_overflow_in_else_regression_8617",
    "signed_truncation",
    "u128_type",
    "u16_support",
    "unsigned_to_signed_cast",
]
ARITHMETIC = (
    "a_1_mul", "a_3_add", "a_4_sub", "a_5_over", "a_6_array", "a_7_function",
    "bit_and", "bit_not", "bool_not", "bool_or", "cast_bool", "cast_regression_7776",
    "cast_signed_to_u1", "cast_to_u128", "if_else_chain", "modulus",
    "nested_if_then_block_same_cond", "pred_eq", "regression_dominated_truncate",
    "regression_inner_if_else_collapse",
)
TYPES = ("u8", "u16", "u32", "u64", "u128", "i8", "i16", "i32", "i64")
FORMS = {
    "div": "x/y",
    "rem": "x%y",
    "both": "(x/y,x%y)",
    "chain": "(x/y) / z",
    "branch": "if b {x/y} else {z}",
    "select": "if b {x/y} else {x/z}",
    "nested": "if b {if c {x/y} else {z}} else {x/z}",
}


def programs(suite="division"):
    if suite == "arithmetic":
        for name in ARITHMETIC:
            yield "arithmetic", name, None
        return
    for name in UPSTREAM:
        yield "noir", name, None
    for t in TYPES:
        for label, expr in FORMS.items():
            params = "b:bool,c:bool," if label == "nested" else ("b:bool," if "if " in expr else "")
            params += f"x:{t},y:{t}" + (f",z:{t}" if "z" in expr else "")
            out = t if label != "both" else f"({t},{t})"
            yield "generated", f"{label}_{t}", f"fn main({params}) -> pub {out} {{ {expr} }}"


def check_agreement(binary, artifact, counts, proofs):
    """Require a second derivation of the coverage, even for partial proofs."""
    if not counts["targets"]:
        return Counter(no_targets=1)
    # Pass the actual replayed scan certificate. A new search could
    # produce a different set of witnesses of exactly the same size.
    selected = [p for p in proofs if p["statement"]["circuit"] == 0]
    if not counts["covered"]:
        if selected or counts["outputs_covered"]:
            raise ValueError(f"inconsistent empty coverage for {artifact}")
        return Counter(no_claims=1)
    (proof,) = selected
    with tempfile.TemporaryDirectory() as work:
        certificate = Path(work) / "coverage.json"
        certificate.write_text(json.dumps(proof, separators=(",", ":")))
        run = subprocess.run(
            [
                sys.executable,
                "-B",
                PAIRED,
                artifact,
                "--dovod",
                binary,
                "--coverage",
                certificate,
                "--all",
            ],
            capture_output=True,
            timeout=120,
            check=False,
        )
    if run.returncode not in (0, 1):
        raise ValueError(f"paired check failed for {artifact}: {run.stderr[-300:]}")
    report = json.loads(run.stdout)
    full = counts["targets"] == counts["covered"]
    expected = {
        "status": "proved" if full else "inconclusive",
        "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
        "program": 0,
        "circuit": 0,
        "fixed": "all-params",
        "scope": "all",
        "targets": counts["targets"],
        "requested": counts["targets"],
        "claims": counts["covered"],
        "proved_by_both": counts["covered"],
        "outputs": counts["outputs"],
        "outputs_proved_by_both": counts["outputs_covered"],
    }
    if run.returncode != int(not full) or any(
        type(report.get(key)) is not type(value) or report[key] != value
        for key, value in expected.items()
    ):
        raise ValueError(f"missing independent confirmation for {artifact}: {report}")
    return Counter(
        agreed=report["proved_by_both"],
        agreed_outputs=report["outputs_proved_by_both"],
        agreed_full=int(full),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("dovod", "base", "nargo", "noir"):
        parser.add_argument(
            "--" + name, type=lambda s: Path(s).resolve(strict=True), required=name != "base"
        )
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--suite", choices=("division", "arithmetic"), default="division")
    parser.add_argument(
        "--paired",
        action="store_true",
        help="require independent confirmation of every coverage claim",
    )
    args = parser.parse_args()
    totals = defaultdict(Counter)
    with tempfile.TemporaryDirectory() as tmp:

        def run(case):
            group, name, src = case
            artifact = compile_case(args, Path(tmp) / name, src)
            result = compare(
                args, artifact, group, None, agreement=check_agreement if args.paired else None
            )
            if group == "generated":
                outputs = 2 if name.startswith("both_") else 1
                if (
                    result["outputs"] != outputs
                    or result["static_outputs"] != outputs
                    or not result["weak"]
                ):
                    raise ValueError(f"missing output proof for {name}")
            return group, name, result

        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            for group, name, result in pool.map(run, programs(args.suite)):
                totals[group].update(result)
                print(name, dict(result), flush=True)
    for group, result in totals.items():
        print('TOTAL', group, dict(result))


if __name__ == '__main__':
    main()
