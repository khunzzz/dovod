//! Small, exact mathematical controls. They never classify ACIR circuits.
use serde_json::{Value, json};
use std::{
    io::Write,
    process::{Command, Output, Stdio},
};
fn lab(args: &[&str], stdin: &Value) -> Output {
    let mut child = Command::new(env!("CARGO_BIN_EXE_dovod"))
        .arg("proof-lab")
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child
        .stdin
        .take()
        .unwrap()
        .write_all(stdin.to_string().as_bytes())
        .unwrap();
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
#[path = "lab/observations.rs"]
mod observations;
#[path = "lab/p16.rs"]
mod p16;
#[path = "lab/paths.rs"]
mod paths;
#[path = "lab/structure.rs"]
mod structure;
#[test]
fn research_examples_execute_through_cli() {
    for (mode, files) in [
        ("separator", "block cost cubic es03 moments visits"),
        (
            "conflict",
            "chain cube plane rectangle shadow six transfer width window",
        ),
    ] {
        for name in files.split_whitespace() {
            let path = format!("examples/certificates/{mode}/{name}.json");
            // File mode never reads stdin. The child may already have exited
            // by the time the parent tries to write a dummy JSON value.
            let out = report(
                Command::new(env!("CARGO_BIN_EXE_dovod"))
                    .args(["proof-lab", mode, &path])
                    .output()
                    .unwrap(),
            );
            assert!(out.is_object());
            match name {
                "es03" => assert_eq!(out["dimensions"], json!({"core":38,"long":40,"peak":41})),
                "visits" => assert_eq!(out["matches"], true),
                "window" => assert_eq!(out["n"], 51),
                "six" => {
                    assert_eq!(out["minimal_conflict"], true);
                    assert_eq!(out["weights"].as_array().unwrap().len(), 10);
                }
                _ => (),
            }
        }
        let bad = lab(&[mode, "-"], &json!({"mode":"invalid","kind":"invalid"}));
        assert!(!bad.status.success() && bad.stdout.is_empty());
    }
}
#[path = "lab/portfolio.rs"]
mod portfolio;
fn binary() -> Value {
    json!({"prime":2,"goal":[[1,[1,1,1]]],"generator":[[1,[0,0,0]],[1,[1,0,0]],[1,[0,1,0]],[1,[0,0,1]],[1,[1,1,0]],[1,[1,0,1]],[1,[0,1,1]]],"weights":[[2,1,1],[1,2,1],[1,1,2]]})
}
#[test]
fn full_cube_and_every_single_deletion() {
    let r = report(lab(&["grid", "-"], &binary()));
    assert_eq!(r["minimal_conflict"], true);
    assert_eq!(r["full"]["rank"], 1);
    assert_eq!(r["full"]["augmented"], 2);
    assert_eq!(r["filter_indices"], json!([0, 1, 2]));
    for i in 0..3 {
        assert_eq!(r["without"][i]["rank"], 2);
        assert_eq!(r["without"][i]["augmented"], 2);
    }
    let mut v = binary();
    v["weights"].as_array_mut().unwrap().push(json!([2, 1, 1]));
    let repeated = report(lab(&["grid", "-"], &v));
    assert_eq!(repeated["minimal_conflict"], false);
    assert_eq!(repeated["filter_indices"], json!([0, 1, 2]));
}
#[test]
fn odd_prime_grid_axis_reduction_and_checked_preconditions() {
    let mut v =
        json!({"prime":3,"goal":[[1,[2,0,0]]],"generator":[[1,[1,0,0]]],"weights":[[1,2,3]]});
    let r = report(lab(&["grid", "-"], &v));
    assert_eq!(r["full"]["attainable"], true);
    assert_eq!(r["minimal_conflict"], false);
    v["goal"] = json!([[1, [1, 0, 0]]]);
    v["generator"] = json!([[1, [2, 0, 0]]]);
    let r = report(lab(&["grid", "-"], &v));
    assert_eq!(r["minimal_conflict"], true);
    assert_eq!(r["without"][0]["attainable"], true);
    for (key, value) in [
        ("prime", json!(4)),
        ("goal", json!([[1, [3, 0, 0]]])),
        ("goal", json!([[1, [0, 0, 0]]])),
        ("generator", json!([[1, [0, 0, 0]]])),
        ("weights", json!([[0, 1, 2]])),
        ("extra", json!(false)),
    ] {
        let mut bad = v.clone();
        bad[key] = value;
        let out = lab(&["grid", "-"], &bad);
        assert!(!out.status.success() && out.stdout.is_empty());
    }
}
#[test]
fn rank_gap_is_bounded_to_verified_instances() {
    for (n, transfer) in [("1", 7), ("2", 11)] {
        let r = report(lab(&["rank", n], &Value::Null));
        assert_eq!(r["rho"], 5);
        assert_eq!(r["r_a"], transfer);
        assert_eq!(r["gap"], transfer - 5);
        assert_eq!(r["profiles"], 9);
    }
    for n in ["0", "3", "4294967295"] {
        let rejected = lab(&["rank", n], &Value::Null);
        assert!(!rejected.status.success() && rejected.stdout.is_empty());
    }
}

#[test]
fn leaf_cli_finds_a_minimum_and_rejects_duplicates() {
    let mut v: Value =
        serde_json::from_str(include_str!("../examples/certificates/leaf.json")).unwrap();
    let r = report(lab(&["leaf", "-"], &v));
    assert_eq!(r["k"], 2);
    assert_eq!(r["t"], 1);
    assert_eq!(r["coordinates"], json!([4]));
    assert_eq!(r["assignments_checked"], 2);
    v["rows"][0] = json!([8, 8]);
    let rejected = lab(&["leaf", "-"], &v);
    assert!(!rejected.status.success() && rejected.stdout.is_empty());
}

#[test]
fn compare_the_projected_spaces_not_only_their_dimensions() {
    let mut case: Value =
        serde_json::from_str(include_str!("../examples/certificates/projection.json")).unwrap();
    let report_for = |v: &Value| report(lab(&["project", "-"], v));
    let r = report_for(&case);
    assert_eq!(r["left_dimension"], 5);
    assert_eq!(r["right_dimension"], 6);
    assert_eq!(r["relation"], "left_strict_subset");
    case["budget"] = json!(3);
    assert_eq!(report_for(&case)["relation"], "equal");
    let mut v = json!({"variables":2,"visible":2,"budget":1,"core":[],"left":[[1]],"right":[[2]]});
    let r = report_for(&v);
    assert_eq!(r["left_dimension"], r["right_dimension"]);
    assert_eq!(r["relation"], "incomparable");
    v["visible"] = json!(1);
    assert_eq!(report_for(&v)["relation"], "right_strict_subset");
    for (key, bad) in [
        ("visible", json!(0)),
        ("variables", json!(9)),
        ("core", json!([[2]])),
        ("left", json!([[1, 1]])),
        ("right", json!([[4]])),
    ] {
        let mut item = v.clone();
        item[key] = bad;
        let out = lab(&["project", "-"], &item);
        assert!(!out.status.success() && out.stdout.is_empty());
    }
}

#[test]
fn fixed_uniform_control_uses_formal_powers() {
    let r = report(lab(&["uniform"], &Value::Null));
    assert_eq!(r["primes"], json!([2, 3, 5]));
    assert_eq!(r["raw"], json!([3, 4, 4]));
    assert_eq!(r["extended"], json!([3, 3, 3]));
}
