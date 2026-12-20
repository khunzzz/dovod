"""Compare two DOVOD builds on identical ACIR and replay with the newer one."""
import argparse
import hashlib
import json
import os
import signal
import shutil
import subprocess
import tempfile
from collections import Counter
from itertools import chain
from pathlib import Path

NOIR_CASES = """
arithmetic_binary_operations cast_bool cast_signed_to_u1 cast_to_u128
conditional_1 conditional_2 division_by_max fold_basic fold_basic_nested_call
fold_call_witness_condition fold_complex_outputs fold_distinct_return
fold_out_of_order_calls simple_add_and_ret_arr simple_bitwise simple_comparison
simple_program_addition simple_shift_left_right tuple_inputs tuples
""".split()


def cases():
    for name in NOIR_CASES:
        yield "noir", name, None
    for width in (8, 16, 32, 64, 128):
        yield "cast", f"cast_{width}", f"fn main(x: Field) -> pub u{width} {{ x as u{width} }}"
    for d in (3, 5, 11, 15, 17):
        yield "div", f"div_{d}", f"fn main(x: u8) -> pub u8 {{ x / {d} }}"
    for width in (8, 16, 32, 64, 128):
        t = f"u{width}"
        yield "mixed", f"mixed_{width}", (
            f"fn main(x: Field, y: {t}) -> pub {t} {{ ((x as {t}) ^ y) / 7 }}"
        )
    for width, d in zip((8, 16, 32, 64, 128), (3, 5, 11, 15, 17)):
        t = f"u{width}"
        yield "transfer", f"transfer_{width}", (
            f"fn main(x: Field, y: Field) -> pub {t} {{ ((x as {t}) & (y as {t})) / {d} }}"
        )


def memory_cases():
    for name in (
        "array_dynamic_main_output",
        "array_oob_regression_7975",
        "array_set_zero_width_store_value",
        "array_set_zero_width_vector_snapshot",
        "predicated_vector_constant_index_truncate",
        "conditional_vector_insert_at_end_of_vector",
    ):
        yield "memory", name, None
    for n in (2, 8, 64, 256):
        yield "memory", f"get{n}", f"fn main(x:[Field;{n}], i:u32) -> pub Field {{ x[i] }}"
        yield "memory", f"put{n}", (
            f"fn main(mut x:[Field;{n}], i:u32, j:u32, v:Field) -> pub Field {{ x[i]=v; x[j] }}"
        )
        yield "memory", f"chain{n}", (
            f"fn main(mut x:[Field;{n}], i:u32, j:u32, k:u32) -> pub Field "
            "{ x[i]=x[j]+1; x[j]=x[k]+x[i]; x[k] }"
        )


def compile_case(args, folder, source):
    if source is None:
        shutil.copytree(args.noir / "test_programs/execution_success" / folder.name, folder,
                        ignore=shutil.ignore_patterns("target"))
    else:
        (folder / "src").mkdir(parents=True)
        (folder / "src/main.nr").write_text(source + "\n")
        (folder / "Nargo.toml").write_text('[package]\nname = "sample"\ntype = "bin"\nauthors = [""]\n')
    subprocess.run([args.nargo, "compile"], cwd=folder, timeout=45, check=True,
                   stdout=subprocess.DEVNULL)
    artifact, = (folder / "target").glob("*.json")
    return artifact


def check(binary, verifier, artifact):
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    cmd = [binary, "prove", artifact, "--shared"]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, start_new_session=True) as process:
        try:
            stdout, _ = process.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            # The SMT fallback can launch workers that inherit the pipe.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.communicate()
            return None
        if process.returncode not in (0, 2):
            raise subprocess.CalledProcessError(process.returncode, cmd)
    report = json.loads(stdout)
    expected = {"artifact_sha256": digest, "fixed": "all-params"}
    if report["scope"] != "returns" or not expected.items() <= report.items():
        raise ValueError(f"unexpected scope or artifact for {artifact}")
    outputs = {}
    for item in report["outputs"]:
        key = item["program"], item["circuit"], item["witness"]
        if key in outputs:
            raise ValueError(f"duplicate output {key}")
        outputs[key] = item["status"], item["method"]
        if item["method"] == "local":
            p, c, w = map(str, key)
            cmd = [verifier, "proof", "verify", artifact, "-", "--local", "--from-prove",
                   "--program", p, "--circuit", c, "--witness", w]
            receipt = json.loads(subprocess.check_output(cmd, input=stdout, timeout=10))
            target = dict(expected, program=key[0], circuit=key[1], witness=key[2],
                          status="verified", schema=item["local_ref"]["schema"])
            if item["status"] != "verified" or not target.items() <= receipt.items():
                raise ValueError(f"invalid receipt for {key}")
    if len(outputs) != report["total"]:
        raise ValueError("unexpected number of outputs")
    return outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("noir", "nargo", "base", "new"):
        parser.add_argument("--" + name, type=Path, required=True)
    groups = ("noir", "cast", "div", "mixed", "transfer")
    parser.add_argument("--group", choices=(*groups, "memory"), action="append", help="repeat to select groups")
    args = parser.parse_args()
    args.nargo = args.nargo.resolve(strict=True)
    totals = {group: (Counter(), Counter()) for group in (args.group or groups)}
    timeouts = Counter()
    regressions = []
    with tempfile.TemporaryDirectory() as tmp:
        for group, name, source in chain(cases(), memory_cases()):
            if group not in totals:
                continue
            artifact = compile_case(args, Path(tmp) / name, source)
            old, new = (check(binary, args.new, artifact) for binary in (args.base, args.new))
            expected = 1 if source else None
            if group == "memory":
                expected = 10 if name == "array_dynamic_main_output" else 1
            if new is None or (old is None and expected is None):
                raise SystemExit(f"cannot compare {name} within 15 seconds")
            if expected is not None and len(new) != expected:
                raise ValueError(f"expected {expected} outputs for {name}")
            if old is not None and old.keys() != new.keys():
                raise ValueError(f"unexpected output set for {name}")
            if old is None:
                # Report a process timeout once, count missing returns separately.
                print(name, "baseline timeout", len(new), "missing outputs", flush=True)
                timeouts[group] += 1
                totals[group][0][("no-report", "-")] += len(new)
                totals[group][1].update(new.values())
                continue
            for counts, outputs in zip(totals[group], (old, new)):
                counts.update(outputs.values())
            print(name, len(new), flush=True)
            for key, before in old.items():
                after = new[key]
                if before != after:
                    print(" ", key, before, "->", after)
                if (before[0] == "verified" and after[0] != "verified"
                        or before[1] == "local" and after[1] != "local"):
                    regressions.append((name, key))
    for group, (old, new) in totals.items():
        print(group, old, "->", new, "baseline timeouts:", timeouts[group])
    if regressions:
        raise SystemExit(f"regressions: {regressions}")


if __name__ == "__main__":
    main()
