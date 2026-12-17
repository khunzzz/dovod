use serde_json::{Value, json};
use std::process::Command;

fn combine(name: &str) -> Value {
    let output = Command::new(env!("CARGO_BIN_EXE_dovod"))
        .args([
            "proof-check",
            "--combine",
            &format!("examples/weighted/{name}.json"),
        ])
        .output()
        .unwrap();
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    serde_json::from_slice(&output.stdout).unwrap()
}

#[test]
fn incompatible_supplied_proofs_have_a_checkable_lower_bound() {
    let data = combine("copy");
    assert_eq!(data["joint_indices"], json!([]));
    let a = &data["affine"];
    assert_eq!(a["uniform_slack"], 1);
    assert_eq!(a["lower_bound"].as_array().unwrap().len(), 2);
}

fn via_stdin(data: &Value) -> std::process::Output {
    use std::io::Write;
    use std::process::Stdio;
    let mut child = Command::new(env!("CARGO_BIN_EXE_dovod"))
        .args(["proof-check", "--combine", "-"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child
        .stdin
        .take()
        .unwrap()
        .write_all(data.to_string().as_bytes())
        .unwrap();
    child.wait_with_output().unwrap()
}

#[test]
fn nonorthogonal_pivots_require_back_substitution() {
    let mut data: Value =
        serde_json::from_str(include_str!("../examples/weighted/affine.json")).unwrap();
    data["profiles"] = json!([{"weights":[1,1,2],"budget":1}]);
    // Perturb the first proof by (t+2) and the second by 1 times the same syzygy.
    let base = data["certificates"][0].clone();
    data["certificates"][0]["multipliers"] = json!([
        [
            [1, [0, 0, 0]],
            [1, [0, 0, 2]],
            [-1, [1, 0, 1]],
            [2, [0, 0, 1]],
            [-2, [1, 0, 0]]
        ],
        [
            [-1, [0, 1, 1]],
            [1, [1, 0, 1]],
            [-2, [0, 1, 0]],
            [2, [1, 0, 0]]
        ]
    ]);
    data["certificates"][1] = base;
    let out = via_stdin(&data);
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    let r: Value = serde_json::from_slice(&out.stdout).unwrap();
    assert_eq!(r["affine"]["uniform_slack"], 2);
    assert_eq!(r["affine"]["costs"], json!([3]));
}

#[test]
fn synthesizes_without_changing_the_individual_verdicts() {
    let data = combine("affine");
    assert_eq!(data["costs"], json!([[5, 2], [5, 2]]));
    assert_eq!(data["joint_indices"], json!([]));
    let a = &data["affine"];
    assert_eq!(a["uniform_slack"], 0);
    assert_eq!(a["lower_bound"], json!([]));
    assert_eq!(a["costs"], json!([2, 1]));
    assert_eq!(
        a["coefficients"],
        json!([
            "2",
            "21888242871839275222246405745257275088548364400416034343698204186575808495616"
        ])
    );
}

#[test]
fn invalid_entry_cannot_be_hidden_by_an_affine_combination() {
    let mut data: Value =
        serde_json::from_str(include_str!("../examples/weighted/affine.json")).unwrap();
    data["certificates"][1]["h"] = json!([]);
    let out = via_stdin(&data);
    assert_eq!(out.status.code(), Some(1));
    assert!(out.stdout.is_empty());
    assert!(
        String::from_utf8_lossy(&out.stderr).contains("certificate 1: polynomial identity failed")
    );
}

#[test]
fn zero_multipliers_and_redundant_entries_need_no_slack() {
    let mut data: Value =
        serde_json::from_str(include_str!("../examples/weighted/affine.json")).unwrap();
    data["observation"] = json!([[1, [1, 0, 0]]]);
    for entry in data["certificates"].as_array_mut().unwrap() {
        entry["multipliers"] = json!([[], []]);
    }
    let out = via_stdin(&data);
    assert!(out.status.success());
    let r: Value = serde_json::from_slice(&out.stdout).unwrap();
    assert_eq!(r["affine"]["uniform_slack"], 0);
    assert_eq!(r["affine"]["costs"], json!([0, 0]));
}
