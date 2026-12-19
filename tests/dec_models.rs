use serde_json::{Value, json};
#[test]
fn finite_profile_counts() {
    let r = check(json!({"kind":"profiles","blocks":4,"q":4294967296u64}));
    assert_eq!(r["PR40A"], json!({"answers":3,"linear_return":13}));
    assert_eq!(r["P55C"]["indices"], 40872);
    assert_eq!(r["P55C"]["a_max"], 20);
    assert_eq!(r["P55C"]["v_min"], 29492);
}
use std::{
    io::Write,
    process::{Command, Output, Stdio},
};
fn lab(input: Value) -> Output {
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_dovod"))
        .args(["proof-lab", "joint", "-"])
        .stdin(Stdio::piped())
        .stderr(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    cmd.stdin
        .take()
        .unwrap()
        .write_all(input.to_string().as_bytes())
        .unwrap();
    cmd.wait_with_output().unwrap()
}
fn check(input: Value) -> Value {
    let out = lab(input);
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    serde_json::from_slice(&out.stdout).unwrap()
}
#[test]
fn paths_need_one_center() {
    let mut x = json!({"kind":"cover","budget":1,"arms":[[[3,1],[1,0]],[[3,1],[2,0]]]});
    assert_eq!(check(x.clone())["feasible"], false);
    x["budget"] = json!(2);
    let result = check(x);
    assert_eq!(result["center"], 3);
    assert_eq!(result["feasible"], true);
}
#[test]
fn different_complex_families() {
    let input = json!({"kind":"bounds","n":10000,"k":1,"s":100,"d":4000});
    let r = check(input.clone());
    assert_eq!(r["P100Y"]["required_levels"], 74960007);
    assert_eq!(r["P174G"]["y"], json!([37470979, 37519724]));
    assert_eq!(r["P174G"]["scalar"], 100000001);
    assert_eq!(r["P176X"]["min_rank_if_applicable"], 18);
    assert_eq!(r["P178W"]["before"], 43758851);
    assert_eq!(r["P178W"]["ceiling"], 19478);
    let odd = check(json!({"kind":"bounds","n":10001,"k":5000,"s":1,"d":101}));
    assert_eq!(odd["P100Y"]["required_levels"], 74970003);
    assert_eq!(odd["P178W"]["ceiling"], 19380);
    for (key, value) in [
        ("n", 0),
        ("s", 101),
        ("d", 99),
        ("d", 4001),
        ("k", 5001),
        ("k", 0),
        ("field", 1),
    ] {
        let mut bad = input.clone();
        bad[key] = json!(value);
        let out = lab(bad);
        assert!(!out.status.success() && out.stdout.is_empty());
    }
}
#[test]
fn optimize_and_reject_outside_scope() {
    let r = check(json!({"kind":"minimum","arms":[[[3,1],[1,0]],[[3,1],[2,0]]]}));
    assert_eq!(r["minimum_budget"], 2);
    assert_eq!(r["center"], 3);
    let impossible = check(json!({"kind":"minimum","arms":[[[1,0],[3,0]],[[1,0]]]}));
    assert_eq!(impossible["feasible"], false);
    for input in [
        json!({"kind":"cover","budget":3,"arms":[[[3,1],[2,0]],[[6,1],[4,0]],[[5,1],[1,0]]]}),
        json!({"kind":"cover","budget":65,"arms":[[[1,0]],[[2,0]]]}),
        json!({"kind":"cover","budget":1,"arms":[[]]}),
    ] {
        let result = lab(input);
        assert!(!result.status.success() && result.stdout.is_empty());
    }
}
