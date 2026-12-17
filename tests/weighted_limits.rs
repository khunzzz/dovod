//! Exercise the inclusive resource and numeric boundaries through the public CLI.
use serde_json::{Value, json};
use std::{
    io::Write,
    process::{Command, Output, Stdio},
};

fn run(bytes: &[u8]) -> Output {
    let mut child = Command::new(env!("CARGO_BIN_EXE_dovod"))
        .args(["proof-check", "--combine", "-"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child.stdin.take().unwrap().write_all(bytes).unwrap();
    child.wait_with_output().unwrap()
}

fn report(input: &Value) -> Value {
    let out = run(&serde_json::to_vec(input).unwrap());
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    serde_json::from_slice(&out.stdout).unwrap()
}

#[test]
fn one_mib_is_inclusive() {
    let mut input = include_bytes!("../examples/weighted/path.json").to_vec();
    input.resize(1 << 20, b' ');
    assert!(run(&input).status.success());
    input.push(b' ');
    let out = run(&input);
    assert_eq!(out.status.code(), Some(1));
    assert!(out.stdout.is_empty());
    assert!(String::from_utf8_lossy(&out.stderr).contains("1048576 bytes"));
}

#[test]
fn cumulative_limit_counts_all_certificates() {
    let geom = |n: usize| (0..n).map(|j| json!([1, [j]])).collect::<Vec<_>>();
    let mut coeff = vec![0; 383];
    for i in 0..256 {
        for j in 0..128 {
            coeff[i + j] += 1;
        }
    }
    let f: Vec<_> = coeff
        .iter()
        .enumerate()
        .map(|(j, c)| json!([c, [j]]))
        .collect();
    let proof = json!({"h":[],"multipliers":[geom(128),[]]});
    let mut data = json!({"schema":"dovod-weighted-bn254-v1","variables":1,"inputs":0,
        "observation":f,"generators":[geom(256),[[1,[1]]]],"certificates":[proof,proof],
        "profiles":[{"weights":[1],"budget":382}]});
    assert_eq!(report(&data)["verified_identities"], 2);
    data["certificates"][1]["multipliers"][1] = json!([[1, [0]]]);
    let out = run(&serde_json::to_vec(&data).unwrap());
    assert_eq!(out.status.code(), Some(1));
    assert!(out.stdout.is_empty());
    assert!(String::from_utf8_lossy(&out.stderr).contains("65536 term products"));
}

#[test]
fn maximum_product_degree_does_not_wrap() {
    let exps = vec![u16::MAX; 64];
    let weights = vec![u32::MAX; 64];
    let expected = 2 * 64 * u64::from(u16::MAX) * u64::from(u32::MAX);
    let data = json!({"schema":"dovod-weighted-bn254-v1","variables":64,"inputs":0,"observation":[],
        "generators":[[[1,exps]],[[1,exps]]],
        "certificates":[{"h":[],"multipliers":[[[1,exps]],[[-1,exps]]]}],
        "profiles":[{"weights":weights,"budget":expected-1}]});
    let r = report(&data);
    assert_eq!(r["costs"], json!([[expected]]));
    assert_eq!(r["affine"]["uniform_slack"], 1);
}
