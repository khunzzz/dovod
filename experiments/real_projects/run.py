#!/usr/bin/env python3
"""Compile real Noir packages twice and scan every successfully built artifact."""

import argparse
import collections
import concurrent.futures
import csv
import hashlib
import json
import os
import pathlib
import re
import signal
import subprocess
import time
import tomllib

PAIR_FIELDS = "repo revision package_sha256 selected first second rc1 rc2 acir1 acir2 abi1 abi2 exact_repeat".split()


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def package_digest(repo, relative_dir):
    prefix = relative_dir.as_posix()
    files = git(repo, "ls-files", "-z", "--", prefix).split(b"\0")
    digest = hashlib.sha256()
    for raw_name in sorted(filter(None, files)):
        name = raw_name.decode()
        if "target" in pathlib.PurePosixPath(name).parts:
            continue
        digest.update(name.encode() + b"\0")
        digest.update((repo / name).read_bytes())
    return digest.hexdigest()


def workspace_for(repo, manifest):
    package_dir = manifest.parent
    for directory in (package_dir, *package_dir.parents):
        candidate = directory / "Nargo.toml"
        if directory == repo.parent:
            break
        if not candidate.is_file():
            continue
        data = tomllib.loads(candidate.read_text())
        members = data.get("workspace", {}).get("members", [])
        if package_dir.relative_to(directory).as_posix() in members:
            return directory
        if directory == repo:
            break
    return None


def discover(repo_name, repo_path):
    repo = repo_path.resolve()
    revision = git(repo, "rev-parse", "HEAD").decode().strip()
    names = git(repo, "ls-files", "-z", "--", ":(glob)**/Nargo.toml").split(b"\0")
    packages = []
    libraries = []
    for raw_name in sorted(filter(None, names)):
        name = raw_name.decode()
        manifest = repo / name
        data = tomllib.loads(manifest.read_text())
        package = data.get("package")
        if not package:
            continue
        relative_dir = manifest.parent.relative_to(repo)
        row = {
            "repo": repo_name,
            "revision": revision,
            "manifest": name,
            "name": package.get("name", manifest.parent.name),
            "package_sha256": package_digest(repo, relative_dir),
            "compiler_version": package.get("compiler_version", ""),
        }
        if package.get("type", "bin") != "bin":
            libraries.append(row)
            continue
        workspace = workspace_for(repo, manifest)
        build_dir = workspace or manifest.parent
        row.update(
            id=f"{row['name']}--{sha256_bytes(name.encode())[:16]}",
            build_dir=build_dir.relative_to(repo).as_posix(),
            artifact=(build_dir / "target" / f"{row['name']}.json").relative_to(repo).as_posix(),
            workspace=workspace is not None,
        )
        packages.append(row)
    return revision, packages, libraries


def invoke(command, cwd, timeout, log_path, stdout_path=None):
    started = time.perf_counter()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if stdout_path:
        stdout_path.parent.mkdir(parents=True, exist_ok=True)
    destination = stdout_path.open("w") if stdout_path else subprocess.PIPE
    try:
        process = subprocess.Popen(
            [str(part) for part in command],
            cwd=cwd,
            stdout=destination,
            stderr=subprocess.PIPE if stdout_path else subprocess.STDOUT,
            text=True,
            start_new_session=True,
        )
        timed_out = False
        try:
            output, errors = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            output, errors = process.communicate()
    finally:
        if stdout_path:
            destination.close()
    log_path.write_text((output or "") + (errors or ""))
    return {
        "rc": 124 if timed_out else process.returncode,
        "timed_out": timed_out,
        "elapsed_secs": round(time.perf_counter() - started, 6),
        "log": str(log_path),
    }


def compile_attempt(package, repo, nargo, attempt, timeout, out):
    command = [nargo, "compile", "--force", "--silence-warnings"]
    if package["workspace"]:
        command.extend(["--package", package["name"]])
    log = out / "logs" / package["repo"] / f"{package['id']}.{attempt}.log"
    result = invoke(command, repo / package["build_dir"], timeout, log)
    result.update(status="nonzero", acir="", abi="", error="")
    artifact = repo / package["artifact"]
    if result["rc"] != 0:
        result["error"] = "compile_timeout" if result["timed_out"] else "compile_failed"
        return result
    try:
        data = json.loads(artifact.read_text())
        bytecode = data["bytecode"]
        abi = data["abi"]
        if not isinstance(bytecode, str):
            raise TypeError("bytecode is not a string")
    except (OSError, ValueError, KeyError, TypeError) as error:
        result.update(rc=1, error=f"invalid_artifact: {error}")
        return result
    result.update(
        status="built",
        acir=sha256_bytes(bytecode.encode()),
        abi=sha256_bytes(canonical_json(abi)),
        noir_version=data.get("noir_version", ""),
        artifact_bytes=artifact.stat().st_size,
    )
    if attempt == 1:
        destination = out / "artifacts" / package["repo"] / f"{package['id']}.json"
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps({"noir_version": data.get("noir_version"), "bytecode": bytecode}))
        result["sanitized_artifact"] = str(destination)
    return result


