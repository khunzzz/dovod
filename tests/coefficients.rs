use serde_json::{Value, json};
use std::{
    io::Write,
    process::{Command, Output, Stdio},
};

fn run(bytes: &[u8], dense: bool) -> Output {
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_dovod"));
    cmd.args(["proof-check", "--combine"]);
    if dense {
        cmd.arg("--dense");
    }
    let mut child = cmd
        .arg("-")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child.stdin.take().unwrap().write_all(bytes).unwrap();
    child.wait_with_output().unwrap()
}
fn bundle() -> Value {
    serde_json::from_str(include_str!("../examples/weighted/residue.json")).unwrap()
}
fn report(out: Output) -> Value {
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    serde_json::from_slice(&out.stdout).unwrap()
}
#[test]
fn half_times_two_is_exact_in_the_scalar_field() {
    let out = report(run(&serde_json::to_vec(&bundle()).unwrap(), false));
    assert_eq!(out["schema"], "dovod-weighted-bn254-v2");
    assert_eq!(out["costs"], json!([[2]]));
    assert_eq!(out["joint_indices"], json!([0]));
    assert_eq!(out["affine"]["uniform_slack"], 0);
}

fn reject(data: &Value, dense: bool, message: &str) {
    let out = run(&serde_json::to_vec(data).unwrap(), dense);
    let error = String::from_utf8_lossy(&out.stderr);
    assert_eq!(out.status.code(), Some(1), "{error}");
    assert!(out.stdout.is_empty());
    assert!(error.contains(message), "{error}");
}

#[test]
fn canonical_residues_only() {
    let mut b = bundle();
    for text in [
        "",
        "00",
        "01",
        "-1",
        "+1",
        " 1",
        "1 ",
        "1.0",
        "1e0",
        "1_0",
        "１",
        "٠",
        &"1".repeat(78),
    ] {
        b["observation"][0][0] = json!(text);
        reject(&b, false, "canonical decimal residue");
    }
    for text in [
        "21888242871839275222246405745257275088548364400416034343698204186575808495617",
        "21888242871839275222246405745257275088548364400416034343698204186575808495618",
    ] {
        b["observation"][0][0] = json!(text);
        reject(&b, false, "outside BN254");
    }
    b["observation"][0][0] = json!(1);
    reject(&b, false, "v2 requires decimal strings");
    b["schema"] = json!("dovod-weighted-bn254-v1");
    reject(&b, false, "v1 requires i64");
}

#[test]
fn dense_is_explicit_and_bounded() {
    let mut b = bundle();
    let a = report(run(&serde_json::to_vec(&b).unwrap(), true));
    assert_eq!(a, report(run(&serde_json::to_vec(&b).unwrap(), false)));
    b["observation"]
        .as_array_mut()
        .unwrap()
        .push(json!(["0", [127, 127]]));
    assert_eq!(a, report(run(&serde_json::to_vec(&b).unwrap(), true)));
    b["observation"][1][1] = json!([128, 0]);
    reject(&b, true, "dense exponent");
    assert_eq!(a, report(run(&serde_json::to_vec(&b).unwrap(), false)));
    b["variables"] = json!(3);
    reject(&b, true, "dense requires");
    let v1: Value = serde_json::from_str(include_str!("../examples/weighted/gap.json")).unwrap();
    reject(&v1, true, "dense requires");
}

#[test]
fn zero_and_minus_one_are_exact() {
    let mut b = bundle();
    let obs = b["observation"].as_array_mut().unwrap();
    obs.push(json!([
        "21888242871839275222246405745257275088548364400416034343698204186575808495616",
        [0, 0]
    ]));
    obs.push(json!(["1", [0, 0]]));
    let result = report(run(&serde_json::to_vec(&b).unwrap(), false));
    assert_eq!(result["costs"], json!([[2]]));
    b["certificates"][0]["multipliers"][0][0][0] = json!("0");
    reject(&b, false, "identity");
}

#[test]
fn two_mib_is_inclusive() {
    let mut bytes = serde_json::to_vec(&bundle()).unwrap();
    for n in [2_097_151, 2_097_152] {
        bytes.resize(n, b' ');
        assert_eq!(report(run(&bytes, true))["verified_identities"], 1);
    }
    bytes.push(b' ');
    let out = run(&bytes, true);
    assert_eq!(out.status.code(), Some(1));
    assert!(out.stdout.is_empty());
    assert!(String::from_utf8_lossy(&out.stderr).contains("2097152 bytes"));
}

#[test]
fn dense_product_budget_spans_all_rows() {
    let mut b = bundle();
    // Opposite products cancel. Each has 1024 * 1024 coefficient pairs.
    let positive: Vec<_> = (0..1024).map(|i| json!(["1", [i / 32, i % 32]])).collect();
    let negative: Vec<_> = (0..1024)
        .map(|i| {
            json!([
                "21888242871839275222246405745257275088548364400416034343698204186575808495616",
                [i / 32, i % 32]
            ])
        })
        .collect();
    b["generators"] = json!([positive, negative, [["1", [0, 0]]]]);
    b["observation"] = json!([]);
    b["certificates"] = json!([{"h":[],"multipliers":[positive,positive,[]]}]);
    reject(&b, false, "65536 term products");
    assert_eq!(
        report(run(&serde_json::to_vec(&b).unwrap(), true))["verified_identities"],
        1
    );
    b["observation"] = json!([["1", [0, 0]]]);
    b["certificates"][0]["multipliers"][2] = b["observation"].clone();
    reject(&b, true, "2097152 term products");
}
