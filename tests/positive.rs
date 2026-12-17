//! Positive evidence must survive a fresh process; the CLI caller owns the claim.
use serde_json::{Value, json};
use std::{
    io::Write,
    process::{Command, Output, Stdio},
};
#[path = "positive/chain.rs"]
mod chain;
#[path = "positive/fixtures.rs"]
mod fixtures;
const A: &str = "experiments/positive_quadratic/results/inputs/A_1.json";

const B: &str = "experiments/positive_quadratic/results/inputs/B_1.json";

#[test]
fn schema_eight_replay_binds_the_proof_not_the_report() {
    let file = "examples/certificates/cubic.json";
    let mut scan = ok(invoke(
        &[
            "scan",
            file,
            "--no-solve",
            "--no-refine",
            "--format",
            "json",
            "--positive-proof",
            "2",
        ],
        &[],
    ));
    let args = [
        "proof",
        "verify",
        file,
        "-",
        "--witness",
        "2",
        "--compose",
        "--from-scan",
    ];
    let replay = |input: &Value| invoke(&args, &serde_json::to_vec(input).unwrap());
    let expected = ok(invoke(
        &args[..7],
        &serde_json::to_vec(&scan["positive_proof"]).unwrap(),
    ));
    assert_eq!(ok(replay(&scan)), expected);
    scan["tool_version"] = json!("unrelated metadata");
    assert_eq!(ok(replay(&scan)), expected);
    reject(replay(&json!([8, scan["positive_proof"]])), "invalid scan");
    let duplicate = scan.to_string().replacen('{', r#"{"schema_version":8,"#, 1);
    reject(invoke(&args, duplicate.as_bytes()), "duplicate field");
    scan["schema_version"] = json!(4);
    reject(replay(&scan), "schema 8");
    scan["schema_version"] = json!(8);
    scan["positive_proof"]["statement"]["witness"] = json!(3);
    assert!(!replay(&scan).status.success());
    scan["positive_proof"] = Value::Null;
    reject(replay(&scan), "invalid scan");
}

#[test]
fn scan_embeds_only_replayable_positive_evidence() {
    let file = "examples/certificates/cubic.json";
    let scan = [
        "scan",
        file,
        "--no-solve",
        "--no-refine",
        "--format",
        "json",
    ];
    let baseline = ok(invoke(&scan, &[]));
    let args = [&scan[..], &["--positive-proof", "2"]].concat();
    let mut report = ok(invoke(&args, &[]));
    assert_eq!(report["schema_version"], 8);
    let proof = report
        .as_object_mut()
        .unwrap()
        .remove("positive_proof")
        .unwrap();
    assert_eq!(proof["statement"]["via"], json!([3]));
    report["schema_version"] = json!(3);
    assert_eq!(report, baseline);
    let verify = ["proof", "verify", file, "-", "--witness", "2", "--compose"];
    let receipt = ok(invoke(&verify, &serde_json::to_vec(&proof).unwrap()));
    assert_eq!(receipt["costs"], json!([[2], [2]]));
    reject(
        invoke(&[&scan[..], &["--positive-proof", "3"]].concat(), &[]),
        "return witness",
    );
    reject(
        invoke(&[args.as_slice(), &["--quadratic-proof"]].concat(), &[]),
        "cannot be used",
    );
    reject(
        invoke(&[args.as_slice(), &["--proof-circuit", "8"]].concat(), &[]),
        "circuit index",
    );
}

fn invoke(args: &[&str], input: &[u8]) -> Output {
    let mut child = Command::new(env!("CARGO_BIN_EXE_dovod"))
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child.stdin.take().unwrap().write_all(input).unwrap();
    child.wait_with_output().unwrap()
}
fn ok(out: Output) -> Value {
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    serde_json::from_slice(&out.stdout).unwrap()
}
fn reject(out: Output, why: &str) {
    let err = String::from_utf8_lossy(&out.stderr);
    assert!(
        !out.status.success() && out.stdout.is_empty() && err.contains(why),
        "{err}"
    );
}
fn create(file: &str, extra: &[&str]) -> Value {
    ok(invoke(
        &[&["proof", "create", file, "--witness", "3"][..], extra].concat(),
        &[],
    ))
}
fn verify(file: &str, cert: &Value, extra: &[&str]) -> Output {
    invoke(
        &[&["proof", "verify", file, "-", "--witness", "3"][..], extra].concat(),
        &serde_json::to_vec(cert).unwrap(),
    )
}
#[test]
fn create_and_verify_bound_output() {
    let proof = create(A, &[]);
    assert_eq!(proof["schema"], "dovod-acir-bn254-v1");
    assert_eq!(
        proof["statement"]["artifact_sha256"],
        "52708fa3db1b16c4755d9186c305b236e01a338e70fbfd5b7cdbca8cbd160ce4"
    );
    assert_eq!(proof["statement"]["witnesses"], json!([0, 1, 2, 3]));
    assert_eq!(proof["steps"][0]["h"], json!([["1", [2, 0, 0, 0]]]));
    let result = ok(verify(A, &proof, &[]));
    assert_eq!(result["status"], "verified");
    assert_eq!(result["costs"], json!([[2]]));
    assert_eq!(result["statement"], proof["statement"]);
    let raw = ok(verify(A, &proof, &["--bundle"]));
    assert_eq!(raw["schema"], "dovod-weighted-bn254-v2");
    assert_eq!(
        ok(invoke(&["proof-check", "-"], raw.to_string().as_bytes()))["joint_indices"],
        json!([0])
    );
}
#[test]
fn reject_substitutions_even_if_json_is_well_formed() {
    let proof = create(A, &[]);
    reject(verify(B, &proof, &[]), "statement mismatch");
    reject(
        verify(A, &proof, &["--fixed", "public"]),
        "statement mismatch",
    );
    reject(verify(A, &proof, &["--degree", "3"]), "statement mismatch");
    for (path, replacement, reason) in [
        ("/statement/opcodes/0", json!(8), "statement mismatch"),
        ("/statement/witnesses/0", json!(1), "statement mismatch"),
        (
            "/statement/profiles/0/budget",
            json!(200),
            "statement mismatch",
        ),
        ("/steps/0/h/0/0", json!("2"), "identity failed"),
        (
            "/steps/0/h/0/1",
            json!([0, 0, 0, 1]),
            "depend only on inputs",
        ),
        ("/steps/0/multipliers/0", json!([]), "identity failed"),
        ("/steps", json!([]), "step count"),
        ("/schema", json!("other"), "schema"),
    ] {
        let mut v = proof.clone();
        *v.pointer_mut(path).unwrap() = replacement;
        reject(verify(A, &v, &[]), reason);
    }
    let mut fake = proof;
    fake["generators"] = json!([]);
    reject(verify(A, &fake, &[]), "unknown field");
}
#[test]
fn independent_budgets_and_no_partial_success() {
    let opts = ["--profile", "4:2,1,1,1", "--profile", "2:1,1,1,1"];
    let mut proof = create(A, &opts);
    assert_eq!(ok(verify(A, &proof, &opts))["costs"], json!([[2, 4, 2]]));
    proof["statement"]["profiles"][1]["budget"] = json!(1);
    reject(
        verify(
            A,
            &proof,
            &["--profile", "1:2,1,1,1", "--profile", "2:1,1,1,1"],
        ),
        "budget",
    );
    reject(
        invoke(
            &["proof", "create", A, "--witness", "3", "--degree", "1"],
            &[],
        ),
        "no certificate",
    );
    reject(
        invoke(&["proof", "create", A, "--witness", "1"], &[]),
        "return",
    );
    reject(
        invoke(
            &["proof", "create", A, "--witness", "3", "--profile", "1:2,1"],
            &[],
        ),
        "weights",
    );
}
#[test]
fn scan_evidence_replays_on_both_families() {
    for family in ['A', 'B'] {
        for k in [1, 2, 3, 5, 7, 11] {
            let path = format!("experiments/positive_quadratic/results/inputs/{family}_{k}.json");
            let scan = ok(invoke(
                &[
                    "scan",
                    &path,
                    "--fixed",
                    "all-params",
                    "--targets",
                    "returns",
                    "--no-solve",
                    "--no-refine",
                    "--format",
                    "json",
                    "--quadratic-proof",
                ],
                &[],
            ));
            let args = [
                "proof",
                "create",
                &path,
                "--witness",
                "3",
                "--from-scan",
                "-",
            ];
            let p = ok(invoke(&args, scan.to_string().as_bytes()));
            let expected = if family == 'A' { 1 } else { 1 + k * k };
            assert_eq!(
                p["steps"][0]["h"],
                json!([[expected.to_string(), [2, 0, 0, 0]]])
            );
            assert_eq!(ok(verify(&path, &p, &[]))["status"], "verified");
            let mut bad = scan;
            bad["programs"][0]["circuits"][0]["targets"][0]["quadratic_proof"][0]["coefficient"] =
                json!("0");
            reject(invoke(&args, bad.to_string().as_bytes()), "residual");
        }
    }
}
