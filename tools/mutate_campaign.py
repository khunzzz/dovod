#!/usr/bin/env python3
"""Compare returns at identical parameters, starting from a successful run.

A different accepted return refutes uniqueness, not necessarily compiler
correctness. A failed execution supplies no baseline for this comparison.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
GENERATOR = HERE / "noir_gen.py"
PROVER = HERE / "make_prover_toml.py"

# Exclude already flagged programs. Silence is not a proof of uniqueness.
UNDERCONSTRAINED_MARKER = "bug:"

# Inlining decides how much of the program ACIR generation sees at once, and
# several published advisories are in passes that run after it, so the same
# source compiled at different aggressiveness exercises different code. The
# three values are the ones Noir's own differential fuzzer uses.
INLINER_LEVELS = ["-9223372036854775808", "0", "9223372036854775807"]


def run(cmd, cwd=None, timeout=120):
    return subprocess.run(
        cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False
    )


def run_case(args, seed: int, work: pathlib.Path) -> tuple[str, dict | None]:
    case = work / f"case_{seed}"
    shutil.rmtree(case, ignore_errors=True)

    generated = run(
        [sys.executable, str(GENERATOR), "--seed", str(seed), "--mode", args.mode,
         "--size", str(args.size), "--out", str(case)]
    )
    if generated.returncode != 0:
        return "gen_failed", None

    inliner = (
        ["--inliner-aggressiveness", INLINER_LEVELS[seed % len(INLINER_LEVELS)]]
        if args.inliner == "vary"
        else []
    )
    compiled = run(
        [args.nargo, "compile", "--force", "--silence-warnings", *inliner], cwd=case
    )
    if compiled.returncode != 0:
        return "compile_failed", None
    if UNDERCONSTRAINED_MARKER in compiled.stderr + compiled.stdout:
        return "self_flagged", None
    artifacts = sorted((case / "target").glob("*.json"))
    if not artifacts:
        return "no_artifact", None

    # Several input draws: a program can reject one and accept the next, and a
    # hint is only mutable along a path the honest run actually took.
    for draw in range(args.draws):
        made = run([sys.executable, str(PROVER), str(case),
                    "--artifact", str(artifacts[0]),
                    "--seed", str(seed * 97 + draw)])
        if made.returncode != 0:
            return "prover_toml_failed", None
        executed = run([args.nargo, "execute", "--silence-warnings", *inliner], cwd=case)
        if executed.returncode != 0:
            continue
        witnesses = sorted((case / "target").glob("*.gz"))
        if not witnesses:
            continue

        searched = run([args.adapter, "mutate", str(artifacts[0]),
                        "--witness", str(witnesses[0]),
                        "--attempts", str(args.attempts), "--format", "json"])
        if not searched.stdout.strip():
            return "mutate_failed", None
        report = json.loads(searched.stdout)

        if report["findings"]:
            keep = args.out / f"finding_{args.mode}_{seed}"
            shutil.rmtree(keep, ignore_errors=True)
            keep.mkdir(parents=True)
            shutil.copy(case / "src/main.nr", keep / "main.nr")
            shutil.copy(case / "Prover.toml", keep / "Prover.toml")
            shutil.copy(artifacts[0], keep / "artifact.json")
            (keep / "findings.json").write_text(json.dumps(report, indent=2))
            return "finding", report
        return "clean", report

    return "no_honest_run", None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapter", required=True)
    parser.add_argument("--nargo", required=True)
    parser.add_argument("--out", type=pathlib.Path, required=True)
    parser.add_argument("--work", type=pathlib.Path, required=True)
    parser.add_argument(
        "--mode",
        choices=["pure", "hints", "field", "control", "math"],
        default="control",
    )
    parser.add_argument("--size", type=int, default=6)
    parser.add_argument("--seed-start", type=int, default=0)
    parser.add_argument("--count", type=int, default=500)
    parser.add_argument("--inliner", choices=["vary", "default"], default="vary")
    parser.add_argument("--attempts", type=int, default=4)
    parser.add_argument("--draws", type=int, default=3)
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    args.work.mkdir(parents=True, exist_ok=True)

    tally: dict[str, int] = {}
    # Count fixed-parameter comparisons, not individual repair diagnostics.
    attempted = 0
    internal_only = 0
    started = time.monotonic()
    for offset in range(args.count):
        seed = args.seed_start + offset
        try:
            outcome, report = run_case(args, seed, args.work)
        except subprocess.TimeoutExpired:
            outcome, report = "timeout", None
        if report:
            attempted += report["attempted"]
            internal_only += report["funnel"]["internal_only"]
        tally[outcome] = tally.get(outcome, 0) + 1
        sys.stdout.write({"clean": ".", "finding": "!"}.get(outcome, "x"))
        sys.stdout.flush()
        if outcome == "finding":
            print(f"\n*** FINDING at seed {seed} — kept in {args.out}", flush=True)
        shutil.rmtree(args.work / f"case_{seed}", ignore_errors=True)

    elapsed = time.monotonic() - started
    print(f"\n{args.count} cases in {elapsed:.1f}s ({args.count / max(elapsed, 1e-9):.2f}/s)")
    print("outcomes:", json.dumps(tally, sort_keys=True))
    print(f"attempts: {attempted}, accepted with unchanged returns: {internal_only}")


if __name__ == "__main__":
    main()
