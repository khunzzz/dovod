"""Reproducible paired experiment on the DOVOD test-only arithmetic matrix."""

import argparse
import hashlib
import itertools
import json
import os
import platform
import statistics
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CASES = {"linear": "Linear", "wrap": "Wrap", "square": "Square", "square_vs_zero": "SquareVsZero"}
ENGINES = {"cvc5_ff": "Cvc5Ff", "cvc5_nia": "Cvc5Nia", "z3_nia": "Z3Nia"}
PREFIX = "backend::tests::arithmetic"
ORDERS = list(itertools.permutations(ENGINES))


def plan():
    index = 0
    for cycle in range(13):  # one excluded warmup round and two cycles of all permutations
        for offset, case in enumerate(CASES):
            order = ORDERS[(cycle - 1 + offset) % len(ORDERS)]
            for slot, engine in enumerate(order):
                yield {"index": index, "round": cycle, "case": case, "slot": slot, "engine": engine}
                index += 1


def verify_answer(case, status, values):
    expected = ("sat", ["1", "0"]) if case == "square_vs_zero" else ("unsat", [])
    if case not in CASES or (status, values) != expected:
        raise ValueError(f"incorrect result for {case}: {status} {values}")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n"


def sources():
    files = [ROOT / name for name in ("Cargo.toml", "Cargo.lock", "build.rs")]
    files += sorted(p for p in (ROOT / "src").rglob("*") if p.is_file())
    files.append(Path(__file__).resolve())
    return sha(encode({str(p.relative_to(ROOT)): sha(p.read_bytes()) for p in files}).encode())


def build():
    result = subprocess.run(
        ["cargo", "test", "--release", "--locked", "--lib", "--no-run", "--message-format=json"],
        cwd=ROOT,
        check=True,
        stdout=subprocess.PIPE,
        text=True,
    )
    artifacts = (json.loads(s) for s in result.stdout.splitlines())
    (binary,) = [
        Path(a["executable"])
        for a in artifacts
        if a.get("executable") and a["target"]["name"] == "dovod" and a["profile"]["test"]
    ]
    return binary


def arguments(row):
    name = f"{PREFIX}::{row['case']}::via_{row['engine']}"
    return ["--exact", name, "--nocapture", "--test-threads=1"]


def parse_result(row):
    if row["exit"] != 0 or row["args"] != arguments(row):
        raise ValueError("process failure or unexpected invocation")
    if (
        sha(row["stdout"].encode()) != row["out_sha"]
        or sha(row["stderr"].encode()) != row["err_sha"]
    ):
        raise ValueError("output digest mismatch")
    lines = row["stdout"].splitlines()
    (record,) = [line for line in lines if "DOVOD_MATH " in line]
    if "1 passed; 0 failed;" not in row["stdout"] or row["args"][1] not in row["stdout"]:
        raise ValueError("expected one successful test")
    answer = json.loads(record.split("DOVOD_MATH ", 1)[1])
    if (answer["case"], answer["engine"]) != (CASES[row["case"]], ENGINES[row["engine"]]):
        raise ValueError("unexpected case or engine")
    verify_answer(row["case"], answer["status"], answer["values"])
    if type(answer["solve_ns"]) is not int or type(row["wall_ns"]) is not int:
        raise ValueError("invalid timer type")
    if not 0 < answer["solve_ns"] <= row["wall_ns"]:
        raise ValueError("invalid timer interval")
    return answer["solve_ns"], row["wall_ns"]


