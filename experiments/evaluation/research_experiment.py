#!/usr/bin/env python3
"""Measure scan on labelled ACIR models and timing samples."""

import argparse
import csv
import json
import os
import pathlib
import signal
import statistics
import subprocess
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATASETS = pathlib.Path("experiments/datasets")
LABELS = DATASETS / "labels.tsv"
ADAPTER = os.environ.get("ADAPTER", str(ROOT / "target/release/noir-determinism"))


def invoke(command, timeout):
    started = time.perf_counter()
    process = subprocess.Popen(
        command,
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        stdout, stderr = process.communicate(timeout=timeout)
        elapsed = time.perf_counter() - started
        try:
            data = json.loads(stdout)
        except ValueError:
            data = {
                "error": (stderr or stdout)[-500:] or f"exit {process.returncode}"
            }
        return data, elapsed
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.communicate()
        return {"error": "wall_clock_timeout"}, time.perf_counter() - started


def scan(artifact, budget_secs):
    budget_ms = max(1, budget_secs * 1000)
    data, elapsed = invoke(
        [
            ADAPTER,
            "scan",
            str(artifact),
            "--fixed",
            "all-params",
            "--targets",
            "all",
            "--format",
            "json",
            "--timeout",
            str(budget_ms),
            "--target-timeout",
            str(budget_ms),
            "--refine-budget",
            str(min(1000, budget_ms)),
        ],
        budget_secs,
    )
    circuits = [
        circuit
        for program in data.get("programs", [])
        for circuit in program.get("circuits", [])
    ]
    return {
        "classification": circuits[0].get("classification") if len(circuits) == 1 else None,
        "outputs": circuits[0].get("variables", {}).get("outputs") if len(circuits) == 1 else None,
        "intermediates": circuits[0].get("variables", {}).get("intermediates")
        if len(circuits) == 1
        else None,
        "targets": sum(len(circuit.get("targets", [])) for circuit in circuits),
        "acir_witnesses": sum(
            circuit.get("variables", {}).get("acir_witnesses", 0) for circuit in circuits
        ),
        "auxiliary_smt_wires": sum(
            circuit.get("variables", {}).get("auxiliary_smt_wires", 0) for circuit in circuits
        ),
        "elapsed_secs": round(elapsed, 6),
        "error": data.get("error"),
    }


def binary_metrics(rows):
    tp = fp = fn = tn = 0
    for row in rows:
        expected = row["expected_classification"] == "output_nondeterminism"
        predicted = row["static"]["classification"] == "output_nondeterminism"
        if expected and predicted:
            tp += 1
        elif expected:
            fn += 1
        elif predicted:
            fp += 1
        else:
            tn += 1
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
    }


def run_scale(sizes, budget_secs, repetitions):
    rows = []
    for size in sizes:
        artifact = ROOT / DATASETS / f"fixtures/scale_chain_{size}.json"
        runs = [scan(artifact, budget_secs) for _ in range(repetitions)]
        elapsed = [run["elapsed_secs"] for run in runs]
        rows.append(
            {
                "case": f"scale_chain_{size}",
                "acir_witnesses": runs[0]["acir_witnesses"],
                "targets": runs[0]["targets"],
                "verified": (runs[0]["outputs"] or {}).get("verified", 0)
                + (runs[0]["intermediates"] or {}).get("verified", 0),
                "median_secs": statistics.median(elapsed),
                "min_secs": min(elapsed),
                "max_secs": max(elapsed),
                "classifications": sorted({str(run["classification"]) for run in runs}),
                "completed_runs": sum(run["error"] is None for run in runs),
                "errors": sorted({str(run["error"]) for run in runs if run["error"] is not None}),
            }
        )
    return rows


def run_corpus(budget_secs):
    names = [
        "medium_chacha_quarter_round",
        "large_private_rollup_batch",
        "stress_rollup_mega_batch",
    ]
    rows = []
    for name in names:
        for variant in ["fixed", "vulnerable"]:
            artifact = ROOT / DATASETS / f"corpus/realistic_artifacts/{name}_{variant}.json"
            result = scan(artifact, budget_secs)
            rows.append({"case": f"{name}_{variant}", **result})
    return rows


def main():
    global ADAPTER
    parser = argparse.ArgumentParser()
    parser.add_argument("--adapter", default=ADAPTER)
    parser.add_argument("--budget-secs", type=int, default=4)
    parser.add_argument("--scale-repetitions", type=int, default=5)
    parser.add_argument("--skip-corpus", action="store_true")
    parser.add_argument("--out", default="experiments/results/latest.json")
    args = parser.parse_args()
    if args.budget_secs < 1 or args.scale_repetitions < 1:
        parser.error("--budget-secs and --scale-repetitions must be positive")
    ADAPTER = args.adapter

    with open(ROOT / LABELS, newline="") as labels_file:
        labels = list(csv.DictReader(labels_file, delimiter="\t"))

    rows = []
    for label in labels:
        artifact = ROOT / label["artifact"]
        row = {
            "case": label["case"],
            "expected_classification": label["classification"],
            "expected_outputs": label["outputs"],
            "expected_intermediates": label["intermediates"],
            "satisfiable": label["satisfiable"],
            "correct": label["correct"],
            "static": scan(artifact, args.budget_secs),
        }
        rows.append(row)
        print(label["case"], flush=True)

    output_rows = [row for row in rows if row["expected_outputs"] != "not_applicable"]
    group_comparisons = [
        (row["static"].get(group) or {}).get("status") == row[f"expected_{group}"]
        for row in rows
        for group in ["outputs", "intermediates"]
    ]
    metrics = {
        "static_group_status_accuracy": sum(group_comparisons) / len(group_comparisons),
        "static_classification_accuracy": sum(
            row["static"]["classification"] == row["expected_classification"] for row in rows
        )
        / len(rows),
        "static_output_detection_on_output_models": binary_metrics(output_rows),
    }
    result = {
        "adapter": args.adapter,
        "fixed_mode": "all-params",
        "budget_secs": args.budget_secs,
        "manual_labels": LABELS.as_posix(),
        "metrics": metrics,
        "cases": rows,
        "scale_chain": run_scale([8, 32, 128, 512], args.budget_secs, args.scale_repetitions),
        "realistic_sample": [] if args.skip_corpus else run_corpus(args.budget_secs),
    }
    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    print(out)


if __name__ == "__main__":
    main()
