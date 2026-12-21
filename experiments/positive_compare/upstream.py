"""Measure checked coverage on a fixed set of upstream Noir regression programs."""
import argparse
from collections import Counter
import json
from pathlib import Path
import tempfile

from local import NOIR_CASES, compile_case
from strong import measure

PROGRAMS = [*NOIR_CASES, "array_sort", "signed_div", "signed_division", "signed_arithmetic",
            "array_dynamic_main_output", "fold_fibonacci", "simple_2d_array", "a_2_div"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("noir", "nargo", "baseline", "dovod"):
        parser.add_argument("--" + name, type=lambda s: Path(s).resolve(strict=True), required=True)
    args = parser.parse_args()
    totals = [Counter(), Counter()]
    with tempfile.TemporaryDirectory() as work:
        for name in PROGRAMS:
            artifact = compile_case(args, Path(work) / name, None)
            old, new = (measure(b, artifact, coverage=True) for b in (args.baseline, args.dovod))
            if old["main_targets"] != new["main_targets"]:
                raise ValueError(f"target count changed for {name}")
            for total, counts in zip(totals, (old, new)):
                counts["verified_without_coverage"] = (
                    counts["coverage_verified"] - counts["coverage_covered_main"])
                total.update(counts)
            print(json.dumps(dict(program=name, old=old, new=new)), flush=True)
    print(json.dumps(dict(program="total", old=totals[0], new=totals[1])))


if __name__ == "__main__":
    main()