def measure(out):
    out.mkdir(parents=True, exist_ok=False)
    before = sources()
    binary = build()
    original = sorted(os.sched_getaffinity(0))
    selected = [original[0]]
    meta = {
        "architecture": platform.machine(),
        "system": platform.system(),
        "python": platform.python_version(),
        "rustc": subprocess.check_output(["rustc", "-V"], text=True).strip(),
        "sources": before,
        "binary": sha(binary.read_bytes()),
        "original": original,
        "selected": selected,
        "timeout_ms": 5000,
        "protocol": 1,
    }
    schedule = list(plan())
    (out / "plan.json").write_text(encode(schedule))
    (out / "build.json").write_text(encode(meta))
    try:
        os.sched_setaffinity(0, selected)
        with (out / "raw.jsonl").open("x") as log:
            for item in schedule:
                args = arguments(item)
                mask = sorted(os.sched_getaffinity(0))
                start = time.perf_counter_ns()
                p = subprocess.run(
                    [binary, *args], cwd=ROOT, check=False, capture_output=True, timeout=20
                )
                wall_ns = time.perf_counter_ns() - start
                row = dict(
                    item,
                    args=args,
                    mask=mask,
                    exit=p.returncode,
                    wall_ns=wall_ns,
                    stdout=p.stdout.decode(),
                    stderr=p.stderr.decode(),
                    out_sha=sha(p.stdout),
                    err_sha=sha(p.stderr),
                )
                log.write(encode(row))
                log.flush()
                parse_result(row)
    finally:
        os.sched_setaffinity(0, original)
    if (
        sorted(os.sched_getaffinity(0)) != original
        or sources() != before
        or sha(binary.read_bytes()) != meta["binary"]
    ):
        raise ValueError("affinity or build changed")
    manifest = {f: sha((out / f).read_bytes()) for f in ("plan.json", "build.json", "raw.jsonl")}
    (out / "manifest.json").write_text(encode(manifest))


def validate(rows, mask):
    result = {}
    for item, row in zip(plan(), rows, strict=True):
        if any(row[k] != v for k, v in item.items()) or row["mask"] != mask:
            raise ValueError("out-of-order entry or affinity mismatch")
        times = parse_result(row)
        if item["round"]:
            result[item["case"], item["round"], item["engine"]] = times
    return result


def check_build(meta):
    if (
        meta["protocol"] != 1
        or meta["selected"] != [meta["original"][0]]
        or meta["timeout_ms"] != 5000
    ):
        raise ValueError("wrong run settings")
    if meta["sources"] != sources():
        raise ValueError("source mismatch: check out the measured revision first")


def summarize(out):
    manifest = json.loads((out / "manifest.json").read_bytes())
    for name in ("plan.json", "build.json", "raw.jsonl"):
        if sha((out / name).read_bytes()) != manifest[name]:
            raise ValueError(f"{name}: digest mismatch")
    meta = json.loads((out / "build.json").read_bytes())
    check_build(meta)
    if (out / "plan.json").read_bytes() != encode(list(plan())).encode():
        raise ValueError("schedule mismatch")
    with (out / "raw.jsonl").open() as log:
        samples = validate(map(json.loads, log), meta["selected"])
    med = statistics.median
    for case in CASES:
        for engine in ENGINES:
            pairs = [samples[case, r, engine] for r in range(1, 13)]
            print(
                case,
                engine,
                "median solve / process (ms):",
                *(f"{med(column) / 1e6:.3f}" for column in zip(*pairs)),
            )
    slots = {(r["case"], r["round"], r["engine"]): r["slot"] for r in plan()}
    for a, b in [("cvc5_ff", "cvc5_nia"), ("cvc5_nia", "z3_nia")]:
        for i, name in enumerate(["solve", "process"]):
            pairs = [
                (r, slots[c, r, a] < slots[c, r, b], samples[c, r, a][i] - samples[c, r, b][i])
                for c in CASES
                for r in range(1, 13)
            ]
            groups = [
                [d for _, _, d in pairs],
                [d for r, _, d in pairs if r <= 6],
                [d for r, _, d in pairs if r > 6],
                [d for _, first, d in pairs if first],
                [d for _, first, d in pairs if not first],
            ]
            print(
                a,
                "-",
                b,
                name,
                "median paired delta (ms), all / halves / A first / B first:",
                *(f"{med(group) / 1e6:.3f}" for group in groups),
            )
    for engine in ENGINES:
        results = [times for (_, _, e), times in samples.items() if e == engine]
        print(
            engine,
            "pooled median solve / process (ms):",
            *(f"{med(column) / 1e6:.3f}" for column in zip(*results)),
        )
    print(len(samples), "measured;", len(list(plan())) - len(samples), "warmups")
    print("manifest sha256:", sha((out / "manifest.json").read_bytes()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["measure", "check"])
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    if args.action == "measure":
        measure(args.directory)
    summarize(args.directory)
