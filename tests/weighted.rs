use serde_json::{Value, json};
use std::{
    io::Write,
    process::{Command, Output, Stdio},
};

fn run(bundle: &Value) -> Output {
    let mut child = Command::new(env!("CARGO_BIN_EXE_dovod"))
        .args(["proof-check", "-"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    let mut input = child.stdin.take().unwrap();
    input.write_all(bundle.to_string().as_bytes()).unwrap();
    drop(input);
    child.wait_with_output().unwrap()
}

fn report(out: Output) -> Value {
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    serde_json::from_slice(&out.stdout).unwrap()
}

fn copy_bundle() -> Value {
    serde_json::from_str(include_str!("../examples/weighted/copy.json")).unwrap()
}

#[test]
fn one_certificate_must_fit_every_profile() {
    let mut data = copy_bundle();
    let result = report(run(&data));
    assert_eq!(result["costs"], json!([[3, 4], [4, 3]]));
    assert_eq!(result["joint_indices"], json!([]));
    data["profiles"][1]["budget"] = json!(4);
    assert_eq!(report(run(&data))["joint_indices"], json!([0]));
}

fn rejected(data: &Value, message: &str) {
    let out = run(data);
    let err = String::from_utf8_lossy(&out.stderr);
    assert_eq!(out.status.code(), Some(1), "{err}");
    assert!(out.stdout.is_empty());
    assert!(err.contains(message), "{err}");
}

#[test]
fn a_certificate_that_wins_neither_profile_can_be_the_only_joint_choice() {
    let out = Command::new(env!("CARGO_BIN_EXE_dovod"))
        .args(["proof-check", "examples/weighted/gap.json"])
        .output()
        .unwrap();
    let result = report(out);
    assert_eq!(result["verified_identities"], 3);
    assert_eq!(result["costs"], json!([[5, 5], [4, 7], [2, 8]]));
    assert_eq!(result["joint_indices"], json!([1]));
}

#[test]
fn cancellation_between_rows_does_not_lower_the_price() {
    let mut data: Value =
        serde_json::from_str(include_str!("../examples/weighted/path.json")).unwrap();
    assert_eq!(report(run(&data))["costs"], json!([[2, 6]]));
    data["certificates"][0]["multipliers"][5] = json!([]);
    rejected(&data, "polynomial identity failed");
}

#[test]
fn reject_invalid_identity_even_if_the_previous_one_passed() {
    let mut data = copy_bundle();
    data["certificates"][1]["h"][0][0] = json!(-1);
    rejected(&data, "certificate 1: polynomial identity failed");
    // The equality f = f is true, but f is not a function of the declared inputs syntactically.
    data["certificates"][1] = json!({"h":data["observation"],"multipliers":[[],[]]});
    rejected(&data, "h must depend only on inputs");
}

#[test]
fn canonical_terms_and_zero_weights() {
    let mut data = copy_bundle();
    data["certificates"][0]["multipliers"][0] = json!([
        [1, [0, 0, 0, 1]],
        [i64::MIN, [0, 0, 65535, 0]],
        [i64::MAX, [0, 0, 65535, 0]],
        [1, [0, 0, 65535, 0]]
    ]);
    data["profiles"][1] = json!({"weights":[0,0,0,0],"budget":0});
    assert_eq!(report(run(&data))["costs"], json!([[3, 0], [4, 0]]));
}

#[test]
fn malformed_packages_fail_closed() {
    for (key, value, msg) in [
        ("variables", json!(65), "invalid variable counts"),
        ("inputs", json!(5), "invalid variable counts"),
        ("schema", json!("other"), "expected schema"),
        ("extra", json!(1), "invalid proof bundle JSON"),
        ("profiles", json!([]), "expected 1..=64 profiles"),
        (
            "profiles",
            json!([{"weights":[1],"budget":1}]),
            "invalid weights length",
        ),
        ("certificates", json!([]), "expected 1..=64 certificates"),
        (
            "certificates",
            json!([{"h":[],"multipliers":[]}]),
            "wrong number of multipliers",
        ),
        (
            "generators",
            json!([[[1, [0, 1, 0, 0]], [-1, [0, 1, 0, 0]]]]),
            "zero generator",
        ),
        (
            "observation",
            json!([[1, [0, 0, 1]]]),
            "expected 4 exponents",
        ),
    ] {
        let mut data = copy_bundle();
        data[key] = value;
        rejected(&data, msg);
    }
}

#[test]
fn reject_oversized_cartesian_product_before_expansion() {
    let terms: Vec<_> = (0..257).map(|e| json!([1, [e, 0, 0, 0]])).collect();
    let mut data = copy_bundle();
    data["generators"][0] = json!(terms);
    data["certificates"][0]["multipliers"][0] = json!(terms);
    rejected(&data, "term products");
}

#[test]
fn three_distinct_weights_reverse_the_preferred_proof() {
    let mut data: Value =
        serde_json::from_str(include_str!("../examples/weighted/three_scales.json")).unwrap();
    let result = report(run(&data));
    assert_eq!(result["costs"], json!([[14, 14], [13, 16]]));
    assert_eq!(result["joint_indices"], json!([]));
    data["profiles"][1]["budget"] = json!(16);
    assert_eq!(report(run(&data))["joint_indices"], json!([1]));
    data["profiles"][0]["budget"] = json!(14);
    assert_eq!(report(run(&data))["joint_indices"], json!([0, 1]));
}