def compile_package(package, repo, nargo, timeout, out):
    attempts = [compile_attempt(package, repo, nargo, attempt, timeout, out) for attempt in (1, 2)]
    first, second = attempts
    exact_repeat = ""
    if all(attempt["status"] == "built" for attempt in attempts):
        exact_repeat = str(int(all(first[key] == second[key] for key in ("acir", "abi"))))
    return {
        **{key: package[key] for key in ("repo", "revision", "manifest", "name", "id", "package_sha256", "compiler_version")},
        "first": first,
        "second": second,
        "exact_repeat": exact_repeat,
    }


def pair_row(result):
    row = {key: result[key] for key in ("repo", "revision", "package_sha256", "exact_repeat")}
    row["selected"] = "1"
    for label, attempt in ((1, result["first"]), (2, result["second"])):
        row[f"{'first' if label == 1 else 'second'}"] = attempt["status"]
        row[f"rc{label}"] = str(attempt["rc"])
        for kind in ("acir", "abi"):
            row[f"{kind}{label}"] = attempt[kind]
    return row


def totals(report):
    result = {
        "classifications": [],
        "acir_witnesses": 0,
        "input_parameters": 0,
        "outputs": 0,
        "intermediates": 0,
        "checked": 0,
        "verified": 0,
        "nondeterministic": 0,
        "unresolved": 0,
        "unsupported_reasons": [],
        "abstracted_reasons": [],
        "unsupported_count": 0,
        "abstracted_count": 0,
        "target_count": 0,
        "target_verified": 0,
        "target_unsafe": 0,
        "target_unknown": 0,
        "target_unsupported": 0,
        "target_error": 0,
    }
    status = report.get("summary", {})
    for target_key, report_key in (("target_count", "targets"), ("target_verified", "verified"), ("target_unsafe", "unsafe"), ("target_unknown", "unknown"), ("target_unsupported", "unsupported"), ("target_error", "error")):
        result[target_key] = status.get(report_key, 0)
    circuits = [circuit for program in report.get("programs", []) for circuit in program.get("circuits", [])]
    for circuit in circuits:
        result["classifications"].append(circuit.get("classification"))
        variables = circuit.get("variables", {})
        for key in ("acir_witnesses", "input_parameters"):
            result[key] += variables.get(key, 0)
        for group in ("outputs", "intermediates"):
            values = variables.get(group, {})
            result[group] += values.get("total", 0)
            for key in ("checked", "verified", "nondeterministic", "unresolved"):
                result[key] += values.get(key, 0)
        unsupported = circuit.get("unsupported_reasons", [])
        abstracted = circuit.get("abstracted_reasons", [])
        result["unsupported_reasons"].extend(unsupported)
        result["abstracted_reasons"].extend(abstracted)
        result["unsupported_count"] += len(unsupported) if unsupported else circuit.get("unsupported", 0)
        result["abstracted_count"] += len(abstracted) if abstracted else circuit.get("abstracted", 0)
    result["unsupported_reasons"] = sorted(set(result["unsupported_reasons"]))
    result["abstracted_reasons"] = sorted(set(result["abstracted_reasons"]))
    return result


def scan_package(result, adapter, timeout, target_timeout, out, full_report_max_bytes):
    if result["first"]["status"] != "built":
        return {"status": "not_built"}
    artifact = result["first"]["sanitized_artifact"]
    report_path = out / "scan" / result["repo"] / f"{result['id']}.json"
    log_path = out / "logs" / result["repo"] / f"{result['id']}.scan.log"
    command = [
        adapter,
        "scan",
        artifact,
        "--fixed",
        "all-params",
        "--targets",
        "all",
        "--format",
        "json",
        "--timeout",
        str(target_timeout),
        "--target-timeout",
        str(target_timeout),
        "--refine-budget",
        str(min(1000, target_timeout)),
    ]
    if pathlib.Path(artifact).stat().st_size > full_report_max_bytes:
        command.append("--summary-only")
    run = invoke(command, pathlib.Path.cwd(), timeout, log_path, report_path)
    if run["timed_out"]:
        return {"status": "timeout", **run}
    if not report_path.exists() or report_path.stat().st_size == 0:
        return {"status": "error", "error": "missing_report", **run}
    try:
        report = json.loads(report_path.read_text())
        if run["rc"] != 0:
            return {"status": "error", "error": "nonzero_exit", **run}
        return {"status": "analyzed", **run, **totals(report)}
    except ValueError as error:
        return {"status": "error", "error": f"invalid_report: {error}", **run}


def reason_kind(reason):
    reason = re.sub(r"^opcode \d+: ", "", reason)
    return re.sub(r"RANGE\(\d+\)", "RANGE(N)", reason)


def reason_counts(scans, key):
    counts = collections.Counter(reason_kind(reason) for scan in scans for reason in scan.get(key, []))
    return dict(sorted(counts.items()))


def summary(rows, libraries):
    repos = sorted({row["repo"] for row in rows})
    per_repo = {}
    for repo in repos:
        selected = [row for row in rows if row["repo"] == repo]
        built = [row for row in selected if row["first"]["status"] == "built"]
        repeated = [row for row in built if row["exact_repeat"] == "1"]
        scans = [row.get("scan", {}) for row in built]
        per_repo[repo] = {
            "selected": len(selected),
            "built": len(built),
            "failed": sum(row["first"]["status"] != "built" or row["second"]["status"] != "built" for row in selected),
            "repeated": len(repeated),
            "different": sum(row["exact_repeat"] == "0" for row in built),
            "unique_acir": len({row["first"]["acir"] for row in repeated}),
            "analyzed": sum(scan.get("status") == "analyzed" for scan in scans),
            "scan_timeouts": sum(scan.get("status") == "timeout" for scan in scans),
            "scan_errors": sum(scan.get("status") == "error" for scan in scans),
            **{
                key: sum(scan.get(key, 0) for scan in scans)
                for key in ("acir_witnesses", "outputs", "intermediates", "checked", "verified", "nondeterministic", "unresolved", "unsupported_count", "abstracted_count", "target_count", "target_verified", "target_unsafe", "target_unknown", "target_unsupported", "target_error")
            },
            "classifications": {
                value: sum(scan.get("classifications", []).count(value) for scan in scans)
                for value in sorted({item for scan in scans for item in scan.get("classifications", [])})
            },
            "unsupported_reasons": reason_counts(scans, "unsupported_reasons"),
            "abstracted_reasons": reason_counts(scans, "abstracted_reasons"),
        }
    return {
        "fixed_mode": "all-params",
        "target_mode": "all",
        "libraries_not_circuits": len(libraries),
        "selected": len(rows),
        "built": sum(row["first"]["status"] == "built" for row in rows),
        "failed": sum(row["first"]["status"] != "built" or row["second"]["status"] != "built" for row in rows),
        "repeated": sum(row["exact_repeat"] == "1" for row in rows),
        "different": sum(row["exact_repeat"] == "0" for row in rows),
        "analyzed": sum(row.get("scan", {}).get("status") == "analyzed" for row in rows),
        "repositories": per_repo,
    }


def previous_builds(out):
    results_path = out / "results.json"
    rows = json.loads(results_path.read_text()) if results_path.exists() else []
    journal = out / "builds.jsonl"
    if journal.exists():
        rows.extend(json.loads(line) for line in journal.read_text().splitlines() if line)
    return {
        (row["repo"], row["manifest"], row["revision"], row["package_sha256"]): row
        for row in rows
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repos", nargs="+", help="name=path to a git checkout")
    parser.add_argument("--nargo", required=True)
    parser.add_argument("--adapter")
    parser.add_argument("--out", required=True)
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--compile-timeout", type=int, default=300, help="seconds per compilation")
    parser.add_argument("--scan-timeout", type=int, default=120, help="wall-clock seconds per package")
    parser.add_argument("--target-timeout", type=int, default=5000, help="milliseconds per ACIR target")
    parser.add_argument("--full-report-max-bytes", type=int, default=16_000_000, help="larger artifacts use --summary-only")
    parser.add_argument("--package", action="append", default=[], help="exact package name or manifest path; repeatable")
    parser.add_argument("--skip-scan", action="store_true")
    parser.add_argument("--scan-existing", action="store_true", help="reuse all first builds from an earlier results.json in --out")
    parser.add_argument("--resume", action="store_true", help="reuse completed builds from results.json or builds.jsonl and compile the rest")
    args = parser.parse_args()
    if args.jobs < 1 or min(args.compile_timeout, args.scan_timeout, args.target_timeout, args.full_report_max_bytes) < 1:
        parser.error("jobs and timeouts must be positive")
    if not args.skip_scan and not args.adapter:
        parser.error("--adapter is required unless --skip-scan is set")
    if args.skip_scan and args.scan_existing:
        parser.error("--skip-scan and --scan-existing are mutually exclusive")
    if not pathlib.Path(args.nargo).is_file():
        parser.error(f"nargo not found: {args.nargo}")
    if not args.skip_scan and not pathlib.Path(args.adapter).is_file():
        parser.error(f"adapter not found: {args.adapter}")
    out = pathlib.Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    packages = []
    libraries = []
    for specification in args.repos:
        repo_name, separator, raw_path = specification.partition("=")
        if not separator or not repo_name or not raw_path:
            parser.error(f"invalid repository {specification!r}; expected name=path")
        _, found, libs = discover(repo_name, pathlib.Path(raw_path))
        packages.extend(found)
        libraries.extend(libs)
    if args.package:
        selected = set(args.package)
        packages = [row for row in packages if row["name"] in selected or row["manifest"] in selected]
    if not packages:
        parser.error("no binary packages selected")
    repo_paths = {spec.split("=", 1)[0]: pathlib.Path(spec.split("=", 1)[1]).resolve() for spec in args.repos}
    started = time.perf_counter()
    rows = []
    previous = previous_builds(out) if args.resume or args.scan_existing else {}
    pending = []
    for package in packages:
        key = (package["repo"], package["manifest"], package["revision"], package["package_sha256"])
        row = previous.get(key)
        if row is not None:
            row.pop("scan", None)
            rows.append(row)
        elif args.scan_existing:
            parser.error(f"no previous build for {package['repo']}:{package['manifest']}")
        else:
            pending.append(package)
    if pending:
        with (out / "builds.jsonl").open("a") as journal:
            with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as executor:
                futures = {
                    executor.submit(compile_package, package, repo_paths[package["repo"]], pathlib.Path(args.nargo).resolve(), args.compile_timeout, out): package
                    for package in pending
                }
                for future in concurrent.futures.as_completed(futures):
                    row = future.result()
                    rows.append(row)
                    journal.write(json.dumps(row, ensure_ascii=False) + "\n")
                    journal.flush()
                    print(f"compiled {row['repo']}:{row['name']} {row['first']['status']}/{row['second']['status']}", flush=True)
    rows.sort(key=lambda row: (row["repo"], row["manifest"]))
    (out / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
    if not args.skip_scan:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as executor:
            futures = {
                executor.submit(scan_package, row, pathlib.Path(args.adapter).resolve(), args.scan_timeout, args.target_timeout, out, args.full_report_max_bytes): row
                for row in rows
            }
            for future in concurrent.futures.as_completed(futures):
                row = futures[future]
                row["scan"] = future.result()
                print(f"scanned {row['repo']}:{row['name']} {row['scan']['status']}", flush=True)
    with (out / "pairs.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=PAIR_FIELDS)
        writer.writeheader()
        writer.writerows(pair_row(row) for row in rows)
    (out / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
    nargo_path = pathlib.Path(args.nargo).resolve()
    adapter_path = None if args.skip_scan else pathlib.Path(args.adapter).resolve()
    version = subprocess.run([nargo_path, "--version"], capture_output=True, text=True, check=False)
    result = {
        **summary(rows, libraries),
        "elapsed_secs": round(time.perf_counter() - started, 6),
        "dovod_revision": git(pathlib.Path(__file__).resolve().parents[2], "rev-parse", "HEAD").decode().strip(),
        "nargo": str(nargo_path),
        "nargo_version": (version.stdout + version.stderr).strip(),
        "nargo_sha256": sha256_bytes(nargo_path.read_bytes()),
        "adapter": None if adapter_path is None else str(adapter_path),
        "adapter_sha256": None if adapter_path is None else sha256_bytes(adapter_path.read_bytes()),
        "compile_timeout_secs": args.compile_timeout,
        "scan_timeout_secs": args.scan_timeout,
        "target_timeout_ms": args.target_timeout,
        "full_report_max_bytes": args.full_report_max_bytes,
    }
    (out / "summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
